"""Reads PDF pages: the text layer when it can be trusted, otherwise a rendered image.

PDFium is not thread-safe, so every call into it holds one process-wide lock.
"""

import ctypes
import math
import re
import threading
import unicodedata
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from app.core.config import get_settings
from app.ingestion.images import check_pixels, encode_jpeg
from app.ingestion.layout import Word, clean_text, words_to_text
from app.schemas.pipeline import DocumentError

POINTS_PER_INCH = 72
MAX_RENDER_PIXELS = 25_000_000
MAX_PAGE_CHARS = 200_000
MIN_TEXT_CHARS = 20
MIN_TEXT_CHARS_OVER_IMAGE = 200
COVERING_IMAGE_SHARE = 0.25
FULL_PAGE_IMAGE_SHARE = 0.8
FILLED_IN_ANNOTATIONS = {raw.FPDF_ANNOT_WIDGET, raw.FPDF_ANNOT_FREETEXT}

_lock = threading.RLock()


@dataclass(slots=True)
class Char:
    text: str
    left: float
    bottom: float
    right: float
    top: float
    turn: int | None


@dataclass(slots=True)
class PdfPage:
    """Either usable text, or a grayscale image that still needs OCR."""

    text: str | None
    image: np.ndarray | None


class PdfFile:
    def __init__(self, document: pdfium.PdfDocument) -> None:
        self._document = document

    @property
    def page_count(self) -> int:
        with _lock:
            return len(self._document)

    def read_page(self, index: int) -> PdfPage:
        with _lock, self._page(index) as page:
            text = _usable_text(page)
            if text is not None:
                return PdfPage(text=text, image=None)
            return PdfPage(text=None, image=self._render_gray(page))

    def render_jpeg(self, index: int, max_side: int) -> bytes:
        with _lock, self._page(index) as page:
            _check_embedded_images(page)
            scale = max_side / max(page.get_size())
            bitmap = page.render(scale=scale)
            try:
                return encode_jpeg(bitmap.to_pil().convert("RGB"), max_side)
            finally:
                bitmap.close()

    def _render_gray(self, page: pdfium.PdfPage) -> np.ndarray:
        _check_embedded_images(page)
        width, height = page.get_size()
        limit = min(MAX_RENDER_PIXELS, get_settings().max_image_pixels)
        scale = min(
            get_settings().ocr_dpi / POINTS_PER_INCH, math.sqrt(limit / max(width * height, 1))
        )
        bitmap = page.render(scale=scale, grayscale=True)
        try:
            return bitmap.to_numpy().reshape(bitmap.height, bitmap.width).copy()
        finally:
            bitmap.close()

    @contextmanager
    def _page(self, index: int) -> Iterator[pdfium.PdfPage]:
        page = self._document[index]
        try:
            if _has_filled_in_annotations(page):
                # Form values live outside the page content until they are flattened into it.
                raw.FPDFPage_Flatten(page, raw.FLAT_NORMALDISPLAY)
                page.close()
                page = self._document[index]
            yield page
        finally:
            page.close()


@contextmanager
def open_pdf(path: Path) -> Iterator[PdfFile]:
    with _lock:
        document = _open_document(path)
    try:
        yield PdfFile(document)
    finally:
        with _lock:
            document.close()


def _open_document(path: Path) -> pdfium.PdfDocument:
    try:
        document = pdfium.PdfDocument(path)
        document.init_forms()
        return document
    except pdfium.PdfiumError as error:
        if error.err_code in (raw.FPDF_ERR_PASSWORD, raw.FPDF_ERR_SECURITY):
            raise DocumentError(
                "encrypted_file", "The PDF is password protected. Remove the password."
            ) from error
        raise DocumentError("corrupted_file", "The PDF is damaged and cannot be opened.") from error


def _has_filled_in_annotations(page: pdfium.PdfPage) -> bool:
    for index in range(raw.FPDFPage_GetAnnotCount(page)):
        annotation = raw.FPDFPage_GetAnnot(page, index)
        if annotation:
            subtype = raw.FPDFAnnot_GetSubtype(annotation)
            raw.FPDFPage_CloseAnnot(annotation)
            if subtype in FILLED_IN_ANNOTATIONS:
                return True
    return False


def _check_embedded_images(page: pdfium.PdfPage) -> None:
    width, height = ctypes.c_uint(), ctypes.c_uint()
    for image in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
        if raw.FPDFImageObj_GetImagePixelSize(image, width, height):
            check_pixels(width.value, height.value)


def _usable_text(page: pdfium.PdfPage) -> str | None:
    """Text of the page, or None when the page has to be read by OCR."""
    textpage = page.get_textpage()
    try:
        count = textpage.count_chars()
        if count > MAX_PAGE_CHARS:
            raise DocumentError("page_too_large", "The page holds too much text to process.")
        chars = _read_chars(textpage, count)
        printed = [char for char in chars if not char.text.isspace()]
        if len(printed) < MIN_TEXT_CHARS:
            return None if _has_drawings(page) else _layout(chars)
        if _is_junk(textpage, chars, printed) or _is_scan(page, textpage, count, printed):
            return None
        return _layout(chars)
    finally:
        textpage.close()


def _has_drawings(page: pdfium.PdfPage) -> bool:
    drawings = (raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING)
    return next(iter(page.get_objects(filter=drawings)), None) is not None


def _read_chars(textpage: pdfium.PdfTextPage, count: int) -> list[Char]:
    chars = []
    handle = textpage.raw
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    for index in range(count):
        code = raw.FPDFText_GetUnicode(handle, index)
        # PDFium reports a hyphen at a line end as 0x02 or U+FFFE.
        text = "-" if code in (0x02, 0xFFFE) else chr(code)
        raw.FPDFText_GetCharBox(handle, index, left, right, bottom, top)
        turn = _quarter_turn(raw.FPDFText_GetCharAngle(handle, index))
        chars.append(Char(text, left.value, bottom.value, right.value, top.value, turn))
    return chars


def _is_junk(textpage: pdfium.PdfTextPage, chars: list[Char], printed: list[Char]) -> bool:
    """True when the characters do not map to real text, usually from a broken font."""
    sampled = range(0, len(chars), max(len(chars) // 500, 1))
    unmapped = sum(raw.FPDFText_HasUnicodeMapError(textpage, index) == 1 for index in sampled)
    if unmapped > 0.1 * len(sampled):
        return True
    bad = sum(
        char.text == "\ufffd" or unicodedata.category(char.text) in ("Cc", "Cn", "Co", "Cs")
        for char in printed
    )
    if bad > 0.1 * len(printed):
        return True

    text = "".join(char.text for char in chars)
    letters_and_digits = sum(char.isalnum() for char in text)
    symbols = len(re.findall(r"[^\w\s.\-*=]", text))
    if symbols > letters_and_digits:
        return True
    # Wrongly mapped fonts give plain letters in an order that no language uses.
    words = re.findall(r"\b[A-Za-z]{4,}\b", text)
    with_vowel = sum(bool(re.search("[aeiouyAEIOUY]", word)) for word in words)
    return len(words) >= 8 and with_vowel < 0.5 * len(words)


def _is_scan(
    page: pdfium.PdfPage, textpage: pdfium.PdfTextPage, count: int, printed: list[Char]
) -> bool:
    """True when an image carries the content and the text is only a stamp or old OCR."""
    invisible = _is_invisible(textpage, count)
    page_area = math.prod(page.get_size())
    text_width = max(char.right for char in printed) - min(char.left for char in printed)
    text_height = max(char.top for char in printed) - min(char.bottom for char in printed)
    only_a_strip = text_width * text_height < 0.15 * page_area
    if len(printed) >= MIN_TEXT_CHARS_OVER_IMAGE and not invisible and not only_a_strip:
        return False
    share = _image_share(page, page_area)
    if invisible or len(printed) < MIN_TEXT_CHARS_OVER_IMAGE:
        return share >= COVERING_IMAGE_SHARE
    return share >= FULL_PAGE_IMAGE_SHARE


def _is_invisible(textpage: pdfium.PdfTextPage, count: int) -> bool:
    modes = Counter()
    for index in range(0, count, max(count // 20, 1)):
        text_object = raw.FPDFText_GetTextObject(textpage, index)
        if text_object:
            modes[
                raw.FPDFTextObj_GetTextRenderMode(text_object) == raw.FPDF_TEXTRENDERMODE_INVISIBLE
            ] += 1
    return modes[True] > modes[False]


def _image_share(page: pdfium.PdfPage, page_area: float) -> float:
    area = 0.0
    for image in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
        bounds = image.get_bounds()
        container = image.container
        while container is not None:
            bounds = container.get_matrix().on_rect(*bounds)
            container = container.container
        left, bottom, right, top = bounds
        area += max(right - left, 0) * max(top - bottom, 0)
    return area / page_area if page_area > 0 else 0


def _layout(chars: list[Char]) -> str:
    """Rebuild rows from positions, because PDF text order often follows the columns."""
    turns = Counter(char.turn for char in chars if not char.text.isspace())
    turns.pop(None, None)
    parts = [
        words_to_text(_words([char for char in chars if char.turn == turn], turn))
        for turn, _ in turns.most_common()
    ]
    slanted = "".join(char.text for char in chars if char.turn is None)
    parts.append(clean_text(" ".join(slanted.split())))
    return "\n\n".join(part for part in parts if part)


def _quarter_turn(angle: float) -> int | None:
    """Counter-clockwise quarter turns of the text, or None for a slanted watermark."""
    turns = -angle / (math.pi / 2)
    nearest = round(turns)
    return nearest % 4 if abs(turns - nearest) < 0.12 else None


def _words(chars: list[Char], turn: int) -> list[Word]:
    words: list[Word] = []
    current: Word | None = None
    for char in chars:
        if char.text.isspace():
            current = None
            continue
        left, top, right, bottom = _upright_box(char, turn)
        if current is not None and _continues(current, left, top, right, bottom):
            current.text += char.text
            current.left = min(current.left, left)
            current.top = min(current.top, top)
            current.right = max(current.right, right)
            current.bottom = max(current.bottom, bottom)
        else:
            current = Word(char.text, left, top, right, bottom)
            words.append(current)
    return words


def _continues(word: Word, left: float, top: float, right: float, bottom: float) -> bool:
    height = max(word.bottom - word.top, bottom - top)
    same_row = min(word.bottom, bottom) - max(word.top, top) > -0.6 * height
    return same_row and -0.5 * height < left - word.right < 0.8 * height


def _upright_box(char: Char, turn: int) -> tuple[float, float, float, float]:
    """Character box as left, top, right, bottom with y growing down the readable page."""
    if turn == 0:
        return char.left, -char.top, char.right, -char.bottom
    if turn == 1:
        return char.bottom, char.left, char.top, char.right
    if turn == 2:
        return -char.right, char.bottom, -char.left, char.top
    return -char.top, -char.right, -char.bottom, -char.left
