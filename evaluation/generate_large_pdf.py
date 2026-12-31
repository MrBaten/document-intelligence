"""Write one long PDF full of invoices, with labels, for the scale test.

The output folder has the same shape as a dataset, so run_eval.py can score it:
    run_eval.py --dataset evaluation/dataset/large --split test
"""

import argparse
import json
import random
from dataclasses import replace
from pathlib import Path
from typing import Any

from reportlab.pdfgen.canvas import Canvas

from synth import degrade
from synth.companies import TEST
from synth.invoices import label, make_invoice
from synth.layouts import LAYOUTS
from synth.page import Page, ScannedPage, rasterise

DEFAULT_OUTPUT = Path(__file__).parent / "dataset" / "large"
LAYOUT_NAMES = ["classic", "sidebar", "modern", "commercial", "letter", "ledger", "minimal"]
SCANNED_SHARE = 0.3


def build(path: Path, page_count: int, seed: int) -> dict[str, Any]:
    """Write the PDF page by page and return its label entry."""
    rng = random.Random(seed)
    canvas = Canvas(str(path), pageCompression=1, invariant=1)
    labels: list[dict[str, Any]] = []
    layouts: list[str] = []
    degradation: list[dict[str, Any] | None] = []
    while len(degradation) < page_count:
        room = page_count - len(degradation)
        layout = rng.choice(LAYOUT_NAMES)
        # Numbers run through the file, so no invoice is a duplicate of another.
        number = f"L{len(labels) + 1:06}"
        is_long = room > 3 and rng.random() < 0.25
        invoice = make_invoice(TEST, rng, lines=(25, 40) if is_long else (1, 9))
        invoice = replace(invoice, invoice_number=number)
        pages = LAYOUTS[layout](invoice)
        first = len(degradation) + 1
        labels.append(label(invoice, first, first + len(pages) - 1))
        layouts.append(layout)
        for page in pages:
            drawn, settings = _maybe_scan(page, rng)
            drawn.replay(canvas)
            degradation.append(settings)
    canvas.save()
    return {
        "id": f"large-{page_count}",
        "file": path.name,
        "split": "test",
        "type": "mixed_pdf",
        "scenario": "large",
        "layouts": layouts,
        "page_count": page_count,
        "degradation": degradation,
        "expected_failure": None,
        "invoices": labels,
    }


def _maybe_scan(page: Page, rng: random.Random) -> tuple[Page | ScannedPage, dict[str, Any] | None]:
    if rng.random() >= SCANNED_SHARE:
        return page, None
    settings = degrade.pick("scan", rng.choice([1, 1, 2]), rng)
    image = degrade.apply(rasterise(page, settings.dpi), settings, rng)
    jpeg = degrade.to_jpeg(image, settings.jpeg_quality)
    return ScannedPage(jpeg, page.width, page.height), settings.as_label()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    arguments = parser.parse_args()
    if arguments.pages < 1:
        parser.error("--pages must be at least 1")
    arguments.output.mkdir(parents=True, exist_ok=True)
    path = arguments.output / f"large-{arguments.pages}.pdf"
    entry = build(path, arguments.pages, arguments.seed)
    labels = {"seed": arguments.seed, "documents": [entry]}
    text = json.dumps(labels, indent=1, ensure_ascii=False)
    (arguments.output / "labels.json").write_text(text + "\n", encoding="utf-8")
    scanned = sum(page is not None for page in entry["degradation"])
    print(
        f"{path}: {entry['page_count']} pages ({scanned} scanned), "
        f"{len(entry['invoices'])} invoices, {path.stat().st_size / 1e6:.1f} MB"
    )


if __name__ == "__main__":
    main()
