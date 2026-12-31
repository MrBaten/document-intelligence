"""Spreadsheet documents: invoice registers, single invoice forms and CSV exports."""

import csv
import io
import random
import re
import zipfile
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

import openpyxl
import xlwt
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from synth.formats import DATE_FORMATS, format_number
from synth.invoices import AMOUNT_FIELDS, HEADER_FIELDS, Invoice

FIXED_TIME = (2026, 1, 1, 0, 0, 0)

EXCEL_DATE_FORMATS = {
    "iso": "yyyy-mm-dd",
    "dmy_slash": "dd/mm/yyyy",
    "mdy_slash": "mm/dd/yyyy",
    "dmy_dot": "dd.mm.yyyy",
    "dmy_dash": "dd-mm-yyyy",
    "dmy_text": "d mmmm yyyy",
    "dmy_short": "dd-mmm-yy",
    "dmy_abbr": "dd mmm yyyy",
    "mdy_text": "mmmm d, yyyy",
}

DEV_HEADERS = {
    "invoice_number": ["Invoice No", "Invoice Number"],
    "invoice_date": ["Invoice Date", "Date"],
    "supplier_name": ["Supplier", "Vendor"],
    "customer_name": ["Customer", "Bill To"],
    "currency": ["Currency", "Cur"],
    "subtotal": ["Net", "Subtotal"],
    "tax": ["VAT", "Tax"],
    "discount": ["Discount"],
    "shipping": ["Shipping"],
    "total": ["Total", "Gross"],
}
TEST_HEADERS = {
    "invoice_number": ["Inv #", "Document No.", "Bill no", "Invoice Ref"],
    "invoice_date": ["Doc. date", "Billing Date", "Issued"],
    "supplier_name": ["Creditor", "Vendor name", "Supplier"],
    "customer_name": ["Sold to", "Client", "Company billed"],
    "currency": ["Ccy", "Currency code", "Currency"],
    "subtotal": ["Net amt", "Amount excl. tax", "Taxable amount"],
    "tax": ["Tax amt", "VAT amount", "GST"],
    "discount": ["Disc.", "Discount given"],
    "shipping": ["Freight", "Carriage"],
    "total": ["Gross amt", "Amount incl. tax", "Invoice value", "Payable"],
}

Cell = str | Decimal | int | date | None
Grid = list[list[Cell]]


@dataclass(frozen=True)
class SheetFormat:
    date_format: str = "iso"
    number_format: str = "plain"


@dataclass(frozen=True)
class Register:
    """A table with one row per invoice, and the labels that follow from its columns."""

    grid: Grid
    invoices: list[Invoice]


def headers_for(is_dev: bool, rng: random.Random) -> dict[str, str]:
    return {k: rng.choice(v) for k, v in (DEV_HEADERS if is_dev else TEST_HEADERS).items()}


def register(
    invoices: list[Invoice],
    headers: dict[str, str],
    columns: list[str],
    *,
    title: str | None = None,
    totals_row: bool = False,
    extras: bool = False,
    currency_in_header: bool = False,
) -> Register:
    """`columns` decides which fields exist in the file; the others are labelled null."""
    names = [headers[column] for column in columns]
    if currency_in_header:
        code = invoices[0].currency
        names = [
            f"{name} ({code})" if column in AMOUNT_FIELDS else name
            for name, column in zip(names, columns, strict=True)
        ]
    grid: Grid = []
    if title:
        grid += [[title], ["Prepared by accounts, for internal use"], []]
    grid.append([*names, *(["Cost centre", "Status"] if extras else [])])
    kept = []
    for index, invoice in enumerate(invoices):
        row: list[Cell] = [getattr(invoice, column) for column in columns]
        if extras:
            row += [f"CC-{410 + index % 5}", ["Open", "Paid", "Approved"][index % 3]]
        grid.append(row)
        visible = {*columns, *(["currency"] if currency_in_header else [])}
        kept.append(_only(invoice, visible))
    if totals_row:
        sums: list[Cell] = []
        for column in columns:
            values = [getattr(invoice, column) for invoice in invoices]
            is_amount = column in AMOUNT_FIELDS
            sums.append(sum((v for v in values if v is not None), Decimal(0)) if is_amount else "")
        sums[0] = f"Total ({len(invoices)} documents)"
        grid += [[], sums]
    return Register(grid, kept)


def _only(invoice: Invoice, columns: set[str]) -> Invoice:
    """Drop everything the sheet does not show, including issues nobody could notice there."""
    hidden = {name: None for name in HEADER_FIELDS if name not in columns}
    unseen = {"line_amount_mismatch", "line_sum_mismatch"}
    if not {"subtotal", "tax", "total"} <= columns:
        unseen.add("total_mismatch")
    issues = [issue for issue in invoice.issues if issue["code"] not in unseen]
    return replace(invoice, **hidden, lines=[], issues=issues)


def form(invoice: Invoice, *, offset: bool = False) -> Grid:
    """An invoice typed into cells, the way small companies use a template."""
    words = invoice.style.words
    pad: list[Cell] = ["", ""] if offset else []
    seller = invoice.supplier
    grid: Grid = [
        [*pad, invoice.supplier_name, None, None, None, words["title"]],
        *[[*pad, line] for line in [*seller.address, seller.phone, seller.tax_id]],
        [],
    ]
    details: list[tuple[str, Cell]] = []
    if invoice.invoice_number:
        details.append((words["number"], invoice.invoice_number))
    if invoice.invoice_date:
        details.append((words["date"], invoice.invoice_date))
    if invoice.currency:
        details.append(("Currency", invoice.currency))
    if invoice.purchase_order:
        details.append(("PO number", invoice.purchase_order))
    customer: list[Cell] = []
    if invoice.customer_name:
        customer = [words["customer"], invoice.customer_name, *invoice.customer.address]
    for index in range(max(len(details), len(customer))):
        left = customer[index] if index < len(customer) else None
        right = details[index] if index < len(details) else (None, None)
        grid.append([*pad, left, None, None, *right])
    grid.append([])
    lump = invoice.style.lump_sum
    grid.append(
        [*pad, words["description"],
         *([] if lump else [words["quantity"], words["unit_price"]]), words["amount"]]
    )  # fmt: skip
    for line in invoice.lines:
        numbers = [] if lump else [line.quantity, line.unit_price]
        grid.append([*pad, line.description, *numbers, line.amount])
    grid.append([])
    gap: list[Cell] = [None] if lump else [None, None]
    for name, value in _total_cells(invoice):
        grid.append([*pad, *gap, name, value] if not lump else [*pad, name, value])
    return grid


def _total_cells(invoice: Invoice) -> list[tuple[str, Decimal]]:
    words = invoice.style.words
    cells = [
        (words["subtotal"], invoice.subtotal),
        (words["discount"], None if invoice.discount is None else -invoice.discount),
        (words["shipping"], invoice.shipping),
        (invoice.tax_label, invoice.tax),
        (words["total"], invoice.total),
    ]
    return [(name, value) for name, value in cells if value is not None]


def line_table(invoices: list[Invoice], number_header: str, is_dev: bool) -> Grid:
    names = (
        ["Description", "Qty", "Unit price", "Amount"]
        if is_dev
        else ["Item text", "Units", "Rate", "Line value"]
    )
    grid: Grid = [[number_header, "Pos", *names]]
    for invoice in invoices:
        for position, line in enumerate(invoice.lines, start=1):
            grid.append(
                [invoice.invoice_number, position, line.description, line.quantity,
                 line.unit_price, line.amount]
            )  # fmt: skip
    return grid


def flat_export(invoices: list[Invoice], headers: dict[str, str]) -> Grid:
    """One row per item, with the invoice fields repeated on every row."""
    columns = [
        "invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
        "subtotal", "tax", "total",
    ]  # fmt: skip
    grid: Grid = [[*(headers[c] for c in columns), "Item", "Item qty", "Item price", "Item amount"]]
    for invoice in invoices:
        for line in invoice.lines:
            grid.append(
                [*(getattr(invoice, c) for c in columns), line.description, line.quantity,
                 line.unit_price, line.amount]
            )  # fmt: skip
    return grid


def write_xlsx(sheets: list[tuple[str, Grid]], style: SheetFormat) -> bytes:
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for name, grid in sheets:
        sheet = workbook.create_sheet(name)
        header = _header_row(grid)
        widths: dict[int, int] = {}
        for row, values in enumerate(grid, start=1):
            for column, value in enumerate(values, start=1):
                if value is None or value == "":
                    continue
                cell = sheet.cell(row, column, value)
                if isinstance(value, Decimal):
                    cell.number_format = "#,##0.00" if value % 1 else "#,##0.##"
                    if value % 1 == 0:
                        cell.number_format = "#,##0"
                elif isinstance(value, date):
                    cell.number_format = EXCEL_DATE_FORMATS[style.date_format]
                if row == header:
                    cell.font = Font(bold=True)
                    cell.fill = PatternFill("solid", fgColor="DDE3EA")
                widths[column] = min(48, max(widths.get(column, 9), len(str(value)) + 2))
        for column, width in widths.items():
            sheet.column_dimensions[get_column_letter(column)].width = width
    buffer = io.BytesIO()
    workbook.save(buffer)
    return _fixed_times(buffer.getvalue())


def write_xls(sheets: list[tuple[str, Grid]], style: SheetFormat) -> bytes:
    workbook = xlwt.Workbook(encoding="utf-8")
    dates = xlwt.easyxf(num_format_str=EXCEL_DATE_FORMATS[style.date_format])
    money, whole = (xlwt.easyxf(num_format_str=text) for text in ("#,##0.00", "#,##0"))
    bold = xlwt.easyxf("font: bold on")
    for name, grid in sheets:
        sheet = workbook.add_sheet(name)
        header = _header_row(grid)
        for row, values in enumerate(grid):
            for column, value in enumerate(values):
                if value is None or value == "":
                    continue
                if isinstance(value, Decimal):
                    sheet.write(row, column, value, money if value % 1 else whole)
                elif isinstance(value, date):
                    sheet.write(row, column, value, dates)
                elif row + 1 == header:
                    sheet.write(row, column, value, bold)
                else:
                    sheet.write(row, column, value)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def write_csv(grid: Grid, style: SheetFormat, *, delimiter: str = ",", encoding="utf-8") -> bytes:
    text = io.StringIO()
    writer = csv.writer(text, delimiter=delimiter, lineterminator="\r\n")
    for row in grid:
        writer.writerow([csv_text(value, style) for value in row])
    return text.getvalue().encode(encoding)


def csv_text(value: Cell, style: SheetFormat) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format_number(value, style.number_format, max(2, _places(value)))
    if isinstance(value, date):
        return DATE_FORMATS[style.date_format](value)
    return str(value)


def _places(value: Decimal) -> int:
    return max(0, -int(value.normalize().as_tuple().exponent))


def _header_row(grid: Grid) -> int:
    """1-based number of the first row that has at least three filled cells."""
    for number, row in enumerate(grid, start=1):
        if sum(value not in (None, "") for value in row) >= 3:
            return number
    return 1


def _fixed_times(data: bytes) -> bytes:
    """openpyxl stamps the current time; replace it so that output is repeatable."""
    stamp = datetime(*FIXED_TIME).strftime("%Y-%m-%dT%H:%M:%SZ")
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for name in source.namelist():
            content = source.read(name)
            if name == "docProps/core.xml":
                pattern = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
                content = re.sub(pattern, stamp, content.decode()).encode()
            target.writestr(zipfile.ZipInfo(name, FIXED_TIME), content, zipfile.ZIP_DEFLATED)
    return buffer.getvalue()
