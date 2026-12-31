"""Matches the invoices of two documents and lists the fields that differ."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from rapidfuzz import fuzz

AMOUNT_TOLERANCE = Decimal("0.01")
SAME_SUPPLIER = 85
UNRELATED_SUPPLIER = 50
AMOUNT_FIELDS = ("subtotal", "tax", "total")


class InvoiceLike(Protocol):
    id: UUID
    invoice_number: str | None
    number_key: str | None
    invoice_date: date | None
    supplier_name: str | None
    supplier_key: str | None
    currency: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    total: Decimal | None


@dataclass
class Match:
    result: str
    left: InvoiceLike | None = None
    right: InvoiceLike | None = None
    matched_by: str | None = None
    differences: dict[str, dict[str, str | None]] = field(default_factory=dict)
    not_compared: list[str] = field(default_factory=list)


def supplier_similarity(left: InvoiceLike, right: InvoiceLike) -> float | None:
    if not left.supplier_key or not right.supplier_key:
        return None
    return fuzz.token_sort_ratio(left.supplier_key, right.supplier_key)


def same_amount(left: Decimal | None, right: Decimal | None) -> bool:
    return left is not None and right is not None and abs(left - right) <= AMOUNT_TOLERANCE


def is_plausible(left: InvoiceLike, right: InvoiceLike) -> bool:
    """Different suppliers reuse simple numbers such as 001, so the number is not enough."""
    similarity = supplier_similarity(left, right)
    return (
        similarity is None
        or similarity >= UNRELATED_SUPPLIER
        or same_amount(left.total, right.total)
    )


def closeness(left: InvoiceLike, right: InvoiceLike) -> tuple[bool, bool, float]:
    return (
        same_amount(left.total, right.total),
        left.invoice_date is not None and left.invoice_date == right.invoice_date,
        supplier_similarity(left, right) or 0,
    )


def find_differences(left: InvoiceLike, right: InvoiceLike) -> dict[str, dict[str, str | None]]:
    """A missing value counts only for the total; registers often omit the rest."""
    differing: list[str] = []
    for name in ("invoice_date", "currency"):
        a, b = getattr(left, name), getattr(right, name)
        if a is not None and b is not None and a != b:
            differing.append(name)
    for name in AMOUNT_FIELDS:
        a, b = getattr(left, name), getattr(right, name)
        if a is None or b is None:
            if name == "total":
                differing.append(name)
        elif not same_amount(a, b):
            differing.append(name)
    if left.number_key and right.number_key and left.number_key != right.number_key:
        differing.append("invoice_number")
    similarity = supplier_similarity(left, right)
    if similarity is not None and similarity < SAME_SUPPLIER:
        differing.append("supplier_name")
    return {name: {"left": _text(left, name), "right": _text(right, name)} for name in differing}


def find_not_compared(left: InvoiceLike, right: InvoiceLike) -> list[str]:
    names = ("invoice_date", "currency", "subtotal", "tax")
    return [n for n in names if getattr(left, n) is None or getattr(right, n) is None]


def _text(invoice: InvoiceLike, name: str) -> str | None:
    value = getattr(invoice, name)
    if value is None:
        return None
    return format(value.normalize(), "f") if isinstance(value, Decimal) else str(value)


def match_invoices(left: Sequence[InvoiceLike], right: Sequence[InvoiceLike]) -> list[Match]:
    by_number: dict[str, list[InvoiceLike]] = defaultdict(list)
    by_amount: dict[tuple[date, Decimal], list[InvoiceLike]] = defaultdict(list)
    for invoice in right:
        if invoice.number_key:
            by_number[invoice.number_key].append(invoice)
        if invoice.invoice_date and invoice.total is not None:
            by_amount[(invoice.invoice_date, invoice.total)].append(invoice)

    pairs: dict[UUID, tuple[InvoiceLike, str]] = {}
    used: set[UUID] = set()

    def pair_up(groups: list[tuple[InvoiceLike, list[InvoiceLike]]], reason: str) -> None:
        options = [(closeness(a, b), a, b) for a, candidates in groups for b in candidates]
        for _, a, b in sorted(options, key=lambda option: option[0], reverse=True):
            if a.id not in pairs and b.id not in used:
                pairs[a.id] = (b, reason)
                used.add(b.id)

    pair_up(
        [
            (a, [b for b in by_number.get(a.number_key or "", []) if is_plausible(a, b)])
            for a in left
        ],
        "invoice_number",
    )
    pair_up(
        [
            (
                a,
                [
                    b
                    for b in by_amount.get((a.invoice_date, a.total), [])
                    if (supplier_similarity(a, b) or 0) >= SAME_SUPPLIER
                ],
            )
            for a in left
            if a.id not in pairs
        ],
        "supplier_date_total",
    )

    matches: list[Match] = []
    for a in left:
        if a.id not in pairs:
            matches.append(Match("missing_right", left=a))
            continue
        b, reason = pairs[a.id]
        differences = find_differences(a, b)
        result = "mismatched" if differences else "matched"
        matches.append(Match(result, a, b, reason, differences, find_not_compared(a, b)))
    matches.extend(Match("missing_left", right=b) for b in right if b.id not in used)
    return matches
