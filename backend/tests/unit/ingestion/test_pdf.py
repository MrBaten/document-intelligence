import io
import re

import pypdfium2 as pdfium
import pytest
from billiard.exceptions import SoftTimeLimitExceeded
from PIL import Image
from reportlab.lib.pdfencrypt import StandardEncryption

from app.core.config import get_settings
from app.ingestion import reader
from app.schemas.pipeline import DocumentError, FileType, ReadMethod
from tests.unit.ingestion import builders
from tests.unit.ingestion.builders import ROW_TEXTS, draw_invoice, draw_scan, pdf_bytes, squash


@pytest.fixture(scope="module")
def scan():
    return builders.scan()


def write(tmp_path, content: bytes):
    path = tmp_path / "stored.pdf"
    path.write_bytes(content)
    return path


def read(tmp_path, content: bytes, start: int = 1, end: int = 1):
    return reader.read_pages(write(tmp_path, content), FileType.PDF, start, end)


def error_code(tmp_path, content: bytes) -> str:
    with pytest.raises(DocumentError) as error:
        reader.count_pages(write(tmp_path, content), FileType.PDF)
    return error.value.code


def assert_rows_intact(text: str) -> None:
    lines = [squash(line) for line in text.splitlines()]
    for row in ROW_TEXTS:
        assert row in lines
    assert "Total due GBP 171.69" in lines


def test_digital_page_keeps_table_rows_on_one_line(tmp_path):
    [page] = read(tmp_path, pdf_bytes(draw_invoice))
    assert page.method == ReadMethod.DIGITAL
    assert not page.needs_vision and page.error is None
    assert_rows_intact(page.text)
    assert re.search(r"Copper wire {3,}3 {3,}48\.90 {3,}146\.70", page.text)


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_sideways_digital_page_is_read_upright(tmp_path, degrees):
    def draw(page):
        page.setPageRotation(degrees)
        page.translate(builders.PAGE_WIDTH / 2, builders.PAGE_HEIGHT / 2)
        page.rotate(degrees)
        page.translate(-builders.PAGE_WIDTH / 2, -builders.PAGE_HEIGHT / 2)
        draw_invoice(page)

    [page] = read(tmp_path, pdf_bytes(draw))
    assert page.method == ReadMethod.DIGITAL
    assert_rows_intact(page.text)


def test_diagonal_watermark_does_not_break_rows(tmp_path):
    def draw(page):
        draw_invoice(page)
        page.translate(300, 650)
        page.rotate(45)
        page.setFont("Helvetica", 70)
        page.drawCentredString(0, 0, "DUPLICATE")

    [page] = read(tmp_path, pdf_bytes(draw))
    assert_rows_intact(page.text)
    assert "DUPLICATE" in page.text


def test_filled_form_values_are_part_of_the_text(tmp_path):
    def draw(page):
        draw_invoice(page)
        page.drawString(50, 500, "Purchase order")
        page.acroForm.textfield(name="po", value="PO-55821", x=150, y=495, width=120, height=18)

    [page] = read(tmp_path, pdf_bytes(draw))
    assert "Purchase order PO-55821" in squash(page.text)


def test_each_page_of_a_mixed_pdf_is_routed_separately(tmp_path, scan):
    content = pdf_bytes(draw_invoice, draw_scan(scan), lambda page: None, draw_invoice)
    pages = read(tmp_path, content, 1, 4)
    assert [page.page_number for page in pages] == [1, 2, 3, 4]
    assert [page.method for page in pages] == ["digital", "ocr", "digital", "digital"]
    assert_rows_intact(pages[1].text)
    assert pages[1].confidence > 0.85
    assert pages[2].text == "" and not pages[2].needs_vision
    assert all(page.duration_ms >= 0 for page in pages)


def test_scan_with_only_a_stamped_footer_goes_to_ocr(tmp_path, scan):
    def draw(page):
        draw_scan(scan)(page)
        page.drawString(50, 20, "Scanned with a mobile app. Page 1 of 1. " * 2)

    [page] = read(tmp_path, pdf_bytes(draw))
    assert page.method == ReadMethod.OCR
    assert_rows_intact(page.text)


def test_long_footer_over_a_full_page_scan_goes_to_ocr(tmp_path, scan):
    def draw(page):
        draw_scan(scan)(page)
        page.setFont("Helvetica", 6)
        for line in range(4):
            page.drawString(
                50, 10 + line * 8, "Archived copy kept under policy 14, reference 998. " * 3
            )

    [page] = read(tmp_path, pdf_bytes(draw))
    assert page.method == ReadMethod.OCR
    assert_rows_intact(page.text)


def test_hidden_text_from_an_earlier_ocr_is_not_trusted(tmp_path, scan):
    def draw(page):
        draw_scan(scan)(page)
        text = page.beginText(50, 780)
        text.setTextRenderMode(3)
        for _ in range(30):
            text.textLine("lnvo1ce t0tal due 99l.69 wrong text from a poor scanner")
        page.drawText(text)

    [page] = read(tmp_path, pdf_bytes(draw))
    assert page.method == ReadMethod.OCR
    assert "wrong text" not in page.text
    assert_rows_intact(page.text)


def test_text_layer_with_scrambled_letters_goes_to_ocr(tmp_path, scan):
    shifted = str.maketrans("aeiouAEIOU", "bfjpvBFJPV")

    def draw(page):
        draw_scan(scan)(page)
        page.setFillColorRGB(1, 1, 1)
        for line in range(30):
            page.drawString(
                50, 400 - line * 12, "Invoice total payable within thirty days".translate(shifted)
            )

    [page] = read(tmp_path, pdf_bytes(draw))
    assert page.method == ReadMethod.OCR


def test_digital_invoice_on_a_background_image_stays_digital(tmp_path):
    def draw(page):
        page.drawImage(
            builders.ImageReader(Image.new("RGB", (400, 560), "#eef4ff")),
            0,
            0,
            builders.PAGE_WIDTH,
            builders.PAGE_HEIGHT,
        )
        draw_invoice(page)
        for line in range(12):
            page.drawString(50, 400 - line * 25, "Payment terms and delivery conditions apply")

    [page] = read(tmp_path, pdf_bytes(draw))
    assert page.method == ReadMethod.DIGITAL
    assert_rows_intact(page.text)


def test_one_bad_page_does_not_stop_the_others(tmp_path):
    content = pdf_bytes(draw_invoice, draw_invoice, draw_invoice)
    second = re.search(rb"/Kids \[ \d+ 0 R (\d+) 0 R", content)[1]
    start = content.index(b"\n" + second + b" 0 obj") + len(second) + 7
    end = content.index(b"endobj", start)
    content = content[:start] + b" 42".ljust(end - start) + content[end:]
    path = write(tmp_path, content)

    assert reader.count_pages(path, FileType.PDF) == 3
    pages = reader.read_pages(path, FileType.PDF, 1, 3)
    assert pages[1].error and pages[1].text == ""
    assert_rows_intact(pages[0].text)
    assert_rows_intact(pages[2].text)
    with pytest.raises(DocumentError):
        reader.render_page(path, FileType.PDF, 2)


def test_worker_time_limit_is_not_mistaken_for_a_bad_page(tmp_path, scan, monkeypatch):
    def time_out(image):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr(reader, "read_image", time_out)
    with pytest.raises(SoftTimeLimitExceeded):
        read(tmp_path, pdf_bytes(draw_scan(scan)))


def test_only_the_requested_pages_are_loaded(tmp_path, monkeypatch):
    path = write(tmp_path, pdf_bytes(*[draw_invoice] * 60))
    loaded = []
    original = pdfium.PdfDocument.get_page

    def get_page(self, index, *args, **kwargs):
        loaded.append(index)
        return original(self, index, *args, **kwargs)

    monkeypatch.setattr(pdfium.PdfDocument, "get_page", get_page)
    monkeypatch.setattr(pdfium.PdfDocument, "__getitem__", get_page)
    assert reader.count_pages(path, FileType.PDF) == 60
    assert loaded == []
    pages = reader.read_pages(path, FileType.PDF, 41, 43)
    assert [page.page_number for page in pages] == [41, 42, 43]
    assert set(loaded) == {40, 41, 42}


def test_refuses_files_that_cannot_be_processed(tmp_path, monkeypatch):
    good = pdf_bytes(draw_invoice, draw_invoice)
    assert error_code(tmp_path, b"") == "empty_file"
    assert error_code(tmp_path, b"%PDF-1.7\ngarbage" * 50) == "corrupted_file"
    assert error_code(tmp_path, good[:400]) == "corrupted_file"
    assert error_code(tmp_path, pdf_bytes(draw_invoice, encrypt="secret")) == "encrypted_file"
    monkeypatch.setattr(get_settings(), "max_pdf_pages", 1)
    assert error_code(tmp_path, good) == "too_many_pages"


def test_reads_pdf_that_only_restricts_editing(tmp_path):
    encryption = StandardEncryption("", ownerPassword="owner", canModify=0)
    [page] = read(tmp_path, pdf_bytes(draw_invoice, encrypt=encryption))
    assert_rows_intact(page.text)


def test_oversized_embedded_image_fails_only_its_page(tmp_path, scan, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_image_pixels", 1_000_000)
    pages = read(tmp_path, pdf_bytes(draw_scan(scan), draw_invoice), 1, 2)
    assert "megapixels" in pages[0].error
    assert_rows_intact(pages[1].text)


def test_render_page_returns_a_jpeg_within_the_limit(tmp_path):
    path = write(tmp_path, pdf_bytes(draw_invoice))
    with Image.open(io.BytesIO(reader.render_page(path, FileType.PDF, 1, max_side=800))) as image:
        assert image.format == "JPEG"
        assert max(image.size) == 800
        assert image.height > image.width
    with pytest.raises(DocumentError) as error:
        reader.render_page(path, FileType.PDF, 2)
    assert error.value.code == "page_not_found"
