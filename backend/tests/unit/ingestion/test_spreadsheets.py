import io
import zipfile
from datetime import date, datetime, time, timedelta

import pytest
import xlwt

from app.core.config import get_settings
from app.ingestion import reader
from app.ingestion.cells import format_number
from app.schemas.pipeline import DocumentError, FileType
from tests.unit.ingestion import builders


def tables(tmp_path, content: bytes, file_type: FileType):
    path = tmp_path / "stored"
    path.write_bytes(content)
    result = reader.read_tables(path, file_type)
    assert reader.count_pages(path, file_type) == len(result)
    return result


def csv_rows(tmp_path, content: bytes) -> list[list[str]]:
    [table] = tables(tmp_path, content, FileType.CSV)
    return table.rows


def error_code(tmp_path, content: bytes, file_type: FileType) -> str:
    path = tmp_path / "stored"
    path.write_bytes(content)
    with pytest.raises(DocumentError) as error:
        reader.read_tables(path, file_type)
    return error.value.code


@pytest.mark.parametrize(
    ("value", "code", "shown"),
    [
        (1234.0, "General", "1234"),
        (0.1 + 0.2, "General", "0.3"),
        (1.1 * 3, "General", "3.3"),
        (12345678901234, "General", "12345678901234"),
        (1e-7, "General", "0.0000001"),
        (-5.5, "General", "-5.5"),
        (1234.5, "0.00", "1234.50"),
        (2.675, "0.00", "2.68"),
        (1234.5, "#,##0.00", "1234.50"),
        (7, "00000", "00007"),
        (1000.4, "#,##0", "1000.4"),
        (33.3333, "#,##0.00", "33.33"),
        (0.2, "0%", "20%"),
        (0.175, "0.0%", "17.5%"),
        (1.5, "0.0##", "1.5"),
        (99.9, "[$€-407]#,##0.00", "€99.90"),
        (99.9, '#,##0.00\\ "EUR"', "EUR 99.90"),
        (99.9, "[$-409]#,##0.00", "99.90"),
        (-12, '_-"£"* #,##0.00_-;-"£"* #,##0.00_-', "-£12.00"),
        (1234567, "0.00E+00", "1234567"),
        (1234567, "#,##0,", "1234567"),
    ],
)
def test_numbers_look_like_the_cell(value, code, shown):
    assert format_number(value, code) == shown


def test_xlsx_with_several_sheets(tmp_path):
    def fill(book):
        first = book.active
        first.title = "March"
        first.append(["Invoice", "Date", "Paid", "Amount", "Time"])
        first.append(["INV-1", datetime(2024, 3, 14), True, 0.1 + 0.2, time(9, 30)])
        first.append(["INV-2", date(2024, 3, 15), False, 1234.0, datetime(2024, 3, 15, 8, 5)])
        first.append([])
        first.append([None, None, None, "Two\nlines"])
        first["Z40"].number_format = "0.00"
        book.create_sheet("Empty")
        hidden = book.create_sheet("Hidden")
        hidden.append(["secret"])
        hidden.sheet_state = "hidden"
        book.create_sheet("April").append(["INV-3"])

    march, april = tables(tmp_path, builders.workbook_bytes(fill), FileType.XLSX)
    assert (march.page_number, march.sheet_name) == (1, "March")
    assert march.rows == [
        ["Invoice", "Date", "Paid", "Amount", "Time"],
        ["INV-1", "2024-03-14", "TRUE", "0.3", "09:30:00"],
        ["INV-2", "2024-03-15", "FALSE", "1234", "2024-03-15 08:05:00"],
        ["", "", "", "", ""],
        ["", "", "", "Two lines", ""],
    ]
    assert (april.page_number, april.sheet_name, april.rows) == (2, "April", [["INV-3"]])


def test_xlsx_uses_the_cached_result_of_a_formula(tmp_path):
    content = builders.workbook_bytes(lambda book: book.active.append(["Total", 30]))
    sheet = (
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        b'<row r="1"><c r="A1"><f>10*3.5</f><v>35</v></c></row></sheetData></worksheet>'
    )
    content = builders.replace_zip_entry(content, "xl/worksheets/sheet1.xml", sheet)
    [table] = tables(tmp_path, content, FileType.XLSX)
    assert table.rows == [["35"]]


def test_xlsx_with_a_wrong_dimension_is_read_in_full(tmp_path):
    content = builders.workbook_bytes(lambda b: [b.active.append([n, n]) for n in range(3)])
    sheet = "xl/worksheets/sheet1.xml"
    xml = zipfile.ZipFile(io.BytesIO(content)).read(sheet)
    assert b'"A1:B3"' in xml
    content = builders.replace_zip_entry(content, sheet, xml.replace(b'"A1:B3"', b'"A1"'))
    [table] = tables(tmp_path, content, FileType.XLSX)
    assert table.rows == [["0", "0"], ["1", "1"], ["2", "2"]]


def test_xlsx_entity_expansion_is_refused(tmp_path):
    content = builders.workbook_bytes(lambda book: book.active.append(["x"]))
    sheet = (
        b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        b'<row r="1"><c r="A1" t="str"><v>&b;</v></c></row></sheetData></worksheet>'
    )
    content = builders.replace_zip_entry(content, "xl/worksheets/sheet1.xml", sheet)
    assert error_code(tmp_path, content, FileType.XLSX) == "corrupted_file"


def test_real_xls(tmp_path):
    book = xlwt.Workbook()
    sheet = book.add_sheet("Ledger")
    day = xlwt.easyxf(num_format_str="DD/MM/YYYY")
    money = xlwt.easyxf(num_format_str='"$"#,##0.00')
    for column, title in enumerate(["Invoice", "Date", "Amount", "Quantity", "Paid"]):
        sheet.write(0, column, title)
    sheet.write(1, 0, "INV-9")
    sheet.write(1, 1, datetime(2023, 12, 31), day)
    sheet.write(1, 2, 1500.5, money)
    sheet.write(1, 3, 4)
    sheet.write(1, 4, True)
    hidden = book.add_sheet("Hidden")
    hidden.write(0, 0, "secret")
    hidden.visibility = 1
    book.add_sheet("Empty")
    buffer = io.BytesIO()
    book.save(buffer)

    [table] = tables(tmp_path, buffer.getvalue(), FileType.XLS)
    assert table.sheet_name == "Ledger"
    assert table.rows == [
        ["Invoice", "Date", "Amount", "Quantity", "Paid"],
        ["INV-9", "2023-12-31", "$1500.50", "4", "TRUE"],
    ]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "cp1252"])
def test_csv_encodings(tmp_path, encoding):
    text = "Supplier,Total\r\nCafé Müller,€12\r\n"
    expected = [["Supplier", "Total"], ["Café Müller", "€12"]]
    assert csv_rows(tmp_path, text.encode(encoding)) == expected


@pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
def test_csv_delimiters(tmp_path, delimiter):
    lines = [["Invoice", "Supplier", "Total"], ["00042", "Smith and Sons", "10"]]
    content = "\n".join(delimiter.join(line) for line in lines).encode()
    assert csv_rows(tmp_path, content) == lines


def test_semicolon_csv_with_decimal_commas(tmp_path):
    content = b"Item;Price;Total\nBolt;1,50;3,00\nNut;2,25;4,50\nWasher;0,10;1,00\n"
    assert csv_rows(tmp_path, content)[1] == ["Bolt", "1,50", "3,00"]


def test_csv_keeps_text_exactly(tmp_path):
    content = b'id,name,amount\n007,"Acme, ""Ltd""",1234.0\n0010,"two\nlines",1e5\n\n'
    assert csv_rows(tmp_path, content) == [
        ["id", "name", "amount"],
        ["007", 'Acme, "Ltd"', "1234.0"],
        ["0010", "two lines", "1e5"],
    ]


def test_csv_with_title_lines_and_a_separator_hint(tmp_path):
    titled = b"Invoice list\nMarch 2024\n\nInvoice;Total\nINV-1;5\nINV-2;6\n"
    assert csv_rows(tmp_path, titled)[3:] == [["Invoice", "Total"], ["INV-1", "5"], ["INV-2", "6"]]
    assert csv_rows(tmp_path, b"sep=|\r\na|b\r\n1|2\r\n") == [["a", "b"], ["1", "2"]]


@pytest.mark.parametrize("file_type", [FileType.CSV, FileType.XLSX])
def test_row_limit(tmp_path, monkeypatch, file_type):
    monkeypatch.setattr(get_settings(), "max_sheet_rows", 10)

    def content(rows: int) -> bytes:
        if file_type == FileType.CSV:
            return b"a,b\n" * rows
        return builders.workbook_bytes(lambda b: [b.active.append(["a"]) for _ in range(rows)])

    assert len(tables(tmp_path, content(10), file_type)[0].rows) == 10
    assert error_code(tmp_path, content(11), file_type) == "too_many_rows"


def test_a_stray_cell_far_away_does_not_exhaust_memory(tmp_path):
    def fill(book):
        book.active.append(["Invoice"])
        book.active["XFD150000"] = "stray"

    assert error_code(tmp_path, builders.workbook_bytes(fill), FileType.XLSX) == "too_many_cells"


def test_workbook_without_visible_data_is_refused(tmp_path):
    empty = builders.workbook_bytes(lambda book: None)
    assert error_code(tmp_path, empty, FileType.XLSX) == "empty_file"
    assert error_code(tmp_path, b"\n\n", FileType.CSV) == "empty_file"


def test_damaged_workbooks_are_refused(tmp_path):
    xlsx = builders.workbook_bytes(lambda book: book.active.append(["x"]))
    broken = builders.replace_zip_entry(xlsx, "xl/worksheets/sheet1.xml", b"<worksheet><sheet")
    assert error_code(tmp_path, broken, FileType.XLSX) == "corrupted_file"
    assert error_code(tmp_path, xlsx[:300], FileType.XLSX) == "corrupted_file"

    book = xlwt.Workbook()
    book.add_sheet("Data").write(0, 0, "x" * 100)
    buffer = io.BytesIO()
    book.save(buffer)
    assert error_code(tmp_path, buffer.getvalue()[:1500], FileType.XLS) == "corrupted_file"


def test_long_durations_are_shown_in_hours(tmp_path):
    content = builders.workbook_bytes(lambda b: b.active.append([timedelta(hours=26, minutes=5)]))
    [table] = tables(tmp_path, content, FileType.XLSX)
    assert table.rows == [["26:05:00"]]
