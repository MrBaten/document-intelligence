import io
import re
from collections import deque
from decimal import Decimal

import pytest
from openpyxl import Workbook
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import func, select

from app.core import storage
from app.core.config import get_settings
from app.db.models import Chunk, Document, Invoice, Page
from app.extraction.llm import LlmError
from app.schemas.pipeline import DocumentError, LlmUsage
from app.validation.service import validate_stored
from app.workers import pipeline

LABELS = {
    "invoice_number": r"Invoice No: (\S+)",
    "invoice_date": r"Date: (\S+)",
    "supplier_name": r"Supplier: (.+)",
    "customer_name": r"Customer: (.+)",
    "currency": r"Total: \S+ (\S+)",
    "subtotal": r"Subtotal: (\S+)",
    "tax": r"Tax: (\S+)",
    "total": r"Total: (\S+)",
}


class FakeClient:
    """Answers from the text it is given, as a perfect model would."""

    def __init__(self):
        self.calls = 0
        self.failures = {}

    def complete(self, *, system, user, reply_type, images=()):
        self.calls += 1
        for text, error in self.failures.items():
            if text in user:
                raise error
        page = int(re.search(r'number="(\d+)"', user)[1])
        reply = {}
        for name in reply_type.model_fields:
            if name == "line_items":
                rows = re.findall(r"Item: (.+?) +(\d+) +([\d.]+) +([\d.]+)", user)
                reply[name] = [
                    {
                        "description": d, "quantity": q, "unit_price": u, "amount": a,
                        "evidence": f"Item: {d} {q} {u} {a}", "page": page,
                    }
                    for d, q, u, a in rows
                ]  # fmt: skip
                continue
            found = re.search(LABELS[name], user) if name in LABELS else None
            reply[name] = {
                "value": found[1] if found else None,
                "evidence": found[0] if found else None,
                "page": page if found else None,
            }
        usage = LlmUsage(
            model="test/model", prompt_tokens=100, completion_tokens=20, cost_usd=Decimal("0.001")
        )
        return reply_type.model_validate(reply), usage


class Queue:
    def __init__(self, client):
        self.client = client
        self.messages = deque()
        self.copies = 1
        self.drop = set()

    def send(self, name, document_id, attempt, *args):
        if name not in self.drop:
            self.messages.extend([(name, document_id, attempt, *args)] * self.copies)

    def run(self):
        steps = {
            "read_batch": pipeline.read_batch,
            "plan_extraction": pipeline.plan_extraction,
            "extract_segment": lambda *a: pipeline.extract_segment(*a, self.client),
            "extract_sheets": lambda *a: pipeline.extract_sheets(*a, None),
            "finish_document": pipeline.finish,
        }
        while self.messages:
            name, *args = self.messages.popleft()
            self.attempt(steps[name], *args)

    def attempt(self, step, document_id, attempt, *args):
        try:
            step(document_id, attempt, *args)
        except DocumentError as error:
            pipeline.fail_document(document_id, attempt, error)

    def process(self, document):
        self.attempt(pipeline.start, document.id, document.attempt)
        self.run()


@pytest.fixture
def client_llm():
    return FakeClient()


@pytest.fixture
def queue(tmp_path, monkeypatch, client_llm):
    queue = Queue(client_llm)
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path)
    monkeypatch.setattr(pipeline, "send", queue.send)
    return queue


def invoice_lines(number, total="120.00", supplier="Northwind Traders"):
    return [
        "INVOICE", f"Supplier: {supplier}", "Customer: Contoso Retail", f"Invoice No: {number}",
        "Date: 2026-03-14", "Item: Steel bolts 10 10.00 100.00",
        "Subtotal: 100.00", "Tax: 20.00", f"Total: {total} EUR",
    ]  # fmt: skip


def pdf(*pages):
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for lines in pages:
        for row, line in enumerate(lines):
            canvas.drawString(72, 760 - row * 18, line)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def add_document(db, content, file_type="pdf", filename="a.pdf"):
    name, size, digest = storage.save_upload(io.BytesIO(content))
    document = Document(
        filename=filename, stored_name=name, file_type=file_type, size_bytes=size, sha256=digest
    )
    db.add(document)
    db.commit()
    return document


def count(db, model, document):
    statement = select(func.count()).select_from(model).where(model.document_id == document.id)
    return db.scalar(statement)


def test_good_invoice_completes(db, queue):
    document = add_document(db, pdf(invoice_lines("INV-1")))
    queue.process(document)
    db.refresh(document)
    [invoice] = document.invoices
    assert document.status == "completed", [i.message for i in invoice.issues]
    assert (invoice.invoice_number, invoice.total) == ("INV-1", Decimal("120"))
    assert invoice.line_items[0].amount == Decimal("100")
    assert document.llm_tokens == 120 and document.llm_cost_usd == Decimal("0.001")
    assert document.finished_at >= document.started_at
    assert [e.stage for e in document.events if e.status == "completed"] == [
        "read", "extract", "validate", "index",
    ]  # fmt: skip


def test_wrong_total_goes_to_review(db, queue):
    document = add_document(db, pdf(invoice_lines("INV-1", total="130.00")))
    queue.process(document)
    db.refresh(document)
    assert document.status == "needs_review"
    assert "total_mismatch" in {i.code for i in document.invoices[0].issues}


def test_many_invoices_across_batches_with_every_message_delivered_twice(db, queue, monkeypatch):
    monkeypatch.setattr(get_settings(), "page_batch_size", 3)
    queue.copies = 2
    document = add_document(db, pdf(*(invoice_lines(f"INV-{n}") for n in range(100, 110))))
    queue.process(document)
    db.refresh(document)
    assert document.status in ("completed", "needs_review")
    assert [i.invoice_number for i in document.invoices] == [f"INV-{n}" for n in range(100, 110)]
    assert queue.client.calls == 10
    assert (document.pages_done, count(db, Page, document)) == (10, 10)
    events = [(event.stage, event.status) for event in document.events]
    assert len(events) == len(set(events)) == 8


@pytest.mark.parametrize(
    "lost", ["read_batch", "plan_extraction", "extract_segment", "finish_document"]
)
def test_lost_messages_are_recovered_by_starting_again(db, queue, lost):
    document = add_document(db, pdf(invoice_lines("INV-1"), invoice_lines("INV-2")))
    queue.drop = {lost}
    queue.process(document)
    db.refresh(document)
    assert document.status == "processing"
    queue.drop = set()
    queue.process(document)
    db.refresh(document)
    assert document.finished_at is not None
    assert len(document.invoices) == 2
    assert queue.client.calls == 2


def test_one_failed_invoice_does_not_lose_the_others_and_can_be_retried(
    db, queue, client, monkeypatch
):
    queue.client.failures = {"INV-2": LlmError("llm_invalid_response", "Wrong format twice.")}
    document = add_document(db, pdf(*(invoice_lines(f"INV-{n}") for n in (1, 2, 3))))
    queue.process(document)
    db.refresh(document)
    assert document.status == "needs_review"
    assert [i.code for i in document.invoices[1].issues] == ["extraction_failed"]

    queue.client.failures = {}
    monkeypatch.setattr("app.api.documents.enqueue_document", lambda *a: None)
    calls = queue.client.calls
    assert client.post(f"/api/v1/documents/{document.id}/reprocess").status_code == 202
    db.refresh(document)
    queue.process(document)
    db.expire_all()
    assert [i.invoice_number for i in document.invoices] == ["INV-1", "INV-2", "INV-3"]
    assert queue.client.calls == calls + 1


def test_ai_outage_fails_the_document_and_resume_keeps_finished_work(
    db, queue, client, monkeypatch
):
    queue.client.failures = {"INV-2": LlmError("llm_unavailable", "Busy.", transient=True)}
    document = add_document(db, pdf(invoice_lines("INV-1"), invoice_lines("INV-2")))
    queue.process(document)
    db.refresh(document)
    assert (document.status, document.error_code) == ("failed", "llm_unavailable")

    queue.client.failures = {}
    monkeypatch.setattr("app.api.documents.enqueue_document", lambda *a: None)
    client.post(f"/api/v1/documents/{document.id}/reprocess")
    db.refresh(document)
    queue.process(document)
    db.expire_all()
    assert len(document.invoices) == 2 and document.error_code is None
    assert queue.client.calls == 3


def test_late_messages_from_an_older_run_are_ignored(db, queue):
    document = add_document(db, pdf(invoice_lines("INV-1")))
    document.attempt = 2
    db.commit()
    pipeline.start(document.id, 1)
    pipeline.read_batch(document.id, 1, 1, 1)
    pipeline.fail_document(document.id, 1, DocumentError("x", "x"))
    db.refresh(document)
    assert document.status == "queued" and count(db, Page, document) == 0


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"%PDF-1.7\nbroken", "corrupted_file"),
        (pdf([]), "no_content"),
    ],
)
def test_unusable_documents_fail_with_a_reason(db, queue, content, code):
    document = add_document(db, content)
    queue.process(document)
    db.refresh(document)
    assert (document.status, document.error_code) == ("failed", code)
    assert document.error_message and document.finished_at


def test_spreadsheet_needs_no_model(db, queue):
    book = Workbook()
    book.active.append(["Invoice No", "Date", "Supplier", "Currency", "Subtotal", "Tax", "Total"])
    for n in range(3):
        book.active.append([f"R-{n}", "2026-03-14", "Northwind", "EUR", 100, 20, 120])
    buffer = io.BytesIO()
    book.save(buffer)
    document = add_document(db, buffer.getvalue(), "xlsx", "register.xlsx")
    queue.process(document)
    db.refresh(document)
    assert [i.invoice_number for i in document.invoices] == ["R-0", "R-1", "R-2"]
    assert document.pages_total == 1 and queue.client.calls == 0


def test_duplicates_flag_the_later_copy_only(db, queue):
    first = add_document(db, pdf(invoice_lines("INV-1")), filename="first.pdf")
    queue.process(first)
    again = add_document(db, pdf(["Second copy"], invoice_lines("INV-1")), filename="again.pdf")
    queue.process(again)
    same = add_document(db, storage.stored_path(first.stored_name).read_bytes())
    queue.process(same)
    db.expire_all()

    def codes(document):
        return {i.code for invoice in document.invoices for i in invoice.issues}

    validate_stored(db, first.invoices[0])
    assert not codes(first)
    assert "duplicate_invoice" in codes(again)
    assert "duplicate_file" in codes(same)
    assert same.status == "needs_review"


def test_correction_revalidates_records_history_and_updates_search(db, queue, client):
    document = add_document(db, pdf(invoice_lines("INV-1", total="130.00")))
    queue.process(document)
    db.refresh(document)
    url = f"/api/v1/invoices/{document.invoices[0].id}"
    before = client.get(url).json()
    changes = {"version": before["version"], "total": "120.00", "supplier_name": "Fabrikam Metals"}
    after = client.patch(url, json=changes)
    assert after.status_code == 200, after.text
    body = after.json()
    assert not body["needs_review"], body["issues"]
    assert body["corrected_fields"] == ["supplier_name", "total"]
    assert {(c["field"], c["old_value"], c["new_value"]) for c in body["corrections"]} == {
        ("total", "130", "120"),
        ("supplier_name", "Northwind Traders", "Fabrikam Metals"),
    }
    assert body["sources"]["total"]["evidence"] == before["sources"]["total"]["evidence"]
    assert client.get(f"/api/v1/documents/{document.id}").json()["status"] == "completed"
    hits = client.get("/api/v1/search", params={"q": "fabrikam"}).json()
    assert [h["invoice"]["id"] for h in hits] == [body["id"]]

    stale = client.patch(url, json=changes)
    assert stale.status_code == 409


def test_confirming_an_unchanged_value_clears_its_warning(db, queue, client):
    document = add_document(db, pdf(invoice_lines("INV-1")))
    queue.process(document)
    db.refresh(document)
    invoice = document.invoices[0]
    extraction = dict(invoice.extraction)
    extraction["customer_name"] = {**extraction["customer_name"], "confidence": 0.4}
    invoice.extraction = extraction
    db.commit()
    url = f"/api/v1/invoices/{invoice.id}"
    version = client.get(url).json()["version"]
    touched = client.patch(url, json={"version": version, "currency": "EUR"}).json()
    assert [i["code"] for i in touched["issues"]] == ["low_confidence"]
    confirm = {"version": touched["version"], "customer_name": "Contoso Retail"}
    body = client.patch(url, json=confirm).json()
    assert body["issues"] == [] and not body["needs_review"]
    assert body["corrections"] == []


def test_line_items_can_be_replaced(db, queue, client):
    document = add_document(db, pdf(invoice_lines("INV-1")))
    queue.process(document)
    db.refresh(document)
    url = f"/api/v1/invoices/{document.invoices[0].id}"
    version = client.get(url).json()["version"]
    lines = [{"description": "A", "amount": "60"}, {"description": "B", "amount": "40"}]
    body = client.patch(url, json={"version": version, "line_items": lines}).json()
    assert [line["amount"] for line in body["line_items"]] == ["60", "40"]
    assert not body["needs_review"], body["issues"]


def test_page_text_and_invoice_summary_are_indexed(db, queue):
    document = add_document(db, pdf(invoice_lines("INV-1")))
    queue.process(document)
    assert count(db, Chunk, document) == 2
    assert count(db, Invoice, document) == 1
