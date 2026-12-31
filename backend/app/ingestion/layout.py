"""Turns positioned words into text that keeps each printed row on one line."""

import re
from dataclasses import dataclass, field
from statistics import median

MAX_GAP_SPACES = 24
OPEN_LINES = 12

# NUL cannot be stored in PostgreSQL text, and lone surrogates cannot be encoded as UTF-8.
_UNSAFE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufeff]")

# OCR sometimes breaks an amount at its decimal point: "9 .99".
_SPLIT_DECIMAL = re.compile(r"\d [.,]\d|\d[.,] \d")


@dataclass(slots=True)
class Word:
    text: str
    left: float
    top: float
    right: float
    bottom: float


@dataclass(slots=True)
class _Line:
    top: float
    bottom: float
    words: list[Word] = field(default_factory=list)


def clean_text(text: str) -> str:
    return _UNSAFE.sub("", text)


def words_to_text(words: list[Word]) -> str:
    """Join words into lines. Wide gaps become several spaces so that columns stay visible."""
    lines = _group_lines(words)
    if not lines:
        return ""
    typical_height = median(word.bottom - word.top for word in words)
    parts = []
    previous_bottom = None
    for line in lines:
        if previous_bottom is not None and line.top - previous_bottom > 2 * typical_height:
            parts.append("")
        parts.append(_join_line(line.words))
        previous_bottom = line.bottom
    return clean_text("\n".join(parts))


def _group_lines(words: list[Word]) -> list[_Line]:
    lines: list[_Line] = []
    for word in sorted(words, key=lambda item: item.top + item.bottom):
        line = _matching_line(lines, word)
        if line is None:
            lines.append(_Line(word.top, word.bottom, [word]))
            continue
        # Keeping only the shared band stops one tall word from merging the two rows beside it.
        line.top = max(line.top, word.top)
        line.bottom = min(line.bottom, word.bottom)
        line.words.append(word)
    lines.sort(key=lambda line: line.top + line.bottom)
    return lines


def _matching_line(lines: list[_Line], word: Word) -> _Line | None:
    best, best_overlap = None, 0.5
    for line in lines[-OPEN_LINES:]:
        shared = min(line.bottom, word.bottom) - max(line.top, word.top)
        smaller = min(line.bottom - line.top, word.bottom - word.top)
        overlap = shared / smaller if smaller > 0 else float(shared >= 0)
        if overlap >= best_overlap:
            best, best_overlap = line, overlap
    return best


def _join_line(words: list[Word]) -> str:
    words = sorted(words, key=lambda item: item.left)
    letters = sum(len(word.text) for word in words)
    char_width = max(sum(word.right - word.left for word in words) / letters, 0.1)
    text = words[0].text
    right = words[0].right
    for word in words[1:]:
        gap = (word.left - right) / char_width
        if gap > 1 or not _SPLIT_DECIMAL.search(f"{text[-2:]} {word.text}"):
            text += " " * min(max(round(gap), 1), MAX_GAP_SPACES)
        text += word.text
        right = max(right, word.right)
    return text
