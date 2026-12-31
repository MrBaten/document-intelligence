from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, column_property, mapped_column, relationship

EMBEDDING_DIMENSIONS = 384
Money = Numeric(18, 4)


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


class Stage(StrEnum):
    READ = "read"
    EXTRACT = "extract"
    VALIDATE = "validate"
    INDEX = "index"


class Base(DeclarativeBase):
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[str]: JSONB,
    }


def primary_key() -> Mapped[UUID]:
    return mapped_column(primary_key=True, default=uuid4)


def created_timestamp() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


def parent_key(target: str) -> Mapped[UUID]:
    return mapped_column(ForeignKey(target, ondelete="CASCADE"), index=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = primary_key()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    # Part of every session token. Raising it signs the user out everywhere.
    session_version: Mapped[int] = mapped_column(default=1, server_default="1")
    created_at: Mapped[datetime] = created_timestamp()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','processing','completed','needs_review','failed')",
            name="ck_documents_status",
        ),
        Index("ix_documents_status_created", "status", "created_at"),
    )

    id: Mapped[UUID] = primary_key()
    filename: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(64), unique=True)
    file_type: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default=DocumentStatus.QUEUED)
    stage: Mapped[str | None] = mapped_column(String(16))
    pages_total: Mapped[int] = mapped_column(default=0)
    pages_done: Mapped[int] = mapped_column(default=0)
    segments_total: Mapped[int] = mapped_column(default=0, server_default="0")
    llm_tokens: Mapped[int] = mapped_column(default=0, server_default="0")
    llm_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal(0), server_default="0"
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    # Raised on every run so that late tasks from an older run can be ignored.
    attempt: Mapped[int] = mapped_column(default=1)
    # Times this run was started again because it had stalled.
    restarts: Mapped[int] = mapped_column(default=0, server_default="0")
    uploaded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_timestamp()
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    # Updated by every finished task; used to find documents whose worker died.
    progress_at: Mapped[datetime] = mapped_column(server_default=func.now())

    pages: Mapped[list["Page"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Page.page_number"
    )
    invoices: Mapped[list["Invoice"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Invoice.position",
    )
    events: Mapped[list["ProcessingEvent"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="ProcessingEvent.created_at"
    )


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number"),)

    id: Mapped[UUID] = primary_key()
    document_id: Mapped[UUID] = parent_key("documents.id")
    page_number: Mapped[int]
    sheet_name: Mapped[str | None] = mapped_column(String(255))
    method: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float | None]
    needs_vision: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(default=0)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("document_id", "position"),
        Index("ix_invoices_supplier_number", "supplier_key", "number_key"),
        Index("ix_invoices_date", "invoice_date"),
        Index("ix_invoices_total", "total"),
    )

    id: Mapped[UUID] = primary_key()
    document_id: Mapped[UUID] = parent_key("documents.id")
    position: Mapped[int]
    page_start: Mapped[int]
    page_end: Mapped[int]
    invoice_number: Mapped[str | None] = mapped_column(String(128))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    supplier_name: Mapped[str | None] = mapped_column(Text)
    customer_name: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(String(3))
    subtotal: Mapped[Decimal | None] = mapped_column(Money)
    tax: Mapped[Decimal | None] = mapped_column(Money)
    discount: Mapped[Decimal | None] = mapped_column(Money)
    shipping: Mapped[Decimal | None] = mapped_column(Money)
    total: Mapped[Decimal | None] = mapped_column(Money)
    # Normalised forms used for duplicate detection and matching.
    supplier_key: Mapped[str | None] = mapped_column(Text)
    number_key: Mapped[str | None] = mapped_column(String(128))
    # True until the rules have run, so an unchecked invoice never looks approved.
    needs_review: Mapped[bool] = mapped_column(default=True, index=True)
    # The extraction as first returned, with evidence. Never updated by corrections.
    extraction: Mapped[dict[str, Any]]
    corrected_fields: Mapped[list[str]] = mapped_column(default=list)
    accepted_issues: Mapped[list[str]] = mapped_column(default=list, server_default="[]")
    model: Mapped[str | None] = mapped_column(String(128))
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = created_timestamp()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    __mapper_args__ = {"version_id_col": version}

    document: Mapped[Document] = relationship(back_populates="invoices")
    line_items: Mapped[list["LineItem"]] = relationship(
        cascade="all, delete-orphan", order_by="LineItem.position"
    )
    issues: Mapped[list["ValidationIssue"]] = relationship(cascade="all, delete-orphan")
    corrections: Mapped[list["Correction"]] = relationship(
        cascade="all, delete-orphan", order_by="Correction.created_at"
    )


# Extractions that failed and that nobody has filled in by hand since.
Document.failed_invoices = column_property(
    select(func.count(Invoice.id))
    .where(
        Invoice.document_id == Document.id,
        Invoice.extraction.has_key("error"),
        func.jsonb_array_length(Invoice.corrected_fields) == 0,
    )
    .correlate_except(Invoice)
    .scalar_subquery()
)


class LineItem(Base):
    __tablename__ = "line_items"
    __table_args__ = (UniqueConstraint("invoice_id", "position"),)

    id: Mapped[UUID] = primary_key()
    invoice_id: Mapped[UUID] = parent_key("invoices.id")
    position: Mapped[int]
    description: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal | None] = mapped_column(Money)
    unit_price: Mapped[Decimal | None] = mapped_column(Money)
    amount: Mapped[Decimal | None] = mapped_column(Money)


class ValidationIssue(Base):
    __tablename__ = "validation_issues"

    id: Mapped[UUID] = primary_key()
    invoice_id: Mapped[UUID] = parent_key("invoices.id")
    code: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(8))
    field: Mapped[str | None] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    expected: Mapped[str | None] = mapped_column(Text)
    actual: Mapped[str | None] = mapped_column(Text)
    # Identifies the issue together with its numbers; see Issue.key.
    key: Mapped[str] = mapped_column(String(16), default="", server_default="")
    accepted: Mapped[bool] = mapped_column(default=False, server_default="false")


class Correction(Base):
    __tablename__ = "corrections"

    id: Mapped[UUID] = primary_key()
    invoice_id: Mapped[UUID] = parent_key("invoices.id")
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    field: Mapped[str] = mapped_column(String(64))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_timestamp()


class ProcessingEvent(Base):
    __tablename__ = "processing_events"

    id: Mapped[UUID] = primary_key()
    document_id: Mapped[UUID] = parent_key("documents.id")
    attempt: Mapped[int]
    stage: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None]
    created_at: Mapped[datetime] = created_timestamp()


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[UUID] = primary_key()
    document_id: Mapped[UUID] = parent_key("documents.id")
    invoice_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    page_number: Mapped[int]
    # True for the description built from an invoice's fields, False for page text.
    is_summary: Mapped[bool] = mapped_column(default=False, server_default="false")
    text: Mapped[str] = mapped_column(Text)
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True)
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))


class Reconciliation(Base):
    __tablename__ = "reconciliations"

    id: Mapped[UUID] = primary_key()
    left_document_id: Mapped[UUID] = parent_key("documents.id")
    right_document_id: Mapped[UUID] = parent_key("documents.id")
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_timestamp()

    items: Mapped[list["ReconciliationItem"]] = relationship(cascade="all, delete-orphan")


class ReconciliationItem(Base):
    __tablename__ = "reconciliation_items"

    id: Mapped[UUID] = primary_key()
    reconciliation_id: Mapped[UUID] = parent_key("reconciliations.id")
    result: Mapped[str] = mapped_column(String(16))
    matched_by: Mapped[str | None] = mapped_column(String(32))
    left_invoice_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL"), index=True
    )
    right_invoice_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL"), index=True
    )
    # The invoices as they were when compared; they may change or be deleted later.
    left_values: Mapped[dict[str, Any] | None]
    right_values: Mapped[dict[str, Any] | None]
    differences: Mapped[dict[str, Any]] = mapped_column(default=dict)
    not_compared: Mapped[list[str]] = mapped_column(default=list, server_default="[]")
