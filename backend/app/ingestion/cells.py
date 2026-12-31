"""Formats spreadsheet values the way a person sees them in the cell."""

import re
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import NamedTuple

CURRENCY_CODES = "USD|EUR|GBP|INR|JPY|CNY|CHF|CAD|AUD|NZD|SGD|HKD|AED|SAR|SEK|NOK|DKK|PLN|ZAR|BRL"

_CURRENCY = re.compile(
    rf"\[\$([^\]\-]+)(?:-[^\]]*)?\]|([$€£¥₹])|\b({CURRENCY_CODES})\b", re.IGNORECASE
)
_IGNORED = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]')
_NUMBER_PATTERN = re.compile(r"([#0?,]*)(?:\.([#0?]*))?(,*)")


class NumberFormat(NamedTuple):
    min_decimals: int = 0
    max_decimals: int | None = None
    min_digits: int = 1
    percent: bool = False
    currency: str = ""


GENERAL = NumberFormat()
MIN_KEPT_DECIMALS = 2


@lru_cache(maxsize=1024)
def parse_number_format(code: str) -> NumberFormat:
    """Read decimals, leading zeros, percent and currency from an Excel number format.

    Formats that change the magnitude or notation (scientific, fractions, scaling to
    thousands) are treated as General so that the real value is kept.
    """
    section = code.split(";")[0]
    # A bare locale such as [$-409] holds a dollar sign but is not a currency.
    currency_match = _CURRENCY.search(re.sub(r"\[\$-[^\]]*\]", "", section))
    currency = next(filter(None, currency_match.groups())).strip() if currency_match else ""

    plain = _IGNORED.sub("", section)
    if plain.strip().lower() in ("", "general", "@"):
        return NumberFormat(currency=currency)
    match = next((m for m in _NUMBER_PATTERN.finditer(plain) if re.search("[0#?]", m[0])), None)
    if match is None or re.search(r"[eE][+-]|/", plain):
        return NumberFormat(currency=currency)
    whole, decimals = match[1], match[2] or ""
    if whole.endswith(",") or match[3]:
        return NumberFormat(currency=currency)
    return NumberFormat(
        min_decimals=decimals.count("0"),
        max_decimals=len(decimals),
        min_digits=whole.count("0"),
        percent="%" in plain,
        currency=currency,
    )


def format_number(value: int | float, code: str = "General") -> str:
    style = parse_number_format(code)
    # Excel keeps 15 significant digits, which also removes binary float artefacts.
    number = Decimal(value) if isinstance(value, int) else Decimal(f"{value:.15g}")
    if not number.is_finite():
        return str(value)
    if style.percent:
        number *= 100

    if style.max_decimals is None:
        text = _strip_zeros(f"{abs(number):f}", 0)
    else:
        # Cents hidden by a format such as #,##0 are kept: the sum on the sheet includes them.
        step = Decimal(1).scaleb(-max(style.max_decimals, MIN_KEPT_DECIMALS))
        if abs(number) < Decimal(10) ** 15:
            number = number.quantize(step, rounding=ROUND_HALF_UP)
        text = _strip_zeros(f"{abs(number):f}", style.min_decimals)
        whole, dot, decimals = text.partition(".")
        text = whole.zfill(style.min_digits) + dot + decimals

    sign = "-" if number < 0 else ""
    spacer = " " if style.currency.isalpha() else ""
    return f"{sign}{style.currency}{spacer}{text}{'%' if style.percent else ''}"


def _strip_zeros(text: str, keep: int) -> str:
    whole, _, decimals = text.partition(".")
    kept = decimals[:keep] + decimals[keep:].rstrip("0")
    return f"{whole}.{kept}" if kept else whole


def format_date(value: datetime | date | time | timedelta) -> str:
    if isinstance(value, datetime):
        if value.time() == time.min:
            return value.date().isoformat()
        # Fractions of a second come from float rounding in the serial number.
        rounded = (value + timedelta(milliseconds=500)).replace(microsecond=0, tzinfo=None)
        text = rounded.isoformat(sep=" ")
        return text.removesuffix(" 00:00:00")
    if isinstance(value, timedelta):
        minutes, seconds = divmod(round(value.total_seconds()), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02}:{seconds:02}"
    if isinstance(value, time):
        return value.replace(microsecond=0).isoformat()
    return value.isoformat()
