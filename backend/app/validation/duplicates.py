from collections import defaultdict
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Row, or_, select, tuple_
from sqlalchemy.orm import Session

from app.db.models import Document, DocumentStatus, Invoice
from app.schemas.pipeline import Issue, Severity


def find_duplicates(
    db: Session, document: Document, invoices: Sequence[Invoice]
) -> dict[UUID, list[Issue]]:
    """Issues by invoice. Only earlier invoices count, so that the first copy is not flagged."""
    copy = db.scalar(
        select(Document.filename)
        .where(
            Document.sha256 == document.sha256,
            Document.status != DocumentStatus.FAILED,
            tuple_(Document.created_at, Document.id) < tuple_(document.created_at, document.id),
        )
        .order_by(Document.created_at, Document.id)
        .limit(1)
    )
    if copy:
        message = f"The same file was uploaded as {copy}."
        issue = Issue(code="duplicate_file", severity=Severity.ERROR, message=message)
        return {invoice.id: [issue] for invoice in invoices}

    same_number: dict[tuple, list[Row]] = defaultdict(list)
    same_amount: dict[tuple, list[Row]] = defaultdict(list)
    for row in _similar(db, invoices):
        same_number[(row.supplier_key, row.number_key)].append(row)
        same_amount[_amount_key(row)].append(row)

    found: dict[UUID, list[Issue]] = {}
    for invoice in invoices:
        own = (document.created_at, document.id, invoice.position)
        issue = _duplicate_number(invoice, own, same_number) or _duplicate_amount(
            invoice, own, same_amount
        )
        if issue:
            found[invoice.id] = [issue]
    return found


def later_documents(db: Session, document: Document) -> list[UUID]:
    """Finished documents uploaded after this one that may hold copies of its invoices."""
    rows = [
        row.document_id
        for row in _similar(db, document.invoices)
        if (row.created_at, row.document_id) > (document.created_at, document.id)
    ]
    copies = db.scalars(
        select(Document.id).where(
            Document.sha256 == document.sha256,
            tuple_(Document.created_at, Document.id) > tuple_(document.created_at, document.id),
        )
    )
    return sorted({*rows, *copies})


def _similar(db: Session, invoices: Sequence[Invoice]) -> Sequence[Row]:
    """Stored invoices that share supplier and number, or supplier, date and total."""
    numbers = {(i.supplier_key, i.number_key) for i in invoices if i.supplier_key and i.number_key}
    amounts = {
        (i.supplier_key, i.invoice_date, i.total)
        for i in invoices
        if i.supplier_key and i.invoice_date and i.total
    }
    conditions = []
    if numbers:
        conditions.append(tuple_(Invoice.supplier_key, Invoice.number_key).in_(numbers))
    if amounts:
        columns = tuple_(Invoice.supplier_key, Invoice.invoice_date, Invoice.total)
        conditions.append(columns.in_(amounts))
    if not conditions:
        return []
    return db.execute(
        select(
            Invoice.document_id,
            Invoice.position,
            Invoice.invoice_number,
            Invoice.supplier_key,
            Invoice.number_key,
            Invoice.invoice_date,
            Invoice.total,
            Invoice.currency,
            Document.filename,
            Document.created_at,
        )
        .join(Document)
        .where(or_(*conditions))
        .order_by(Document.created_at, Document.id, Invoice.position)
    ).all()


def _amount_key(item: Any) -> tuple:
    return (item.supplier_key, item.invoice_date, item.total, item.currency)


def _first_before(rows: Sequence[Row], own: tuple) -> Row | None:
    return next((r for r in rows if (r.created_at, r.document_id, r.position) < own), None)


def _duplicate_number(invoice: Invoice, own: tuple, known: dict[tuple, list[Row]]) -> Issue | None:
    if not (invoice.supplier_key and invoice.number_key):
        return None
    row = _first_before(known[(invoice.supplier_key, invoice.number_key)], own)
    if row is None:
        return None
    return Issue(
        code="duplicate_invoice",
        severity=Severity.ERROR,
        field="invoice_number",
        message=f"This supplier's invoice number already exists in {row.filename}.",
    )


def _duplicate_amount(invoice: Invoice, own: tuple, known: dict[tuple, list[Row]]) -> Issue | None:
    if not (invoice.supplier_key and invoice.invoice_date and invoice.total):
        return None
    row = _first_before(known[_amount_key(invoice)], own)
    if row is None:
        return None
    name = row.invoice_number or "without a number"
    return Issue(
        code="possible_duplicate",
        severity=Severity.WARNING,
        message=f"Same supplier, date and total as invoice {name} in {row.filename}.",
    )
