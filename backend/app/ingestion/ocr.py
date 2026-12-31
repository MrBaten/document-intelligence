"""Cleans up page images with OpenCV and reads them with Tesseract.

Each clean-up step runs only when a measurement of the page shows that it is needed.
Skew and shadows are fixed before reading, because Tesseract silently skips the affected
text and still reports a high confidence for the rest.
"""

import logging
import os
from dataclasses import dataclass

import cv2
import numpy as np
import pytesseract
from PIL import Image

from app.core.config import get_settings
from app.ingestion.layout import Word, clean_text, words_to_text

# One thread per Tesseract process: Celery already runs one page per core.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 45
MAX_PIXELS = 25_000_000

TARGET_TEXT_HEIGHT = 30
SMALL_TEXT_HEIGHT = 20
LARGE_TEXT_HEIGHT = 70
MAX_UPSCALE = 4
MIN_LETTERS_TO_MEASURE = 10

MAX_SKEW_DEGREES = 15
MIN_SKEW_DEGREES = 0.15
WEAK_CONFIDENCE = 0.80
ALMOST_NO_TEXT = 10
DARK_PAGE_LEVEL = 110
MAX_MISSED_MARKS = 200
MAX_UNREAD_SHARE = 0.15

# Tesseract page segmentation modes.
AUTOMATIC_LAYOUT = 3
SINGLE_BLOCK = 6


@dataclass(slots=True)
class OcrResult:
    text: str
    confidence: float
    needs_vision: bool


@dataclass(slots=True)
class _Reading:
    words: list[Word]
    confidences: list[float]
    unread_share: float = 0.0

    @property
    def confidence(self) -> float:
        """Mean word confidence, weighted by word length."""
        letters = sum(len(word.text) for word in self.words)
        if not letters:
            return 0.0
        pairs = zip(self.words, self.confidences, strict=True)
        return sum(len(word.text) * confidence for word, confidence in pairs) / letters

    @property
    def characters(self) -> int:
        return sum(char.isalnum() for word in self.words for char in word.text)

    @property
    def score(self) -> int:
        """Letters of level words read with confidence, so more noise never wins."""
        pairs = zip(self.words, self.confidences, strict=True)
        return sum(
            len(word.text) for word, confidence in pairs if confidence >= 0.6 and _is_level(word)
        )

    @property
    def is_weak(self) -> bool:
        level = sum(len(word.text) for word in self.words if _is_level(word))
        letters = sum(len(word.text) for word in self.words)
        return (
            self.characters < ALMOST_NO_TEXT
            or self.confidence < WEAK_CONFIDENCE
            or level < 0.5 * letters
        )


def _is_level(word: Word) -> bool:
    """Tesseract also reads vertical lines; their boxes are taller than they are wide."""
    return len(word.text) < 3 or word.right - word.left > word.bottom - word.top


def read_image(gray: np.ndarray) -> OcrResult:
    """Read one page given as an 8-bit grayscale array with dark text on light paper."""
    page = _clean(gray)
    if _is_blank(page):
        return OcrResult(text="", confidence=1.0, needs_vision=False)

    reading = _read_upright(_deskew(page))
    if reading.is_weak and np.median(gray) < DARK_PAGE_LEVEL:
        inverted = _read_upright(_deskew(_clean(cv2.bitwise_not(gray))))
        reading = max(reading, inverted, key=lambda item: item.score)
    if reading.is_weak:
        turn = _best_turn(page)
        if turn:
            turned = _read_upright(_deskew(np.ascontiguousarray(np.rot90(page, turn))))
            reading = max(reading, turned, key=lambda item: item.score)

    confidence = min(reading.confidence, 1.0)
    # Confidence covers only what was read, so text that was passed over is checked as well.
    incomplete = reading.characters < ALMOST_NO_TEXT or reading.unread_share > MAX_UNREAD_SHARE
    return OcrResult(
        text=words_to_text(reading.words),
        confidence=confidence,
        needs_vision=incomplete or confidence < get_settings().ocr_min_confidence,
    )


def _clean(gray: np.ndarray) -> np.ndarray:
    page = _even_lighting(gray)
    height = _text_height(page)
    small_text = False
    if height and (height < SMALL_TEXT_HEIGHT or height > LARGE_TEXT_HEIGHT):
        small_text = height < SMALL_TEXT_HEIGHT
        page = _resize(page, min(TARGET_TEXT_HEIGHT / height, MAX_UPSCALE))
    elif page.size > MAX_PIXELS:
        page = _resize(page, 1)
    if _is_noisy(page):
        # A median filter would eat the strokes of small print, which are a pixel or two wide.
        page = page if small_text else cv2.medianBlur(page, 3)
        page = cv2.GaussianBlur(page, (0, 0), 1.2)
    return page


def _resize(page: np.ndarray, factor: float) -> np.ndarray:
    factor = min(factor, (MAX_PIXELS / page.size) ** 0.5)
    method = cv2.INTER_CUBIC if factor > 1 else cv2.INTER_AREA
    return cv2.resize(page, None, fx=factor, fy=factor, interpolation=method)


def _even_lighting(gray: np.ndarray) -> np.ndarray:
    """Remove shadows and grey paper."""
    height, width = gray.shape
    shrink = 200 / max(width, 1)
    small = cv2.resize(gray, (200, max(round(height * shrink), 1)), interpolation=cv2.INTER_AREA)
    paper = cv2.medianBlur(cv2.dilate(small, np.ones((9, 9), np.uint8)), 21)
    darkest, lightest = np.percentile(paper, [2, 98])
    if lightest - darkest <= 25 and lightest >= 200:
        return gray
    paper = cv2.GaussianBlur(np.maximum(paper, 40), (0, 0), 5)
    paper = cv2.resize(paper, (width, height), interpolation=cv2.INTER_LINEAR)
    return cv2.divide(gray, paper, scale=255)


def _is_noisy(page: np.ndarray) -> bool:
    residue = cv2.absdiff(page, cv2.medianBlur(page, 3))
    grain = float(np.median(residue))
    specks = float(np.mean(residue > 80))
    return grain >= 1 or specks > 0.003


def _is_blank(page: np.ndarray) -> bool:
    height, width = page.shape
    inner = page[height // 50 : height - height // 50, width // 50 : width - width // 50]
    if not inner.size:
        return True
    smooth = cv2.medianBlur(np.ascontiguousarray(inner), 5)
    contrast = cv2.absdiff(smooth, np.full_like(smooth, np.median(smooth)))
    return bool(np.mean(contrast > 20) < 0.0001)


def _letters(page: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mask of letter-sized marks, and their boxes as rows of left, top, width, height."""
    smooth = cv2.medianBlur(page, 3)
    _, ink = cv2.threshold(smooth, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    widths, heights = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]
    keep = (heights >= 5) & (heights < page.shape[0] / 15) & (widths < page.shape[1] / 10)
    keep[0] = False
    return keep[labels], stats[keep, :4]


def _text_height(page: np.ndarray) -> float | None:
    _, boxes = _letters(page)
    if len(boxes) < MIN_LETTERS_TO_MEASURE:
        return None
    # The longer side is the letter height even when the page lies on its side.
    return float(np.median(boxes[:, 2:].max(axis=1)))


def _deskew(page: np.ndarray) -> np.ndarray:
    angle = _skew_angle(page)
    if abs(angle) < MIN_SKEW_DEGREES:
        return page
    height, width = page.shape
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1)
    cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
    new_width, new_height = int(height * sin + width * cos), int(height * cos + width * sin)
    matrix[0, 2] += (new_width - width) / 2
    matrix[1, 2] += (new_height - height) / 2
    return cv2.warpAffine(
        page, matrix, (new_width, new_height), flags=cv2.INTER_CUBIC, borderValue=255
    )


def _skew_angle(page: np.ndarray) -> float:
    """Degrees the page must turn, counter-clockwise, for its text rows to be level."""
    mask, _ = _letters(page)
    shrink = min(1200 / max(page.shape), 1)
    small = cv2.resize(
        mask.astype(np.uint8) * 255, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA
    )
    rows, columns = np.nonzero(small > 100)
    if len(rows) < 200:
        return 0.0

    def sharpness(degrees: float) -> float:
        radians = np.deg2rad(degrees)
        levels = rows * np.cos(radians) - columns * np.sin(radians)
        profile = np.bincount((levels - levels.min()).astype(np.int64))
        return float(np.sum(np.diff(profile.astype(np.float64)) ** 2))

    coarse = max(np.arange(-MAX_SKEW_DEGREES, MAX_SKEW_DEGREES + 0.5, 0.5), key=sharpness)
    best = float(max(np.arange(coarse - 0.5, coarse + 0.55, 0.05), key=sharpness))
    return best if sharpness(best) > 1.1 * sharpness(0) else 0.0


def _best_turn(page: np.ndarray) -> int:
    """Quarter turns, counter-clockwise, that make the page readable."""
    small = _resize(page, 0.6)
    readings = [_recognise(np.rot90(small, turn)).score for turn in range(4)]
    return int(np.argmax(readings))


def _read_upright(page: np.ndarray) -> _Reading:
    """Read a level page, then go back for lone digits that Tesseract passed over."""
    reading = _recognise(page)
    missed, reading.unread_share = _missed_marks(page, reading.words)
    if missed:
        digits = _read_digits(page, missed)
        reading.words.extend(digits.words)
        reading.confidences.extend(digits.confidences)
    return reading


def _missed_marks(page: np.ndarray, words: list[Word]) -> tuple[list[Word], float]:
    """Letter-sized marks that stand on a line of text but belong to no word.

    Tesseract's layout analysis tends to drop a lone digit in a column, such as a quantity.
    The second value is the share of all letter-sized marks on the page that were not read.
    """
    if not words:
        return [], 0.0
    line_height = float(np.median([word.bottom - word.top for word in words]))
    edges = np.array([(word.left, word.top, word.right, word.bottom) for word in words])
    _, boxes = _letters(page)
    missed: list[Word] = []
    marks = unread = 0
    for left, top, width, height in boxes[np.argsort(boxes[:, 0])].tolist():
        if width < 3 or not 0.5 * line_height < height < 1.6 * line_height:
            continue
        marks += 1
        x, y = left + width / 2, top + height / 2
        on_line = (edges[:, 1] < y) & (y < edges[:, 3])
        in_word = on_line & (edges[:, 0] - 3 < x) & (x < edges[:, 2] + 3)
        if in_word.any():
            continue
        unread += 1
        if not on_line.any():
            continue
        mark = Word("", left, top, left + width, top + height)
        neighbour = next((other for other in missed if _is_next_to(other, mark)), None)
        if neighbour is None:
            missed.append(mark)
        else:
            neighbour.top = min(neighbour.top, mark.top)
            neighbour.right = max(neighbour.right, mark.right)
            neighbour.bottom = max(neighbour.bottom, mark.bottom)
    unread_share = unread / marks if marks else 0.0
    return missed if len(missed) <= MAX_MISSED_MARKS else [], unread_share


def _is_next_to(left: Word, right: Word) -> bool:
    height = left.bottom - left.top
    shared = min(left.bottom, right.bottom) - max(left.top, right.top)
    return shared > 0.5 * height and right.left - left.right < 0.6 * height


def _read_digits(page: np.ndarray, marks: list[Word]) -> _Reading:
    """Read all marks in one call by stacking their cut-outs as the lines of a new page."""
    margin = TARGET_TEXT_HEIGHT // 3
    cutouts = [
        page[
            max(int(mark.top) - margin, 0) : int(mark.bottom) + margin,
            max(int(mark.left) - margin, 0) : int(mark.right) + margin,
        ]
        for mark in marks
    ]
    pitch = max(cutout.shape[0] for cutout in cutouts) + margin
    width = max(cutout.shape[1] for cutout in cutouts) + 10 * margin
    stack = np.full((pitch * len(cutouts), width), 255, np.uint8)
    for index, cutout in enumerate(cutouts):
        height, cutout_width = cutout.shape
        top = index * pitch
        stack[top : top + height, 5 * margin : 5 * margin + cutout_width] = cutout

    lines = _recognise(stack, mode=SINGLE_BLOCK)
    digits = _Reading([], [])
    for line, confidence in zip(lines.words, lines.confidences, strict=True):
        mark = marks[min(int((line.top + line.bottom) / 2 / pitch), len(marks) - 1)]
        if confidence >= 0.5 and line.text.isdecimal():
            digits.words.append(Word(line.text, mark.left, mark.top, mark.right, mark.bottom))
            digits.confidences.append(confidence)
    return digits


def _recognise(page: np.ndarray, mode: int = AUTOMATIC_LAYOUT) -> _Reading:
    image = Image.fromarray(page)
    # An uncompressed file is much quicker to hand over than the default PNG.
    image.format = "PPM"
    settings = get_settings()
    try:
        data = pytesseract.image_to_data(
            image,
            lang=settings.ocr_languages,
            config=f"--psm {mode} --dpi 300",
            output_type=pytesseract.Output.DICT,
            timeout=TIMEOUT_SECONDS,
        )
    except pytesseract.TesseractError:
        raise
    except RuntimeError:
        # pytesseract reports a timeout this way. Such a page is left to the vision model.
        logger.warning("Tesseract gave up on a page after %s seconds", TIMEOUT_SECONDS)
        return _Reading([], [])
    words, confidences = [], []
    boxes = zip(data["left"], data["top"], data["width"], data["height"], strict=True)
    for text, confidence, box in zip(data["text"], data["conf"], boxes, strict=True):
        text = clean_text(text).strip()
        confidence = float(confidence) / 100
        if not text or confidence < 0 or _is_stray_mark(text, confidence):
            continue
        left, top, width, height = box
        words.append(Word(text, left, top, left + width, top + height))
        confidences.append(confidence)
    return _Reading(words, confidences)


def _is_stray_mark(text: str, confidence: float) -> bool:
    """Table rules and specks come back as bars or as punctuation of low confidence."""
    if any(char.isalnum() for char in text):
        return False
    return set(text) <= {"|", "_", "—"} or confidence < 0.3
