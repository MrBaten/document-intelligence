from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Row, Subquery, func, select, tuple_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import InstrumentedAttribute, Session, aliased

from app.db.models import Document, DocumentStatus, Invoice
from app.schemas.pipeline import SPREADSHEETS, Issue, Severity

type Columns = tuple[InstrumentedAttribute[Any], ...]

NUMBER: Columns = (Invoice.supplier_key, Invoice.number_key)
AMOUNT: Columns = (Invoice.supplier_key, Invoice.invoice_date, Invoice.total)


def find_duplicates(
    db: Session, document: Document, invoices: Sequence[Invoice]
) -> dict[UUID, list[Issue]]:
    """Issues by invoice. Only earlier invoices count, so that the first copy is not flagged.

    A register that lists an invoice is not a second invoice, so spreadsheets are only compared
    with spreadsheets, and PDFs and images with each other."""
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

    # A correction checks one invoice, and most documents have only one: that is a plain lookup.
    only = invoices[0] if len(invoices) == 1 else None
    same_number = _earliest(db, _matches(document, NUMBER, only), NUMBER)
    same_amount = _earliest(db, _matches(document, AMOUNT, only), (*AMOUNT, Invoice.currency))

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
    own = tuple_(document.created_at, document.id)
    copies = select(Document.id).where(
        Document.sha256 == document.sha256, tuple_(Document.created_at, Document.id) > own
    )
    found = set(db.scalars(copies))
    first = db.scalars(select(Invoice).where(Invoice.document_id == document.id).limit(2)).all()
    only = first[0] if len(first) == 1 else None
    for columns in (NUMBER, AMOUNT):
        rows = _matches(document, columns, only).c
        later = tuple_(rows.created_at, rows.document_id) > own
        found.update(db.scalars(select(rows.document_id).where(later).distinct()))
    return sorted(found)


def _matches(document: Document, columns: Columns, only: Invoice | None) -> Subquery:
    """Stored invoices that share the columns with the document, or with the given invoice of it,
    in documents of the same kind.

    The database looks up the values of the document itself. Sending them made a statement that
    grew with the document, and a long register used up the memory of the server."""
    rows = select(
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
    ).join(Document)
    is_sheet = Document.file_type.in_(SPREADSHEETS)
    rows = rows.where(is_sheet if document.file_type in SPREADSHEETS else ~is_sheet)
    if columns is AMOUNT:
        rows = rows.where(Invoice.invoice_date.is_not(None), Invoice.total != 0)
    if only:
        values = tuple(getattr(only, column.key) for column in columns)
        return rows.where(tuple_(*columns).in_([values])).subquery()

    own = aliased(Invoice)
    if columns is NUMBER:
        numbers = select(own.supplier_key, own.number_key).where(own.document_id == document.id)
        return rows.where(tuple_(*columns).in_(numbers)).subquery()

    # No index covers supplier, date and total, so a join could compare every invoice of a supplier
    # with every other one. This reads them once and marks the groups the document is part of.
    suppliers = select(own.supplier_key).where(own.document_id == document.id).distinct().subquery()
    shared = func.bool_or(Invoice.document_id == document.id).over(partition_by=columns)
    marked = (
        rows.add_columns(shared.label("shared"))
        .join(suppliers, suppliers.c.supplier_key == Invoice.supplier_key)
        .subquery()
    )
    return select(marked).where(marked.c.shared).subquery()


def _earliest(db: Session, matches: Subquery, columns: Columns) -> dict[tuple, Row]:
    """The first match for each key. If it is not before a given invoice, no match is."""
    key = [matches.c[column.key] for column in columns]
    order = (matches.c.created_at, matches.c.document_id, matches.c.position)
    rows = db.execute(select(matches).ext(distinct_on(*key)).order_by(*key, *order))
    return {tuple(getattr(row, column.key) for column in columns): row for row in rows}


def _before(row: Row | None, own: tuple) -> Row | None:
    return row if row and (row.created_at, row.document_id, row.position) < own else None


def _duplicate_number(invoice: Invoice, own: tuple, known: dict[tuple, Row]) -> Issue | None:
    if not (invoice.supplier_key and invoice.number_key):
        return None
    row = _before(known.get((invoice.supplier_key, invoice.number_key)), own)
    if row is None:
        return None
    return Issue(
        code="duplicate_invoice",
        severity=Severity.ERROR,
        field="invoice_number",
        message=f"This supplier's invoice number already exists in {row.filename}.",
    )


def _duplicate_amount(invoice: Invoice, own: tuple, known: dict[tuple, Row]) -> Issue | None:
    if not (invoice.supplier_key and invoice.invoice_date and invoice.total):
        return None
    key = (invoice.supplier_key, invoice.invoice_date, invoice.total, invoice.currency)
    row = _before(known.get(key), own)
    if row is None:
        return None
    name = row.invoice_number or "without a number"
    return Issue(
        code="possible_duplicate",
        severity=Severity.WARNING,
        message=f"Same supplier, date and total as invoice {name} in {row.filename}.",
    )
