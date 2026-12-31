"""The JSON the model must return. Values stay text: code does all parsing."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldReply(Reply):
    value: str | None
    evidence: str | None
    page: int | None


class LineReply(Reply):
    description: str | None
    quantity: str | None
    unit_price: str | None
    amount: str | None
    evidence: str | None
    page: int | None


class FieldsReply(Reply):
    invoice_number: FieldReply
    invoice_date: FieldReply
    supplier_name: FieldReply
    customer_name: FieldReply
    currency: FieldReply
    subtotal: FieldReply
    tax: FieldReply
    discount: FieldReply
    shipping: FieldReply
    total: FieldReply


class LineItemsReply(Reply):
    line_items: list[LineReply]


class InvoiceReply(FieldsReply):
    line_items: list[LineReply]


class ColumnReply(Reply):
    index: int
    field: (
        Literal[
            "invoice_number",
            "invoice_date",
            "supplier_name",
            "customer_name",
            "currency",
            "subtotal",
            "tax",
            "discount",
            "shipping",
            "total",
            "description",
            "quantity",
            "unit_price",
            "amount",
        ]
        | None
    )


class ColumnsReply(Reply):
    columns: list[ColumnReply]
