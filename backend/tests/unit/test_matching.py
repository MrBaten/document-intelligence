from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from app.reconciliation.matching import match_invoices


@dataclass
class Fake:
    invoice_number: str | None = "INV-1"
    supplier_name: str | None = "Northwind"
    total: Decimal | None = Decimal("120.00")
    invoice_date: date | None = date(2026, 3, 14)
    currency: str | None = "EUR"
    subtotal: Decimal | None = Decimal("100.00")
    tax: Decimal | None = Decimal("20.00")
    id: UUID = field(default_factory=uuid4)

    @property
    def number_key(self):
        return self.invoice_number and self.invoice_number.replace("-", "")

    @property
    def supplier_key(self):
        return self.supplier_name and self.supplier_name.lower()


def test_same_invoice_matches_by_number():
    [match] = match_invoices([Fake()], [Fake(invoice_number="INV1")])
    assert (match.result, match.matched_by, match.differences) == ("matched", "invoice_number", {})


def test_different_total_is_reported_with_both_values():
    [match] = match_invoices([Fake()], [Fake(total=Decimal("125.5"))])
    assert match.result == "mismatched"
    assert match.differences == {"total": {"left": "120", "right": "125.5"}}


def test_columns_missing_from_a_register_are_not_differences():
    [match] = match_invoices([Fake()], [Fake(subtotal=None, tax=None)])
    assert match.result == "matched"


def test_missing_total_is_a_difference():
    [match] = match_invoices([Fake()], [Fake(total=None)])
    assert match.differences["total"] == {"left": "120", "right": None}


def test_unrelated_suppliers_sharing_a_number_are_not_paired():
    left = Fake(invoice_number="001", supplier_name="Northwind")
    right = Fake(invoice_number="001", supplier_name="Kobe Marble", total=Decimal("9"))
    assert {m.result for m in match_invoices([left], [right])} == {"missing_left", "missing_right"}


def test_repeated_number_pairs_with_the_closest_invoice():
    left = [Fake(total=Decimal("10")), Fake(total=Decimal("20"))]
    right = [Fake(total=Decimal("20")), Fake(total=Decimal("10"))]
    matches = match_invoices(left, right)
    assert [m.result for m in matches] == ["matched", "matched"]
    assert matches[0].right is right[1]


def test_falls_back_to_supplier_date_and_total():
    [match] = match_invoices([Fake()], [Fake(invoice_number=None)])
    assert (match.result, match.matched_by) == ("matched", "supplier_date_total")


def test_each_invoice_is_used_once():
    matches = match_invoices([Fake(), Fake()], [Fake()])
    assert sorted(m.result for m in matches) == ["matched", "missing_right"]


def test_empty_sides():
    assert match_invoices([], []) == []
    assert [m.result for m in match_invoices([], [Fake()])] == ["missing_left"]
