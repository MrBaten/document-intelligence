"""Splits the pages of a document into invoices, using only text patterns.

A page starts a new invoice when it says so: its own "page 1 of n", a different invoice
number, a date together with a customer or a number, or an invoice heading after the
previous invoice showed its total.

When there is no such signal the page continues the current invoice, so terms, annexes and
long tables stay together. The exception is a scanned page whose text cannot be read: it
becomes an invoice of its own, because joining two invoices would hide one of them, while a
page split off by mistake shows up for review with fields missing.

Blank and failed pages belong to the invoice before them, or to the first invoice if they
come at the start. Several invoices on one page are not separated.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from app.extraction.parsing import clean_text, find_dates
from app.schemas.pipeline import PageContent, ReadMethod

_DOCUMENT_WORDS = (
    r"(?:tax |vat |sales |commercial |proforma |pro forma |pro-forma )?(?:invoice|bill|receipt)"
    r"|credit (?:note|memo|invoice)|debit note"
    r"|inv\.?|rechnung|gutschrift|facture|avoir|factura|recibo|fattura|ricevuta|fatura|factuur"
)
_NUMBER_WORDS = r"(?:no|nos|nr|num|number|nummer|numero|número|numéro|n°|nº|n|#|id|ref|reference)"
_NUMBER_LABEL = re.compile(
    rf"(?P<before>[^\n]{{0,25}})\b(?:{_DOCUMENT_WORDS})s?[ \t]*[-_]?[ \t]*"
    rf"(?:{_NUMBER_WORDS}(?![^\W\d_])[.:]?[ \t]*)+[:#.\-]*",
    re.IGNORECASE,
)
_GLUED_LABEL = re.compile(r"\b(?:rechnungs|factuur)-?(?:nummer|nr)\b\.?[ \t]*[:#]*", re.IGNORECASE)
_HASH_LABEL = re.compile(
    rf"(?:^|\n|[ \t]{{2}})[ \t]*(?:{_DOCUMENT_WORDS})[ \t]*[#:][ \t]*", re.IGNORECASE
)
# A title with the number beside it: `Sales Invoice L000082`.
_TITLE_LABEL = re.compile(
    rf"(?:^|\n|[ \t]{{2}})[ \t]*(?:{_DOCUMENT_WORDS})[ \t]+(?=[A-Z0-9./\-]*\d)", re.IGNORECASE
)
_PARTY_LABEL = re.compile(
    r"(?:^|\n|[ \t]{2})[ \t]*(?:bill(?:ed)? to|sold to|invoiced? to|customer|client|buyer|consignee"
    r"|kunde|rechnung an|client|cliente|factur[ée]e? [àa]|acheteur)\b",
    re.IGNORECASE,
)
_OTHER_INVOICE = re.compile(
    r"\b(?:original|related|previous|against|for|ref|reference|your|credited|corrects?"
    r"|(?<!bill )(?<!ship )(?<!sold )to)[.:]? ?$",
    re.IGNORECASE,
)
_CODE = re.compile(r"(?<![\w.,/-])[A-Z0-9][A-Z0-9./_\-]*", re.IGNORECASE)
_PAGE_OF = re.compile(
    r"\b(?:page|pg|seite|página|pagina|pag)\.?\s*(?:no\.?\s*)?(\d{1,4})\s*"
    r"(?:of|/|von|de|di|sur|van)\s*(\d{1,4})\b",
    re.IGNORECASE,
)
_HEADING = re.compile(rf"\W*(?:{_DOCUMENT_WORDS})\W*(?:original|copy|duplicate)?\W*", re.IGNORECASE)
_TOTAL_LINE = re.compile(
    r"(?<!sub)(?<!sub )(?<!sub-)\b(?:grand total|invoice total|total(?: amount)?(?: due| payable)?"
    r"|amount due|balance due|total ttc|gesamtbetrag|gesamtsumme|importe total|totale|totaal)\b"
    r"(?!\s+(?:pages|items|quantity|qty|hours|weight|units)\b)"
    r"[^\n\d]{0,40}(?:\n[^\n\d]{0,10})?\d",
    re.IGNORECASE,
)
_HEADING_LINES = 15
_LOOKALIKES = str.maketrans("OQILSBZ", "0011582")


@dataclass(frozen=True)
class _Number:
    text: str
    scanned: bool

    def same_as(self, other: "_Number") -> bool:
        if self.scanned or other.scanned:
            return self.text.translate(_LOOKALIKES) == other.text.translate(_LOOKALIKES)
        return self.text == other.text


@dataclass
class _PageSignals:
    readable: bool
    number: _Number | None
    heading: bool
    has_total: bool
    has_date: bool
    has_party: bool
    counter: tuple[int, int] | None


def segment_pages(pages: Sequence[PageContent]) -> list[tuple[int, int]]:
    """First and last page number of each invoice, in order.

    The ranges cover every page. The list is empty if no page has any content.
    """
    pages = sorted(pages, key=lambda page: page.page_number)
    content = [page for page in pages if _has_content(page)]
    if not content:
        return []
    signals = [_read_signals(page) for page in content]
    _drop_file_counter(content, signals)

    starts = [pages[0].page_number]
    current = _Current(signals[0])
    for page, page_signals in zip(content[1:], signals[1:], strict=True):
        if current.ends_before(page_signals):
            starts.append(page.page_number)
            current = _Current(page_signals)
        else:
            current.add(page_signals)
    ends = [start - 1 for start in starts[1:]] + [pages[-1].page_number]
    return list(zip(starts, ends, strict=True))


def has_total(text: str) -> bool:
    return bool(_TOTAL_LINE.search(text))


def is_document_title(text: str) -> bool:
    return bool(_HEADING.fullmatch(text))


class _Current:
    """What is known about the invoice being collected."""

    def __init__(self, first: _PageSignals) -> None:
        self.number = first.number
        self.total_seen = first.has_total
        self.counter = first.counter
        self.last_readable = first.readable

    def add(self, page: _PageSignals) -> None:
        self.number = self.number or page.number
        self.total_seen |= page.has_total
        self.counter = page.counter or self.counter
        self.last_readable = page.readable

    def ends_before(self, page: _PageSignals) -> bool:
        if page.counter and page.counter[0] == 1:
            return True
        if page.number and self.number:
            return not page.number.same_as(self.number)
        if page.counter and self.counter:
            follows = (self.counter[0] + 1, self.counter[1])
            if page.counter == follows:
                return False
        if not page.readable or not self.last_readable:
            return True
        # An invoice states who is billed, or its number, once: beside its date, at the top.
        if page.has_date and (page.has_party or page.number):
            return True
        if not self.total_seen:
            return False
        return page.heading or page.number is not None or (page.has_total and page.has_date)


def _has_content(page: PageContent) -> bool:
    return page.needs_vision or (page.error is None and bool(page.text.strip()))


def _read_signals(page: PageContent) -> _PageSignals:
    text = clean_text(page.text)
    counter = _PAGE_OF.search(text)
    lines = [line for line in text.splitlines() if line.strip()]
    number = _find_number(text, scanned=page.method is ReadMethod.OCR)
    # A title may share its line with the company name, in a column of its own.
    heading = any(
        is_document_title(part)
        for line in lines[:_HEADING_LINES]
        for part in re.split(r"\t|\s{2,}", line.strip())
    )
    total = has_total(text)
    return _PageSignals(
        # Poor OCR text counts only if a pattern was recognised in it.
        readable=not page.needs_vision or bool(number or heading or total or counter),
        number=number,
        heading=heading,
        has_total=total,
        has_date=bool(find_dates(text)),
        has_party=bool(_PARTY_LABEL.search(text)),
        counter=(int(counter[1]), int(counter[2])) if counter else None,
    )


def _drop_file_counter(pages: Sequence[PageContent], signals: Sequence[_PageSignals]) -> None:
    """A counter that runs over the whole file says nothing about single invoices."""
    counters = [
        (page.page_number, signal.counter)
        for page, signal in zip(pages, signals, strict=True)
        if signal.counter
    ]
    last_page = pages[-1].page_number
    if len(counters) > 1 and all(
        number == counter[0] and counter[1] >= last_page for number, counter in counters
    ):
        for signal in signals:
            signal.counter = None


def _find_number(text: str, *, scanned: bool) -> _Number | None:
    return next(_labelled_numbers(text, scanned=scanned), None)


def _labelled_numbers(text: str, *, scanned: bool) -> Iterator[_Number]:
    for pattern in (_NUMBER_LABEL, _GLUED_LABEL, _HASH_LABEL, _TITLE_LABEL):
        for match in pattern.finditer(text):
            if "before" in match.groupdict() and _OTHER_INVOICE.search(match["before"]):
                continue
            number = _number_after(text, match.end())
            if number:
                key = "".join(ch for ch in number.upper() if ch.isalnum())
                yield _Number(key, scanned)


def names_several_invoices(pages: Sequence[PageContent]) -> bool:
    """Whether the labels on these pages give different numbers for the invoice itself."""
    found: list[_Number] = []
    for page in pages:
        text = clean_text(page.text)
        for number in _labelled_numbers(text, scanned=page.method is ReadMethod.OCR):
            if not any(number.same_as(known) for known in found):
                found.append(number)
    return len(found) > 1


def _number_after(text: str, position: int) -> str | None:
    """The first code on the label's line, or on the next line when labels are headings."""
    lines = text[position : position + 400].split("\n")
    for line in [lines[0], *[rest for rest in lines[1:] if rest.strip()][:1]]:
        for match in _CODE.finditer(line):
            code = match.group().rstrip("./-_")
            if not any(ch.isdigit() for ch in code):
                continue
            if find_dates(code) or re.fullmatch(r"\d+[.,]\d{2}", code):
                continue
            return code
    return None
