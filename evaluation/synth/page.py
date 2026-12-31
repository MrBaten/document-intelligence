"""Pages as recorded drawing operations, so that one page can be printed or rasterised."""

import io
from collections.abc import Callable
from dataclasses import dataclass, field

import pypdfium2
from PIL import Image
from reportlab import rl_config
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from synth.invoices import Line

rl_config.useA85 = 0

SIZES = {"a4": A4, "letter": LETTER}


class Page:
    """Coordinates are in points from the top left corner. Text is placed by its baseline."""

    def __init__(self, width: float, height: float) -> None:
        self.width = width
        self.height = height
        self._operations: list[Callable[[Canvas], None]] = []

    def text(
        self,
        x: float,
        y: float,
        value: str,
        *,
        font: str = "Helvetica",
        size: float = 9,
        align: str = "left",
        color: str = "#111111",
    ) -> None:
        def draw(canvas: Canvas) -> None:
            canvas.setFont(font, size)
            canvas.setFillColor(HexColor(color))
            method = {
                "left": canvas.drawString,
                "right": canvas.drawRightString,
                "center": canvas.drawCentredString,
            }[align]
            method(x, self.height - y, value)

        self._operations.append(draw)

    def block(self, x: float, y: float, lines: list[str], *, leading: float = 12, **style) -> float:
        for line in lines:
            self.text(x, y, line, **style)
            y += leading
        return y

    def rect(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        fill: str | None = None,
        stroke: str | None = None,
        line_width: float = 0.6,
    ) -> None:
        def draw(canvas: Canvas) -> None:
            canvas.setLineWidth(line_width)
            if fill:
                canvas.setFillColor(HexColor(fill))
            if stroke:
                canvas.setStrokeColor(HexColor(stroke))
            canvas.rect(
                x, self.height - y - height, width, height, fill=bool(fill), stroke=bool(stroke)
            )

        self._operations.append(draw)

    def line(
        self, x1: float, y1: float, x2: float, y2: float, color: str = "#333333", width: float = 0.6
    ) -> None:
        def draw(canvas: Canvas) -> None:
            canvas.setStrokeColor(HexColor(color))
            canvas.setLineWidth(width)
            canvas.line(x1, self.height - y1, x2, self.height - y2)

        self._operations.append(draw)

    def stamp(self, x: float, y: float, value: str, angle: float, color: str) -> None:
        def draw(canvas: Canvas) -> None:
            canvas.saveState()
            canvas.translate(x, self.height - y)
            canvas.rotate(angle)
            canvas.setFillAlpha(0.45)
            canvas.setStrokeAlpha(0.45)
            canvas.setStrokeColor(HexColor(color))
            canvas.setFillColor(HexColor(color))
            canvas.setLineWidth(2)
            width = stringWidth(value, "Helvetica-Bold", 24) + 20
            canvas.roundRect(-width / 2, -10, width, 36, 5, fill=0)
            canvas.setFont("Helvetica-Bold", 24)
            canvas.drawCentredString(0, 0, value)
            canvas.restoreState()

        self._operations.append(draw)

    def replay(self, canvas: Canvas) -> None:
        canvas.setPageSize((self.width, self.height))
        for operation in self._operations:
            operation(canvas)
        canvas.showPage()


@dataclass(frozen=True)
class ScannedPage:
    """A page that exists only as a JPEG."""

    jpeg: bytes
    width: float
    height: float

    def replay(self, canvas: Canvas) -> None:
        canvas.setPageSize((self.width, self.height))
        image = ImageReader(io.BytesIO(self.jpeg))
        canvas.drawImage(image, 0, 0, self.width, self.height)
        canvas.showPage()


def write_pdf(pages: list[Page | ScannedPage], *, password: str | None = None) -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pageCompression=1, invariant=1, encrypt=password)
    for page in pages:
        page.replay(canvas)
    canvas.save()
    return buffer.getvalue()


def rasterise(page: Page, dpi: int) -> Image.Image:
    with pypdfium2.PdfDocument(write_pdf([page])) as document:
        return document[0].render(scale=dpi / 72).to_pil().convert("RGB")


@dataclass(frozen=True)
class Column:
    title: str
    width: float
    align: str
    value: Callable[[int, Line], str]


@dataclass(frozen=True)
class TableStyle:
    font: str = "Helvetica"
    bold: str = "Helvetica-Bold"
    size: float = 8.5
    padding: float = 4
    header_fill: str | None = None
    header_color: str = "#111111"
    zebra: str | None = None
    row_lines: str | None = None
    column_lines: str | None = None


@dataclass
class Table:
    """Draws the line items and continues on new pages when `bottom` is reached."""

    columns: list[Column]
    style: TableStyle
    x: float
    bottom: float
    new_page: Callable[[], tuple[Page, float]]
    _row: int = field(default=0, init=False)

    @property
    def width(self) -> float:
        return sum(column.width for column in self.columns)

    def draw(self, page: Page, y: float, lines: list[Line]) -> tuple[Page, float]:
        y = self._header(page, y)
        for index, line in enumerate(lines):
            cells = [self._wrap(column, column.value(index, line)) for column in self.columns]
            height = max(len(cell) for cell in cells) * self._leading + self.style.padding
            if y + height > self.bottom:
                page, y = self.new_page()
                y = self._header(page, y)
            y = self._cells(page, y, height, cells, index)
        return page, y

    @property
    def _leading(self) -> float:
        return self.style.size + 2.5

    def _wrap(self, column: Column, value: str) -> list[str]:
        width = column.width - 2 * self.style.padding
        return simpleSplit(value, self.style.font, self.style.size, width) or [""]

    def _header(self, page: Page, y: float) -> float:
        style = self.style
        height = self._leading + 2 * style.padding
        if style.header_fill:
            page.rect(self.x, y, self.width, height, fill=style.header_fill)
        baseline = y + style.padding + style.size
        self._row_text(
            page, baseline, [[c.title] for c in self.columns], style.bold, style.header_color
        )
        self._rules(page, y, height)
        page.line(self.x, y + height, self.x + self.width, y + height)
        return y + height

    def _cells(
        self, page: Page, y: float, height: float, cells: list[list[str]], index: int
    ) -> float:
        style = self.style
        if style.zebra and index % 2:
            page.rect(self.x, y, self.width, height, fill=style.zebra)
        baseline = y + style.padding / 2 + style.size
        self._row_text(page, baseline, cells, style.font, "#111111")
        self._rules(page, y, height)
        if style.row_lines:
            bottom = y + height
            page.line(self.x, bottom, self.x + self.width, bottom, style.row_lines, 0.4)
        return y + height

    def _row_text(
        self, page: Page, baseline: float, cells: list[list[str]], font: str, color: str
    ) -> None:
        x = self.x
        for column, cell in zip(self.columns, cells, strict=True):
            offset = {
                "left": self.style.padding,
                "right": column.width - self.style.padding,
                "center": column.width / 2,
            }[column.align]
            page.block(
                x + offset, baseline, cell, leading=self._leading,
                font=font, size=self.style.size, align=column.align, color=color,
            )  # fmt: skip
            x += column.width

    def _rules(self, page: Page, y: float, height: float) -> None:
        if not self.style.column_lines:
            return
        x = self.x
        for width in [0, *(column.width for column in self.columns)]:
            x += width
            page.line(x, y, x, y + height, self.style.column_lines, 0.4)
