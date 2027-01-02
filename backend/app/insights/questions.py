"""Answers questions about the stored invoices.

The model only turns the question into a lookup. It sees no invoice and returns no figure: the
database finds the invoices and does the arithmetic, so an amount can never be invented.
"""

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import AfterValidator
from sqlalchemy import ColumnElement, Subquery, and_, func, literal, null, select, tuple_
from sqlalchemy.orm import Session

from app.db.models import Invoice
from app.extraction.llm import LlmClient
from app.extraction.prompts import load_prompt
from app.extraction.replies import Reply
from app.insights.totals import unique_invoices
from app.schemas.api import InvoiceSummary
from app.schemas.insights import Answer, AnswerPart, AnswerRow
from app.schemas.pipeline import LlmUsage
from app.search.filters import InvoiceFilters
from app.validation.currencies import CURRENCY_CODES

MAX_ROWS = 50
MAX_INVOICES = 50
MAX_AMOUNT = Decimal(10) ** 14

Group = Literal["none", "supplier", "customer", "month", "year", "currency"]


def _read_date(value: str) -> date | None:
    return date.fromisoformat(value.strip()) if value.strip() else None


def _read_amount(value: str) -> Decimal | None:
    if not value.strip():
        return None
    try:
        amount = Decimal(value.strip())
    except InvalidOperation:
        raise ValueError("must be a plain number or empty") from None
    if not amount.is_finite() or abs(amount) >= MAX_AMOUNT or amount.as_tuple().exponent < -4:
        raise ValueError("is not a usable amount")
    return amount


def _checked(read):
    """A value that cannot be read makes the reply invalid, so the model is asked once more."""

    def check(value: str) -> str:
        read(value)
        return value

    return AfterValidator(check)


DateText = Annotated[str, _checked(_read_date)]
AmountText = Annotated[str, _checked(_read_amount)]


class QuestionReply(Reply):
    answerable: bool
    operation: Literal["list", "count", "sum", "average"]
    measure: Literal["total", "subtotal", "tax", "discount", "shipping"]
    group_by: Group
    order: Literal["highest", "lowest", "newest", "oldest"]
    limit: int
    supplier: str
    customer: str
    invoice_number: str
    currency: str
    date_from: DateText
    date_to: DateText
    total_min: AmountText
    total_max: AmountText
    review: Literal["any", "needed", "done"]


class NotAnswerable(Exception):
    """The question does not fit, or the model's lookup cannot be trusted."""


@dataclass(frozen=True)
class Lookup:
    reply: QuestionReply
    filters: InvoiceFilters
    limit: int

    def review(self) -> list[ColumnElement[bool]]:
        if self.reply.review == "any":
            return []
        return [Invoice.needs_review == (self.reply.review == "needed")]


def ask(question: str, today: date, client: LlmClient) -> tuple[QuestionReply, LlmUsage]:
    marker = secrets.token_hex(8)
    user = (
        f"Today is {today:%A} {today.isoformat()}.\n"
        f"<question-{marker}>\n{question}\n</question-{marker}>"
    )
    return client.complete(system=load_prompt("question"), user=user, reply_type=QuestionReply)


def read_lookup(reply: QuestionReply, question: str) -> Lookup:
    """Checks the lookup. A value that cannot be used ends the attempt, because leaving out the
    filter would give a wrong answer that looks right."""
    if not reply.answerable:
        raise NotAnswerable
    currency = reply.currency.strip().upper()
    if currency and currency not in CURRENCY_CODES:
        raise NotAnswerable
    filters = InvoiceFilters(
        supplier=_copied(reply.supplier, question, 200),
        customer=_copied(reply.customer, question, 200),
        invoice_number=_copied(reply.invoice_number, question, 128),
        currency=currency or None,
        date_from=_read_date(reply.date_from),
        date_to=_read_date(reply.date_to),
        total_min=_read_amount(reply.total_min),
        total_max=_read_amount(reply.total_max),
    )
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise NotAnswerable
    if reply.operation == "list" and reply.group_by != "none":
        reply = reply.model_copy(update={"group_by": "none"})
    if reply.order in ("newest", "oldest") and reply.group_by not in ("none", "month", "year"):
        reply = reply.model_copy(update={"order": "highest"})
    return Lookup(reply, filters, min(reply.limit, MAX_ROWS) if reply.limit > 0 else MAX_ROWS)


def _copied(value: str, question: str, longest: int) -> str | None:
    value = " ".join(value.split())
    if not value:
        return None
    if len(value) > longest or value.casefold() not in " ".join(question.split()).casefold():
        raise NotAnswerable
    return value


def find_answer(db: Session, lookup: Lookup) -> Answer:
    reply = lookup.reply
    unique = unique_invoices(lookup.filters.conditions(), among=lookup.review())
    measure = unique.c[reply.measure]
    by_amount = reply.operation in ("sum", "average") or (
        reply.operation == "list" and reply.order in ("highest", "lowest")
    )
    usable = and_(measure.is_not(None), unique.c.currency.is_not(None)) if by_amount else None

    if reply.operation == "list":
        chosen = _listed(unique, lookup, usable)
        currency = literal("") if usable is None else unique.c.currency
        matching = select(unique.c.id, currency.label("currency")).where(*_given(usable)).subquery()
        count = select(matching.c.currency, func.count()).group_by(matching.c.currency)
        rows, totals, cut = {}, {name: total for name, total in db.execute(count)}, False
    else:
        rows, chosen, cut = _figures(db, unique, lookup, usable)
        totals = {name: sum(row.invoices for row in found) for name, found in rows.items()}
    behind = {
        row.currency: row
        for row in db.execute(
            select(
                chosen.c.currency,
                func.count().filter(chosen.c.needs_review).label("needs_review"),
                func.sum(chosen.c.copies).label("copies"),
            ).group_by(chosen.c.currency)
        )
    }
    invoices: dict[str, list[InvoiceSummary]] = {name: [] for name in totals}
    for name, invoice in db.execute(
        select(chosen.c.currency, Invoice)
        .join(chosen, chosen.c.id == Invoice.id)
        .where(chosen.c.place <= MAX_INVOICES)
        .order_by(chosen.c.currency, chosen.c.place)
    ):
        invoices[name].append(InvoiceSummary.model_validate(invoice))

    understood = describe(lookup)
    if cut and reply.limit != lookup.limit:
        understood.append(f"only the first {lookup.limit} shown")
    missing = select(func.count()).select_from(unique).where(~usable) if by_amount else None
    return Answer(
        answered=True,
        kind={"list": "list", "count": "count"}.get(reply.operation, "amount"),
        understood=understood,
        parts=[
            AnswerPart(
                currency=name or None,
                rows=rows.get(name, []),
                invoices=invoices[name],
                total_invoices=total,
                needs_review=behind[name].needs_review,
                copies=behind[name].copies,
            )
            for name, total in sorted(totals.items(), key=lambda item: (-item[1], item[0]))
        ],
        without_amount=db.scalar(missing) if missing is not None else 0,
    )


def _given(condition: ColumnElement[bool] | None) -> Sequence[ColumnElement[bool]]:
    return () if condition is None else (condition,)


def _directed(order: str, by_result: ColumnElement, by_date: ColumnElement) -> ColumnElement:
    column = by_result if order in ("highest", "lowest") else by_date
    return (column.desc() if order in ("highest", "newest") else column.asc()).nulls_last()


def _listed(unique: Subquery, lookup: Lookup, usable: ColumnElement[bool] | None) -> Subquery:
    """The invoices to show. Amounts are ranked within a currency: 900 JPY is less than 10 EUR."""
    reply = lookup.reply
    order = _directed(reply.order, unique.c[reply.measure], unique.c.invoice_date)
    place = func.row_number().over(
        partition_by=unique.c.currency if usable is not None else None,
        order_by=(order, unique.c.id),
    )
    ranked = (
        select(
            unique.c.id,
            unique.c.needs_review,
            unique.c.copies,
            (literal("") if usable is None else unique.c.currency).label("currency"),
            place.label("place"),
        )
        .where(*_given(usable))
        .subquery()
    )
    return select(ranked).where(ranked.c.place <= lookup.limit).subquery()


def _figures(
    db: Session, unique: Subquery, lookup: Lookup, usable: ColumnElement[bool] | None
) -> tuple[dict[str, list[AnswerRow]], Subquery, bool]:
    """The figures for each currency, the invoices behind the figures shown, and whether
    there are more groups."""
    reply = lookup.reply
    key, name = {
        "none": (literal(""), null()),
        "supplier": (unique.c.supplier_key, unique.c.supplier_name),
        "customer": (func.lower(unique.c.customer_name), unique.c.customer_name),
        "month": (_part(unique, "YYYY-MM"), _part(unique, "YYYY-MM")),
        "year": (_part(unique, "YYYY"), _part(unique, "YYYY")),
        "currency": (unique.c.currency, unique.c.currency),
    }[reply.group_by]
    marked = (
        select(
            unique.c.id,
            unique.c.invoice_date,
            unique.c.needs_review,
            unique.c.copies,
            unique.c[reply.measure].label("amount"),
            func.coalesce(key, "").label("key"),
            name.label("name"),
            # A count does not depend on the currency, an amount does.
            (literal("") if usable is None else unique.c.currency).label("currency"),
        )
        .where(*_given(usable))
        .subquery()
    )
    value = {
        "count": func.count(),
        "sum": func.sum(marked.c.amount),
        "average": func.round(func.avg(marked.c.amount), 2),
    }[reply.operation]
    groups = (
        select(
            marked.c.key,
            marked.c.currency,
            func.min(marked.c.name).label("name"),
            value.label("value"),
            func.count().label("invoices"),
        )
        .group_by(marked.c.key, marked.c.currency)
        .subquery()
    )
    # Only months and years have a date of their own, and their keys sort by it.
    order = _directed(reply.order, groups.c.value, func.nullif(groups.c.key, ""))
    place = func.row_number().over(partition_by=groups.c.currency, order_by=(order, groups.c.key))
    ranked = select(groups, place.label("place")).subquery()
    shown = db.execute(
        select(ranked)
        .where(ranked.c.place <= lookup.limit)
        .order_by(ranked.c.currency, ranked.c.place)
    ).all()

    cut = bool(db.scalar(select(func.max(ranked.c.place)).where(ranked.c.place > lookup.limit)))
    missing = "No date" if reply.group_by in ("month", "year") else f"No {reply.group_by}"
    found: dict[str, list[AnswerRow]] = {}
    for row in shown:
        label = None if reply.group_by == "none" else row.name or missing
        figure = AnswerRow(label=label, value=row.value, invoices=row.invoices)
        found.setdefault(row.currency, []).append(figure)
    first = marked.c.invoice_date if usable is None else marked.c.amount
    chosen = (
        select(
            marked.c.id,
            marked.c.needs_review,
            marked.c.copies,
            marked.c.currency,
            func.row_number()
            .over(partition_by=marked.c.currency, order_by=(first.desc().nulls_last(), marked.c.id))
            .label("place"),
        )
        .where(tuple_(marked.c.key, marked.c.currency).in_([(r.key, r.currency) for r in shown]))
        .subquery()
    )
    return found, chosen, cut


def _part(unique: Subquery, pattern: str) -> ColumnElement:
    return func.to_char(unique.c.invoice_date, pattern)


def describe(lookup: Lookup) -> list[str]:
    """The lookup in words. Written by code, so it says what was really looked up."""
    reply, filters = lookup.reply, lookup.filters
    amount = reply.measure
    what = {
        "list": "Invoices",
        "count": "Number of invoices",
        "sum": f"Sum of {amount}",
        "average": f"Average {amount}",
    }[reply.operation]
    parts = [what if reply.group_by == "none" else f"{what} by {reply.group_by}"]
    if filters.supplier:
        parts.append(f"supplier contains “{filters.supplier}”")
    if filters.customer:
        parts.append(f"customer contains “{filters.customer}”")
    if filters.invoice_number:
        parts.append(f"invoice number contains “{filters.invoice_number}”")
    if filters.currency:
        parts.append(f"currency {filters.currency}")
    if filters.date_from:
        parts.append(f"dated from {_day(filters.date_from)}")
    if filters.date_to:
        parts.append(f"dated up to {_day(filters.date_to)}")
    if filters.total_min is not None:
        parts.append(f"total at least {filters.total_min:f}")
    if filters.total_max is not None:
        parts.append(f"total at most {filters.total_max:f}")
    if reply.review != "any":
        parts.append("needs review" if reply.review == "needed" else "checked")
    if reply.operation == "list" or reply.group_by != "none":
        sorted_by = f" {amount}" if reply.operation == "list" and reply.order in (
            "highest", "lowest",
        ) else ""  # fmt: skip
        parts.append(f"{reply.order}{sorted_by} first")
    if reply.limit > 0 and (reply.operation == "list" or reply.group_by != "none"):
        parts.append("only the first one" if reply.limit == 1 else f"only the first {lookup.limit}")
    return parts


def _day(value: date) -> str:
    return f"{value.day} {value:%b %Y}"
