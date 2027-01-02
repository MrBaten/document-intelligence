"""The invoice list as an Excel file: one sheet for invoices, one for their line items."""

import re
import tempfile
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from typing import IO, Any

from openpyxl import Workbook
from openpyxl.cell import Cell, WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

# Excel opens no sheet that is longer than this.
MAX_ROWS = 1_048_576
MEMORY_BYTES = 10 * 1024 * 1024

# Not allowed in the XML inside an Excel file. The library only knows the first group.
UNUSABLE = re.compile(f"{ILLEGAL_CHARACTERS_RE.pattern}|[\ud800-\udfff\ufffe\uffff]")

type Column = tuple[str, int]


def write_workbook(
    sheets: Iterable[tuple[str, Sequence[Column], Iterable[Sequence[Any]]]],
) -> IO[bytes]:
    book = Workbook(write_only=True)
    for title, columns, rows in sheets:
        _write_rows(book, title, columns, rows)
    file = tempfile.SpooledTemporaryFile(max_size=MEMORY_BYTES)  # noqa: SIM115
    book.save(file)
    file.seek(0)
    return file


def _write_rows(
    book: Workbook, title: str, columns: Sequence[Column], rows: Iterable[Sequence[Any]]
) -> None:
    sheet, parts = _new_sheet(book, title, columns), 1
    used = 1
    for row in rows:
        if used == MAX_ROWS:
            parts += 1
            sheet, used = _new_sheet(book, f"{title} {parts}", columns), 1
        sheet.append([_cell(sheet, value) for value in row])
        used += 1


def _new_sheet(book: Workbook, title: str, columns: Sequence[Column]):
    sheet = book.create_sheet(title)
    sheet.freeze_panes = "A2"
    for index, (_, width) in enumerate(columns, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    heading = []
    for name, _ in columns:
        cell = WriteOnlyCell(sheet, name)
        cell.font = Font(bold=True)
        heading.append(cell)
    sheet.append(heading)
    return sheet


def _cell(sheet, value: Any) -> Cell | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return WriteOnlyCell(sheet, "Yes" if value else "No")
    if isinstance(value, Decimal):
        cell = WriteOnlyCell(sheet, value)
        cell.number_format = "#,##0.00##"
        return cell
    if isinstance(value, date):
        cell = WriteOnlyCell(sheet, value)
        cell.number_format = "yyyy-mm-dd"
        return cell
    if isinstance(value, int):
        return WriteOnlyCell(sheet, value)
    cell = WriteOnlyCell(sheet, UNUSABLE.sub("", value))
    # Stored as text, so that a name from a document can never run as a formula.
    cell.data_type = "s"
    return cell
