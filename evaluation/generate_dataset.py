"""Write the labelled synthetic dataset to evaluation/dataset/synthetic.

The same seed always gives the same files. Every document has its own random stream,
so adding a document does not change the others.
"""

import argparse
import io
import json
import random
import shutil
import zipfile
from collections import Counter
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

from PIL import Image

from synth import degrade, sheets
from synth.companies import DEV, TEST, Company, CompanyPool
from synth.degrade import Degradation
from synth.formats import is_ambiguous
from synth.invoices import Invoice, label, make_invoice, without_fields
from synth.layouts import LAYOUTS, cover_letter, terms_page
from synth.page import Page, ScannedPage, rasterise, write_pdf

DEFAULT_SEED = 20260101
DEFAULT_OUTPUT = Path(__file__).parent / "dataset" / "synthetic"

DEV_LAYOUTS = ["classic", "modern", "letter", "receipt", "ledger", "minimal"]
TEST_LAYOUTS = [
    "classic", "sidebar", "modern", "commercial", "letter", "gst",
    "receipt", "sidebar", "ledger", "commercial", "minimal", "gst",
]  # fmt: skip

ABSENT = {
    "no_number": ["invoice_number"],
    "no_date": ["invoice_date"],
    "no_customer": ["customer_name"],
    "no_supplier": ["supplier_name"],
    "no_currency": ["currency"],
    "no_subtotal": ["subtotal"],
    "no_tax": ["subtotal", "tax"],
    "no_total": ["total"],
    "no_date_or_number": ["invoice_number", "invoice_date"],
}
ERRORS = {
    "line_error": "line_amount_mismatch",
    "subtotal_error": "line_sum_mismatch",
    "total_error": "total_mismatch",
}

# One entry per document. The split is part of the plan, so it cannot move between runs.
PLAN: dict[str, dict[str, list[str]]] = {
    "digital_pdf": {
        "dev": [
            "plain", "plain", "plain", "long", "multi", "no_currency",
            "total_error", "ambiguous_date", "line_error", "duplicate",
        ],
        "test": [
            "plain", "plain", "plain", "plain", "plain", "long", "long", "multi", "multi",
            "no_number", "no_date", "no_currency", "line_error", "subtotal_error",
            "total_error", "ambiguous_date", "ambiguous_date", "duplicate",
            "repeated_inside", "enclosed",
        ],
    },
    "scanned_pdf": {
        "dev": ["plain", "plain", "plain", "no_customer", "long", "multi", "total_error"],
        "test": [
            "plain", "plain", "plain", "plain", "plain", "no_supplier", "no_tax", "long",
            "multi", "multi", "line_error", "ambiguous_date", "two_on_a_page", "duplicate",
        ],
    },
    "mixed_pdf": {
        "dev": ["multi", "long", "enclosed"],
        "test": ["multi", "multi", "long", "long", "enclosed", "total_error_long"],
    },
    "jpg": {
        "dev": ["receipt", "receipt", "plain", "no_number", "subtotal_error"],
        "test": [
            "receipt", "receipt", "receipt", "receipt", "plain", "plain", "plain",
            "no_date", "no_total", "total_error",
        ],
    },
    "png": {
        "dev": ["receipt", "plain"],
        "test": ["receipt", "plain", "plain", "no_subtotal"],
    },
    "tiff": {
        "dev": ["long", "multi", "plain"],
        "test": ["long", "multi", "multi", "plain", "plain", "line_error"],
    },
    "xlsx": {
        "dev": ["register", "register_gaps", "form", "two_sheets"],
        "test": [
            "register", "register_titled", "register_gaps", "register_error",
            "form", "form_offset", "two_sheets", "two_sheets",
        ],
    },
    "xls": {
        "dev": ["register", "form"],
        "test": ["register_titled", "register_duplicate", "form", "form_offset"],
    },
    "csv": {
        "dev": ["register", "semicolon", "flat"],
        "test": [
            "register_gaps", "register_error", "semicolon", "semicolon_latin", "flat", "flat",
        ],
    },
    "invalid": {
        "dev": ["corrupted_pdf", "empty_csv", "png_named_pdf"],
        "test": [
            "encrypted_pdf", "corrupted_pdf_2", "empty_pdf", "zip_named_xlsx",
            "text_named_jpg", "corrupted_tiff",
        ],
    },
}  # fmt: skip

EXTENSIONS = {"digital_pdf": "pdf", "scanned_pdf": "pdf", "mixed_pdf": "pdf", "tiff": "tif"}

# A file counts as handled when it is refused at upload or ends in `failed`.
INVALID_FILES = {
    "corrupted_pdf": ("pdf", "corrupted_file"),
    "corrupted_pdf_2": ("pdf", "corrupted_file"),
    "empty_csv": ("csv", "empty_file"),
    "empty_pdf": ("pdf", "empty_file"),
    "png_named_pdf": ("pdf", "file_type_mismatch"),
    "text_named_jpg": ("jpg", "file_type_mismatch"),
    "zip_named_xlsx": ("xlsx", "unsupported_file_type"),
    "encrypted_pdf": ("pdf", "encrypted_file"),
    "corrupted_tiff": ("tif", "corrupted_file"),
}


@dataclass
class Document:
    content: bytes
    layouts: list[str]
    page_count: int
    invoices: list[dict[str, Any]]
    degradation: list[Degradation | None] = field(default_factory=list)
    expected_failure: str | None = None


@dataclass(frozen=True)
class Placed:
    """An invoice with its pages, before anything is scanned."""

    invoice: Invoice
    layout: str
    pages: list[Page]


@dataclass(frozen=True)
class Context:
    """What a builder needs to know about the document it makes."""

    split: str
    kind: str
    scenario: str
    index: int
    rng: random.Random
    originals: dict[str, Placed]

    @property
    def pool(self) -> CompanyPool:
        return DEV if self.split == "dev" else TEST

    @property
    def duplicate_group(self) -> str:
        return f"{self.kind}-{self.split}"

    def layout(self, offset: int = 0) -> str:
        choices = DEV_LAYOUTS if self.split == "dev" else TEST_LAYOUTS
        start = sorted(PLAN).index(self.kind) * 5
        name = choices[(start + self.index + offset) % len(choices)]
        # A till receipt has no customer, no long tables and no separate net amount.
        if name == "receipt" and self.scenario not in ("plain", "receipt", "multi"):
            return "classic"
        return name


def build_documents(
    seed: int, kinds: Collection[str] = tuple(PLAN)
) -> Iterator[tuple[dict[str, Any], bytes]]:
    """Yield the label entry and the bytes of every planned document of these kinds."""
    for kind in kinds:
        splits = PLAN[kind]
        for split, scenarios in splits.items():
            originals: dict[str, Placed] = {}
            for index, scenario in enumerate(scenarios):
                name = f"{kind}-{split}-{index + 1:02}"
                rng = random.Random(f"{seed}:{name}")
                context = Context(split, kind, scenario, index, rng, originals)
                document = BUILDERS[kind](context)
                extension = EXTENSIONS.get(kind, kind)
                if document.expected_failure:
                    extension = INVALID_FILES[scenario][0]
                entry = {
                    "id": name,
                    "file": f"{split}/{name}.{extension}",
                    "split": split,
                    "type": kind,
                    "scenario": scenario,
                    "layouts": document.layouts,
                    "page_count": document.page_count,
                    "degradation": [d.as_label() if d else None for d in document.degradation],
                    "expected_failure": document.expected_failure,
                    "invoices": document.invoices,
                }
                yield entry, document.content


def place(invoice: Invoice, layout: str) -> Placed:
    return Placed(invoice, layout, LAYOUTS[layout](invoice))


def make_placed(context: Context, *, offset: int = 0, scenario: str | None = None) -> Placed:
    """One invoice for the scenario, on the layout whose turn it is."""
    scenario = scenario or context.scenario
    layout = "receipt" if scenario == "receipt" else context.layout(offset)
    is_receipt = layout == "receipt"
    supplier = _supplier_for(layout, context)
    lines = {"long": (24, 40), "total_error_long": (30, 40), "multi": (1, 12)}.get(
        scenario, (2, 7) if is_receipt else (1, 9)
    )
    invoice = make_invoice(
        context.pool,
        context.rng,
        lines=lines,
        supplier=supplier,
        receipt=is_receipt,
        absent=ABSENT.get(scenario),
        error=ERRORS.get(scenario.removesuffix("_long")),
        ambiguous_date=scenario == "ambiguous_date",
    )
    if context.kind != "digital_pdf" and not is_receipt and context.rng.random() < 0.2:
        invoice = replace(invoice, paid_stamp=True)
    return place(invoice, layout)


def _supplier_for(layout: str, context: Context) -> Company | None:
    if layout == "receipt":
        return None
    indian = [c for c in context.pool.suppliers if c.country == "IN"]
    others = [c for c in context.pool.suppliers if c.country != "IN"]
    return context.rng.choice(indian if layout == "gst" else others)


def paper_documents(context: Context) -> tuple[list[Placed], list[Page], list[tuple[int, int]]]:
    """Invoices, all pages in order, and the page range of each invoice."""
    scenario = context.scenario
    before: list[Page] = []
    after: list[Page] = []
    if scenario in ("multi", "repeated_inside"):
        count = context.rng.randint(3, 5)
        placed = [make_placed(context, offset=i, scenario="multi") for i in range(count)]
        if scenario == "repeated_inside":
            invoice = replace(
                placed[0].invoice, duplicate_group=context.duplicate_group + "-inside"
            )
            repeated = replace(placed[0], invoice=invoice)
            placed = [repeated, *placed[1:], repeated]
    elif scenario == "duplicate":
        placed = [_duplicate_of(context)]
    else:
        placed = [make_placed(context)]
    if scenario == "enclosed":
        before, after = [cover_letter(placed[0].invoice)], [terms_page(placed[0].invoice)]
    if scenario == "plain" and not context.originals:
        if "duplicate" in PLAN[context.kind][context.split]:
            invoice = replace(placed[0].invoice, duplicate_group=context.duplicate_group)
            placed = [replace(placed[0], invoice=invoice)]
        context.originals["plain"] = placed[0]
    pages, ranges = list(before), []
    for item in placed:
        ranges.append((len(pages) + 1, len(pages) + len(item.pages)))
        pages += item.pages
    return placed, [*pages, *after], ranges


def _duplicate_of(context: Context) -> Placed:
    """The first plain invoice of the same kind and split, sent again on a new layout."""
    original = context.originals["plain"]
    options = [n for n in ("classic", "minimal", "letter") if n != original.layout]
    return place(original.invoice, context.rng.choice(options))


def _document(
    content: bytes,
    placed: list[Placed],
    ranges: list[tuple[int, int]],
    page_count: int,
    degradation: list[Degradation | None],
) -> Document:
    return Document(
        content=content,
        layouts=[item.layout for item in placed],
        page_count=page_count,
        invoices=[label(p.invoice, *r) for p, r in zip(placed, ranges, strict=True)],
        degradation=degradation,
    )


def digital_pdf(context: Context) -> Document:
    placed, pages, ranges = paper_documents(context)
    return _document(write_pdf(pages), placed, ranges, len(pages), [None] * len(pages))


def scan(
    page: Page, context: Context, severity: int, *, rotation: int = 0
) -> tuple[ScannedPage, Degradation]:
    settings = degrade.pick("scan", severity, context.rng, rotation=rotation)
    image = degrade.apply(rasterise(page, settings.dpi), settings, context.rng)
    width, height = page.width, page.height
    if rotation in (90, 270):
        width, height = height, width
    return ScannedPage(degrade.to_jpeg(image, settings.jpeg_quality), width, height), settings


def scanned_pdf(context: Context) -> Document:
    severity = 1 + context.index % 3
    # Every fifth scan was fed in sideways or upside down.
    rotation = context.rng.choice([90, 180, 270]) if context.index % 5 == 3 else 0
    if context.scenario == "two_on_a_page":
        placed, pages = _two_receipts(context)
        ranges = [(1, 1), (1, 1)]
    else:
        placed, pages, ranges = paper_documents(context)
    scans = [scan(page, context, severity, rotation=rotation) for page in pages]
    content = write_pdf([page for page, _ in scans])
    return _document(content, placed, ranges, len(pages), [settings for _, settings in scans])


def _two_receipts(context: Context) -> tuple[list[Placed], list[Page]]:
    placed = [make_placed(context, scenario="receipt") for _ in range(2)]
    sheet = _SideBySide([item.pages[0] for item in placed])
    return placed, [sheet]


class _SideBySide(Page):
    """Receipts copied next to each other on one A4 sheet."""

    def __init__(self, parts: list[Page]) -> None:
        super().__init__(595.0, 842.0)
        self._parts = parts

    def replay(self, canvas) -> None:
        canvas.setPageSize((self.width, self.height))
        for x, part in zip((40, 320), self._parts, strict=True):
            canvas.saveState()
            canvas.translate(x, self.height - part.height - 50)
            for operation in part._operations:
                operation(canvas)
            canvas.restoreState()
        canvas.showPage()


def mixed_pdf(context: Context) -> Document:
    """Digital and scanned pages alternate, sometimes inside one invoice."""
    placed, pages, ranges = paper_documents(context)
    result: list[Page | ScannedPage] = []
    settings: list[Degradation | None] = []
    for number, page in enumerate(pages):
        if number % 2 == context.index % 2:
            result.append(page)
            settings.append(None)
        else:
            scanned, used = scan(page, context, 1 + (context.index + number) % 2)
            result.append(scanned)
            settings.append(used)
    return _document(write_pdf(result), placed, ranges, len(pages), settings)


def photo(context: Context) -> Document:
    placed, pages, ranges = paper_documents(context)
    severity = 1 + context.index % 3
    rotation = context.rng.choice([90, 270]) if context.index % 5 == 4 else 0
    settings = degrade.pick("photo", severity, context.rng, rotation=rotation)
    if len(pages) != 1:
        raise ValueError("a photo shows exactly one page")
    # Receipts are small, so a phone camera covers them with more pixels per inch.
    dpi = settings.dpi * 2 if placed[0].layout == "receipt" else settings.dpi
    settings = replace(settings, dpi=dpi)
    image = degrade.apply(rasterise(pages[0], dpi), settings, context.rng)
    if context.kind == "png":
        buffer = io.BytesIO()
        image.quantize(64, method=Image.Quantize.FASTOCTREE).save(buffer, "PNG", optimize=True)
        content = buffer.getvalue()
    else:
        content = degrade.to_jpeg(image, settings.jpeg_quality)
    return _document(content, placed, ranges, 1, [settings])


def tiff(context: Context) -> Document:
    """Multi-frame files: grey scans, and black and white ones like a fax."""
    placed, pages, ranges = paper_documents(context)
    is_fax = context.index % 2 == 1
    severity = 1 if is_fax else 1 + context.index % 3
    frames, settings = [], []
    for page in pages:
        used = replace(
            degrade.pick("scan", severity, context.rng), kind="fax" if is_fax else "scan"
        )
        used = replace(used, dpi=200, noise=0.0, shadow=0.0) if is_fax else used
        frame = degrade.apply(rasterise(page, used.dpi), used, context.rng)
        frames.append(
            frame.point(lambda v: 255 if v > 150 else 0).convert("1") if is_fax else frame
        )
        settings.append(used)
    buffer = io.BytesIO()
    options = (
        {"compression": "group4"}
        if is_fax
        else {"compression": "jpeg", "quality": settings[0].jpeg_quality}
    )
    dpi = (settings[0].dpi, settings[0].dpi)
    frames[0].save(buffer, "TIFF", save_all=True, append_images=frames[1:], dpi=dpi, **options)
    return _document(buffer.getvalue(), placed, ranges, len(pages), settings)


FULL_COLUMNS = [
    "invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
    "subtotal", "tax", "total",
]  # fmt: skip


def spreadsheet(context: Context) -> Document:
    if context.scenario.startswith("form"):
        return _form_document(context)
    if context.scenario == "two_sheets":
        return _two_sheet_document(context)
    return _register_document(context)


def _sheet_invoices(context: Context, count: int, **options: Any) -> list[Invoice]:
    result: list[Invoice] = []
    numbers: set[str | None] = set()
    while len(result) < count:
        invoice = make_invoice(context.pool, context.rng, plain_totals=True, **options)
        if invoice.invoice_number not in numbers:
            numbers.add(invoice.invoice_number)
            result.append(invoice)
    return result


def _sheet_format(context: Context, invoices: list[Invoice]) -> sheets.SheetFormat:
    if context.kind == "csv":
        if context.scenario.startswith("semicolon"):
            return sheets.SheetFormat("dmy_dot", "eu")
        return sheets.SheetFormat("iso", "plain")
    return sheets.SheetFormat(context.rng.choice(sorted(sheets.EXCEL_DATE_FORMATS)), "en")


def _register_document(context: Context) -> Document:
    rng, scenario = context.rng, context.scenario
    invoices = _sheet_invoices(context, rng.randint(6, 14))
    style = _sheet_format(context, invoices)
    if context.kind == "csv" and style.date_format != "iso":
        invoices = [_clear_date(invoice, style.date_format) for invoice in invoices]
    columns = list(FULL_COLUMNS)
    if scenario == "register_titled":
        # A sales register: the title and the columns never name the seller.
        columns.remove("supplier_name")
        invoices = _same_currency(context, invoices)
    if scenario == "register_gaps":
        columns.remove("customer_name")
        gaps = [["invoice_number"], ["invoice_date"], ["currency"], ["total"]]
        for position, names in zip(rng.sample(range(len(invoices)), 4), gaps, strict=True):
            invoices[position] = without_fields(invoices[position], names)
    if scenario == "register_error":
        for position in rng.sample(range(len(invoices)), 2):
            invoices[position] = make_invoice(
                context.pool, rng, plain_totals=True, error="total_mismatch"
            )
    if scenario == "register_duplicate":
        first, last = rng.sample(range(len(invoices)), 2)
        group = context.duplicate_group + "-row"
        invoices[first] = replace(invoices[first], duplicate_group=group)
        invoices[last] = invoices[first]
    titled = scenario == "register_titled"
    table = sheets.register(
        invoices,
        sheets.headers_for(context.split == "dev", rng),
        [c for c in columns if not (titled and c == "currency")],
        title="Sales register, first half year" if titled else None,
        totals_row=titled,
        extras=rng.random() < 0.5,
        currency_in_header=titled,
    )
    return _sheet_document(context, [("Register", table.grid)], table.invoices, style, "register")


def _same_currency(context: Context, invoices: list[Invoice]) -> list[Invoice]:
    supplier = context.rng.choice(context.pool.suppliers)
    return _sheet_invoices(context, len(invoices), supplier=supplier)


def _clear_date(invoice: Invoice, date_format: str) -> Invoice:
    """In a text file nothing else tells 03.04. from 04.03., so keep to clear dates."""
    issued = invoice.invoice_date
    if issued and is_ambiguous(issued, date_format):
        return replace(invoice, invoice_date=date(issued.year, issued.month, issued.day + 15))
    return invoice


def _form_document(context: Context) -> Document:
    invoice = _sheet_invoices(context, 1, lines=(2, 12))[0]
    style = _sheet_format(context, [invoice])
    grid = sheets.form(invoice, offset=context.scenario == "form_offset")
    return _sheet_document(context, [("Invoice", grid)], [invoice], style, "form")


def _two_sheet_document(context: Context) -> Document:
    is_dev = context.split == "dev"
    invoices = _sheet_invoices(context, context.rng.randint(4, 8), lines=(1, 6))
    headers = sheets.headers_for(is_dev, context.rng)
    table = sheets.register(invoices, headers, FULL_COLUMNS)
    kept = [
        replace(seen, lines=invoice.lines)
        for seen, invoice in zip(table.invoices, invoices, strict=True)
    ]
    lines = sheets.line_table(invoices, headers["invoice_number"], is_dev)
    names = ("Invoices", "Line Items") if is_dev else ("Documents", "Positions")
    style = _sheet_format(context, invoices)
    return _sheet_document(
        context, [(names[0], table.grid), (names[1], lines)], kept, style, "two_sheets"
    )


def _sheet_document(
    context: Context,
    grids: list[tuple[str, sheets.Grid]],
    invoices: list[Invoice],
    style: sheets.SheetFormat,
    layout: str,
) -> Document:
    if context.kind == "xlsx":
        content = sheets.write_xlsx(grids, style)
    elif context.kind == "xls":
        content = sheets.write_xls(grids, style)
    else:
        semicolon = context.scenario.startswith("semicolon")
        latin = context.scenario == "semicolon_latin"
        content = sheets.write_csv(
            grids[0][1],
            style,
            delimiter=";" if semicolon else ",",
            encoding="cp1252" if latin else "utf-8-sig" if semicolon else "utf-8",
        )
    shown = [replace(i, style=replace(i.style, date_format="iso")) for i in invoices]
    return Document(
        content=content,
        layouts=[layout],
        page_count=len(grids),
        invoices=[label(i, 1, len(grids), with_printed=False) for i in shown],
    )


def csv_file(context: Context) -> Document:
    if context.scenario != "flat":
        return _register_document(context)
    invoices = _sheet_invoices(context, context.rng.randint(4, 8), lines=(1, 5))
    headers = sheets.headers_for(context.split == "dev", context.rng)
    grid = sheets.flat_export(invoices, headers)
    return _sheet_document(context, [("", grid)], invoices, sheets.SheetFormat(), "flat")


def invalid(context: Context) -> Document:
    scenario, rng = context.scenario, context.rng
    sample = LAYOUTS["classic"](make_invoice(context.pool, rng))
    picture = io.BytesIO()
    rasterise(sample[0], 60).convert("L").save(picture, "PNG")
    if scenario == "encrypted_pdf":
        content = write_pdf(sample, password="not-in-the-labels")  # noqa: S106
    elif scenario == "corrupted_pdf":
        content = b"%PDF-1.4\n" + rng.randbytes(4000)
    elif scenario == "corrupted_pdf_2":
        # Only the start of a download: no page tree and no cross-reference table.
        content = write_pdf(sample)[:350]
    elif scenario == "png_named_pdf":
        content = picture.getvalue()
    elif scenario == "text_named_jpg":
        content = b"This is a plain text note, not a photo.\n" * 20
    elif scenario == "zip_named_xlsx":
        content = _zip_without_workbook()
    elif scenario == "corrupted_tiff":
        content = b"II*\x00\x08\x00\x00\x00" + rng.randbytes(2000)
    elif scenario == "empty_csv":
        content = b"\r\n,,,\r\n\r\n"
    else:
        content = b""
    return Document(content, [], 0, [], expected_failure=INVALID_FILES[scenario][1])


def _zip_without_workbook() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo("notes.txt", sheets.FIXED_TIME), "Not a workbook.")
    return buffer.getvalue()


BUILDERS: dict[str, Callable[[Context], Document]] = {
    "digital_pdf": digital_pdf,
    "scanned_pdf": scanned_pdf,
    "mixed_pdf": mixed_pdf,
    "jpg": photo,
    "png": photo,
    "tiff": tiff,
    "xlsx": spreadsheet,
    "xls": spreadsheet,
    "csv": csv_file,
    "invalid": invalid,
}


def write_dataset(output: Path, seed: int) -> list[dict[str, Any]]:
    entries = []
    for split in ("dev", "test"):
        shutil.rmtree(output / split, ignore_errors=True)
        (output / split).mkdir(parents=True)
    for entry, content in build_documents(seed):
        (output / entry["file"]).write_bytes(content)
        entries.append(entry)
    labels = {"seed": seed, "documents": entries}
    text = json.dumps(labels, indent=1, ensure_ascii=False)
    (output / "labels.json").write_text(text + "\n", encoding="utf-8")
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    arguments = parser.parse_args()
    entries = write_dataset(arguments.output, arguments.seed)
    size = sum(p.stat().st_size for p in arguments.output.rglob("*") if p.is_file())
    print(f"{len(entries)} documents, {sum(len(e['invoices']) for e in entries)} invoices")
    for (kind, split), count in sorted(Counter((e["type"], e["split"]) for e in entries).items()):
        print(f"  {kind:<12} {split:<5} {count}")
    print(f"{size / 1e6:.1f} MB in {arguments.output}")


if __name__ == "__main__":
    main()
