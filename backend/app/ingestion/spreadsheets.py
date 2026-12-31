"""Reads XLSX, XLS and CSV into tables of strings."""

import io
import re
import struct
import warnings
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import date, datetime, time, timedelta
from pathlib import Path
from xml.etree.ElementTree import ParseError  # noqa: S405

import openpyxl
import xlrd

from app.core.config import get_settings
from app.ingestion.cells import format_date, format_number
from app.ingestion.delimited import read_csv_rows
from app.ingestion.layout import clean_text
from app.schemas.pipeline import DocumentError, FileType, SheetTable

MAX_CELLS = 5_000_000
CSV_SHEET_NAME = "CSV"

# Raised by openpyxl and xlrd on damaged input. Worker time limits must not be caught here.
_PARSER_ERRORS = (
    xlrd.XLRDError,
    xlrd.compdoc.CompDocError,
    zipfile.BadZipFile,
    zlib.error,
    struct.error,
    ParseError,
    ArithmeticError,
    AssertionError,
    AttributeError,
    EOFError,
    LookupError,
    OSError,
    TypeError,
    ValueError,
)


def read_tables(path: Path, file_type: FileType) -> list[SheetTable]:
    """Every visible sheet that holds data, numbered from 1 in workbook order."""
    tables = []
    for name, rows in _sheets(path, file_type):
        collected = _collect_rows(rows)
        if collected:
            tables.append(SheetTable(page_number=len(tables) + 1, sheet_name=name, rows=collected))
    if not tables:
        raise _empty_error()
    return tables


def count_sheets(path: Path, file_type: FileType) -> int:
    count = sum(any(any(row) for row in rows) for _, rows in _sheets(path, file_type))
    if count == 0:
        raise _empty_error()
    return count


def open_xls(path: Path, *, formatting: bool = False) -> xlrd.Book:
    try:
        return xlrd.open_workbook(
            str(path), on_demand=True, formatting_info=formatting, logfile=io.StringIO()
        )
    except _PARSER_ERRORS as error:
        reason = str(error).lower()
        if "encrypted" in reason or "password" in reason:
            raise DocumentError(
                "encrypted_file", "The workbook is password protected. Remove the password."
            ) from error
        if re.search("can't find workbook|expected bof|unsupported format", reason):
            raise DocumentError(
                "unsupported_file_type", "This Office file is not an Excel workbook (XLS)."
            ) from error
        raise _corrupted_error() from error


def _empty_error() -> DocumentError:
    return DocumentError("empty_file", "The file has no visible data.")


def _corrupted_error() -> DocumentError:
    return DocumentError("corrupted_file", "The workbook is damaged or incomplete.")


def _sheets(path: Path, file_type: FileType) -> Iterator[tuple[str, Iterator[list[str]]]]:
    if file_type == FileType.CSV:
        yield CSV_SHEET_NAME, ([_clean(cell) for cell in row] for row in read_csv_rows(path))
        return
    reader = _xlsx_sheets if file_type == FileType.XLSX else _xls_sheets
    for name, rows in reader(path):
        yield clean_text(name), _guarded(rows)


def _guarded(rows: Iterator[list[str]]) -> Iterator[list[str]]:
    try:
        yield from rows
    except _PARSER_ERRORS as error:
        raise _corrupted_error() from error


def _xlsx_sheets(path: Path) -> Iterator[tuple[str, Iterator[list[str]]]]:
    # openpyxl checks the extension of a path, and stored uploads may not have one.
    with path.open("rb") as file, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            workbook = openpyxl.load_workbook(file, read_only=True, data_only=True)
        except _PARSER_ERRORS as error:
            raise _corrupted_error() from error
        with closing(workbook):
            for sheet in workbook.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                # Some generators write a wrong size, which would cut the sheet short.
                sheet.reset_dimensions()
                yield sheet.title, ([_xlsx_cell(cell) for cell in row] for row in sheet.iter_rows())


def _xlsx_cell(cell) -> str:
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, int | float):
        return format_number(value, cell.number_format or "General")
    if isinstance(value, datetime | date | time | timedelta):
        return format_date(value)
    return _clean(str(value))


def _xls_sheets(path: Path) -> Iterator[tuple[str, Iterator[list[str]]]]:
    with open_xls(path, formatting=True) as book:
        for index, name in enumerate(book.sheet_names()):
            try:
                sheet = book.sheet_by_index(index)
            except _PARSER_ERRORS as error:
                raise _corrupted_error() from error
            if sheet.visibility == 0:
                yield (
                    name,
                    ([_xls_cell(book, cell) for cell in sheet.row(n)] for n in range(sheet.nrows)),
                )
            book.unload_sheet(index)


def _xls_cell(book: xlrd.Book, cell: xlrd.sheet.Cell) -> str:
    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return ""
    if cell.ctype == xlrd.XL_CELL_BOOLEAN:
        return str(bool(cell.value)).upper()
    if cell.ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(cell.value, "#ERROR")
    if cell.ctype == xlrd.XL_CELL_DATE:
        try:
            value = xlrd.xldate_as_datetime(cell.value, book.datemode)
        except (OverflowError, ValueError):
            return format_number(cell.value)
        return format_date(value.time() if 0 <= cell.value < 1 else value)
    if cell.ctype == xlrd.XL_CELL_NUMBER:
        style = book.format_map.get(book.xf_list[cell.xf_index].format_key)
        return format_number(cell.value, style.format_str if style else "General")
    return _clean(str(cell.value))


def _clean(text: str) -> str:
    return " ".join(clean_text(text).split())


def _collect_rows(rows: Iterable[list[str]]) -> list[list[str]]:
    """Rows up to the last one with data, all of the same width."""
    max_rows = get_settings().max_sheet_rows
    collected: list[list[str]] = []
    blank_rows = 0
    width = 0
    for row in rows:
        while row and not row[-1]:
            row.pop()
        if not row:
            blank_rows += 1
            if blank_rows > max(max_rows, 1_048_576):
                break
            continue
        if len(collected) + blank_rows + 1 > max_rows:
            raise DocumentError(
                "too_many_rows", f"A sheet has more than {max_rows:,} rows. Split the file."
            )
        collected.extend([] for _ in range(blank_rows))
        blank_rows = 0
        collected.append(row)
        width = max(width, len(row))
        if len(collected) * width > MAX_CELLS:
            raise DocumentError("too_many_cells", "A sheet has too many cells. Split the file.")
    for row in collected:
        row.extend([""] * (width - len(row)))
    return collected
