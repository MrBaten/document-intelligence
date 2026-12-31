import io

import openpyxl
import pytest
import xlwt
from PIL import Image

from app.core.config import get_settings
from app.ingestion.detect import detect_file_type
from app.schemas.pipeline import DocumentError, FileType
from tests.unit.ingestion import builders


def image_bytes(kind: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(buffer, kind)
    return buffer.getvalue()


def xls_bytes() -> bytes:
    book = xlwt.Workbook()
    book.add_sheet("Data").write(0, 0, "Invoice")
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def xlsx_bytes() -> bytes:
    return builders.workbook_bytes(lambda book: book.active.append(["Invoice", 1]))


SAMPLES = {
    FileType.PDF: lambda: builders.pdf_bytes(builders.draw_invoice),
    FileType.JPG: lambda: image_bytes("JPEG"),
    FileType.PNG: lambda: image_bytes("PNG"),
    FileType.TIFF: lambda: image_bytes("TIFF"),
    FileType.XLSX: xlsx_bytes,
    FileType.XLS: xls_bytes,
    FileType.CSV: lambda: b"Invoice,Total\nINV-1,10.00\n",
}


def detect(tmp_path, content: bytes, filename: str) -> FileType:
    path = tmp_path / "stored-upload"
    path.write_bytes(content)
    return detect_file_type(path, filename)


def code_for(tmp_path, content: bytes, filename: str) -> str:
    with pytest.raises(DocumentError) as error:
        detect(tmp_path, content, filename)
    return error.value.code


@pytest.mark.parametrize("file_type", SAMPLES)
def test_accepts_each_supported_type(tmp_path, file_type):
    assert detect(tmp_path, SAMPLES[file_type](), f"Upload.{file_type.value.upper()}") == file_type


def test_accepts_alternative_extensions(tmp_path):
    assert detect(tmp_path, image_bytes("JPEG"), "photo.jpeg") == FileType.JPG
    assert detect(tmp_path, image_bytes("TIFF"), "fax.tif") == FileType.TIFF


@pytest.mark.parametrize(
    ("actual", "filename"),
    [
        (FileType.PNG, "invoice.pdf"),
        (FileType.PDF, "invoice.png"),
        (FileType.JPG, "photo.png"),
        (FileType.XLSX, "book.xls"),
        (FileType.XLS, "book.xlsx"),
        (FileType.CSV, "book.xls"),
        (FileType.XLSX, "book.csv"),
    ],
)
def test_rejects_a_name_that_does_not_match_the_content(tmp_path, actual, filename):
    assert code_for(tmp_path, SAMPLES[actual](), filename) == "file_type_mismatch"


@pytest.mark.parametrize(
    "content",
    [b"\x7fELF\x02\x01\x01\x00\x00\x00,,,", b"<html><table><tr><td>a,b</td></tr></table></html>"],
)
def test_rejects_non_text_content_named_csv(tmp_path, content):
    assert code_for(tmp_path, content, "data.csv") == "file_type_mismatch"


def test_rejects_empty_and_unsupported_files(tmp_path):
    assert code_for(tmp_path, b"", "invoice.pdf") == "empty_file"
    assert code_for(tmp_path, b"MZ\x90", "setup.exe") == "unsupported_file_type"
    assert code_for(tmp_path, b"hello", "no-extension") == "unsupported_file_type"


def test_rejects_other_zip_files_named_xlsx(tmp_path):
    word = builders.replace_zip_entry(
        xlsx_bytes(),
        "[Content_Types].xml",
        b'<Types><Override ContentType="application/vnd.openxmlformats-officedocument.'
        b'wordprocessingml.document.main+xml"/></Types>',
    )
    assert code_for(tmp_path, word, "book.xlsx") == "unsupported_file_type"


def test_rejects_macros_even_when_renamed(tmp_path):
    with_macros = builders.replace_zip_entry(xlsx_bytes(), "xl/vbaProject.bin", b"macro")
    assert code_for(tmp_path, with_macros, "book.xlsx") == "macro_file"
    assert code_for(tmp_path, with_macros, "book.xlsm") == "macro_file"


def test_rejects_old_office_file_that_is_not_a_workbook(tmp_path):
    content = xls_bytes().replace("Workbook".encode("utf-16-le"), "WordFile".encode("utf-16-le"))
    assert code_for(tmp_path, content, "book.xls") == "unsupported_file_type"


def test_rejects_password_protected_xlsx(tmp_path):
    # A protected XLSX is an OLE container with this stream inside.
    name = "EncryptedPackage".encode("utf-16-le")
    assert code_for(tmp_path, xls_bytes() + name, "book.xlsx") == "encrypted_file"


def test_rejects_truncated_xlsx(tmp_path):
    content = xlsx_bytes()
    assert code_for(tmp_path, content[: len(content) // 2], "book.xlsx") == "corrupted_file"


def test_rejects_zip_bomb_before_any_parser_opens_it(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_unpacked_bytes", 5_000_000)
    monkeypatch.setattr(openpyxl, "load_workbook", lambda *a, **k: pytest.fail("parser was called"))
    sheet = "xl/worksheets/sheet1.xml"
    bomb = builders.replace_zip_entry(xlsx_bytes(), sheet, b"0" * 50_000_000)
    assert len(bomb) < 100_000
    assert code_for(tmp_path, bomb, "book.xlsx") == "unpacked_too_large"


def test_rejects_zip_bomb_that_lies_about_its_size(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_unpacked_bytes", 5_000_000)
    sheet = "xl/worksheets/sheet1.xml"
    bomb = builders.replace_zip_entry(xlsx_bytes(), sheet, b"0" * 50_000_000)
    lying = builders.understate_size(bomb, sheet, 1000)
    assert code_for(tmp_path, lying, "book.xlsx") == "unpacked_too_large"
