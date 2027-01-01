"""Data passed between the processing stages. No database or framework types here."""

import hashlib
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field


class FileType(StrEnum):
    PDF = "pdf"
    JPG = "jpg"
    PNG = "png"
    TIFF = "tiff"
    XLSX = "xlsx"
    XLS = "xls"
    CSV = "csv"


SPREADSHEETS = {FileType.XLSX, FileType.XLS, FileType.CSV}


class ReadMethod(StrEnum):
    DIGITAL = "digital"
    OCR = "ocr"
    SPREADSHEET = "spreadsheet"


class PageContent(BaseModel):
    page_number: int = Field(ge=1)
    sheet_name: str | None = None
    method: ReadMethod
    text: str = ""
    confidence: float | None = Field(default=None, ge=0, le=1)
    needs_vision: bool = False
    error: str | None = None
    duration_ms: int = 0


class SheetTable(BaseModel):
    """One worksheet. Cells are strings exactly as displayed; empty cells are ''."""

    page_number: int = Field(ge=1)
    sheet_name: str
    rows: list[list[str]]


class ExtractedField[T](BaseModel):
    value: T | None = None
    evidence: str | None = None
    page: int | None = None
    confidence: float = Field(default=0, ge=0, le=1)
    grounded: bool = False


class ExtractedLineItem(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    evidence: str | None = None
    page: int | None = None
    grounded: bool = False


class ExtractedInvoice(BaseModel):
    page_start: int
    page_end: int
    invoice_number: ExtractedField[str] = ExtractedField[str]()
    invoice_date: ExtractedField[date] = ExtractedField[date]()
    supplier_name: ExtractedField[str] = ExtractedField[str]()
    customer_name: ExtractedField[str] = ExtractedField[str]()
    currency: ExtractedField[str] = ExtractedField[str]()
    subtotal: ExtractedField[Decimal] = ExtractedField[Decimal]()
    tax: ExtractedField[Decimal] = ExtractedField[Decimal]()
    discount: ExtractedField[Decimal] = ExtractedField[Decimal]()
    shipping: ExtractedField[Decimal] = ExtractedField[Decimal]()
    total: ExtractedField[Decimal] = ExtractedField[Decimal]()
    line_items: list[ExtractedLineItem] = []
    used_vision: bool = False
    date_ambiguous: bool = False
    # More than one invoice number was found, so several invoices may have been read as one.
    several_invoices: bool = False


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class Issue(BaseModel):
    code: str
    severity: Severity
    field: str | None = None
    message: str
    expected: str | None = None
    actual: str | None = None

    @property
    def key(self) -> str:
        """Changes with the numbers, so accepting one problem never hides a different one."""
        parts = (self.code, self.field, self.message, self.expected, self.actual)
        return hashlib.sha256("\x1f".join(part or "" for part in parts).encode()).hexdigest()[:16]


class LlmUsage(BaseModel):
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    duration_ms: int = 0


class DocumentError(Exception):
    """A document cannot be processed. `code` is stable; `message` is shown to users."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
