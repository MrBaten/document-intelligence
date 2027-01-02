import csv
import io
from collections.abc import Iterator
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.exc import StaleDataError
from starlette.background import BackgroundTask

from app.api.deps import CurrentUser, Db
from app.db.models import Correction, Document, DocumentStatus, Invoice, LineItem
from app.insights.workbook import write_workbook
from app.schemas.api import (
    FieldSource,
    InvoiceDetail,
    InvoicePatch,
    InvoiceSummary,
    LineItemValues,
    ListPage,
    ReviewNeighbours,
)
from app.search.filters import InvoiceFilters
from app.search.indexing import index_summary
from app.validation.service import make_line_items, update_keys, validate_document
from app.workers.pipeline import set_review_status

router = APIRouter(prefix="/invoices", tags=["invoices"])

EXPORT_COLUMNS = (
    "invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
    "subtotal", "tax", "discount", "shipping", "total", "needs_review",
)  # fmt: skip
SOURCE_FIELDS = EXPORT_COLUMNS[:-1]
LINE_COLUMNS = ("description", "quantity", "unit_price", "amount")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET_COLUMNS = (
    ("Document", 30), ("Invoice number", 18), ("Invoice date", 13), ("Supplier", 30),
    ("Customer", 30), ("Currency", 10), ("Subtotal", 14), ("Tax", 12), ("Discount", 12),
    ("Shipping", 12), ("Total", 14), ("Needs review", 14),
)  # fmt: skip
LINE_SHEET_COLUMNS = (
    ("Document", 30), ("Invoice number", 18), ("Supplier", 30), ("Currency", 10), ("Line", 7),
    ("Description", 44), ("Quantity", 12), ("Unit price", 14), ("Amount", 14),
)  # fmt: skip
LIST_ORDER = (Document.created_at.desc(), Document.id, Invoice.position)


class InvoiceQuery(InvoiceFilters):
    document_id: UUID | None = None
    needs_review: bool | None = None

    def conditions(self) -> list[ColumnElement[bool]]:
        found = super().conditions()
        if self.document_id:
            found.append(Invoice.document_id == self.document_id)
        if self.needs_review is not None:
            found.append(Invoice.needs_review == self.needs_review)
        return found


class InvoicePageQuery(InvoiceQuery):
    limit: Annotated[int, Query(ge=1, le=200)] = 50
    offset: Annotated[int, Query(ge=0)] = 0


class InvoiceExportQuery(InvoiceQuery):
    format: Literal["csv", "xlsx"] = "csv"


def to_detail(invoice: Invoice) -> InvoiceDetail:
    sources = {
        name: FieldSource.model_validate(invoice.extraction[name])
        for name in SOURCE_FIELDS
        if name in invoice.extraction
    }
    return InvoiceDetail.model_validate(
        {
            **{name: getattr(invoice, name) for name in InvoiceSummary.model_fields},
            "version": invoice.version,
            "model": invoice.model,
            "corrected_fields": invoice.corrected_fields,
            "line_items": invoice.line_items,
            "issues": invoice.issues,
            "corrections": invoice.corrections,
            "sources": sources,
        }
    )


@router.get("", response_model=ListPage[InvoiceSummary])
def list_invoices(params: Annotated[InvoicePageQuery, Query()], db: Db, user: CurrentUser) -> dict:
    conditions = params.conditions()
    items = db.scalars(
        select(Invoice)
        .join(Document)
        .where(*conditions)
        .order_by(*LIST_ORDER)
        .limit(params.limit)
        .offset(params.offset)
    ).all()
    total = db.scalar(select(func.count()).select_from(Invoice).where(*conditions))
    return {"items": items, "total": total, "limit": params.limit, "offset": params.offset}


def safe_cell(value: object) -> str:
    """Spreadsheet programs run cells that start with these characters as formulas."""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    text = str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@router.get("/export")
def export_invoices(
    params: Annotated[InvoiceExportQuery, Query()], db: Db, user: CurrentUser
) -> StreamingResponse:
    statement = (
        select(Document.filename, *(getattr(Invoice, name) for name in EXPORT_COLUMNS))
        .select_from(Invoice)
        .join(Document)
        .where(*params.conditions())
        .order_by(*LIST_ORDER)
        .execution_options(yield_per=500)
    )
    if params.format == "xlsx":
        line_items = (
            select(
                Document.filename,
                Invoice.invoice_number,
                Invoice.supplier_name,
                Invoice.currency,
                LineItem.position + 1,
                *(getattr(LineItem, name) for name in LINE_COLUMNS),
            )
            .select_from(LineItem)
            .join(Invoice)
            .join(Document)
            .where(*params.conditions())
            .order_by(*LIST_ORDER, LineItem.position)
            .execution_options(yield_per=500)
        )
        file = write_workbook(
            [
                ("Invoices", SHEET_COLUMNS, db.execute(statement)),
                ("Line items", LINE_SHEET_COLUMNS, db.execute(line_items)),
            ]
        )
        return StreamingResponse(
            iter(lambda: file.read(64_000), b""),
            media_type=XLSX,
            headers={"Content-Disposition": 'attachment; filename="invoices.xlsx"'},
            background=BackgroundTask(file.close),
        )

    def lines() -> Iterator[str]:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["document", *EXPORT_COLUMNS])
        for row in db.execute(statement):
            writer.writerow([safe_cell(value) for value in row])
            if buffer.tell() > 64_000:
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate()
        yield buffer.getvalue()

    return StreamingResponse(
        lines(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="invoices.csv"'},
    )


def load_invoice(db: Db, invoice_id: UUID) -> Invoice:
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(
            selectinload(Invoice.line_items),
            selectinload(Invoice.issues),
            selectinload(Invoice.corrections),
        )
        .execution_options(populate_existing=True)
    )
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found.")
    return invoice


@router.get("/{invoice_id}", response_model=InvoiceDetail)
def read_invoice(invoice_id: UUID, db: Db, user: CurrentUser) -> InvoiceDetail:
    return to_detail(load_invoice(db, invoice_id))


@router.get("/{invoice_id}/neighbours", response_model=ReviewNeighbours)
def read_neighbours(invoice_id: UUID, db: Db, user: CurrentUser) -> ReviewNeighbours:
    """An invoice that is not in the review list is followed by the first one that is."""
    queue = (
        select(
            Invoice.id,
            func.lag(Invoice.id).over(order_by=LIST_ORDER).label("previous"),
            func.lead(Invoice.id).over(order_by=LIST_ORDER).label("next"),
            func.row_number().over(order_by=LIST_ORDER).label("position"),
            func.count().over().label("total"),
        )
        .join(Document)
        .where(Invoice.needs_review)
        .subquery()
    )
    # The first row is a fallback: it carries the total when the invoice itself is not found.
    row = db.execute(
        select(queue)
        .where(or_(queue.c.id == invoice_id, queue.c.position == 1))
        .order_by(queue.c.position.desc())
        .limit(1)
    ).one_or_none()
    if row is None:
        return ReviewNeighbours(previous=None, next=None, position=None, total=0)
    if row.id != invoice_id:
        return ReviewNeighbours(previous=None, next=row.id, position=None, total=row.total)
    return ReviewNeighbours.model_validate(row)


def line_key(line: object) -> tuple:
    return tuple(getattr(line, name) for name in LineItemValues.model_fields)


def as_text(value: object) -> str | None:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return None if value is None else str(value)


def apply_changes(invoice: Invoice, patch: InvoicePatch, user_id: UUID) -> None:
    """Sending a field confirms it, even when its value stays the same."""
    names = patch.model_fields_set - {"version", "accepted_issues"}
    for name in sorted(names):
        old, new = getattr(invoice, name), getattr(patch, name)
        if name == "line_items":
            new = new or []
            changed = [line_key(line) for line in old] != [line_key(line) for line in new]
            old_text, new_text = f"{len(old)} lines", f"{len(new)} lines"
            if changed:
                invoice.line_items = []
        else:
            changed = old != new
            old_text, new_text = as_text(old), as_text(new)
            if changed:
                setattr(invoice, name, new)
        if changed:
            invoice.corrections.append(
                Correction(user_id=user_id, field=name, old_value=old_text, new_value=new_text)
            )
    invoice.corrected_fields = sorted({*invoice.corrected_fields, *names})
    if "accepted_issues" in patch.model_fields_set:
        accepted = set(patch.accepted_issues or [])
        for issue in invoice.issues:
            if (issue.key in accepted) != issue.accepted:
                before, after = ("accepted", "open") if issue.accepted else ("open", "accepted")
                note = f"{issue.message} ({after})"
                invoice.corrections.append(
                    Correction(
                        user_id=user_id, field="accepted_issues", old_value=before, new_value=note
                    )
                )
        invoice.accepted_issues = sorted(accepted)


@router.patch("/{invoice_id}", response_model=InvoiceDetail)
def correct_invoice(
    invoice_id: UUID, patch: InvoicePatch, db: Db, user: CurrentUser
) -> InvoiceDetail:
    conflict = HTTPException(
        status.HTTP_409_CONFLICT, "Someone else changed this invoice. Load the latest version."
    )
    # Everything about one document changes under its lock, as in the workers.
    owner = select(Invoice.document_id).where(Invoice.id == invoice_id).scalar_subquery()
    document = db.scalar(select(Document).where(Document.id == owner).with_for_update())
    invoice = load_invoice(db, invoice_id)
    if invoice.version != patch.version:
        raise conflict
    if document.status in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
        raise HTTPException(status.HTTP_409_CONFLICT, "The document is being processed.")
    if not patch.model_fields_set - {"version"}:
        return to_detail(invoice)
    try:
        apply_changes(invoice, patch, user.id)
        # Old rows must be gone before new ones take their positions.
        db.flush()
        if "line_items" in patch.model_fields_set and not invoice.line_items:
            invoice.line_items = make_line_items(patch.line_items or [])
        update_keys(invoice)
        db.flush()
        validate_document(db, document, [invoice])
        set_review_status(db, document)
        index_summary(db, invoice)
        db.commit()
    except StaleDataError as error:
        raise conflict from error
    return to_detail(load_invoice(db, invoice_id))
