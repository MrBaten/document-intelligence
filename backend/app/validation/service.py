"""Applies the validation rules to stored invoices."""

from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Invoice, LineItem, ValidationIssue
from app.schemas.pipeline import ExtractedInvoice, Issue, Severity
from app.validation.duplicates import find_duplicates
from app.validation.normalize import number_key, supplier_key
from app.validation.rules import FIELDS, InvoiceValues, needs_review, validate_invoice

TEXT_LIMITS = {"invoice_number": 128, "currency": 3}
AMOUNT_LIMIT = Decimal(10) ** 14


def storable(name: str, value: Any) -> Any:
    """Values that do not fit their column stay in the extraction, where the rules see them."""
    if isinstance(value, Decimal):
        return value if abs(value) < AMOUNT_LIMIT else None
    if isinstance(value, str) and name in TEXT_LIMITS:
        return value if len(value) <= TEXT_LIMITS[name] else None
    return value


def new_invoice(position: int, extracted: ExtractedInvoice, model: str | None) -> Invoice:
    invoice = Invoice(
        position=position,
        page_start=extracted.page_start,
        page_end=extracted.page_end,
        extraction=extracted.model_dump(mode="json"),
        model=model,
        **{name: storable(name, getattr(extracted, name).value) for name in FIELDS},
    )
    invoice.line_items = make_line_items(extracted.line_items)
    update_keys(invoice)
    return invoice


def make_line_items(lines: list[Any]) -> list[LineItem]:
    names = ("description", "quantity", "unit_price", "amount")
    return [
        LineItem(position=n, **{name: storable(name, getattr(line, name)) for name in names})
        for n, line in enumerate(lines)
    ]


def update_keys(invoice: Invoice) -> None:
    invoice.supplier_key = supplier_key(invoice.supplier_name)
    invoice.number_key = number_key(invoice.invoice_number)


def failed_invoice(position: int, start: int, end: int, code: str, message: str) -> Invoice:
    """Keeps the place of an invoice that could not be extracted, so that it gets reviewed."""
    return Invoice(
        position=position,
        page_start=start,
        page_end=end,
        extraction={"error": {"code": code, "message": message}},
    )


def current_values(invoice: Invoice) -> InvoiceValues:
    if "error" in invoice.extraction:
        values = InvoiceValues()
    else:
        values = InvoiceValues.from_extraction(ExtractedInvoice.model_validate(invoice.extraction))
    corrected = {name: getattr(invoice, name) for name in invoice.corrected_fields}
    return values.corrected(corrected) if corrected else values


def validate_stored(db: Session, invoice: Invoice) -> None:
    """Replaces the issues of an invoice and sets whether it needs review."""
    failure = invoice.extraction.get("error")
    if failure and not invoice.corrected_fields:
        issues = [
            Issue(code="extraction_failed", severity=Severity.ERROR, message=failure["message"])
        ]
    else:
        issues = [*validate_invoice(current_values(invoice)), *find_duplicates(db, invoice)]
    invoice.issues = [ValidationIssue(**issue.model_dump()) for issue in issues]
    invoice.needs_review = needs_review(issues) or any(
        issue.code == "possible_duplicate" for issue in issues
    )
