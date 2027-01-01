"""The labels must describe what is printed, and the split must not leak."""

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl
import pypdfium2
import pytest
import xlrd
from PIL import Image, ImageChops, ImageSequence, ImageStat

import generate_dataset
import generate_large_pdf
from synth import degrade
from synth.formats import MONTHS

DATASET = generate_dataset.DEFAULT_OUTPUT
AMOUNTS = ["subtotal", "tax", "discount", "shipping", "total"]


@pytest.fixture(scope="module")
def documents() -> list[dict[str, Any]]:
    return json.loads((DATASET / "labels.json").read_text(encoding="utf-8"))["documents"]


@pytest.fixture(scope="module")
def unscanned_text() -> dict[str, str]:
    """The text of every scanned PDF, from building it again and leaving out the scan."""

    def keep_digital(page, context, severity, *, rotation=0):
        return page, degrade.pick("scan", severity, context.rng, rotation=rotation)

    seed = json.loads((DATASET / "labels.json").read_text(encoding="utf-8"))["seed"]
    texts = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(generate_dataset, "scan", keep_digital)
        for entry, content in generate_dataset.build_documents(seed, kinds=("scanned_pdf",)):
            with pypdfium2.PdfDocument(content) as pdf:
                texts[entry["id"]] = "\n".join(p.get_textpage().get_text_bounded() for p in pdf)
    return texts


def of_type(documents: list[dict[str, Any]], *kinds: str) -> list[dict[str, Any]]:
    return [d for d in documents if d["type"] in kinds]


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def read_amount(text: str) -> Decimal:
    """Parse a printed amount without knowing its format: the last separator is the point."""
    digits = re.sub(r"[^\d.,']", "", text.replace("Rs.", ""))
    match = re.fullmatch(r"([\d.,']*?)(?:[.,](\d{2}))?", digits)
    assert match, text
    return Decimal(re.sub(r"\D", "", match[1]) + "." + (match[2] or "0"))


def read_dates(text: str) -> set[date]:
    """Every calendar date that the printed text can mean."""
    if match := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", text):
        return {date(*map(int, match.groups()))}
    if match := re.fullmatch(r"(\d\d)[./-](\d\d)[./-](\d{4})", text):
        first, second, year = map(int, match.groups())
        options = [(first, second), (second, first)]
        return {date(year, month, day) for day, month in options if month <= 12}
    words = re.findall(r"[A-Za-z]+|\d+", text)
    month = next(MONTHS.index(m) + 1 for m in MONTHS for w in words if m[:3] == w[:3])
    day, year = (int(w) for w in words if w.isdigit())
    return {date(year if year > 99 else 2000 + year, month, day)}


def digital_page_text(documents: list[dict[str, Any]]) -> Iterator[tuple[dict[str, Any], str]]:
    """Labelled invoices whose pages all have a text layer, with that text."""
    for document in of_type(documents, "digital_pdf", "mixed_pdf"):
        with pypdfium2.PdfDocument(DATASET / document["file"]) as pdf:
            assert len(pdf) == document["page_count"]
            for label in document["invoices"]:
                pages = range(label["page_start"] - 1, label["page_end"])
                if any(document["degradation"][page] for page in pages):
                    continue
                yield label, "\n".join(pdf[p].get_textpage().get_text_bounded() for p in pages)


def test_digital_pages_contain_every_labelled_value(documents):
    checked = 0
    for label, text in digital_page_text(documents):
        page = squash(text)
        for name, printed in label["printed"].items():
            assert (label[name] is None) == (printed is None), name
            if printed is not None:
                assert squash(printed) in page, (name, printed)
        for line in label["line_items"]:
            for word in line["description"].split():
                assert word in page
        checked += 1
    assert checked > 45


def test_scanned_pages_contain_every_labelled_value(documents, unscanned_text):
    for document in of_type(documents, "scanned_pdf"):
        text = squash(unscanned_text[document["id"]])
        for label in document["invoices"]:
            for name, printed in label["printed"].items():
                assert printed is None or squash(printed) in text, (document["id"], name)
            for line in label["line_items"]:
                assert all(word in text for word in line["description"].split())


def test_an_absent_supplier_is_not_named_elsewhere_on_the_page(documents, unscanned_text):
    """A null label is only fair if the page gives no other hint, such as a mailbox name."""
    suppliers = {i["supplier_name"] for d in documents for i in d["invoices"] if i["supplier_name"]}
    for document in documents:
        if document["scenario"] != "no_supplier":
            continue
        text = squash(unscanned_text[document["id"]]).casefold()
        for supplier in suppliers:
            assert squash(supplier).casefold() not in text
            assert supplier.split()[0].casefold() + ".example" not in text


def test_printed_text_means_the_labelled_value(documents):
    for document in documents:
        for label in document["invoices"]:
            printed = label["printed"]
            if printed is None:
                continue
            for name in AMOUNTS:
                if label[name] is not None:
                    assert read_amount(printed[name]) == Decimal(label[name])
            if label["invoice_date"]:
                readings = {day.isoformat() for day in read_dates(printed["invoice_date"])}
                assert readings == set(label["acceptable_dates"]), printed["invoice_date"]


def _sheet_rows(document: dict[str, Any]) -> list[list[Any]]:
    path = DATASET / document["file"]
    if document["type"] == "xlsx":
        book = openpyxl.load_workbook(path)
        return [list(row) for sheet in book for row in sheet.iter_rows(values_only=True)]
    if document["type"] == "xls":
        book = xlrd.open_workbook(path)
        return [
            [
                xlrd.xldate_as_datetime(c.value, book.datemode) if c.ctype == 3 else c.value
                for c in sheet.row(number)
            ]
            for sheet in book.sheets()
            for number in range(sheet.nrows)
        ]
    raw = path.read_bytes()
    is_latin = document["scenario"] == "semicolon_latin"
    text = raw.decode("cp1252" if is_latin else "utf-8-sig")
    delimiter = ";" if document["scenario"].startswith("semicolon") else ","
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def _cell_values(document: dict[str, Any]) -> set[Any]:
    found: set[Any] = set()
    for row in _sheet_rows(document):
        for cell in row:
            if isinstance(cell, datetime):
                found.add(cell.date().isoformat())
            elif isinstance(cell, int | float):
                found.add(round(Decimal(str(cell)), 2))
            elif cell:
                found.add(str(cell))
                if document["type"] == "csv":
                    if re.fullmatch(r"-?[\d.]*\d,\d\d", cell) or re.fullmatch(r"-?\d+\.\d\d", cell):
                        found.add(round(read_amount(cell), 2))
                    if re.fullmatch(r"\d\d\.\d\d\.\d{4}", cell):
                        found |= {day.isoformat() for day in read_dates(cell)}
    return found


def test_spreadsheet_cells_contain_every_labelled_value(documents):
    for document in of_type(documents, "xlsx", "xls", "csv"):
        cells = _cell_values(document)
        for label in document["invoices"]:
            for name in ["invoice_number", "invoice_date", "supplier_name", "customer_name"]:
                assert label[name] is None or label[name] in cells, (document["id"], name)
            for name in AMOUNTS:
                if label[name] is not None:
                    value = round(Decimal(label[name]), 2)
                    assert value in cells or -value in cells, (document["id"], name)
            for line in label["line_items"]:
                assert line["description"] in cells
                assert round(Decimal(line["amount"]), 2) in cells


def test_arithmetic_issues_are_labelled_exactly_where_the_numbers_disagree(documents):
    arithmetic = {"line_amount_mismatch", "line_sum_mismatch", "total_mismatch"}
    planted = 0
    for document in documents:
        for label in document["invoices"]:
            value = {n: Decimal(label[n]) if label[n] is not None else None for n in AMOUNTS}
            lines = [
                {k: Decimal(line[k]) if line[k] is not None else None for k in list(line)[1:]}
                for line in label["line_items"]
            ]
            actual = set()
            unit = Decimal(1) if label["currency"] == "JPY" else Decimal("0.01")
            for line in lines:
                if line["quantity"] is None:
                    continue
                if abs(line["quantity"] * line["unit_price"] - line["amount"]) > unit / 2:
                    actual.add("line_amount_mismatch")
            total_of_lines = sum(line["amount"] for line in lines)
            if lines and value["subtotal"] not in (None, total_of_lines):
                actual.add("line_sum_mismatch")
            base = total_of_lines if value["subtotal"] is None else value["subtotal"]
            if value["total"] is not None and (lines or value["subtotal"] is not None):
                net = base - (value["discount"] or 0) + (value["shipping"] or 0)
                accepted = {net + (value["tax"] or 0)}
                if value["subtotal"] is None:
                    # Till prices already contain the tax that is shown.
                    accepted.add(net)
                if value["total"] not in accepted:
                    actual.add("total_mismatch")
            labelled = {i["code"] for i in label["expected_issues"]} & arithmetic
            assert labelled == actual, document["id"]
            planted += len(actual)
    assert planted >= 12


def test_missing_and_ambiguous_issues_follow_from_the_labels(documents):
    reported = {
        "invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
        "subtotal", "tax", "total",
    }  # fmt: skip
    for document in documents:
        for label in document["invoices"]:
            issues = label["expected_issues"]
            missing = {i["field"] for i in issues if i["code"] == "missing_field"}
            assert missing == {name for name in reported if label[name] is None}
            is_ambiguous = any(i["code"] == "date_ambiguous" for i in issues)
            assert is_ambiguous == (len(label["acceptable_dates"]) == 2)


def test_duplicate_groups_repeat_supplier_and_number_and_nothing_else_does(documents):
    groups = defaultdict(set)
    sizes = defaultdict(int)
    owners = defaultdict(set)
    for document in documents:
        for index, label in enumerate(document["invoices"]):
            key = (label["supplier_name"], label["invoice_number"])
            if label["duplicate_group"]:
                groups[label["duplicate_group"]].add(key)
                sizes[label["duplicate_group"]] += 1
                assert label["duplicate_group"].split("-")[1] == document["split"]
            if None not in key:
                owners[key].add(label["duplicate_group"] or f"{document['id']}#{index}")
    assert len(groups) >= 5
    assert all(len(keys) == 1 for keys in groups.values())
    assert set(sizes.values()) == {2}
    assert all(len(owner) == 1 for owner in owners.values())


def test_split_does_not_leak(documents):
    def collect(split: str, name: str) -> set[str]:
        chosen = [d for d in documents if d["split"] == split]
        if name == "layouts":
            return {layout for d in chosen for layout in d["layouts"]}
        return {i[name] for d in chosen for i in d["invoices"] if i[name]}

    for name in ("supplier_name", "customer_name"):
        assert not collect("dev", name) & collect("test", name)
    assert {"sidebar", "commercial", "gst"} <= collect("test", "layouts")
    assert not {"sidebar", "commercial", "gst"} & collect("dev", "layouts")


def test_split_is_stratified(documents):
    assert len(documents) == 126
    for kind in {d["type"] for d in documents}:
        rows = of_type(documents, kind)
        share = sum(d["split"] == "dev" for d in rows) / len(rows)
        assert 0.3 <= share <= 0.36, kind


def test_files_match_the_labels(documents):
    listed = {d["file"] for d in documents}
    actual = {str(p.relative_to(DATASET)) for s in ("dev", "test") for p in (DATASET / s).iterdir()}
    assert listed == actual
    assert sum((DATASET / f).stat().st_size for f in listed) < 25_000_000
    for document in of_type(documents, "tiff"):
        with Image.open(DATASET / document["file"]) as image:
            assert sum(1 for _ in ImageSequence.Iterator(image)) == document["page_count"]
    for document in documents:
        for label in document["invoices"]:
            assert 1 <= label["page_start"] <= label["page_end"] <= document["page_count"]


def test_scanned_pages_have_no_text_layer(documents):
    for document in of_type(documents, "scanned_pdf", "mixed_pdf"):
        with pypdfium2.PdfDocument(DATASET / document["file"]) as pdf:
            for page, settings in zip(pdf, document["degradation"], strict=True):
                has_text = bool(page.get_textpage().get_text_bounded().strip())
                assert has_text == (settings is None)


def pdf_text(content: bytes) -> list[str] | None:
    """The text of every page, or None for the files that are meant to be unreadable."""
    try:
        with pypdfium2.PdfDocument(content) as pdf:
            return [page.get_textpage().get_text_bounded() for page in pdf]
    except pypdfium2.PdfiumError:
        return None


def same_content(made: bytes, committed: bytes) -> bool:
    """Compression and the rounding of pixels differ a little between processors."""
    if made == committed:
        return True
    if made.startswith(b"PK") and committed.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(made)) as a, zipfile.ZipFile(io.BytesIO(committed)) as b:
            return a.namelist() == b.namelist() and all(
                a.read(n) == b.read(n) for n in a.namelist()
            )
    if made.startswith(b"%PDF") and committed.startswith(b"%PDF"):
        return pdf_text(made) == pdf_text(committed)
    if not (made.startswith(b"\x89PNG") and committed.startswith(b"\x89PNG")):
        return False
    with Image.open(io.BytesIO(made)) as a, Image.open(io.BytesIO(committed)) as b:
        if a.size != b.size or a.mode != b.mode:
            return False
        return max(ImageStat.Stat(ImageChops.difference(a, b)).mean) < 1


def test_the_generator_reproduces_the_committed_files():
    labels = json.loads((DATASET / "labels.json").read_text(encoding="utf-8"))
    committed = {d["id"]: d for d in labels["documents"]}
    kinds = ("digital_pdf", "xlsx", "xls", "csv", "invalid", "png")
    for entry, content in generate_dataset.build_documents(labels["seed"], kinds=kinds):
        assert entry == committed[entry["id"]]
        assert same_content(content, (DATASET / entry["file"]).read_bytes()), entry["id"]


def test_large_pdf_has_the_asked_page_count(tmp_path: Path):
    path = tmp_path / "large.pdf"
    entry = generate_large_pdf.build(path, 23, seed=3)
    with pypdfium2.PdfDocument(path) as pdf:
        assert len(pdf) == entry["page_count"] == len(entry["degradation"]) == 23
        expected_start = 1
        for label in entry["invoices"]:
            assert label["page_start"] == expected_start
            expected_start = label["page_end"] + 1
            if entry["degradation"][label["page_start"] - 1] is None:
                text = pdf[label["page_start"] - 1].get_textpage().get_text_bounded()
                assert label["invoice_number"] in text
    assert expected_start == 24
    numbers = [label["invoice_number"] for label in entry["invoices"]]
    assert len(set(numbers)) == len(numbers)
