from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement

from app.db.models import Invoice
from app.schemas.api import Text


class InvoiceFilters(BaseModel):
    supplier: Text | None = Field(default=None, max_length=200)
    customer: Text | None = Field(default=None, max_length=200)
    invoice_number: Text | None = Field(default=None, max_length=128)
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    date_from: date | None = None
    date_to: date | None = None
    total_min: Decimal | None = None
    total_max: Decimal | None = None

    def conditions(self) -> list[ColumnElement[bool]]:
        found: list[ColumnElement[bool]] = []
        if self.supplier:
            found.append(Invoice.supplier_name.icontains(self.supplier, autoescape=True))
        if self.customer:
            found.append(Invoice.customer_name.icontains(self.customer, autoescape=True))
        if self.invoice_number:
            found.append(Invoice.invoice_number.icontains(self.invoice_number, autoescape=True))
        if self.currency:
            found.append(Invoice.currency == self.currency.upper())
        if self.date_from:
            found.append(Invoice.invoice_date >= self.date_from)
        if self.date_to:
            found.append(Invoice.invoice_date <= self.date_to)
        if self.total_min is not None:
            found.append(Invoice.total >= self.total_min)
        if self.total_max is not None:
            found.append(Invoice.total <= self.total_max)
        return found


Filters = Annotated[InvoiceFilters, Query()]
