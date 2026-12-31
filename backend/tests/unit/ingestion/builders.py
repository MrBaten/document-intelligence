"""Builds sample documents in memory for the ingestion tests."""

import io
import struct
import zipfile
import zlib
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium
from openpyxl import Workbook
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

# Embedded, because PDFium replaces Helvetica with a different font on each system.
pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("Vera-Bold", "VeraBd.ttf"))

ITEMS = [
    ("A-100", "Steel bolts M8", "12", "1.25", "15.00"),
    ("B-220", "Copper wire", "3", "48.90", "146.70"),
    ("C-731", "Safety gloves", "1", "9.99", "9.99"),
]
ROW_TEXTS = [" ".join(row) for row in ITEMS]
PAGE_WIDTH, PAGE_HEIGHT = A4


def squash(text: str) -> str:
    return " ".join(text.split())


def draw_invoice(page: canvas.Canvas, number: str = "INV-2024-00187") -> None:
    page.setFont("Vera-Bold", 20)
    page.drawString(50, 780, "INVOICE")
    page.setFont("Vera", 10)
    page.drawString(50, 755, "Northwind Supplies Ltd")
    page.drawRightString(545, 755, f"Invoice number: {number}")
    page.drawString(50, 735, "Bill to: Contoso Retail GmbH")
    columns = [54, 124, 334, 384, 454]
    # Drawn one column after another, as many invoice generators do.
    for index, left in enumerate(columns):
        for row, item in enumerate(ITEMS):
            page.drawString(left, 690 - row * 20, item[index])
    for row in range(len(ITEMS) + 1):
        page.line(50, 704 - row * 20, 545, 704 - row * 20)
    page.drawString(384, 600, "Total due GBP")
    page.drawRightString(541, 600, "171.69")


def pdf_bytes(*draw_pages, **options) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4, **options)
    for draw in draw_pages:
        draw(page)
        page.showPage()
    page.save()
    return buffer.getvalue()


def scan(dpi: int = 300, number: str = "INV-2024-00187") -> np.ndarray:
    """A clean grayscale image of the sample invoice."""
    document = pdfium.PdfDocument(pdf_bytes(lambda page: draw_invoice(page, number)))
    bitmap = document[0].render(scale=dpi / 72, grayscale=True)
    image = bitmap.to_numpy().reshape(bitmap.height, bitmap.width).copy()
    bitmap.close()
    document.close()
    return image


def rotate(image: np.ndarray, degrees: float) -> np.ndarray:
    height, width = image.shape
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), degrees, 1)
    return cv2.warpAffine(image, matrix, (width, height), borderValue=255)


def add_noise(image: np.ndarray, sigma: float) -> np.ndarray:
    noise = np.random.default_rng(7).normal(0, sigma, image.shape)
    return np.clip(image + noise, 0, 255).astype(np.uint8)


def draw_scan(image: np.ndarray):
    def draw(page: canvas.Canvas) -> None:
        page.drawImage(ImageReader(Image.fromarray(image)), 0, 0, PAGE_WIDTH, PAGE_HEIGHT)

    return draw


def save_image(path: Path, image: np.ndarray, **options) -> Path:
    Image.fromarray(image).save(path, **options)
    return path


def workbook_bytes(fill) -> bytes:
    workbook = Workbook()
    fill(workbook)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def replace_zip_entry(data: bytes, name: str, content: bytes) -> bytes:
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for entry in source.namelist():
            if entry != name:
                target.writestr(entry, source.read(entry))
        target.writestr(name, content)
    return buffer.getvalue()


def understate_size(data: bytes, name: str, declared: int) -> bytes:
    """Rewrite both ZIP headers of an entry so that they claim a small unpacked size."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry = archive.getinfo(name)
        real = struct.pack("<I", entry.file_size)
        offset = entry.header_offset
        directory = archive.start_dir
    patched = bytearray(data)
    patched[offset + 22 : offset + 26] = struct.pack("<I", declared)
    position = directory
    while patched[position : position + 4] == b"PK\x01\x02":
        name_length, extra, comment = struct.unpack_from("<3H", patched, position + 28)
        if patched[position + 46 : position + 46 + name_length] == name.encode():
            assert patched[position + 24 : position + 28] == real
            patched[position + 24 : position + 28] = struct.pack("<I", declared)
        position += 46 + name_length + extra + comment
    return bytes(patched)


def png_header_only(width: int, height: int) -> bytes:
    """A tiny PNG that claims a huge size."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00" * 100))
        + chunk(b"IEND", b"")
    )
