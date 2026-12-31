"""Checks on one invoice. They run after extraction and again after every correction.

Issue codes are stable. Duplicates need the database, so `duplicate_file`,
`duplicate_invoice` and `possible_duplicate` are reserved here and raised elsewhere.
"""

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Self

from pydantic import BaseModel

from app.core.config import get_settings
from app.extraction.parsing import find_currencies
from app.schemas.pipeline import ExtractedInvoice, Issue, Severity
from app.validation.arithmetic import (
    ZERO,
    TotalCheck,
    check_total,
    expected_total,
    line_sum,
    line_tolerance,
    sum_tolerance,
    total_tolerance,
)
from app.validation.currencies import CURRENCY_CODES, currency_decimals

AMOUNT_FIELDS = ("subtotal", "tax", "discount", "shipping", "total")
FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "currency",
    *AMOUNT_FIELDS,
)
REQUIRED_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "currency", "total")
# Most invoices have no discount or shipping, so their absence says nothing.
EXPECTED_FIELDS = ("customer_name", "subtotal", "tax")

DUPLICATE_CODES = frozenset({"duplicate_file", "duplicate_invoice", "possible_duplicate"})
REVIEW_CODES = frozenset(
    {
        "low_confidence",
        "ungrounded_value",
        "ungrounded_line_items",
        "missing_line_amount",
        "tax_included",
        "possible_duplicate",
    }
)

_LABELS = {
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "supplier_name": "Supplier name",
    "customer_name": "Customer name",
    "currency": "Currency",
    "subtotal": "Subtotal",
    "tax": "Tax",
    "discount": "Discount",
    "shipping": "Shipping",
    "total": "Total",
}
# The database stores amounts as numeric(18, 4).
_AMOUNT_LIMIT = Decimal(10) ** 14
_FUTURE_ALLOWANCE = timedelta(days=1)
_OLDEST_YEARS = 20
_MAX_ISSUES_PER_LINE_RULE = 20


class FieldCheck(BaseModel):
    confidence: float
    grounded: bool
    evidence: str | None = None


class LineValues(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    # None means confirmed by a user, or not known.
    grounded: bool | None = None


class InvoiceValues(BaseModel):
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    discount: Decimal | None = None
    shipping: Decimal | None = None
    total: Decimal | None = None
    line_items: list[LineValues] = []
    date_ambiguous: bool = False
    several_invoices: bool = False
    # How each extracted field was read. A field without an entry counts as confirmed.
    checks: dict[str, FieldCheck] = {}
    confirmed: frozenset[str] = frozenset()

    @classmethod
    def from_extraction(cls, invoice: ExtractedInvoice) -> Self:
        fields = {name: getattr(invoice, name) for name in FIELDS}
        return cls(
            **{name: field.value for name, field in fields.items()},
            line_items=[
                LineValues(
                    description=line.description,
                    quantity=line.quantity,
                    unit_price=line.unit_price,
                    amount=line.amount,
                    grounded=line.grounded,
                )
                for line in invoice.line_items
            ],
            date_ambiguous=invoice.date_ambiguous,
            several_invoices=invoice.several_invoices,
            checks={
                name: FieldCheck(
                    confidence=field.confidence, grounded=field.grounded, evidence=field.evidence
                )
                for name, field in fields.items()
                if field.value is not None or field.evidence is not None
            },
        )

    def corrected(self, changes: Mapping[str, Any]) -> Self:
        """A copy with values set by a user. Those fields count as confirmed.

        `changes` maps field names, including `line_items`, to their current values.
        """
        unknown = set(changes) - {*FIELDS, "line_items"}
        if unknown:
            raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}")
        data = self.model_dump()
        data.update(changes)
        if "line_items" in changes:
            data["line_items"] = [
                LineValues.model_validate(line, from_attributes=True).model_copy(
                    update={"grounded": None}
                )
                for line in changes["line_items"] or []
            ]
        if "invoice_date" in changes:
            data["date_ambiguous"] = False
        data["checks"] = {k: v for k, v in data["checks"].items() if k not in changes}
        data["confirmed"] = self.confirmed | set(changes)
        return type(self).model_validate(data)


def needs_review(issues: Iterable[Issue]) -> bool:
    return any(i.severity is Severity.ERROR or i.code in REVIEW_CODES for i in issues)


def validate_invoice(values: InvoiceValues) -> list[Issue]:
    return [
        *_several(values),
        *_presence(values),
        *_confidence(values),
        *_currency(values),
        *_date(values),
        *_amounts(values),
        *_lines(values),
        *_line_total(values),
        *_total(values),
    ]


def _error(code: str, field: str | None, message: str, **values: str) -> Issue:
    return Issue(code=code, severity=Severity.ERROR, field=field, message=message, **values)


def _warning(code: str, field: str | None, message: str, **values: str) -> Issue:
    return Issue(code=code, severity=Severity.WARNING, field=field, message=message, **values)


def _present(value: object) -> bool:
    return bool(value.strip()) if isinstance(value, str) else value is not None


def _several(values: InvoiceValues) -> list[Issue]:
    if not values.several_invoices:
        return []
    message = "More than one invoice number was found here. Some invoices may be missing."
    return [_error("several_invoices", None, message)]


def _presence(values: InvoiceValues) -> list[Issue]:
    issues = []
    for name in FIELDS:
        if _present(getattr(values, name)):
            continue
        label = _LABELS[name]
        required = name in REQUIRED_FIELDS
        check = values.checks.get(name)
        if check and check.evidence:
            if name == "currency" and find_currencies(check.evidence)[1]:
                code = "currency_ambiguous"
                message = "The currency symbol is used by more than one currency."
            else:
                code = "invalid_value"
                message = f"{label} is present but could not be read as a valid value."
            issues.append(_error(code, name, message, actual=check.evidence[:200]))
        elif required:
            issues.append(_error("missing_field", name, f"{label} is missing."))
        elif name in EXPECTED_FIELDS and name not in values.confirmed:
            issues.append(_warning("missing_field", name, f"{label} is missing."))
    if not values.line_items and "line_items" not in values.confirmed:
        issues.append(_warning("missing_line_items", "line_items", "No line items were found."))
    return issues


def _confidence(values: InvoiceValues) -> list[Issue]:
    minimum = get_settings().field_min_confidence
    issues = []
    for name, check in values.checks.items():
        if not _present(getattr(values, name)):
            continue
        label = _LABELS[name]
        if not check.grounded:
            message = f"{label} could not be confirmed against the document text."
            issues.append(_warning("ungrounded_value", name, message))
        elif check.confidence < minimum:
            message = f"{label} was read with low confidence ({check.confidence:.0%})."
            issues.append(_warning("low_confidence", name, message))

    rows = [str(n) for n, line in enumerate(values.line_items, 1) if line.grounded is False]
    if rows:
        shown = ", ".join(rows[:10]) + (f" and {len(rows) - 10} more" if len(rows) > 10 else "")
        message = f"Line items could not be confirmed against the document text: {shown}."
        issues.append(_warning("ungrounded_line_items", "line_items", message))
    return issues


def _currency(values: InvoiceValues) -> list[Issue]:
    if not _present(values.currency) or values.currency in CURRENCY_CODES:
        return []
    message = "Currency is not a known ISO 4217 code."
    return [_error("currency_unknown", "currency", message, actual=values.currency)]


def _date(values: InvoiceValues) -> list[Issue]:
    day = values.invoice_date
    if day is None:
        return []
    today = datetime.now(UTC).date()
    if values.date_ambiguous:
        message = "The day and month could be the other way round. Confirm the invoice date."
        return [_error("date_ambiguous", "invoice_date", message, actual=day.isoformat())]
    if day > today + _FUTURE_ALLOWANCE:
        message = "Invoice date is in the future."
        return [_error("date_in_future", "invoice_date", message, actual=day.isoformat())]
    if day.year < today.year - _OLDEST_YEARS:
        message = f"Invoice date is more than {_OLDEST_YEARS} years old."
        return [_error("date_implausible", "invoice_date", message, actual=day.isoformat())]
    return []


def _format(amount: Decimal, currency: str | None) -> str:
    decimals = currency_decimals(currency)
    text = format(amount.normalize(), "f")
    whole, _, fraction = text.partition(".")
    if len(fraction) >= decimals:
        return text
    return f"{whole}.{fraction:0<{decimals}}"


def _amounts(values: InvoiceValues) -> list[Issue]:
    issues = []
    decimals = currency_decimals(values.currency)
    for name in AMOUNT_FIELDS:
        amount = getattr(values, name)
        if amount is None:
            continue
        label = _LABELS[name]
        if abs(amount) >= _AMOUNT_LIMIT:
            message = f"{label} is too large to be an invoice amount."
            issues.append(_error("amount_out_of_range", name, message, actual=str(amount)))
        elif -amount.normalize().as_tuple().exponent > decimals:
            message = f"{label} has more decimals than its currency uses."
            issues.append(_warning("amount_precision", name, message, actual=str(amount)))
    if values.total is not None and values.total == 0:
        issues.append(_warning("zero_total", "total", "Total is zero."))
    if values.tax and values.total and (values.tax < 0) != (values.total < 0):
        message = "Tax and total have opposite signs."
        issues.append(
            _error(
                "sign_mismatch", "tax", message, actual=f"{values.tax:f} against {values.total:f}"
            )
        )
    return issues


def _limited(issues: list[Issue], what: str) -> list[Issue]:
    extra = len(issues) - _MAX_ISSUES_PER_LINE_RULE
    if extra <= 0:
        return issues
    kept = issues[:_MAX_ISSUES_PER_LINE_RULE]
    summary = f"{extra} more line items {what}."
    return [
        *kept,
        issues[0].model_copy(update={"message": summary, "expected": None, "actual": None}),
    ]


def _lines(values: InvoiceValues) -> list[Issue]:
    mismatched, missing, too_large = [], [], []
    base = values.subtotal
    tax_rate = values.tax / base if values.tax and base else None
    for number, line in enumerate(values.line_items, 1):
        numbers = (line.quantity, line.unit_price, line.amount)
        if any(n is not None and abs(n) >= _AMOUNT_LIMIT for n in numbers):
            message = f"Line {number}: a number is too large."
            too_large.append(_error("amount_out_of_range", "line_items", message))
            continue
        if line.amount is None:
            if line.quantity is not None or line.unit_price is not None:
                message = f"Line {number}: the amount is missing."
                missing.append(_warning("missing_line_amount", "line_items", message))
            continue
        if line.quantity is None or line.unit_price is None:
            continue
        expected = line.quantity * line.unit_price
        accepted = [expected]
        if tax_rate is not None:
            # Net unit price beside a gross amount, or the reverse.
            accepted.append(expected * (1 + tax_rate))
            if tax_rate != -1:
                accepted.append(expected / (1 + tax_rate))
        if line.amount < 0:
            # A credit may carry its minus sign on the amount only.
            accepted.append(-abs(expected))
        tolerance = line_tolerance(line.quantity, line.unit_price, values.currency)
        if all(abs(value - line.amount) > tolerance for value in accepted):
            mismatched.append(
                _error(
                    "line_amount_mismatch",
                    "line_items",
                    f"Line {number}: quantity x unit price does not equal the amount.",
                    expected=_format(expected, values.currency),
                    actual=_format(line.amount, values.currency),
                )
            )
    return [
        *_limited(too_large, "have a number that is too large"),
        *_limited(mismatched, "have an amount that does not match"),
        *_limited(missing, "have no amount"),
    ]


def _priced_amounts(values: InvoiceValues) -> list[Decimal | None]:
    """Amounts of the lines that carry any number. Text-only lines are notes."""
    return [
        line.amount
        for line in values.line_items
        if not (line.amount is None and line.quantity is None and line.unit_price is None)
    ]


def _line_total(values: InvoiceValues) -> list[Issue]:
    amounts = _priced_amounts(values)
    lines = line_sum(amounts)
    if lines is None or values.subtotal is None:
        return []
    tax, discount = values.tax or ZERO, values.discount or ZERO
    # Line prices may include tax, and the subtotal may be printed after the discount.
    accepted = (lines, lines - tax, lines - discount, lines - discount - tax)
    tolerance = sum_tolerance(len(amounts), values.currency)
    if any(abs(value - values.subtotal) <= tolerance for value in accepted):
        return []
    return [
        _error(
            "line_sum_mismatch",
            "subtotal",
            "The line items do not add up to the subtotal.",
            expected=_format(lines, values.currency),
            actual=_format(values.subtotal, values.currency),
        )
    ]


def _total(values: InvoiceValues) -> list[Issue]:
    total = values.total
    amounts = _priced_amounts(values)
    lines = line_sum(amounts)
    base = values.subtotal if values.subtotal is not None else lines
    if total is None or base is None:
        return []
    tolerance = total_tolerance(values.currency)
    if values.subtotal is None:
        tolerance = max(tolerance, sum_tolerance(len(amounts), values.currency))
    discount, tax, shipping = values.discount, values.tax, values.shipping

    result = check_total(base, discount, tax, shipping, total, tolerance)
    if result is TotalCheck.MISMATCH and discount and values.subtotal is not None and lines:
        after_discount = abs(lines - discount - base) <= sum_tolerance(
            len(amounts), values.currency
        )
        if after_discount:
            result = check_total(base, None, tax, shipping, total, tolerance)

    # Line prices that already include tax are normal when no subtotal is printed.
    if result is TotalCheck.MATCHES or (
        result is TotalCheck.TAX_INCLUDED and values.subtotal is None
    ):
        return []
    expected = _format(expected_total(base, discount, tax, shipping), values.currency)
    actual = _format(total, values.currency)
    if result is TotalCheck.TAX_INCLUDED:
        message = "The total matches only if the subtotal already includes the tax."
        return [_warning("tax_included", "total", message, expected=expected, actual=actual)]
    start = "Subtotal" if values.subtotal is not None else "The sum of the line items"
    message = f"{start} less discount plus tax and shipping does not equal the total."
    return [_error("total_mismatch", "total", message, expected=expected, actual=actual)]
