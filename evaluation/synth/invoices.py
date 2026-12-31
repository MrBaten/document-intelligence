"""Invoice content: random but internally consistent, unless an error is asked for."""

import random
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from synth.companies import (
    CATALOGUE,
    COUNTRIES,
    DEV,
    GOODS_VARIANTS,
    SERVICE_VARIANTS,
    Company,
    CompanyPool,
    Party,
    Product,
    make_party,
)
from synth.formats import (
    CURRENCY_SYMBOLS,
    DATE_FORMATS,
    NUMERIC_DATE_FORMATS,
    currency_decimals,
    format_money,
    format_number,
    format_quantity,
    is_ambiguous,
)

HEADER_FIELDS = [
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
]
AMOUNT_FIELDS = ["subtotal", "tax", "discount", "shipping", "total"]
# Fields whose absence the system reports. Most invoices have no discount or shipping.
REPORTED_IF_MISSING = [n for n in HEADER_FIELDS if n not in ("discount", "shipping")]

DEV_WORDS = {
    "title": ["INVOICE", "Invoice", "TAX INVOICE"],
    "number": ["Invoice No.", "Invoice #", "Invoice number"],
    "date": ["Invoice date", "Date", "Date of issue"],
    "due": ["Due date", "Payment due"],
    "customer": ["Bill To", "Sold to", "Customer"],
    "subtotal": ["Subtotal", "Net total", "Net amount"],
    "discount": ["Discount", "Less discount"],
    "shipping": ["Shipping", "Delivery"],
    "total": ["Total", "Amount due", "Grand total"],
    "description": ["Description", "Item"],
    "quantity": ["Qty", "Quantity"],
    "unit_price": ["Unit price", "Price"],
    "amount": ["Amount", "Total"],
}
TEST_WORDS = {
    "title": ["INVOICE", "Tax Invoice", "SALES INVOICE", "Bill"],
    "number": ["Invoice No.", "Inv. No.", "Document no.", "Bill number", "Our reference"],
    "date": ["Invoice date", "Issued on", "Dated", "Billing date"],
    "due": ["Due date", "Payable by", "Please pay before"],
    "customer": ["Bill To", "Invoiced to", "Client", "Billed to", "Account of"],
    "subtotal": ["Subtotal", "Goods total", "Total before tax", "Net value"],
    "discount": ["Discount", "Trade discount", "Rebate"],
    "shipping": ["Shipping", "Carriage", "Freight", "Postage & packing"],
    "total": ["Total", "Balance due", "Total payable", "Amount payable", "Invoice total"],
    "description": ["Description", "Particulars", "Goods / services"],
    "quantity": ["Qty", "Quantity", "Units"],
    "unit_price": ["Unit price", "Rate", "Price each"],
    "amount": ["Amount", "Line total", "Value"],
}

# Rough price of the same goods compared with the euro, to keep quantities believable.
PRICE_LEVEL = defaultdict(lambda: 1, IN=20, JP=100)

ACCENTS = ["#1f4e79", "#7a2e2e", "#2f6b4f", "#5b4a8a", "#8a5a12", "#30475e", "#0f6e78", "#444444"]


@dataclass(frozen=True)
class Line:
    description: str
    quantity: Decimal | None
    unit_price: Decimal | None
    amount: Decimal
    sku: str = ""
    unit: str = ""


@dataclass(frozen=True)
class Style:
    words: dict[str, str]
    accent: str
    date_format: str
    display: str
    number_format: str
    show_sku: bool
    show_unit: bool
    lump_sum: bool = False


@dataclass(frozen=True)
class Invoice:
    supplier: Party
    customer: Party
    country: str
    style: Style
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    currency: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    discount: Decimal | None
    shipping: Decimal | None
    total: Decimal | None
    lines: list[Line]
    tax_label: str
    tax_included: bool = False
    due_date: date | None = None
    purchase_order: str = ""
    ship_to: Party | None = None
    paid_stamp: bool = False
    issues: list[dict[str, str | None]] = field(default_factory=list)
    duplicate_group: str | None = None

    def money(self, value: Decimal) -> str:
        return format_money(value, self.currency, self.style.number_format, self.style.display)

    def number(self, value: Decimal) -> str:
        return format_number(value, self.style.number_format, currency_decimals(self.currency))

    def quantity(self, value: Decimal) -> str:
        return format_quantity(value, self.style.number_format)

    def date(self, value: date) -> str:
        return DATE_FORMATS[self.style.date_format](value)

    def total_rows(self) -> list[tuple[str, str, bool]]:
        """Rows of the totals block: label, printed amount, whether it is the grand total."""
        words = self.style.words
        rows: list[tuple[str, str, bool]] = []
        if self.subtotal is not None:
            rows.append((words["subtotal"], self.money(self.subtotal), False))
        if self.discount is not None:
            rows.append((words["discount"], "-" + self.money(self.discount), False))
        if self.shipping is not None:
            rows.append((words["shipping"], self.money(self.shipping), False))
        if self.tax is not None and not self.tax_included:
            rows.append((self.tax_label, self.money(self.tax), False))
        if self.total is not None:
            rows.append((words["total"], self.money(self.total), True))
        if self.tax is not None and self.tax_included:
            rows.append((f"Includes {self.tax_label}", self.money(self.tax), False))
        return rows


def make_invoice(
    pool: CompanyPool,
    rng: random.Random,
    *,
    lines: tuple[int, int] = (1, 8),
    supplier: Company | None = None,
    receipt: bool = False,
    absent: list[str] | None = None,
    error: str | None = None,
    ambiguous_date: bool = False,
    clear_dates: bool = False,
    plain_totals: bool = False,
) -> Invoice:
    company = supplier or rng.choice(pool.shops if receipt else pool.suppliers)
    country = COUNTRIES[company.country]
    # A supplier keeps the same look and wording on all of its invoices.
    style = _supplier_style(company, pool, receipt)
    if clear_dates:
        style = replace(style, date_format="iso")
    if ambiguous_date:
        style = replace(style, date_format=country.ambiguous_format)
    if rng.random() < 0.12 and not receipt and not error:
        style = replace(style, lump_sum=True)

    seller = make_party(company, rng)
    buyer = make_party(rng.choice(pool.customers), rng)
    issued = _issue_date(rng, style.date_format, ambiguous_date)
    currency: str | None = country.currency
    unit = Decimal(1).scaleb(-currency_decimals(currency))
    goods = _make_lines(company, rng, rng.randint(*lines), unit, style.lump_sum)

    if error == "line_amount_mismatch":
        index = rng.randrange(len(goods))
        wrong = goods[index].amount + _error_amount(goods[index].amount, unit, rng)
        goods[index] = replace(goods[index], amount=wrong)
    net = sum((line.amount for line in goods), Decimal(0))
    if error == "line_sum_mismatch":
        net += _error_amount(net, unit, rng)

    rate = Decimal(country.tax_rate)
    exempt = not receipt and rng.random() < 0.08
    # A tax that is charged but not printed would make the visible numbers disagree.
    if exempt or "tax" in (absent or []):
        rate = Decimal(0)
    tax_included = receipt and country.currency != "USD"
    discount = shipping = None
    simple = receipt or plain_totals
    if not simple and rng.random() < 0.3:
        discount = _money(net * rng.choice([5, 8, 10]) / 100, unit)
    if not simple and rng.random() < 0.35:
        shipping = _money(Decimal(rng.randint(500, 9500)) / 100, unit)
    if tax_included:
        tax = _money(net * rate / (100 + rate), unit)
        subtotal, total = None, net
    else:
        base = net - (discount or 0) + (shipping or 0)
        tax = _money(base * rate / 100, unit)
        subtotal, total = net, base + tax
    if error == "total_mismatch":
        total += _error_amount(total, unit, rng)

    issues: list[dict[str, str | None]] = []
    if error:
        issues.append({"code": error, "field": None})
    if ambiguous_date:
        issues.append({"code": "date_ambiguous", "field": "invoice_date"})
    has_due_date = not receipt and not ambiguous_date and rng.random() < 0.7

    invoice = Invoice(
        supplier=seller,
        customer=buyer,
        country=company.country,
        style=style,
        invoice_number=_invoice_number(rng, issued, receipt),
        invoice_date=issued,
        supplier_name=seller.name,
        customer_name=None if receipt else buyer.name,
        currency=currency,
        subtotal=subtotal,
        tax=tax,
        discount=discount,
        shipping=shipping,
        total=total,
        lines=goods,
        tax_label=f"{country.tax_name} {rate}%",
        tax_included=tax_included,
        due_date=issued + timedelta(days=rng.choice([14, 30, 45])) if has_due_date else None,
        purchase_order=f"PO-{rng.randint(10000, 99999)}" if rng.random() < 0.4 else "",
        ship_to=Party(f"Goods reception, Gate {rng.randint(1, 9)}", buyer.address)
        if not receipt and rng.random() < 0.3
        else None,
        issues=issues,
    )
    return without_fields(invoice, absent or [])


def without_fields(invoice: Invoice, names: list[str]) -> Invoice:
    """Leave fields off the page. The matching label becomes null."""
    return replace(invoice, **{name: None for name in names})


def printed_fields(invoice: Invoice) -> dict[str, str | None]:
    """The exact text on the page for every header field."""
    amounts = {name: getattr(invoice, name) for name in AMOUNT_FIELDS}
    if invoice.currency and invoice.style.display.startswith("symbol"):
        currency_text: str | None = CURRENCY_SYMBOLS[invoice.currency]
    else:
        currency_text = invoice.currency
    return {
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.date(invoice.invoice_date) if invoice.invoice_date else None,
        "supplier_name": invoice.supplier_name,
        "customer_name": invoice.customer_name,
        "currency": currency_text,
        **{k: invoice.money(v) if v is not None else None for k, v in amounts.items()},
    }


def label(
    invoice: Invoice, page_start: int, page_end: int, *, with_printed: bool = True
) -> dict[str, Any]:
    """What a correct reader would return for this invoice."""
    issued = invoice.invoice_date
    acceptable = [issued.isoformat()] if issued else []
    if issued and is_ambiguous(issued, invoice.style.date_format):
        acceptable.append(issued.replace(month=issued.day, day=issued.month).isoformat())
    missing = [
        {"code": "missing_field", "field": name}
        for name in REPORTED_IF_MISSING
        if getattr(invoice, name) is None
    ]
    return {
        "page_start": page_start,
        "page_end": page_end,
        "invoice_number": invoice.invoice_number,
        "invoice_date": issued.isoformat() if issued else None,
        "acceptable_dates": acceptable,
        "supplier_name": invoice.supplier_name,
        "customer_name": invoice.customer_name,
        "currency": invoice.currency,
        **{name: _text(getattr(invoice, name)) for name in AMOUNT_FIELDS},
        "line_items": [
            {
                "description": line.description,
                "quantity": _text(line.quantity),
                "unit_price": _text(line.unit_price),
                "amount": _text(line.amount),
            }
            for line in invoice.lines
        ],
        "printed": printed_fields(invoice) if with_printed else None,
        "expected_issues": [*invoice.issues, *missing],
        "duplicate_group": invoice.duplicate_group,
    }


def _supplier_style(company: Company, pool: CompanyPool, receipt: bool) -> Style:
    rng = random.Random(f"style:{company.name}")
    country = COUNTRIES[company.country]
    words = {k: rng.choice(v) for k, v in (DEV_WORDS if pool is DEV else TEST_WORDS).items()}
    if receipt:
        words |= {"number": rng.choice(["Receipt #", "Receipt no.", "Trans."]), "total": "TOTAL"}
    return Style(
        words=words,
        accent=rng.choice(ACCENTS),
        date_format=rng.choice(country.date_formats),
        display=rng.choice(country.displays),
        number_format=country.number_format,
        show_sku=rng.random() < 0.4,
        show_unit=rng.random() < 0.5,
    )


def _issue_date(rng: random.Random, date_format: str, ambiguous: bool) -> date:
    while True:
        day = date(2025, 1, 2) + timedelta(days=rng.randint(0, 600))
        if ambiguous == is_ambiguous(day, date_format) or date_format not in NUMERIC_DATE_FORMATS:
            return day


def _make_lines(
    company: Company, rng: random.Random, count: int, unit: Decimal, lump_sum: bool
) -> list[Line]:
    products = CATALOGUE[company.sector]
    choices: list[tuple[Product, str | None]] = [(product, None) for product in products]
    for product in products:
        is_service = product.unit in ("h", "day", "month", "pers")
        variants = SERVICE_VARIANTS if is_service else GOODS_VARIANTS
        choices += [(product, variant) for variant in variants]
    if company.sector in ("grocery", "cafe", "hardware") or count <= len(products):
        picked = rng.sample(choices[: len(products)], min(count, len(products)))
    else:
        picked = rng.sample(choices, count)
    # Yen prices are roughly a hundred times larger and have no decimals.
    scale = 100 if unit == 1 else 1
    result = []
    for product, variant in picked:
        price = _money(
            Decimal(str(round(rng.uniform(float(product.low), float(product.high)), 2))) * scale,
            unit,
        )
        if product.fractional:
            quantity = Decimal(rng.randint(2, 160)) / 4
        elif company.sector in ("grocery", "cafe", "hardware"):
            quantity = Decimal(rng.choice([1, 1, 1, 2, 3]))
        else:
            quantity = Decimal(rng.choice(_usual_quantities(price / PRICE_LEVEL[company.country])))
        result.append(
            Line(
                description=product.description + (f", {variant}" if variant else ""),
                quantity=None if lump_sum else quantity,
                unit_price=None if lump_sum else price,
                amount=_money(quantity * price, unit),
                sku=f"{rng.choice('ABKMRT')}{rng.randint(100, 999)}-{rng.randint(10, 99)}",
                unit=product.unit,
            )
        )
    return result


def _usual_quantities(price: Decimal) -> list[int]:
    if price > 100:
        return [1, 1, 2, 3, 4]
    if price > 20:
        return [1, 2, 3, 4, 5, 6, 8, 10, 12, 20]
    return [2, 4, 5, 6, 8, 10, 12, 20, 25, 48, 100, 250]


def _invoice_number(rng: random.Random, issued: date, receipt: bool) -> str:
    serial = rng.randint(1000, 99999)
    if receipt:
        return rng.choice([f"{serial:06}", f"{rng.randint(1, 9):02}-{serial:05}"])
    return rng.choice(
        [
            f"INV-{serial:06}",
            f"{issued.year}-{serial:05}",
            f"RE{issued.year % 100}{serial:05}",
            f"{serial}/{issued.year % 100}-{(issued.year + 1) % 100}",
            f"{rng.choice('ACFSX')}{rng.choice('BDKLV')}-{serial}",
            f"{rng.randint(10_000_000, 99_999_999)}",
        ]
    )


def _error_amount(value: Decimal, unit: Decimal, rng: random.Random) -> Decimal:
    """Large enough that no rounding tolerance could hide it."""
    share = Decimal(rng.choice([1, 4, 9, 18])) / 100
    return _money(value * share, unit) + 2 * (100 if unit == 1 else 1)


def _money(value: Decimal, unit: Decimal) -> Decimal:
    return value.quantize(unit, ROUND_HALF_UP)


def _text(value: Decimal | None) -> str | None:
    return None if value is None else format(value.normalize(), "f")
