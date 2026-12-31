"""Applies the validation rules to stored invoices."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Document, Invoice, LineItem, Page, ValidationIssue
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


def validate_document(
    db: Session, document: Document, invoices: Sequence[Invoice] | None = None
) -> list[Invoice]:
    """Runs the rules on the given invoices, or on all of them, and stores the issues."""
    if invoices is None:
        invoices = db.scalars(
            select(Invoice)
            .where(Invoice.document_id == document.id)
            .order_by(Invoice.position)
            .options(selectinload(Invoice.line_items), selectinload(Invoice.issues))
        ).all()
    duplicates = find_duplicates(db, document, invoices)
    unreadable = db.scalars(
        select(Page.page_number).where(Page.document_id == document.id, Page.error.is_not(None))
    ).all()
    for invoice in invoices:
        pages = [n for n in unreadable if invoice.page_start <= n <= invoice.page_end]
        issues = [*_page_issues(pages), *_rule_issues(invoice), *duplicates.get(invoice.id, [])]
        _store_issues(invoice, issues)
    return list(invoices)


def _page_issues(pages: Sequence[int]) -> list[Issue]:
    if not pages:
        return []
    numbers = ", ".join(map(str, pages))
    which = f"Page {numbers}" if len(pages) == 1 else f"Pages {numbers}"
    message = f"{which} could not be read. Data or a whole invoice may be missing."
    return [Issue(code="unreadable_page", severity=Severity.ERROR, message=message)]


def _rule_issues(invoice: Invoice) -> list[Issue]:
    failure = invoice.extraction.get("error")
    if failure and not invoice.corrected_fields:
        message = failure["message"]
        return [Issue(code="extraction_failed", severity=Severity.ERROR, message=message)]
    return validate_invoice(current_values(invoice))


def _store_issues(invoice: Invoice, issues: Sequence[Issue]) -> None:
    accepted = set(invoice.accepted_issues or [])
    invoice.issues = [
        ValidationIssue(**issue.model_dump(), key=issue.key, accepted=issue.key in accepted)
        for issue in issues
    ]
    invoice.needs_review = needs_review(issue for issue in issues if issue.key not in accepted)
