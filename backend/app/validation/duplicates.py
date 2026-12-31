from uuid import UUID

from sqlalchemy import and_, or_, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.db.models import Document, Invoice
from app.schemas.pipeline import Issue, Severity


def find_duplicates(db: Session, invoice: Invoice) -> list[Issue]:
    """Compares with earlier invoices only, so that the first copy is not flagged."""
    document = db.get(Document, invoice.document_id)
    other, other_document = aliased(Invoice), aliased(Document)
    earlier = or_(
        tuple_(other_document.created_at, other_document.id)
        < tuple_(document.created_at, document.id),
        and_(other.document_id == invoice.document_id, other.position < invoice.position),
    )

    copy = db.scalar(
        select(Document.filename)
        .where(
            Document.sha256 == document.sha256,
            tuple_(Document.created_at, Document.id) < tuple_(document.created_at, document.id),
        )
        .order_by(Document.created_at)
        .limit(1)
    )
    if copy:
        return [
            _issue("duplicate_file", Severity.ERROR, None, f"The same file was uploaded as {copy}.")
        ]

    base = (
        select(other.id, other.invoice_number, other_document.filename)
        .join(other_document, other_document.id == other.document_id)
        .where(earlier, other.supplier_key == invoice.supplier_key)
        .order_by(other_document.created_at, other.position)
        .limit(1)
    )
    if invoice.supplier_key and invoice.number_key:
        same = db.execute(base.where(other.number_key == invoice.number_key)).first()
        if same:
            message = f"This supplier's invoice number already exists in {same.filename}."
            return [_issue("duplicate_invoice", Severity.ERROR, "invoice_number", message, same.id)]

    if invoice.supplier_key and invoice.invoice_date and invoice.total:
        close = db.execute(
            base.where(
                other.invoice_date == invoice.invoice_date,
                other.total == invoice.total,
                other.currency.is_not_distinct_from(invoice.currency),
            )
        ).first()
        if close:
            message = (
                "Same supplier, date and total as invoice "
                f"{close.invoice_number or 'without a number'} in {close.filename}."
            )
            return [_issue("possible_duplicate", Severity.WARNING, None, message, close.id)]
    return []


def _issue(
    code: str, severity: Severity, field: str | None, message: str, original: UUID | None = None
) -> Issue:
    return Issue(
        code=code,
        severity=severity,
        field=field,
        message=message,
        actual=str(original) if original else None,
    )
