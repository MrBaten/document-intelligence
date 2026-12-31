"""Moves a document through read, extract, validate and index.

Every step can run twice without harm. Finished pages and invoices are stored as they are
completed, so a step first looks at what is already there. The step that completes a stage
moves the document on while holding a lock on its row, so each stage starts once.
"""

import logging
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.storage import stored_path
from app.db.models import Document, DocumentStatus, Invoice, Page, ProcessingEvent, Stage
from app.db.session import SessionLocal
from app.extraction.extract import extract_invoice
from app.extraction.llm import LlmClient, LlmError
from app.extraction.segment import segment_pages
from app.extraction.spreadsheet import extract_tables
from app.ingestion.reader import SPREADSHEETS, count_pages, read_pages, read_tables, render_page
from app.schemas.pipeline import (
    DocumentError,
    FileType,
    LlmUsage,
    PageContent,
    ReadMethod,
    SheetTable,
)
from app.search.indexing import index_document
from app.validation.service import failed_invoice, new_invoice, validate_stored
from app.workers.celery_app import celery

logger = logging.getLogger(__name__)

# These concern one invoice. Any other AI error would hit every invoice in the document.
INVOICE_ERRORS = frozenset(
    {"llm_invalid_response", "llm_refused", "llm_truncated", "llm_too_large"}
)
VISION_IMAGE_SIDE = 2000


@contextmanager
def locked_document(document_id: UUID, attempt: int) -> Iterator[tuple[Session, Document | None]]:
    """Yields None for a deleted, finished or restarted document: the task is out of date."""
    with SessionLocal() as db:
        document = db.scalar(
            select(Document)
            .where(
                Document.id == document_id,
                Document.attempt == attempt,
                Document.status.in_([DocumentStatus.QUEUED, DocumentStatus.PROCESSING]),
            )
            .with_for_update()
        )
        if document is not None:
            document.progress_at = datetime.now(UTC)
        yield db, document
        db.commit()


def add_event(
    db: Session,
    document: Document,
    stage: str,
    status: str,
    message: str | None = None,
    duration_ms: int | None = None,
) -> None:
    db.add(
        ProcessingEvent(
            document_id=document.id,
            attempt=document.attempt,
            stage=stage,
            status=status,
            message=message,
            duration_ms=duration_ms,
            created_at=datetime.now(UTC),
        )
    )


def enter_stage(db: Session, document: Document, stage: Stage) -> None:
    if document.stage != stage:
        document.stage = stage
        add_event(db, document, stage, "started")


def end_stage(db: Session, document: Document, message: str) -> None:
    started = db.scalar(
        select(func.max(ProcessingEvent.created_at)).where(
            ProcessingEvent.document_id == document.id,
            ProcessingEvent.attempt == document.attempt,
            ProcessingEvent.stage == document.stage,
            ProcessingEvent.status == "started",
        )
    )
    elapsed = round((datetime.now(UTC) - started).total_seconds() * 1000) if started else None
    add_event(db, document, document.stage, "completed", message, elapsed)


def fail_document(document_id: UUID, attempt: int, error: DocumentError) -> None:
    with locked_document(document_id, attempt) as (db, document):
        if document is None:
            return
        document.status = DocumentStatus.FAILED
        document.error_code = error.code
        document.error_message = error.message
        document.finished_at = datetime.now(UTC)
        add_event(db, document, document.stage or Stage.READ, "failed", error.message)
    logger.warning("Document %s failed: %s", document_id, error.code)


def send(name: str, document_id: UUID, attempt: int, *args: object) -> None:
    celery.send_task(name, args=[str(document_id), attempt, *args])


# Read


def start(document_id: UUID, attempt: int) -> None:
    """Starts a document, or continues it from whatever is already stored."""
    with locked_document(document_id, attempt) as (db, document):
        if document is None:
            return
        if document.status == DocumentStatus.QUEUED:
            document.status = DocumentStatus.PROCESSING
            document.started_at = datetime.now(UTC)
        file_type = FileType(document.file_type)
        path = stored_path(document.stored_name)
        reading_done = 0 < document.pages_total == document.pages_done
        if not reading_done:
            enter_stage(db, document, Stage.READ)

    if reading_done:
        send("plan_extraction", document_id, attempt)
    elif file_type in SPREADSHEETS:
        store_pages(document_id, attempt, table_pages(read_tables(path, file_type)))
    else:
        total = count_pages(path, file_type)
        with locked_document(document_id, attempt) as (db, document):
            if document is None:
                return
            document.pages_total = total
            stored = set(
                db.scalars(select(Page.page_number).where(Page.document_id == document_id))
            )
        missing = [n for n in range(1, total + 1) if n not in stored]
        for first, last in batches(missing, get_settings().page_batch_size):
            send("read_batch", document_id, attempt, first, last)


def batches(numbers: list[int], size: int) -> Iterator[tuple[int, int]]:
    """Consecutive ranges of at most `size` numbers."""
    start = previous = None
    for number in numbers:
        if start is None:
            start = number
        elif number != previous + 1 or number - start >= size:
            yield start, previous
            start = number
        previous = number
    if start is not None:
        yield start, previous


def table_pages(tables: list[SheetTable]) -> list[PageContent]:
    if not tables:
        raise DocumentError("empty_file", "The spreadsheet has no data.")
    return [
        PageContent(
            page_number=table.page_number,
            sheet_name=table.sheet_name,
            method=ReadMethod.SPREADSHEET,
            text="\n".join("\t".join(row).rstrip() for row in table.rows),
        )
        for table in tables
    ]


def read_batch(document_id: UUID, attempt: int, first: int, last: int) -> None:
    with SessionLocal() as db:
        document = db.get(Document, document_id)
        if document is None or document.attempt != attempt:
            return
        path, file_type = stored_path(document.stored_name), FileType(document.file_type)
        stored = set(
            db.scalars(
                select(Page.page_number).where(
                    Page.document_id == document_id, Page.page_number.between(first, last)
                )
            )
        )
    missing = [n for n in range(first, last + 1) if n not in stored]
    contents = [
        page
        for low, high in batches(missing, len(missing) or 1)
        for page in read_pages(path, file_type, low, high)
    ]
    store_pages(document_id, attempt, contents)


def skip_page(document_id: UUID, attempt: int, number: int, message: str) -> None:
    page = PageContent(page_number=number, method=ReadMethod.OCR, error=message)
    store_pages(document_id, attempt, [page])


def store_pages(document_id: UUID, attempt: int, contents: list[PageContent]) -> None:
    rows = [
        {
            **content.model_dump(),
            "document_id": document_id,
            # PostgreSQL text cannot hold NUL characters.
            "text": content.text.replace("\x00", ""),
        }
        for content in contents
    ]
    finished = False
    with locked_document(document_id, attempt) as (db, document):
        if document is None:
            return
        if rows:
            db.execute(insert(Page).values(rows).on_conflict_do_nothing())
        document.pages_done = db.scalar(
            select(func.count()).select_from(Page).where(Page.document_id == document_id)
        )
        if FileType(document.file_type) in SPREADSHEETS:
            document.pages_total = document.pages_done
        if document.stage == Stage.READ and document.pages_done == document.pages_total:
            finished = True
            end_stage(db, document, describe_pages(db, document_id))
            enter_stage(db, document, Stage.EXTRACT)
    if finished:
        send("plan_extraction", document_id, attempt)


def describe_pages(db: Session, document_id: UUID) -> str:
    total, ocr, failed = db.execute(
        select(
            func.count(),
            func.count().filter(Page.method == ReadMethod.OCR, Page.error.is_(None)),
            func.count(Page.error),
        ).where(Page.document_id == document_id)
    ).one()
    parts = [f"{total} {'page' if total == 1 else 'pages'}"]
    if ocr:
        parts.append(f"{ocr} by OCR")
    if failed:
        parts.append(f"{failed} unreadable")
    return ", ".join(parts)


# Extract


def load_pages(db: Session, document_id: UUID, first: int, last: int) -> list[PageContent]:
    rows = db.scalars(
        select(Page)
        .where(Page.document_id == document_id, Page.page_number.between(first, last))
        .order_by(Page.page_number)
    )
    return [PageContent.model_validate(row, from_attributes=True) for row in rows]


def plan_extraction(document_id: UUID, attempt: int) -> None:
    with locked_document(document_id, attempt) as (db, document):
        if document is None:
            return
        if document.stage in (Stage.VALIDATE, Stage.INDEX):
            extracted = True
        else:
            enter_stage(db, document, Stage.EXTRACT)
            extracted = False
        is_spreadsheet = FileType(document.file_type) in SPREADSHEETS
        pages = [] if extracted else load_pages(db, document_id, 1, document.pages_total)
        done = set(db.scalars(select(Invoice.position).where(Invoice.document_id == document_id)))

    if extracted:
        send("finish_document", document_id, attempt)
        return
    if is_spreadsheet:
        send("extract_sheets", document_id, attempt)
        return
    if all(page.error for page in pages):
        raise DocumentError("unreadable_document", "None of the pages could be read.")
    segments = segment_pages(pages)
    if not segments:
        raise DocumentError("no_content", "No text was found in the document.")

    with locked_document(document_id, attempt) as (_, document):
        if document is None:
            return
        document.segments_total = len(segments)
    waiting = [(n, *segment) for n, segment in enumerate(segments) if n not in done]
    for position, first, last in waiting:
        send("extract_segment", document_id, attempt, position, first, last)
    if not waiting:
        complete_extraction(document_id, attempt)


def extract_segment(
    document_id: UUID, attempt: int, position: int, first: int, last: int, client: LlmClient
) -> None:
    with SessionLocal() as db:
        document = db.get(Document, document_id)
        if (
            document is None
            or document.attempt != attempt
            or document.status != DocumentStatus.PROCESSING
        ):
            return
        exists = db.scalar(
            select(Invoice.id).where(
                Invoice.document_id == document_id, Invoice.position == position
            )
        )
        pages = [] if exists else load_pages(db, document_id, first, last)
        path, file_type = stored_path(document.stored_name), FileType(document.file_type)
    if exists:
        complete_extraction(document_id, attempt)
        return

    images = {
        page.page_number: render_page(path, file_type, page.page_number, VISION_IMAGE_SIDE)
        for page in pages
        if page.needs_vision
    }
    try:
        extracted, usage = extract_invoice(pages, images, client)
        invoice = new_invoice(position, extracted, usage.model or None)
    except LlmError as error:
        if error.code not in INVOICE_ERRORS or error.transient:
            add_usage_to_document(document_id, attempt, error.usage)
            raise
        usage = error.usage
        invoice = failed_invoice(position, first, last, error.code, error.message)
    store_invoices(document_id, attempt, [invoice], usage)


def extract_sheets(document_id: UUID, attempt: int, client: LlmClient | None) -> None:
    with SessionLocal() as db:
        document = db.get(Document, document_id)
        if document is None or document.attempt != attempt:
            return
        path, file_type = stored_path(document.stored_name), FileType(document.file_type)
    extracted, usage = extract_tables(read_tables(path, file_type), client)
    if not extracted:
        raise DocumentError("no_invoices_found", "No invoices were recognised in the spreadsheet.")
    model = usage.model if usage else None
    invoices = [new_invoice(n, invoice, model) for n, invoice in enumerate(extracted)]
    with locked_document(document_id, attempt) as (_, document):
        if document is None:
            return
        document.segments_total = len(invoices)
    store_invoices(document_id, attempt, invoices, usage)


def add_usage_to_document(document_id: UUID, attempt: int, usage: LlmUsage | None) -> None:
    if usage is None:
        return
    with locked_document(document_id, attempt) as (_, document):
        if document is not None:
            record_usage(document, usage)


def record_usage(document: Document, usage: LlmUsage | None) -> None:
    if usage is not None:
        document.llm_tokens += usage.prompt_tokens + usage.completion_tokens
        document.llm_cost_usd += usage.cost_usd


def store_invoices(
    document_id: UUID, attempt: int, invoices: Iterable[Invoice], usage: LlmUsage | None
) -> None:
    with locked_document(document_id, attempt) as (db, document):
        if document is None:
            return
        record_usage(document, usage)
        taken = set(db.scalars(select(Invoice.position).where(Invoice.document_id == document_id)))
        for invoice in invoices:
            if invoice.position not in taken:
                invoice.document_id = document_id
                db.add(invoice)
    complete_extraction(document_id, attempt)


def complete_extraction(document_id: UUID, attempt: int) -> None:
    with locked_document(document_id, attempt) as (db, document):
        if document is None or document.stage != Stage.EXTRACT:
            return
        extractions = Invoice.extraction.has_key("error")
        total, failed = db.execute(
            select(func.count(), func.count().filter(extractions)).where(
                Invoice.document_id == document_id
            )
        ).one()
        if total < document.segments_total:
            return
        error = None
        if failed == total:
            error = db.scalar(
                select(Invoice.extraction["error"])
                .where(Invoice.document_id == document_id)
                .order_by(Invoice.position)
                .limit(1)
            )
        else:
            message = f"{total} {'invoice' if total == 1 else 'invoices'}"
            end_stage(db, document, f"{message}, {failed} failed" if failed else message)
            enter_stage(db, document, Stage.VALIDATE)
    if error:
        fail_document(document_id, attempt, DocumentError(error["code"], error["message"]))
    else:
        send("finish_document", document_id, attempt)


def remove_failed_invoices(db: Session, document_id: UUID) -> int:
    return db.execute(
        delete(Invoice).where(
            Invoice.document_id == document_id, Invoice.extraction.has_key("error")
        )
    ).rowcount


# Validate and index


def finish(document_id: UUID, attempt: int) -> None:
    with locked_document(document_id, attempt) as (db, document):
        if document is None or document.stage not in (Stage.VALIDATE, Stage.INDEX):
            return
        enter_stage(db, document, Stage.VALIDATE)
        invoices = db.scalars(
            select(Invoice).where(Invoice.document_id == document_id).order_by(Invoice.position)
        ).all()
        for invoice in invoices:
            validate_stored(db, invoice)
        flagged = sum(invoice.needs_review for invoice in invoices)
        end_stage(db, document, f"{flagged} of {len(invoices)} need review")
        enter_stage(db, document, Stage.INDEX)

    started = time.perf_counter()
    with SessionLocal() as db:
        chunks = index_document(db, document_id)
        db.commit()
    elapsed = round((time.perf_counter() - started) * 1000)

    with locked_document(document_id, attempt) as (db, document):
        if document is None:
            return
        add_event(db, document, Stage.INDEX, "completed", f"{chunks} passages", elapsed)
        set_final_status(db, document)
        document.finished_at = datetime.now(UTC)


def set_final_status(db: Session, document: Document) -> None:
    flagged = db.scalar(
        select(func.count())
        .select_from(Invoice)
        .where(Invoice.document_id == document.id, Invoice.needs_review)
    )
    document.status = DocumentStatus.NEEDS_REVIEW if flagged else DocumentStatus.COMPLETED
