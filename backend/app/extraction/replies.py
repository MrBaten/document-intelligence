"""The JSON the model must return. Values stay text: code does all parsing.

Missing values are empty text, or page 0. Nullable fields would be more natural, but some
providers refuse schemas with more than a few of them.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict

Text = Annotated[str, BeforeValidator(lambda value: "" if value is None else value)]
PageNumber = Annotated[int, BeforeValidator(lambda value: 0 if value is None else value)]


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldReply(Reply):
    value: Text
    evidence: Text
    page: PageNumber


class LineReply(Reply):
    description: Text
    quantity: Text
    unit_price: Text
    amount: Text
    evidence: Text
    page: PageNumber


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
