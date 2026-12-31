"""Reads CSV files: finds the encoding and the delimiter, then streams the rows."""

import codecs
import csv
import re
from collections import Counter
from collections.abc import Iterator
from itertools import islice
from pathlib import Path

from app.schemas.pipeline import DocumentError

# Order breaks ties: a comma is the most likely of these to appear inside a value.
DELIMITERS = ("\t", ";", "|", ",")
SAMPLE_BYTES = 256 * 1024
SAMPLE_ROWS = 100

_CONTROL_CHARS = re.compile("[\x00-\x08\x0e-\x19\x1b-\x1f]")
_SEPARATOR_LINE = re.compile(r'^"?sep=(.)"?\s*$', re.IGNORECASE)
_MARKUP = re.compile(r"\s*(<\?xml|<!doctype|<html|<table|\{\\rtf)", re.IGNORECASE)


def looks_like_csv(path: Path) -> bool:
    encoding = detect_encoding(path)
    if encoding is None:
        return False
    with path.open(encoding=encoding, newline="") as file:
        sample = file.read(SAMPLE_BYTES)
    if _CONTROL_CHARS.search(sample) or _MARKUP.match(sample):
        return False
    return any(delimiter in sample for delimiter in DELIMITERS)


def detect_encoding(path: Path) -> str | None:
    with path.open("rb") as file:
        head = file.read(4096)
    if head.startswith(codecs.BOM_UTF8):
        candidates = ["utf-8-sig"]
    elif head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        candidates = ["utf-16"]
    elif b"\x00" in head:
        # Without a BOM, mostly Latin UTF-16 has its zero bytes on one side of each pair.
        little_endian = head[1::2].count(0) > head[0::2].count(0)
        candidates = ["utf-16-le" if little_endian else "utf-16-be"]
    else:
        candidates = ["utf-8", "cp1252"]
    return next((name for name in candidates if _decodes(path, name)), None)


def _decodes(path: Path, encoding: str) -> bool:
    try:
        with path.open(encoding=encoding, newline="") as file:
            while file.read(SAMPLE_BYTES):
                pass
    except UnicodeError:
        return False
    return True


def detect_delimiter(sample: str) -> str:
    best, best_score = ",", 0.0
    for delimiter in DELIMITERS:
        reader = csv.reader(sample.splitlines(keepends=True), delimiter=delimiter)
        try:
            widths = [len(row) for row in islice(reader, SAMPLE_ROWS) if any(row)]
        except csv.Error:
            continue
        split_widths = Counter(width for width in widths if width > 1)
        if not split_widths:
            continue
        # The right delimiter splits many rows, and mostly into the same number of columns.
        score = split_widths.most_common(1)[0][1] / len(widths) + sum(split_widths.values()) / len(
            widths
        )
        if score > best_score:
            best, best_score = delimiter, score
    return best


def read_csv_rows(path: Path) -> Iterator[list[str]]:
    encoding = detect_encoding(path)
    if encoding is None:
        raise DocumentError("corrupted_file", "The CSV file is not readable text.")
    with path.open(encoding=encoding, newline="") as file:
        first_line = file.readline(SAMPLE_BYTES)
        separator = _SEPARATOR_LINE.match(first_line)
        if separator:
            delimiter = separator[1]
        else:
            delimiter = detect_delimiter(first_line + file.read(SAMPLE_BYTES))
            file.seek(0)
        try:
            yield from csv.reader(file, delimiter=delimiter, skipinitialspace=True)
        except csv.Error as error:
            raise DocumentError(
                "corrupted_file", "The CSV file has a broken quote or an oversized cell."
            ) from error
