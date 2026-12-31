"""Checks every value from the model against the text of the page it cites.

The model's own confidence is never asked for. A value is `grounded` when its evidence is on
the cited page and the value can be read from that evidence. Everything is read from the
page's copy of the evidence, not from the model's copy.

Pages the model saw as images have no reliable text to check against. Their values are never
grounded and their confidence stays below the review threshold; it is only a little higher
when the poor OCR text happens to agree.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cached_property

from rapidfuzz import fuzz

from app.core.config import get_settings
from app.extraction.parsing import (
    ParsedAmount,
    choose_date,
    clean_text,
    currencies_for_symbol,
    currency_marks,
    detect_day_first,
    detect_decimal_mark,
    find_amounts,
    find_currencies,
    find_dates,
    parse_amount,
    parse_currency,
)
from app.extraction.replies import FieldReply, LineReply
from app.schemas.pipeline import (
    ExtractedField,
    ExtractedLineItem,
    PageContent,
    ReadMethod,
)

_DIGITAL_CONFIDENCE = 0.99
_UNKNOWN_OCR_CONFIDENCE = 0.5
_FUZZY_SCORE = 90
_DESCRIPTION_SCORE = 75
_LOOKALIKES = str.maketrans("!1|i0589$", "llllosbgs")
_FUZZY_QUALITY = 0.95
_MIN_FUZZY_LENGTH = 6
_MAX_FIELD_EVIDENCE = 300
_MAX_LINE_EVIDENCE = 2000
_MAX_INVOICE_NUMBER = 128
_NOTHING = frozenset({"", "-", "--", "n/a", "na", "none", "null", "nil", "unknown", "not found"})


_CODE = r"(?<![^\W\d_])(?:[A-Z]{3}|US ?\$|[ACS]\$|NZ\$|HK\$)(?![^\W\d_])"
_CURRENCY_USE = re.compile(
    rf"{_CODE}[ \t]*-?\$?[ \t]*\d[\d,. ']*[.,]\d{{2}}(?!\d)"
    rf"|(?<![\d.,])\d[\d,. ']*[.,]\d{{2}}[ \t]*{_CODE}"
    rf"|(?i:currency|amounts?|prices?|payable|payment|total)\b[^\n\d]{{0,20}}?{_CODE}"
)


_OTHER_DATE = re.compile(
    r"\b(?:due(?: date| on| by)?|pay(?:able|ment)?(?: due)?(?: by| before| on| date)"
    r"|deliver(?:y|ed)(?: date| on)?|ship(?:ped|ping)?(?: date| on)|order(?: date|ed on)"
    r"|valid until|expir(?:y|es)(?: date| on)?|fällig(?:keit)?(?: am)?|zahlbar bis|échéance)\b",
    re.IGNORECASE,
)
_ISSUE_DATE = re.compile(
    r"\b(?:date|dated|issued|invoice|datum|rechnungsdatum|fecha|data)\b", re.IGNORECASE
)


@dataclass(frozen=True)
class Match:
    """The page's own copy of the evidence. Wide gaps between words are tabs."""

    text: str
    exact: bool


class SourcePage:
    def __init__(self, page: PageContent, *, seen_as_image: bool) -> None:
        self.number = page.page_number
        self.reliable = not page.needs_vision
        self.seen_as_image = seen_as_image
        self.scanned = page.method is ReadMethod.OCR
        if self.scanned:
            confidence = page.confidence
            self.confidence = _UNKNOWN_OCR_CONFIDENCE if confidence is None else confidence
        else:
            self.confidence = _DIGITAL_CONFIDENCE
        # Same length as `flat`, so that a position in one is a position in the other.
        self.lines = [line for line in clean_text(page.text).splitlines() if line.strip()]
        self.shown = _mark_gaps(clean_text(page.text))
        self.flat = _lower(self.shown.replace("\t", " "))

    @cached_property
    def _squeezed(self) -> tuple[str, list[int]]:
        return _squeeze(self.flat)

    @cached_property
    def _loosened(self) -> tuple[str, list[int]]:
        return _loosen(self.shown)

    def locate(self, evidence: str) -> Match | None:
        needle = _lower(_mark_gaps(clean_text(evidence)).replace("\t", " ")).strip()
        if not needle:
            return None
        span = _find(needle, self.flat)
        if span is None:
            span = _find_in(_squeeze(needle)[0], self._squeezed)
        exact = span is not None
        if span is None and self.scanned:
            span = _find_in(_loosen(needle)[0], self._loosened)
        if span is None:
            span = self._find_similar(needle)
        if span is None:
            return None
        start, end = self._widen(*span)
        text = self.shown[start:end]
        return Match(_repair_marks(text) if self.scanned else text, exact)

    def row_of(self, description: str) -> Match | None:
        """The line with this description and the one below it, where receipts put the price."""
        needle = _squeeze(_lower(description))[0]
        for i, line in enumerate(self.lines):
            if needle and needle in _squeeze(_lower(line.replace("\t", " ")))[0]:
                return Match(_mark_gaps("\n".join(self.lines[i : i + 2])), exact=True)
        return None

    def contexts_of(self, value: str) -> list[str]:
        """Each line with the value and the two above it, where labels of columns stand."""
        needle = _squeeze(_lower(value))[0]
        return [
            "\n".join(self.lines[max(0, i - 2) : i + 1])
            for i, line in enumerate(self.lines)
            if needle and needle in _squeeze(_lower(line))[0]
        ]

    def lines_with(self, evidence: str) -> list[str]:
        """Lines that hold the evidence. A line without words is given with the one above it."""
        needle = _squeeze(_lower(_mark_gaps(clean_text(evidence)).replace("\t", " ")))[0]
        found = []
        for i, line in enumerate(self.lines):
            if needle and needle in _squeeze(_lower(line.replace("\t", " ")))[0]:
                has_words = any(ch.isalpha() for ch in line)
                found.append(line if has_words or i == 0 else f"{self.lines[i - 1]}\n{line}")
        return found

    def _find_similar(self, needle: str) -> tuple[int, int] | None:
        if len(needle) < _MIN_FUZZY_LENGTH:
            return None
        best = fuzz.partial_ratio_alignment(needle, self.flat, score_cutoff=_FUZZY_SCORE)
        if best is None or len(needle) > len(self.flat):
            return None
        start, end = best.dest_start, best.dest_end
        while start > 0 and self.flat[start - 1] in "0123456789.,":
            start -= 1
        while end < len(self.flat) and self.flat[end] in "0123456789.,":
            end += 1
        wanted, found = _digit_groups(needle), _digit_groups(self.flat[start:end])
        if self.scanned:
            # OCR gains and loses spaces inside numbers. The value is checked separately.
            wanted, found = ["".join(wanted)], ["".join(found)]
        return (start, end) if wanted == found else None

    def _widen(self, start: int, end: int) -> tuple[int, int]:
        """Takes in what the model left out of a number or code it cut short: the rest of
        the code, leading digit groups, a sign or a percent mark."""
        if self.shown[start].isalnum():
            before = re.search(r"(?:[^\W_][-/]?)*$", self.shown[max(0, start - 40) : start])
            start -= len(before.group()) if before else 0
        if self.shown[end - 1].isalnum():
            after = re.match(r"(?:[-/]?[^\W_])*(?: ?%)?", self.shown[end : end + 40])
            end += after.end() if after else 0
        if re.match(r"\d{3}(?!\d)", self.shown[start:end]):
            group = re.search(
                r"(?<!\d)\d{1,3}(?: \d{3})* $", self.shown[max(0, start - 24) : start]
            )
            if group:
                start -= len(group.group())
        sign = re.search(
            r"(?:^|(?<=[\s:]))[-(][^\w\s]{0,2}$", self.shown[max(0, start - 4) : start]
        )
        if sign and re.match(r"[\d(]|[^\w\s]{1,3}\d|[A-Z]{3} ?\d", self.shown[start:end]):
            start -= len(sign.group())
        closing = re.match(r"[)-](?=\s|$)", self.shown[end : end + 2])
        if closing and self.shown[end - 1 : end].isdigit():
            end += 1
        return start, end


def _mark_gaps(text: str) -> str:
    """Up to two spaces separate words. Anything wider separates table cells."""
    return re.sub(r"\s+", lambda m: " " if m.group() in (" ", "  ") else "\t", text.strip())


def _repair_marks(text: str) -> str:
    """OCR mixes up points and commas, and puts a space after them. In 2.002.74 only the last
    mark can be the decimal, and `6. 03` is 6.03."""
    text = re.sub(r"(?<=\d)([.,]) (?=\d{2}(?!\d))", r"\1", text)
    return re.sub(
        r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+)[.,](\d{2})(?![\d.,]*\d)",
        lambda m: f"{re.sub('[.,]', '', m[1])}.{m[2]}",
        text,
    )


def _lower(text: str) -> str:
    return "".join(low if len(low := ch.lower()) == 1 else ch for ch in text)


def _squeeze(text: str) -> tuple[str, list[int]]:
    """Drops spaces except between digits, where they separate two numbers."""
    kept = [
        i
        for i, ch in enumerate(text)
        if ch != " " or (0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit())
    ]
    return "".join(text[i] for i in kept), kept


def _find(needle: str, text: str) -> tuple[int, int] | None:
    """An occurrence that does not cut a number in two."""
    start = text.find(needle)
    while start >= 0:
        end = start + len(needle)
        cut_before = needle[0].isdigit() and re.search(
            r"\d[.,']?$", text[max(0, start - 2) : start]
        )
        cut_after = needle[-1].isdigit() and re.match(r"[.,']?\d", text[end : end + 2])
        if not cut_before and not cut_after:
            return start, end
        start = text.find(needle, start + 1)
    return None


def _loosen(text: str) -> tuple[str, list[int]]:
    """For OCR text, which gains and loses spaces inside numbers and mixes up points and
    commas. The value is still read from the page's own characters."""
    kept = [
        i
        for i, ch in enumerate(text)
        if ch != " " and (ch != "\t" or (text[i - 1].isdigit() and text[i + 1].isdigit()))
    ]
    return _lower("".join(text[i] for i in kept)).replace(".", ","), kept


def _find_in(needle: str, reduced: tuple[str, list[int]]) -> tuple[int, int] | None:
    """Position in the full text of a match in text that had characters taken out."""
    text, positions = reduced
    span = _find(needle, text) if needle else None
    return (positions[span[0]], positions[span[1] - 1] + 1) if span else None


def _digit_groups(text: str) -> list[str]:
    return re.findall(r"\d+", text)


def _given(text: str | None) -> str | None:
    if text is None:
        return None
    text = " ".join(clean_text(text).split())
    return None if text.lower() in _NOTHING else text


class Sources:
    """The pages of one invoice, and the number and date conventions they use."""

    def __init__(self, pages: Sequence[PageContent], image_pages: set[int]) -> None:
        self.pages = {
            page.page_number: SourcePage(page, seen_as_image=page.page_number in image_pages)
            for page in pages
        }
        text = "\n".join(page.shown for page in self.pages.values())
        self.decimal_mark = detect_decimal_mark(text)
        self.day_first = detect_day_first(text)

    def learn_from(self, amounts: Sequence[str | None]) -> None:
        """Image pages have no text, so the printed amounts the model copied must do."""
        if self.decimal_mark is None:
            self.decimal_mark = detect_decimal_mark("\n".join(a for a in amounts if a))

    def page_number(self, cited: int | None) -> int | None:
        if cited in self.pages:
            return cited
        return next(iter(self.pages)) if len(self.pages) == 1 else None

    def locate(self, evidence: str | None, page: int | None, limit: int) -> Match | None:
        if evidence is None or page is None or len(evidence) > limit:
            return None
        return self.pages[page].locate(evidence)

    def lines_with(self, evidence: str | None, page: int | None) -> list[str]:
        if evidence is None or page not in self.pages:
            return []
        return self.pages[page].lines_with(evidence) or [evidence]

    def confidence(self, page: int | None, match: Match | None, supported: bool) -> float:
        """`supported` means that the value can be read from the matched text."""
        minimum = get_settings().field_min_confidence
        source = self.pages.get(page) if page is not None else None
        if source is not None and not source.reliable:
            return max(0.0, minimum - 0.05) if match and supported else minimum * 0.8
        if source is None or match is None or not supported:
            return minimum * 0.5
        return source.confidence * (1 if match.exact else _FUZZY_QUALITY)

    def is_grounded(self, page: int | None, match: Match | None, supported: bool) -> bool:
        source = self.pages.get(page) if page is not None else None
        return bool(source and source.reliable and match and supported)


def ground_amount(
    reply: FieldReply, sources: Sources, *, ignore_sign: bool = False
) -> ExtractedField[Decimal]:
    printed = _given(reply.value)
    if printed is None:
        return ExtractedField()
    parsed = parse_amount(printed, sources.decimal_mark)

    def supported(text: str) -> bool:
        if parsed is None or parsed.ambiguous:
            return False
        if ignore_sign:
            found = find_amounts(text, sources.decimal_mark)
            return any(abs(amount.value) == abs(parsed.value) for amount in found)
        return _has_amount(text, parsed, sources)

    return _ground(reply, sources, parsed.value if parsed else None, supported, needs_quote=True)


def ground_date(reply: FieldReply, sources: Sources) -> tuple[ExtractedField[date], bool]:
    """The field, and whether day and month could be the other way round."""
    printed = _given(reply.value)
    if printed is None:
        return ExtractedField(), False
    options = find_dates(printed)
    if len(options) != 1:
        return _ground(reply, sources, None, lambda text: False), False
    parsed = choose_date(options[0], sources.day_first)

    def supported(text: str) -> bool:
        if sources.day_first is None:
            return any(parsed.value in readings for readings in find_dates(text))
        return any(
            parsed.value == choose_date(readings, sources.day_first).value
            for readings in find_dates(text)
        )

    field = _ground(reply, sources, parsed.value, supported)
    if _is_another_date(printed, field, sources):
        field.confidence = min(field.confidence, get_settings().field_min_confidence * 0.8)
    # The model may have rewritten 03/04/2026 as 2026-04-03, which hides the doubt.
    readings = [r for r in find_dates(field.evidence or "") if parsed.value in r]
    hidden = sources.day_first is None and readings and all(len(r) > 1 for r in readings)
    return field, parsed.ambiguous or bool(hidden)


def _is_another_date(printed: str, field: ExtractedField[date], sources: Sources) -> bool:
    """Whether every place with this date names only a due or delivery date nearby."""
    page = sources.pages.get(field.page) if field.page is not None else None
    contexts = page.contexts_of(printed) if page else []
    return bool(contexts) and all(
        _OTHER_DATE.search(text) and not _ISSUE_DATE.search(_OTHER_DATE.sub(" ", text))
        for text in contexts
    )


def ground_text(reply: FieldReply, sources: Sources) -> ExtractedField[str]:
    value = _given(reply.value)
    if value is None:
        return ExtractedField()
    return _ground(reply, sources, value, lambda text: _has_text(text, value))


def ground_invoice_number(reply: FieldReply, sources: Sources) -> ExtractedField[str]:
    value = (_given(reply.value) or "").lstrip("# ")
    if not value:
        return ExtractedField()
    code = re.compile(rf"(?<![^\W_])(?<!\w[-/]){re.escape(_lower(value))}(?![^\W_])(?![-/]\w)")
    return _ground(
        reply,
        sources,
        value if len(value) <= _MAX_INVOICE_NUMBER else None,
        lambda text: bool(code.search(_lower(text.replace("\t", " ")))),
    )


def ground_currency(reply: FieldReply, sources: Sources) -> ExtractedField[str]:
    printed = _given(reply.value)
    if printed is None:
        return ExtractedField()
    currency = parse_currency(printed)
    field = _ground(reply, sources, currency, lambda text: currency in find_currencies(text)[0])
    if field.grounded:
        return field
    _, shared = find_currencies(f"{printed} {field.evidence or ''}")
    settled = _settle_currency(shared, sources)
    if settled is not None and currency in (None, settled.value):
        return settled
    return field


def _settle_currency(symbols: set[str], sources: Sources) -> ExtractedField[str] | None:
    """A bare `$` is settled only if the invoice uses exactly one dollar code as a currency:
    beside an amount or after a word such as `currency`. `CAD drawings` does not count."""
    if len(symbols) != 1:
        return None
    possible = currencies_for_symbol(next(iter(symbols)))
    named = [
        (page.number, match.group().strip(), currency)
        for page in sources.pages.values()
        for match in _CURRENCY_USE.finditer(page.shown)
        for _, currency in currency_marks(match.group())
        if currency in possible
    ]
    if len({currency for _, _, currency in named}) != 1:
        return None
    page, evidence, currency = named[0]
    reply = FieldReply(value=currency, evidence=evidence, page=page)
    return _ground(reply, sources, currency, lambda text: True)


def currency_beside_total(total: ExtractedField[Decimal], sources: Sources) -> ExtractedField[str]:
    """The currency mark printed with a confirmed total, when the model returned none."""
    if not total.grounded or total.evidence is None:
        return ExtractedField()
    match = sources.locate(total.evidence, total.page, _MAX_FIELD_EVIDENCE)
    codes, shared = find_currencies(match.text if match else "")
    marks = codes or shared
    if len(marks) != 1:
        return ExtractedField()
    reply = FieldReply(value=next(iter(marks)), evidence=total.evidence, page=total.page)
    return ground_currency(reply, sources)


def ground_line(reply: LineReply, sources: Sources) -> ExtractedLineItem:
    page = sources.page_number(reply.page)
    evidence = _given(reply.evidence)
    match = sources.locate(evidence, page, _MAX_LINE_EVIDENCE)
    description = _given(reply.description)
    if match is None and description is not None and page is not None:
        match = sources.pages[page].row_of(description)
    supported = match is not None and (description is None or _has_text(match.text, description))
    numbers: dict[str, Decimal | None] = {}
    unseen: list[str] = []
    for name in ("quantity", "unit_price", "amount"):
        printed = _given(getattr(reply, name))
        if printed is not None and name == "quantity":
            printed = re.sub(r"(?<=\d)\s*[^\W\d_][^\d]*$", "", printed)
        parsed = parse_amount(printed, sources.decimal_mark) if printed else None
        numbers[name] = parsed.value if parsed else None
        if printed is None:
            continue
        if parsed is None or parsed.ambiguous:
            supported = False
        elif match is None or not _has_amount(match.text, parsed, sources, split_spaces=True):
            unseen.append(name)
    if unseen and not _is_confirmed_by_product(unseen, numbers, sources, page):
        supported = False
    return ExtractedLineItem(
        description=description,
        **numbers,
        evidence=evidence,
        page=page,
        grounded=sources.is_grounded(page, match, supported),
    )


def confirm_lines(
    lines: Sequence[ExtractedLineItem],
    subtotal: ExtractedField[Decimal],
    total: ExtractedField[Decimal],
    sources: Sources,
) -> None:
    """Lines that multiply out and add up to the confirmed subtotal are right, even where OCR
    missed a digit. The description must still resemble something on the page."""
    target = subtotal if subtotal.value is not None else total
    amounts = [line.amount for line in lines if line.amount is not None]
    if not target.grounded or len(amounts) != len(lines) or sum(amounts) != target.value:
        return
    for line in lines:
        if line.quantity is None or line.unit_price is None or line.page not in sources.pages:
            continue
        page = sources.pages[line.page]
        product = (line.quantity * line.unit_price).quantize(Decimal("0.01"))
        likeness = fuzz.partial_ratio(_lower(line.description or ""), page.flat)
        if (
            page.reliable
            and line.amount.quantize(Decimal("0.01")) == product
            and likeness >= _DESCRIPTION_SCORE
        ):
            line.grounded = True


def _is_confirmed_by_product(
    unseen: list[str], numbers: dict[str, Decimal | None], sources: Sources, page: int | None
) -> bool:
    """OCR often drops a digit that the model reads from the image. One such number is trusted
    if quantity x price = amount holds with the other two, which OCR did see."""
    quantity, price, amount = (numbers[name] for name in ("quantity", "unit_price", "amount"))
    if len(unseen) != 1 or page is None or not sources.pages[page].seen_as_image:
        return False
    if quantity is None or price is None or amount is None or not amount:
        return False
    return (quantity * price).quantize(Decimal("0.01")) == amount.quantize(Decimal("0.01"))


def _ground[T](
    reply: FieldReply,
    sources: Sources,
    value: T | None,
    supports: Callable[[str], bool],
    *,
    needs_quote: bool = False,
) -> ExtractedField[T]:
    page = sources.page_number(reply.page)
    evidence = _given(reply.evidence)
    match = sources.locate(evidence, page, _MAX_FIELD_EVIDENCE)
    supported = match is not None and supports(match.text)
    if not supported and not needs_quote:
        # The quote may be inexact although the value itself is printed on the page. An amount
        # needs its quote, because the same number can stand for many things.
        printed = _given(reply.value)
        found = sources.locate(printed, page, _MAX_FIELD_EVIDENCE)
        if found is not None and supports(found.text):
            match, supported, evidence = found, True, printed
    return ExtractedField(
        value=value,
        # What the model copied is kept when it could not be parsed, for the reviewer.
        evidence=evidence or (_given(reply.value) if value is None else None),
        page=page,
        confidence=round(sources.confidence(page, match, supported), 3) if value is not None else 0,
        grounded=value is not None and sources.is_grounded(page, match, supported),
    )


def _has_amount(
    text: str, wanted: ParsedAmount, sources: Sources, *, split_spaces: bool = False
) -> bool:
    found = find_amounts(text, sources.decimal_mark, split_spaces=split_spaces)
    return any(amount.value == wanted.value for amount in found)


def _look_alike(text: str) -> str:
    return _squeeze(text)[0].translate(_LOOKALIKES)


def _has_text(text: str, value: str) -> bool:
    haystack, needle = _lower(text.replace("\t", " ")), _lower(value)
    if _squeeze(needle)[0] in _squeeze(haystack)[0]:
        return True
    if len(needle) < _MIN_FUZZY_LENGTH or len(haystack) < 0.9 * len(needle):
        return False
    # `Schoo!` is School badly read. `Pinebrook` for `Pinecrook` is a different name.
    return _look_alike(needle) in _look_alike(haystack)
