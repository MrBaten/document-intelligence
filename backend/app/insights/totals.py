"""Amounts added up by the database. Currencies are never mixed or converted."""

from collections.abc import Sequence

from sqlalchemy import ColumnElement, Subquery, and_, case, extract, func, literal_column, select
from sqlalchemy.orm import Session

from app.db.models import Document, DocumentStatus, Invoice, ValidationIssue
from app.schemas.insights import CurrencyTotals, Dashboard, IssueCount, TotalRow

TOP_SUPPLIERS = 8
MONTHS = 12
TOP_ISSUES = 10


def unique_invoices(
    conditions: Sequence[ColumnElement[bool]] = (),
    *,
    among: Sequence[ColumnElement[bool]] = (),
) -> Subquery:
    """Each invoice once, although it may be stored several times: uploaded twice, or as a PDF and
    as a row in a register. Copies share the supplier, the number and the year, because some
    suppliers start again at 1 every January. The checked copy is used, then the oldest.

    `conditions` apply to the copy that is used, so a wrong copy is never picked because only it
    fits. `among` limits which copies exist in the first place."""
    known = and_(Invoice.supplier_key.is_not(None), Invoice.number_key.is_not(None))
    same = (
        Invoice.supplier_key,
        Invoice.number_key,
        extract("year", Invoice.invoice_date),
        case((known, None), else_=Invoice.id),
    )
    order = (Invoice.needs_review, Document.created_at, Document.id, Invoice.position)
    ranked = (
        select(
            Invoice.id,
            func.row_number().over(partition_by=same, order_by=order).label("copy"),
            (func.count().over(partition_by=same) - 1).label("copies"),
        )
        .join(Document)
        .where(*among)
        .subquery()
    )
    return (
        select(
            Invoice.id,
            Invoice.invoice_date,
            Invoice.supplier_key,
            Invoice.supplier_name,
            Invoice.customer_name,
            Invoice.currency,
            Invoice.subtotal,
            Invoice.tax,
            Invoice.discount,
            Invoice.shipping,
            Invoice.total,
            Invoice.needs_review,
            ranked.c.copies,
        )
        .join(ranked, ranked.c.id == Invoice.id)
        .where(ranked.c.copy == 1, *conditions)
        .subquery()
    )


def build_dashboard(db: Session) -> Dashboard:
    statuses = dict(
        db.execute(select(Document.status, func.count()).group_by(Document.status)).all()
    )
    stored, waiting = db.execute(
        select(func.count(), func.count().filter(Invoice.needs_review)).select_from(Invoice)
    ).one()
    unique = unique_invoices()
    usable = and_(unique.c.currency.is_not(None), unique.c.total.is_not(None))
    distinct, counted = db.execute(
        select(func.count(), func.count().filter(usable)).select_from(unique)
    ).one()

    totals = (
        select(unique.c.currency, func.sum(unique.c.total), func.count())
        .where(usable)
        .group_by(unique.c.currency)
        .order_by(func.count().desc(), unique.c.currency)
    )
    currencies = {
        currency: CurrencyTotals(
            currency=currency, total=total, invoices=invoices, suppliers=[], months=[]
        )
        for currency, total, invoices in db.execute(totals)
    }

    month = func.to_char(unique.c.invoice_date, literal_column("'YYYY-MM'"))
    for currency, name, total, invoices in _top(
        db, unique, unique.c.supplier_key, func.min(unique.c.supplier_name),
        and_(usable, unique.c.supplier_key.is_not(None)), func.sum(unique.c.total), TOP_SUPPLIERS,
    ):  # fmt: skip
        row = TotalRow(label=name, total=total, invoices=invoices)
        currencies[currency].suppliers.append(row)
    for currency, name, total, invoices in _top(
        db, unique, month, month, and_(usable, unique.c.invoice_date.is_not(None)), month, MONTHS
    ):
        row = TotalRow(label=name, total=total, invoices=invoices)
        currencies[currency].months.insert(0, row)

    affected = func.count(ValidationIssue.invoice_id.distinct())
    issues = (
        select(ValidationIssue.code, ValidationIssue.severity, affected)
        .where(ValidationIssue.accepted.is_(False))
        .group_by(ValidationIssue.code, ValidationIssue.severity)
        # "error" comes before "warning".
        .order_by(ValidationIssue.severity, affected.desc(), ValidationIssue.code)
        .limit(TOP_ISSUES)
    )
    return Dashboard(
        documents={name.value: statuses.get(name.value, 0) for name in DocumentStatus},
        invoices=stored,
        needs_review=waiting,
        copies=stored - distinct,
        without_amount=distinct - counted,
        ai_cost_usd=db.scalar(select(func.coalesce(func.sum(Document.llm_cost_usd), 0))),
        currencies=list(currencies.values()),
        issues=[
            IssueCount(code=code, severity=severity, invoices=count)
            for code, severity, count in db.execute(issues)
        ],
    )


def _top(
    db: Session,
    unique: Subquery,
    key: ColumnElement,
    name: ColumnElement,
    condition: ColumnElement[bool],
    order: ColumnElement,
    limit: int,
):
    """The first groups of every currency, highest first."""
    place = func.row_number().over(partition_by=unique.c.currency, order_by=(order.desc(), key))
    groups = (
        select(
            unique.c.currency,
            name.label("name"),
            func.sum(unique.c.total).label("total"),
            func.count().label("invoices"),
            place.label("place"),
        )
        .where(condition)
        .group_by(unique.c.currency, key)
        .subquery()
    )
    return db.execute(
        select(groups.c.currency, groups.c.name, groups.c.total, groups.c.invoices)
        .where(groups.c.place <= limit)
        .order_by(groups.c.currency, groups.c.place)
    )
