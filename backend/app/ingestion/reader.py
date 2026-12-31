"""Entry points for reading documents: page counts, page text, tables and previews."""

import logging
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import pytesseract
from PIL import Image

from app.core.config import get_settings
from app.ingestion import images, pdf, spreadsheets
from app.ingestion.ocr import read_image
from app.schemas.pipeline import DocumentError, FileType, PageContent, ReadMethod, SheetTable

logger = logging.getLogger(__name__)

SPREADSHEETS = {FileType.XLSX, FileType.XLS, FileType.CSV}

# What a damaged page can raise. Worker time limits are deliberately not in this list.
_PAGE_ERRORS = (
    *images.IMAGE_ERRORS,
    Image.DecompressionBombError,
    RuntimeError,
    MemoryError,
    cv2.error,
)


def count_pages(path: Path, file_type: FileType) -> int:
    """PDF pages, TIFF frames, 1 for a photo, or sheets with data for a spreadsheet."""
    if path.stat().st_size == 0:
        raise DocumentError("empty_file", "The file is empty.")
    if file_type in SPREADSHEETS:
        return spreadsheets.count_sheets(path, file_type)
    if file_type != FileType.PDF:
        return images.count_frames(path, file_type)

    with pdf.open_pdf(path) as document:
        count = document.page_count
    limit = get_settings().max_pdf_pages
    if count == 0:
        raise DocumentError("empty_file", "The PDF has no pages.")
    if count > limit:
        raise DocumentError(
            "too_many_pages", f"The PDF has {count:,} pages. The limit is {limit:,}."
        )
    return count


def read_pages(path: Path, file_type: FileType, start: int, end: int) -> list[PageContent]:
    """Text of pages `start` to `end`, both included. A bad page is reported on that page."""
    if file_type in SPREADSHEETS:
        raise ValueError("Spreadsheets are read with read_tables")
    if not 1 <= start <= end:
        raise ValueError(f"Invalid page range {start}-{end}")

    numbers = range(start, end + 1)
    if file_type != FileType.PDF:
        return [
            _read_page(number, lambda index: _read_frame(path, file_type, index))
            for number in numbers
        ]
    with pdf.open_pdf(path) as document:
        return [
            _read_page(number, lambda index: _read_pdf_page(document, index)) for number in numbers
        ]


def read_tables(path: Path, file_type: FileType) -> list[SheetTable]:
    """Every visible sheet with data, as rows of displayed text."""
    if file_type not in SPREADSHEETS:
        raise ValueError(f"{file_type} is not a spreadsheet")
    return spreadsheets.read_tables(path, file_type)


def render_page(path: Path, file_type: FileType, page_number: int, max_side: int = 1600) -> bytes:
    """One page as a JPEG whose longer side is at most `max_side` pixels."""
    if file_type in SPREADSHEETS:
        raise DocumentError("no_page_image", "Spreadsheets have no page image.")
    if page_number < 1:
        raise _page_not_found()
    try:
        if file_type != FileType.PDF:
            return images.render_jpeg(path, file_type, page_number - 1, max_side)
        with pdf.open_pdf(path) as document:
            if page_number > document.page_count:
                raise _page_not_found()
            return document.render_jpeg(page_number - 1, max_side)
    except _PAGE_ERRORS as error:
        raise DocumentError("unreadable_page", "This page is damaged.") from error


def _read_page(number: int, read: Callable[[int], PageContent]) -> PageContent:
    started = time.perf_counter()
    try:
        page = read(number - 1)
    except pytesseract.TesseractNotFoundError:
        raise
    except DocumentError as error:
        page = _failed_page(number, error.message)
    except _PAGE_ERRORS:
        logger.warning("Page %s could not be read", number, exc_info=True)
        page = _failed_page(number, "This page is damaged and could not be read.")
    page.duration_ms = round((time.perf_counter() - started) * 1000)
    return page


def _read_pdf_page(document: pdf.PdfFile, index: int) -> PageContent:
    page = document.read_page(index)
    if page.text is None:
        return _ocr_page(index, page.image)
    return PageContent(page_number=index + 1, method=ReadMethod.DIGITAL, text=page.text)


def _read_frame(path: Path, file_type: FileType, index: int) -> PageContent:
    return _ocr_page(index, images.load_gray(path, file_type, index))


def _ocr_page(index: int, image) -> PageContent:
    result = read_image(image)
    return PageContent(
        page_number=index + 1,
        method=ReadMethod.OCR,
        text=result.text,
        confidence=result.confidence,
        needs_vision=result.needs_vision,
    )


def _failed_page(number: int, message: str) -> PageContent:
    return PageContent(page_number=number, method=ReadMethod.OCR, error=message)


def _page_not_found() -> DocumentError:
    return DocumentError("page_not_found", "The page does not exist.")
