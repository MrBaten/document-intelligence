from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Path, Query, Response, UploadFile, status
from sqlalchemy import delete, func, select

from app.api.deps import CurrentUser, Db
from app.core import storage
from app.core.config import get_settings
from app.core.rate_limit import enforce
from app.db.models import Document, DocumentStatus, Invoice, Page, ProcessingEvent
from app.ingestion.detect import detect_file_type
from app.ingestion.reader import render_page
from app.schemas.api import (
    DocumentOut,
    DocumentStatusName,
    EventOut,
    ListPage,
    PageOut,
    RejectedFile,
    Text,
    UploadResult,
)
from app.schemas.pipeline import DocumentError, FileType
from app.workers.celery_app import enqueue_document
from app.workers.pipeline import remove_failed_invoices

router = APIRouter(prefix="/documents", tags=["documents"])

ACTIVE = (DocumentStatus.QUEUED, DocumentStatus.PROCESSING)
SPREADSHEETS = {FileType.XLSX, FileType.XLS, FileType.CSV}
PageNumber = Annotated[int, Path(ge=1, le=1_000_000)]


def get_document(db: Db, document_id: UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document


def clean_filename(name: str | None) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in base if c.isprintable())[-255:] or "unnamed"


def store_file(upload: UploadFile, user_id: UUID) -> Document:
    filename = clean_filename(upload.filename)
    stored_name, size, sha256 = storage.save_upload(upload.file)
    try:
        file_type = detect_file_type(storage.stored_path(stored_name), filename)
    except BaseException:
        storage.delete_stored(stored_name)
        raise
    return Document(
        filename=filename,
        stored_name=stored_name,
        file_type=file_type,
        size_bytes=size,
        sha256=sha256,
        uploaded_by=user_id,
    )


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=UploadResult)
def upload_documents(
    files: Annotated[list[UploadFile], File()], db: Db, user: CurrentUser
) -> UploadResult:
    settings = get_settings()
    enforce("upload", str(user.id), settings.uploads_per_minute)
    if len(files) > settings.max_files_per_upload:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"Upload at most {settings.max_files_per_upload} files at a time.",
        )
    accepted: list[Document] = []
    rejected: list[RejectedFile] = []
    for upload in files:
        try:
            document = store_file(upload, user.id)
        except DocumentError as error:
            rejected.append(
                RejectedFile(
                    filename=clean_filename(upload.filename), code=error.code, message=error.message
                )
            )
            continue
        db.add(document)
        # Committed before queueing so that a worker can always find the row.
        db.commit()
        db.refresh(document)
        enqueue_document(document.id, document.attempt)
        accepted.append(document)
    return UploadResult(
        accepted=[DocumentOut.model_validate(document) for document in accepted], rejected=rejected
    )


@router.get("", response_model=ListPage[DocumentOut])
def list_documents(
    db: Db,
    user: CurrentUser,
    status: DocumentStatusName | None = None,
    q: Annotated[Text | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    conditions = []
    if status:
        conditions.append(Document.status == status)
    if q:
        conditions.append(Document.filename.icontains(q, autoescape=True))
    items = db.scalars(
        select(Document)
        .where(*conditions)
        .order_by(Document.created_at.desc(), Document.id)
        .limit(limit)
        .offset(offset)
    ).all()
    total = db.scalar(select(func.count()).select_from(Document).where(*conditions))
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{document_id}", response_model=DocumentOut)
@router.get("/{document_id}/status", response_model=DocumentOut)
def read_document(document_id: UUID, db: Db, user: CurrentUser) -> Document:
    return get_document(db, document_id)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: UUID, db: Db, user: CurrentUser) -> None:
    document = get_document(db, document_id)
    if document.status == DocumentStatus.PROCESSING:
        raise HTTPException(status.HTTP_409_CONFLICT, "The document is being processed.")
    stored_name = document.stored_name
    db.delete(document)
    db.commit()
    storage.delete_stored(stored_name)


@router.get("/{document_id}/pages/{page_number}", response_model=PageOut)
def read_page(document_id: UUID, page_number: PageNumber, db: Db, user: CurrentUser) -> Page:
    page = db.scalar(
        select(Page).where(Page.document_id == document_id, Page.page_number == page_number)
    )
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page not found.")
    return page


@router.get("/{document_id}/pages/{page_number}/image")
def read_page_image(
    document_id: UUID, page_number: PageNumber, db: Db, user: CurrentUser
) -> Response:
    document = get_document(db, document_id)
    file_type = FileType(document.file_type)
    if file_type in SPREADSHEETS or not 1 <= page_number <= document.pages_total:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This page has no image.")
    try:
        image = render_page(storage.stored_path(document.stored_name), file_type, page_number)
    except DocumentError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, error.message) from error
    return Response(
        image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"}
    )


@router.get("/{document_id}/history", response_model=list[EventOut])
def read_history(document_id: UUID, db: Db, user: CurrentUser) -> list[ProcessingEvent]:
    return get_document(db, document_id).events


@router.post(
    "/{document_id}/reprocess", status_code=status.HTTP_202_ACCEPTED, response_model=DocumentOut
)
def reprocess(document_id: UUID, db: Db, user: CurrentUser, from_start: bool = False) -> Document:
    document = db.scalar(select(Document).where(Document.id == document_id).with_for_update())
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    if document.status in ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "The document is already being processed.")
    removed = remove_failed_invoices(db, document_id)
    if from_start:
        db.execute(delete(Page).where(Page.document_id == document_id))
        db.execute(delete(Invoice).where(Invoice.document_id == document_id))
        document.pages_done = 0
        document.pages_total = 0
        document.segments_total = 0
    elif document.status != DocumentStatus.FAILED and not removed:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is nothing to retry. Start over.")
    document.status = DocumentStatus.QUEUED
    document.attempt += 1
    document.restarts = 0
    document.stage = None
    document.error_code = None
    document.error_message = None
    document.finished_at = None
    document.progress_at = datetime.now(UTC)
    db.commit()
    db.refresh(document)
    enqueue_document(document.id, document.attempt)
    return document
