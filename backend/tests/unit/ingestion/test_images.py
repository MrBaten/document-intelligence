import io

import cv2
import numpy as np
import pytest
from PIL import Image
from rapidfuzz import fuzz

from app.core.config import get_settings
from app.ingestion import ocr, reader
from app.schemas.pipeline import DocumentError, FileType, PageContent, ReadMethod
from tests.unit.ingestion import builders
from tests.unit.ingestion.builders import ROW_TEXTS, squash


@pytest.fixture(scope="module")
def scan():
    return builders.scan()


EXPECTED_LINES = [
    *ROW_TEXTS,
    "Total due GBP 171.69",
    "Northwind Supplies Ltd Invoice number: INV-2024-00187",
]


def read_png(tmp_path, image: np.ndarray) -> PageContent:
    path = builders.save_image(tmp_path / "scan.png", image, compress_level=1)
    [page] = reader.read_pages(path, FileType.PNG, 1, 1)
    assert page.method == ReadMethod.OCR
    return page


def assert_read_well(page: PageContent) -> None:
    lines = [squash(line) for line in page.text.splitlines()]
    for row in ROW_TEXTS:
        assert row in lines
    assert "Total due GBP 171.69" in lines
    assert "INV-2024-00187" in page.text
    assert page.confidence > 0.85
    assert not page.needs_vision


def assert_readable(page: PageContent) -> None:
    """For spoiled pages. Tesseract versions differ by a letter here and there, but no row may
    be lost, and only one may be misread."""
    lines = [squash(line) for line in page.text.splitlines()]
    likeness = [max(fuzz.ratio(row, line) for line in lines) for row in EXPECTED_LINES]
    assert min(likeness) >= 85, page.text
    assert sum(score < 100 for score in likeness) <= 1, page.text
    assert not page.needs_vision


def test_clean_scan_keeps_columns_apart(tmp_path, scan):
    page = read_png(tmp_path, scan)
    assert_read_well(page)
    row = next(line for line in page.text.splitlines() if "Copper" in line)
    assert row.count("   ") >= 3


def shadowed(image: np.ndarray) -> np.ndarray:
    return (image * np.linspace(0.25, 1, image.shape[1])).astype(np.uint8)


def test_skewed_scan(tmp_path, scan):
    assert_readable(read_png(tmp_path, builders.rotate(scan, 4)))


def test_noisy_scan(tmp_path, scan):
    assert_readable(read_png(tmp_path, builders.add_noise(scan, 45)))


def test_scan_with_a_shadow(tmp_path, scan):
    assert_readable(read_png(tmp_path, shadowed(scan)))


def test_low_resolution_scan(tmp_path):
    assert_readable(read_png(tmp_path, builders.scan(dpi=100)))


def test_photo_taken_at_an_angle_keeps_single_digit_quantities(tmp_path, scan):
    height, width = scan.shape
    corners = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    seen = np.float32([[200, 150], [2300, 60], [2430, 3400], [60, 3300]])
    transform = cv2.getPerspectiveTransform(corners, seen)
    photo = cv2.warpPerspective(scan, transform, (width, height), borderValue=90)
    lines = [squash(line) for line in read_png(tmp_path, photo).text.splitlines()]
    # Prices may be lost on such a photo, depending on the Tesseract version.
    for _, description, quantity, *_ in builders.ITEMS:
        assert any(f"{description} {quantity}" in line for line in lines), lines


def test_white_text_on_a_dark_page(tmp_path, scan):
    assert_read_well(read_png(tmp_path, 255 - scan))


@pytest.mark.parametrize("turns", [1, 2, 3])
def test_scan_lying_on_its_side_or_upside_down(tmp_path, scan, turns):
    assert_read_well(read_png(tmp_path, np.rot90(scan, turns)))


def test_photo_with_exif_orientation(tmp_path, scan):
    exif = Image.Exif()
    exif[0x0112] = 6
    path = builders.save_image(tmp_path / "photo.jpg", np.rot90(scan), exif=exif, quality=80)
    [page] = reader.read_pages(path, FileType.JPG, 1, 1)
    assert_read_well(page)
    with Image.open(io.BytesIO(reader.render_page(path, FileType.JPG, 1))) as preview:
        assert preview.height == 1600 > preview.width


def test_blank_page_is_not_sent_to_the_vision_model(tmp_path):
    paper = builders.add_noise(np.full((1600, 1200), 245, np.uint8), 4)
    page = read_png(tmp_path, paper)
    assert page.text == "" and page.error is None
    assert not page.needs_vision


def test_unreadable_drawing_needs_vision(tmp_path):
    image = np.full((1200, 1000), 255, np.uint8)
    image[300:900, 200:800] = np.where(np.indices((600, 600)).sum(axis=0) % 120 < 60, 0, 255)
    assert read_png(tmp_path, image).needs_vision


def test_text_that_was_passed_over_needs_vision(tmp_path, scan, monkeypatch):
    # Tilted beyond what deskewing corrects: part of the page is read, the rest is skipped.
    monkeypatch.setattr(get_settings(), "ocr_min_confidence", 0.0)
    page = read_png(tmp_path, builders.rotate(scan, 20))
    assert len(page.text) > 50
    assert page.needs_vision


def test_low_confidence_needs_vision(tmp_path, scan, monkeypatch):
    monkeypatch.setattr(get_settings(), "ocr_min_confidence", 0.999)
    assert read_png(tmp_path, scan).needs_vision


def test_confidence_is_weighted_by_word_length(monkeypatch):
    data = {
        "text": ["", "Northwind1", "x"], "conf": [-1, 90, 10],
        "left": [0, 10, 200], "top": [0, 10, 10], "width": [0, 100, 10], "height": [0, 12, 12],
    }  # fmt: skip
    monkeypatch.setattr(ocr.pytesseract, "image_to_data", lambda *args, **kwargs: data)
    result = ocr.read_image(builders.scan(dpi=150))
    assert result.confidence == pytest.approx((10 * 0.9 + 1 * 0.1) / 11)


def test_ocr_timeout_leaves_the_page_to_the_vision_model(monkeypatch):
    def time_out(*args, **kwargs):
        raise RuntimeError("Tesseract process timeout")

    monkeypatch.setattr(ocr.pytesseract, "image_to_data", time_out)
    result = ocr.read_image(builders.scan(dpi=150))
    assert result.needs_vision and result.text == ""


def test_multi_frame_tiff(tmp_path):
    frames = [Image.fromarray(builders.scan(200, f"INV-{number}")) for number in (111, 222, 333)]
    path = tmp_path / "fax.tiff"
    frames[0].convert("1").save(
        path, save_all=True, append_images=frames[1:], compression="tiff_lzw"
    )
    assert reader.count_pages(path, FileType.TIFF) == 3
    pages = reader.read_pages(path, FileType.TIFF, 2, 3)
    assert [page.page_number for page in pages] == [2, 3]
    assert "INV-222" in pages[0].text and "INV-333" in pages[1].text
    assert reader.render_page(path, FileType.TIFF, 3).startswith(b"\xff\xd8")


def test_fax_with_half_the_vertical_resolution(tmp_path):
    image = Image.fromarray(builders.scan(200))
    path = tmp_path / "fax.tiff"
    squashed = image.resize((image.width, image.height // 2), Image.Resampling.BOX)
    squashed.save(path, dpi=(200, 100))
    [page] = reader.read_pages(path, FileType.TIFF, 1, 1)
    assert_readable(page)
    with Image.open(io.BytesIO(reader.render_page(path, FileType.TIFF, 1))) as preview:
        assert preview.height / preview.width == pytest.approx(image.height / image.width, rel=0.01)


def test_transparent_png_is_read_on_white(tmp_path, scan):
    alpha = Image.fromarray(255 - scan)
    image = Image.new("RGBA", alpha.size, (0, 0, 0, 0))
    image.putalpha(alpha)
    path = tmp_path / "logo.png"
    image.save(path, compress_level=1)
    [page] = reader.read_pages(path, FileType.PNG, 1, 1)
    assert_read_well(page)


def count_error(path, file_type) -> str:
    with pytest.raises(DocumentError) as error:
        reader.count_pages(path, file_type)
    return error.value.code


@pytest.mark.parametrize(("suffix", "file_type"), [("jpg", FileType.JPG), ("png", FileType.PNG)])
def test_truncated_image_is_refused(tmp_path, scan, suffix, file_type):
    path = builders.save_image(tmp_path / f"scan.{suffix}", scan)
    assert reader.count_pages(path, file_type) == 1
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    assert count_error(path, file_type) == "corrupted_file"


def test_corrupted_and_empty_images_are_refused(tmp_path):
    path = tmp_path / "broken"
    path.write_bytes(b"II*\x00" + b"\xff" * 50)
    assert count_error(path, FileType.TIFF) == "corrupted_file"
    path.write_bytes(b"")
    assert count_error(path, FileType.PNG) == "empty_file"


@pytest.mark.parametrize("side", [10_000, 40_000])
def test_oversized_image_is_refused_before_decoding(tmp_path, side, monkeypatch):
    path = tmp_path / "huge.png"
    path.write_bytes(builders.png_header_only(side, side))
    monkeypatch.setattr(Image.Image, "load", lambda self: pytest.fail("image was decoded"))
    assert count_error(path, FileType.PNG) == "image_too_large"


def test_tiff_page_limit(tmp_path, monkeypatch):
    frame = Image.new("L", (50, 50), 255)
    path = tmp_path / "many.tiff"
    frame.save(path, save_all=True, append_images=[frame] * 5)
    monkeypatch.setattr(get_settings(), "max_pdf_pages", 5)
    assert count_error(path, FileType.TIFF) == "too_many_pages"
