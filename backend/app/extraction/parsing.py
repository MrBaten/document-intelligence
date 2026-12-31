"""Reads amounts, dates and currencies from the text printed in a document.

Currency policy: a code or a symbol that belongs to one currency (EUR, US$, ₹) is accepted.
A bare `$`, `¥`, `kr` or `Rs` is shared by several currencies and is never resolved by
guessing; the caller may settle it only with a code printed elsewhere in the same invoice.
A bare `£` is read as GBP because the other pound currencies are written with their code.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.validation.currencies import CURRENCY_CODES


class DecimalMark(StrEnum):
    POINT = "."
    COMMA = ","


@dataclass(frozen=True)
class ParsedAmount:
    value: Decimal
    # True when 1.234 could be one thousand or one and a bit.
    ambiguous: bool = False


@dataclass(frozen=True)
class ParsedDate:
    value: date
    ambiguous: bool = False


_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−﹣－"), "-")
_QUOTES = dict.fromkeys(map(ord, "‘’`´′"), "'")


def clean_text(text: str) -> str:
    """One form for look-alike characters, so that copies can be compared."""
    if text.isascii() and text.isprintable() and "`" not in text:
        return text
    text = unicodedata.normalize("NFKC", text).translate(_DASHES | _QUOTES)
    return "".join(ch for ch in text if ch.isprintable() or ch in "\n\t")


# Currency

_SYMBOLS = {
    "US$": "USD", "U.S.$": "USD", "$US": "USD", "A$": "AUD", "AU$": "AUD", "C$": "CAD",
    "CA$": "CAD", "CDN$": "CAD", "NZ$": "NZD", "HK$": "HKD", "S$": "SGD", "SG$": "SGD",
    "NT$": "TWD", "MX$": "MXN", "R$": "BRL", "€": "EUR", "£": "GBP", "₹": "INR", "₩": "KRW",
    "₺": "TRY", "₽": "RUB", "₴": "UAH", "₫": "VND", "₪": "ILS", "₱": "PHP", "₦": "NGN",
    "฿": "THB", "₸": "KZT", "₾": "GEL", "₵": "GHS", "₡": "CRC", "₲": "PYG", "zł": "PLN",
    "Kč": "CZK", "Ft": "HUF", "RM": "MYR", "Rp": "IDR", "CN¥": "CNY", "JP¥": "JPY",
    "Euro": "EUR", "Euros": "EUR", "euro": "EUR", "euros": "EUR", "EURO": "EUR",
}  # fmt: skip
_SHARED_SYMBOLS = {
    "$": frozenset(
        "USD AUD CAD NZD HKD SGD TWD MXN ARS CLP COP UYU BSD BBD BMD BZD BND DOP FJD GYD JMD "
        "KYD LRD NAD SBD SRD TTD XCD".split()
    ),
    "¥": frozenset({"JPY", "CNY"}),
    "kr": frozenset({"SEK", "NOK", "DKK", "ISK"}),
    "Rs": frozenset({"INR", "PKR", "LKR", "NPR", "MUR", "SCR"}),
}
_ALL_SYMBOLS = sorted({*_SYMBOLS, *_SHARED_SYMBOLS}, key=len, reverse=True)


def _symbol_pattern(symbol: str) -> str:
    pattern = re.escape(symbol)
    if symbol[0].isalpha():
        pattern = r"(?<![^\W\d_])" + pattern
    if symbol[-1].isalpha():
        pattern += r"(?![^\W\d_])\.?"
    return pattern


_CURRENCY = re.compile(
    r"(?<![^\W\d_])(?P<code>" + "|".join(sorted(CURRENCY_CODES)) + r")(?![^\W\d_])"
    r"|(?P<symbol>" + "|".join(map(_symbol_pattern, _ALL_SYMBOLS)) + ")"
)


def currency_marks(text: str) -> list[tuple[str, str | None]]:
    """Each currency code or symbol as printed, with its ISO code unless it is shared."""
    marks = []
    for match in _CURRENCY.finditer(text):
        printed = match.group()
        code = match["code"] or _SYMBOLS.get(printed.removesuffix("."))
        marks.append((printed, code))
    return marks


def find_currencies(text: str) -> tuple[set[str], set[str]]:
    """ISO codes named in the text, and shared symbols that do not settle a currency."""
    marks = currency_marks(text)
    codes = {code for _, code in marks if code}
    return codes, {printed.removesuffix(".") for printed, code in marks if not code}


def parse_currency(text: str) -> str | None:
    """The one currency the text names, or None if it names none, several or a bare `$`."""
    text = clean_text(text).strip()
    if text.upper() in CURRENCY_CODES:
        return text.upper()
    codes, _ = find_currencies(text)
    return next(iter(codes)) if len(codes) == 1 else None


def currencies_for_symbol(symbol: str) -> frozenset[str]:
    return _SHARED_SYMBOLS[symbol]


# Amounts

_POINT_STYLE = re.compile(
    r"(?<![\d.,])(?:\d{1,3}(?:[, ']\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}|\d+)\.\d{2}(?![\d.,]*\d)"
)
_COMMA_STYLE = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[. ']\d{3})+|\d+),\d{2}(?![\d.,]*\d)")
_GROUPED = re.compile(r"\d{1,3}(?:[ ']\d{3})+(?:[.,]\d*)?")
_DIGITS_AND_MARKS = re.compile(r"\d*[\d.,]*\d[.,]?")


def detect_decimal_mark(text: str) -> DecimalMark | None:
    """The decimal mark used by the amounts in a text, if they clearly agree on one."""
    point = sum(1 for _ in _POINT_STYLE.finditer(text))
    comma = sum(1 for _ in _COMMA_STYLE.finditer(text))
    if point > 3 * comma:
        return DecimalMark.POINT
    if comma > 3 * point:
        return DecimalMark.COMMA
    return None


def _is_grouped(number: str, mark: str) -> bool:
    mark = re.escape(mark)
    return bool(
        re.fullmatch(rf"\d{{1,3}}(?:{mark}\d{{3}})+", number)
        or re.fullmatch(rf"\d{{1,2}}(?:{mark}\d{{2}})+{mark}\d{{3}}", number)
    )


def _unsigned(number: str, decimal_mark: DecimalMark | None) -> ParsedAmount | None:
    if " " in number or "'" in number:
        if not _GROUPED.fullmatch(number):
            return None
        number = re.sub(r"[ ']", "", number)
        decimal_mark = decimal_mark or DecimalMark.POINT
        if number.count(".") + number.count(",") == 1:
            return ParsedAmount(Decimal(number.replace(",", ".")))
    if not _DIGITS_AND_MARKS.fullmatch(number):
        return None
    marks = {ch for ch in number if ch in ".,"}
    if not marks:
        return ParsedAmount(Decimal(number))
    last = max(marks, key=number.rfind)
    if len(marks) == 2:
        whole, fraction = number.rsplit(last, 1)
        other = "," if last == "." else "."
        if last in whole or not _is_grouped(whole, other):
            return None
        return ParsedAmount(Decimal(f"{whole.replace(other, '')}.{fraction}"))
    if number.count(last) > 1:
        return (
            ParsedAmount(Decimal(number.replace(last, ""))) if _is_grouped(number, last) else None
        )
    whole, fraction = number.split(last)
    as_decimal = Decimal(f"{whole or 0}.{fraction or 0}")
    if len(fraction) != 3 or not 1 <= len(whole) <= 3 or whole.startswith("0"):
        return ParsedAmount(as_decimal)
    as_thousands = Decimal(whole + fraction)
    if decimal_mark is None:
        # A comma before three digits is nearly always a thousands separator.
        return ParsedAmount(as_thousands, ambiguous=last == ".")
    return ParsedAmount(as_decimal if last == decimal_mark else as_thousands)


def parse_amount(text: str, decimal_mark: DecimalMark | None = None) -> ParsedAmount | None:
    """Reads text that holds one amount and nothing else but a sign and a currency."""
    text = _CURRENCY.sub(" ", clean_text(text)).strip()
    text = re.sub(r"(?<=\d)[.,]-$", "", text)
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1].strip()
    if text.startswith("-") or text.endswith("-"):
        if negative or (text.startswith("-") and text.endswith("-")):
            return None
        negative, text = True, text.strip("-").strip()
    parsed = _unsigned(re.sub(r"\s+", " ", text.removeprefix("+").strip()), decimal_mark)
    if parsed is None or not negative:
        return parsed
    return ParsedAmount(-parsed.value, parsed.ambiguous)


_SPACED_NUMBER = r"\d{1,3}(?:[ ']\d{3}(?!\d))+(?:[.,]\d+)?"
_PLAIN_NUMBER = r"\d+(?:[.,]\d+)*|(?<!\w)\.\d+"
_NUMBER = re.compile(rf"(?<!\d)(?<!\d[.,])(?:{_SPACED_NUMBER}|{_PLAIN_NUMBER})")
_UNSPACED_NUMBER = re.compile(rf"(?<!\d)(?<!\d[.,])(?:{_PLAIN_NUMBER})")
_ANY_CURRENCY = _CURRENCY.pattern.replace("?P<code>", "?:").replace("?P<symbol>", "?:")
_CURRENCY_BEFORE = re.compile(rf"(?:{_ANY_CURRENCY})\s?$")
_CURRENCY_AFTER = re.compile(rf"\s?(?:{_ANY_CURRENCY})")
_MINUS_BEFORE = re.compile(r"(?:^|[\s:(])-$|(?:^|[\t\n:])-\s$")
_CODE_BEFORE = re.compile(r"\w-$|\d/$")


def find_amounts(
    text: str, decimal_mark: DecimalMark | None = None, *, split_spaces: bool = False
) -> list[ParsedAmount]:
    """Every amount in the text with its sign. Percentages and parts of codes are left out.

    `1 234.00` is one amount. With `split_spaces` it is also read as 1 and 234.00, which is
    how neighbouring table cells look once they are joined into a line.
    """
    found = _scan(_NUMBER, text, decimal_mark)
    if split_spaces:
        found += _scan(_UNSPACED_NUMBER, text, decimal_mark)
    return found


def _scan(pattern: re.Pattern[str], text: str, mark: DecimalMark | None) -> list[ParsedAmount]:
    found = []
    for match in pattern.finditer(text):
        before, after = text[max(0, match.start() - 12) : match.start()], text[match.end() :][:12]
        if re.match(r"\s?%", after):
            continue
        currency = _CURRENCY_BEFORE.search(before)
        if currency:
            before = before[: currency.start()]
        elif before[-1:].isalpha():
            continue
        signed_currency = _CURRENCY_BEFORE.search(before.removesuffix("-"))
        if (_CODE_BEFORE.search(before) and not signed_currency) or re.match(r"/\d", after):
            continue
        parsed = _unsigned(match.group(), mark)
        if parsed is None:
            continue
        currency = _CURRENCY_AFTER.match(after)
        if currency:
            after = after[currency.end() :]
        negative = bool(
            _MINUS_BEFORE.search(before)
            or (signed_currency and before.endswith("-"))
            or (before.rstrip().endswith("(") and after.lstrip().startswith(")"))
            or re.match(r"-(?:\s|$)", after)
        )
        found.append(ParsedAmount(-parsed.value, parsed.ambiguous) if negative else parsed)
    return found


# Dates

_MONTH_NAMES = """
    jan january januar janvier enero ene gennaio gen janeiro januari
    feb february februar février févr fév febrero febbraio fevereiro fev februari
    mar march märz mär mrz mars marzo março maart mrt
    apr april avril avr abril abr aprile
    may mai mayo maggio mag maio mei
    jun june juni juin junio giugno giu junho
    jul july juli juillet juil julio luglio lug julho
    aug august août aou agosto ago augustus
    sep sept september septembre septiembre settembre set setembro
    oct october oktober okt octobre octubre ottobre ott outubro out
    nov november novembre noviembre novembro
    dec december dezember dez décembre déc diciembre dic dicembre dezembro
"""
_MONTHS = {
    name: number
    for number, line in enumerate(_MONTH_NAMES.strip().splitlines(), 1)
    for name in line.split()
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_NUMERIC_DATE = re.compile(
    r"(?<![\d.,/-])(\d{1,4})\s?([./-])\s?(\d{1,2})\s?\2\s?(\d{4}|\d{2})(?!\d)"
)
_CJK_DATE = re.compile(r"(\d{4})\s?年\s?(\d{1,2})\s?月\s?(\d{1,2})\s?日")
_DAY_MONTH_YEAR = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th|er|º|\.)?[\s\-/.]*(?:of\s+|de\s+)?({_MONTH})\b\.?"
    rf"[\s\-/.,']*(?:de\s+|del\s+)?(\d{{4}}|\d{{2}})(?!\d)",
    re.IGNORECASE,
)
_MONTH_DAY_YEAR = re.compile(
    rf"\b({_MONTH})\b\.?[\s\-/]*(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/.,]+(\d{{4}}|\d{{2}})(?!\d)",
    re.IGNORECASE,
)


def _year(text: str) -> int:
    year = int(text)
    if len(text) == 4:
        return year
    return year + (2000 if year < 70 else 1900)


def _dates(*candidates: tuple[int, int, int]) -> tuple[date, ...]:
    valid = []
    for candidate in candidates:
        try:
            value = date(*candidate)
        except ValueError:
            continue
        if value not in valid:
            valid.append(value)
    return tuple(valid)


def _numeric_options(match: re.Match[str]) -> tuple[date, ...]:
    """The possible readings, day before month first."""
    first, _, second, third = match.groups()
    if len(first) == 4:
        return _dates((int(first), int(second), int(third))) if len(third) == 2 else ()
    if len(first) == 3:
        return ()
    year = _year(third)
    return _dates((year, int(second), int(first)), (year, int(first), int(second)))


def find_dates(text: str) -> list[tuple[date, ...]]:
    """Every date in the text. A date has two entries when day and month could be swapped."""
    found = [(m.start(), _numeric_options(m)) for m in _NUMERIC_DATE.finditer(text)]
    for m in _CJK_DATE.finditer(text):
        found.append((m.start(), _dates((int(m[1]), int(m[2]), int(m[3])))))
    for m in _DAY_MONTH_YEAR.finditer(text):
        found.append((m.start(), _dates((_year(m[3]), _MONTHS[m[2].lower()], int(m[1])))))
    for m in _MONTH_DAY_YEAR.finditer(text):
        found.append((m.start(), _dates((_year(m[3]), _MONTHS[m[1].lower()], int(m[2])))))
    return [options for _, options in sorted(found, key=lambda item: item[0]) if options]


def detect_day_first(text: str) -> bool | None:
    """Whether numeric dates put the day first, if at least one date in the text proves it."""
    day_first = month_first = False
    for match in _NUMERIC_DATE.finditer(text):
        first, _, second, _ = match.groups()
        if len(first) > 2 or not _numeric_options(match):
            continue
        day_first |= int(first) > 12
        month_first |= int(second) > 12
    return None if day_first == month_first else day_first


def choose_date(options: tuple[date, ...], day_first: bool | None) -> ParsedDate:
    """Without proof of the order, the day-first reading is returned and marked ambiguous."""
    if len(options) == 1:
        return ParsedDate(options[0])
    return ParsedDate(options[1 if day_first is False else 0], ambiguous=day_first is None)


def parse_date(text: str, day_first: bool | None = None) -> ParsedDate | None:
    """Reads text that holds one date."""
    found = find_dates(clean_text(text))
    return choose_date(found[0], day_first) if len(set(found)) == 1 else None
