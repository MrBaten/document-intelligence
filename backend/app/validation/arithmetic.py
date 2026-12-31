"""Tolerances and sums shared by the validation rules and the confidence scores."""

from collections.abc import Sequence
from decimal import Decimal
from enum import StrEnum

from app.validation.currencies import currency_decimals, minor_unit

ZERO = Decimal(0)
_MAX_LINE_TOLERANCE_SHARE = Decimal("0.001")


class TotalCheck(StrEnum):
    MATCHES = "matches"
    # The tax shown is already part of the subtotal and is not added again.
    TAX_INCLUDED = "tax_included"
    MISMATCH = "mismatch"


def line_tolerance(quantity: Decimal, unit_price: Decimal, currency: str | None) -> Decimal:
    """A unit price is printed rounded, so its rounding error grows with the quantity."""
    printed = -unit_price.normalize().as_tuple().exponent
    decimals = max(printed, currency_decimals(currency))
    rounding = abs(quantity) * Decimal(5).scaleb(-decimals - 1)
    limit = abs(quantity * unit_price) * _MAX_LINE_TOLERANCE_SHARE
    return minor_unit(currency) + min(rounding, limit)


def sum_tolerance(count: int, currency: str | None) -> Decimal:
    """Independent rounding errors add up with the square root of how many there are."""
    return minor_unit(currency) * max(Decimal(1), Decimal(count).sqrt())


def total_tolerance(currency: str | None) -> Decimal:
    return 2 * minor_unit(currency)


def line_sum(amounts: Sequence[Decimal | None]) -> Decimal | None:
    """None when there are no lines or an amount is unknown, since the sum would be wrong."""
    known = [amount for amount in amounts if amount is not None]
    if not known or len(known) != len(amounts):
        return None
    return sum(known, ZERO)


def expected_total(
    base: Decimal, discount: Decimal | None, tax: Decimal | None, shipping: Decimal | None
) -> Decimal:
    return base - (discount or ZERO) + (tax or ZERO) + (shipping or ZERO)


def check_total(
    base: Decimal,
    discount: Decimal | None,
    tax: Decimal | None,
    shipping: Decimal | None,
    total: Decimal,
    tolerance: Decimal,
) -> TotalCheck:
    if abs(expected_total(base, discount, tax, shipping) - total) <= tolerance:
        return TotalCheck.MATCHES
    if tax and abs(expected_total(base, discount, None, shipping) - total) <= tolerance:
        return TotalCheck.TAX_INCLUDED
    return TotalCheck.MISMATCH
