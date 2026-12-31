"""How amounts and dates are printed in different countries."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal

SEPARATORS = {
    "en": (",", "."),
    "eu": (".", ","),
    "fr": (" ", ","),
    "ch": ("'", "."),
    "in": (",", "."),
    "plain": ("", "."),
}

CURRENCY_SYMBOLS = {"USD": "$", "GBP": "£", "EUR": "€", "JPY": "¥", "INR": "Rs."}

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]  # fmt: skip

DATE_FORMATS: dict[str, Callable[[date], str]] = {
    "iso": lambda d: d.isoformat(),
    "dmy_slash": lambda d: f"{d.day:02}/{d.month:02}/{d.year}",
    "mdy_slash": lambda d: f"{d.month:02}/{d.day:02}/{d.year}",
    "dmy_dot": lambda d: f"{d.day:02}.{d.month:02}.{d.year}",
    "dmy_dash": lambda d: f"{d.day:02}-{d.month:02}-{d.year}",
    "dmy_text": lambda d: f"{d.day} {MONTHS[d.month - 1]} {d.year}",
    "dmy_short": lambda d: f"{d.day:02}-{MONTHS[d.month - 1][:3]}-{d.year % 100:02}",
    "dmy_abbr": lambda d: f"{d.day:02} {MONTHS[d.month - 1][:3]} {d.year}",
    "mdy_text": lambda d: f"{MONTHS[d.month - 1]} {d.day}, {d.year}",
}
NUMERIC_DATE_FORMATS = {"dmy_slash", "mdy_slash", "dmy_dot", "dmy_dash"}


def format_number(value: Decimal, style: str, decimals: int = 2) -> str:
    thousands, point = SEPARATORS[style]
    whole, _, fraction = f"{abs(value):.{decimals}f}".partition(".")
    groups = [whole[-3:]]
    rest = whole[:-3]
    size = 2 if style == "in" else 3
    while rest:
        groups.insert(0, rest[-size:])
        rest = rest[:-size]
    sign = "-" if value < 0 else ""
    return sign + thousands.join(groups) + (point + fraction if fraction else "")


def format_quantity(value: Decimal, style: str) -> str:
    if value == value.to_integral_value():
        return format_number(value, style, 0)
    return format_number(value, style, -int(value.normalize().as_tuple().exponent))


def format_money(value: Decimal, currency: str | None, style: str, display: str) -> str:
    number = format_number(value, style, currency_decimals(currency))
    if currency is None or display == "none":
        return number
    if display == "code_suffix":
        return f"{number} {currency}"
    if display == "code_prefix":
        return f"{currency} {number}"
    symbol = CURRENCY_SYMBOLS[currency]
    if display == "symbol_suffix":
        return f"{number} {symbol}"
    return f"{symbol} {number}" if len(symbol) > 1 else f"{symbol}{number}"


def currency_decimals(currency: str | None) -> int:
    return 0 if currency == "JPY" else 2


def is_ambiguous(value: date, date_format: str) -> bool:
    return date_format in NUMERIC_DATE_FORMATS and value.day <= 12 and value.day != value.month
