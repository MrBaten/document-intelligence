from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.api import Amount, InvoiceSummary, Text


class TotalRow(BaseModel):
    label: str
    total: Amount
    invoices: int


class CurrencyTotals(BaseModel):
    currency: str
    total: Amount
    invoices: int
    # Highest first.
    suppliers: list[TotalRow]
    # Oldest first. Months without invoices are left out.
    months: list[TotalRow]


class IssueCount(BaseModel):
    code: str
    invoices: int


class Dashboard(BaseModel):
    documents: dict[str, int]
    invoices: int
    needs_review: int
    # Stored invoices that repeat another one. They are left out of the amounts.
    copies: int
    # Invoices that are in no amount because their total or currency is missing.
    without_amount: int
    ai_cost_usd: Amount
    currencies: list[CurrencyTotals]
    issues: list[IssueCount]


class QuestionRequest(BaseModel):
    question: Annotated[
        Text, StringConstraints(strip_whitespace=True), Field(min_length=3, max_length=300)
    ]


class AnswerRow(BaseModel):
    # Null when the answer is one figure for all invoices.
    label: str | None
    # Null when invoices are counted, because a count does not depend on the currency.
    currency: str | None
    value: Amount
    invoices: int


class Answer(BaseModel):
    answered: bool
    kind: Literal["list", "count", "amount"] = "list"
    # What was looked up, in words, so that the user can see whether the question was understood.
    understood: list[str] = []
    rows: list[AnswerRow] = []
    # Invoices behind the answer, at most `MAX_INVOICES` of them.
    invoices: list[InvoiceSummary] = []
    total_invoices: int = 0
    needs_review: int = 0
    copies: int = 0
    # Invoices that match but lack the amount or the currency.
    without_amount: int = 0
