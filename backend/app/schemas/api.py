from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer

DocumentStatusName = Literal["queued", "processing", "completed", "needs_review", "failed"]
# Money goes over the wire as a string so that browsers never round it.
Amount = Annotated[Decimal, PlainSerializer(lambda v: format(v.normalize(), "f"), return_type=str)]


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ListPage[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserOut(ApiModel):
    id: UUID
    email: str


class DocumentOut(ApiModel):
    id: UUID
    filename: str
    file_type: str
    size_bytes: int
    status: DocumentStatusName
    stage: str | None
    pages_total: int
    pages_done: int
    error_code: str | None
    error_message: str | None
    attempt: int
    llm_tokens: int
    llm_cost_usd: Amount
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RejectedFile(BaseModel):
    filename: str
    code: str
    message: str


class UploadResult(BaseModel):
    accepted: list[DocumentOut]
    rejected: list[RejectedFile]


class PageOut(ApiModel):
    page_number: int
    sheet_name: str | None
    method: str
    text: str
    confidence: float | None
    needs_vision: bool
    error: str | None


class EventOut(ApiModel):
    attempt: int
    stage: str
    status: str
    message: str | None
    duration_ms: int | None
    created_at: datetime


class LineItemValues(ApiModel):
    description: str | None = None
    quantity: Amount | None = None
    unit_price: Amount | None = None
    amount: Amount | None = None


class IssueOut(ApiModel):
    code: str
    severity: Literal["error", "warning"]
    field: str | None
    message: str
    expected: str | None
    actual: str | None


class CorrectionOut(ApiModel):
    field: str
    old_value: str | None
    new_value: str | None
    created_at: datetime


class InvoiceSummary(ApiModel):
    id: UUID
    document_id: UUID
    position: int
    page_start: int
    page_end: int
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    currency: str | None
    subtotal: Amount | None
    tax: Amount | None
    discount: Amount | None
    shipping: Amount | None
    total: Amount | None
    needs_review: bool


class FieldSource(BaseModel):
    evidence: str | None
    page: int | None
    confidence: float
    grounded: bool


class InvoiceDetail(InvoiceSummary):
    version: int
    model: str | None
    corrected_fields: list[str]
    line_items: list[LineItemValues]
    issues: list[IssueOut]
    corrections: list[CorrectionOut]
    sources: dict[str, FieldSource]


class InvoicePatch(BaseModel):
    """Only the fields that are sent are changed. Sending null clears a field."""

    model_config = ConfigDict(extra="forbid")

    version: int
    invoice_number: str | None = Field(default=None, max_length=128)
    invoice_date: date | None = None
    supplier_name: str | None = Field(default=None, max_length=500)
    customer_name: str | None = Field(default=None, max_length=500)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    subtotal: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    tax: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    discount: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    shipping: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    total: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    line_items: list[LineItemValues] | None = Field(default=None, max_length=5000)


class SearchHit(BaseModel):
    invoice: InvoiceSummary | None
    document_id: UUID
    filename: str
    page_number: int
    snippet: str
    score: float


class ReconciliationRequest(BaseModel):
    left_document_id: UUID
    right_document_id: UUID


class ReconciliationItemOut(BaseModel):
    result: Literal["matched", "mismatched", "missing_left", "missing_right"]
    matched_by: str | None
    left: InvoiceSummary | None
    right: InvoiceSummary | None
    # {"total": {"left": "10.00", "right": "12.00"}}
    differences: dict[str, Any]


class ReconciliationOut(BaseModel):
    id: UUID
    left_document: DocumentOut
    right_document: DocumentOut
    created_at: datetime
    counts: dict[str, int]
    items: list[ReconciliationItemOut]
