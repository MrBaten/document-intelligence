"""Cases in which missing or wrong data once looked finished."""

import asyncio
import io
import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from celery.exceptions import TimeLimitExceeded
from openpyxl import Workbook
from sqlalchemy import event

from app.db.models import Document
from app.db.session import SessionLocal, engine
from app.extraction.llm import LlmError
from app.main import app
from app.schemas.pipeline import LlmUsage
from app.validation.service import validate_document
from app.workers import pipeline, tasks
from tests.integration.factories import make_document, make_invoice
from tests.integration.harness import add_document, invoice_lines, pdf


def codes(invoice):
    return {issue.code for issue in invoice.issues}


def open_keys(body):
    return [issue["key"] for issue in body["issues"]]


@pytest.fixture
def no_enqueue(monkeypatch):
    monkeypatch.setattr("app.api.documents.enqueue_document", lambda *a: None)


def test_unreadable_page_sends_the_document_to_review(db, queue):
    document = add_document(db, pdf(*(invoice_lines(f"INV-{n}") for n in (1, 2, 3))))
    pipeline.skip_page(document.id, 1, 2, "This page could not be read in the time allowed.")
    queue.process(document)
    db.refresh(document)
    assert document.status == "needs_review"
    assert any("unreadable_page" in codes(i) for i in document.invoices)


def test_correcting_an_invoice_does_not_complete_a_failed_document(db, queue, client):
    queue.client.failures = {"INV-2": LlmError("llm_credits", "No credit left.")}
    document = add_document(db, pdf(*(invoice_lines(f"INV-{n}") for n in (1, 2, 3))))
    queue.process(document)
    db.refresh(document)
    assert document.status == "failed"
    listed = client.get("/api/v1/invoices", params={"needs_review": False}).json()
    assert listed["total"] == 0
    [first] = document.invoices
    change = {"version": first.version, "customer_name": "Contoso Ltd"}
    assert client.patch(f"/api/v1/invoices/{first.id}", json=change).status_code == 200
    db.expire_all()
    assert (document.status, document.error_code) == ("failed", "llm_credits")


def test_duplicate_is_found_when_the_later_upload_finishes_first(db, queue):
    first = add_document(db, pdf(invoice_lines("INV-9"), invoice_lines("INV-10")))
    later = add_document(db, pdf(invoice_lines("INV-9")))
    queue.process(later)
    db.refresh(later)
    assert later.status == "completed"
    queue.process(first)
    db.expire_all()
    assert later.status == "needs_review"
    assert codes(later.invoices[0]) == {"duplicate_invoice"}
    assert "duplicate_invoice" not in codes(first.invoices[0])


def test_copy_of_a_failed_upload_is_not_a_duplicate(db, queue):
    content = pdf(invoice_lines("INV-1"))
    failed = add_document(db, content)
    pipeline.fail_document(failed.id, 1, LlmError("llm_credits", "No credit left."))
    again = add_document(db, content)
    queue.process(again)
    db.refresh(again)
    assert again.status == "completed"


def test_hand_filled_invoice_survives_a_retry(db, queue, client, no_enqueue):
    queue.client.failures = {
        "INV-2": LlmError("llm_refused", "Refused."),
        "INV-3": LlmError("llm_refused", "Refused."),
    }
    document = add_document(db, pdf(*(invoice_lines(f"INV-{n}") for n in (1, 2, 3))))
    queue.process(document)
    db.refresh(document)
    url = f"/api/v1/documents/{document.id}"
    assert client.get(url).json()["failed_invoices"] == 2
    second = document.invoices[1]
    typed = {"version": second.version, "invoice_number": "INV-2", "total": "120"}
    client.patch(f"/api/v1/invoices/{second.id}", json=typed)
    assert client.get(url).json()["failed_invoices"] == 1

    queue.client.failures = {}
    assert client.post(f"{url}/reprocess").status_code == 202
    db.expire_all()
    queue.process(document)
    db.expire_all()
    assert document.invoices[1].id == second.id
    assert [i.invoice_number for i in document.invoices] == ["INV-1", "INV-2", "INV-3"]


def test_accepting_an_issue_clears_review_until_the_numbers_change(db, queue, client):
    document = add_document(db, pdf(invoice_lines("INV-1", total="130.00")))
    queue.process(document)
    db.refresh(document)
    url = f"/api/v1/invoices/{document.invoices[0].id}"
    before = client.get(url).json()
    accept = {"version": before["version"], "accepted_issues": open_keys(before)}
    body = client.patch(url, json=accept).json()
    assert not body["needs_review"] and all(issue["accepted"] for issue in body["issues"])
    assert body["corrections"][0]["new_value"].endswith("(accepted)")
    db.expire_all()
    assert document.status == "completed"

    body = client.patch(url, json={"version": body["version"], "total": "140"}).json()
    assert body["needs_review"]
    undo = client.patch(url, json={"version": body["version"], "accepted_issues": []}).json()
    assert undo["needs_review"]


def test_saved_comparison_keeps_its_values(db, client, no_enqueue):
    left, right = make_document(db), make_document(db)
    make_invoice(db, left)
    make_invoice(db, right, total=Decimal("999"), tax=None)
    request = {"left_document_id": str(left.id), "right_document_id": str(right.id)}
    created = client.post("/api/v1/reconciliations", json=request).json()
    assert created["items"][0]["not_compared"] == ["tax"]
    url = f"/api/v1/documents/{left.id}/reprocess"
    assert client.post(url).status_code == 409
    assert client.post(url, params={"from_start": True}).status_code == 202
    saved = client.get(f"/api/v1/reconciliations/{created['id']}").json()
    assert saved["counts"] == created["counts"]
    [item] = saved["items"]
    assert item["left"]["total"] == "120"
    assert (item["left_available"], item["right_available"]) == (False, True)


def test_simultaneous_corrections_leave_the_right_status(db, client):
    document = make_document(db, status="needs_review")
    invoices = [
        make_invoice(
            db,
            document,
            n,
            total=Decimal("130"),
            invoice_date=date(2026, 3, n + 1),
            needs_review=True,
        )
        for n in (0, 1)
    ]
    barrier = threading.Barrier(2)

    def correct(invoice_id, version):
        barrier.wait()
        change = {"version": version, "total": "120"}
        assert client.patch(f"/api/v1/invoices/{invoice_id}", json=change).status_code == 200

    threads = [threading.Thread(target=correct, args=(i.id, i.version)) for i in invoices]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    db.expire_all()
    assert not any(invoice.needs_review for invoice in document.invoices)
    assert document.status == "completed"


def test_cost_is_recorded_for_every_call_even_if_the_invoice_fails(db, queue):
    document = add_document(db, pdf(invoice_lines("INV-1")))
    spent = LlmUsage(model="m", prompt_tokens=50, completion_tokens=5, cost_usd=Decimal("0.01"))
    failure = LlmError("llm_unavailable", "Busy.", transient=True, usage=spent)
    queue.client.failures = {"INV-1": failure}
    queue.process(document)
    db.refresh(document)
    assert (document.llm_tokens, document.llm_cost_usd) == (55, Decimal("0.01"))


def test_page_that_hangs_is_skipped_and_other_steps_fail(db, queue):
    document = add_document(db, pdf(invoice_lines("INV-1"), invoice_lines("INV-2")))
    pipeline.start(document.id, 1)
    queue.messages.clear()
    hang = TimeLimitExceeded(1)
    key = str(document.id)
    tasks.read_batch.on_failure(hang, "id", (key, 1, 1, 2), {}, None)
    assert [message[3:] for message in queue.messages] == [(1, 1), (2, 2)]
    queue.messages.popleft()
    tasks.read_batch.on_failure(hang, "id", (key, 1, 1, 1), {}, None)
    queue.run()
    db.refresh(document)
    assert document.status == "needs_review" and document.pages[0].error

    other = add_document(db, pdf(invoice_lines("INV-3")))
    tasks.plan_extraction.on_failure(hang, "id", (str(other.id), 1), {}, None)
    db.refresh(other)
    assert (other.status, other.error_code) == ("failed", "processing_timeout")


def test_stalled_document_is_restarted_a_few_times_then_fails(db, monkeypatch):
    sent = []
    monkeypatch.setattr(tasks, "enqueue_document", lambda *a: sent.append(a))
    document = make_document(db, status="processing")

    def let_time_pass():
        with SessionLocal() as other:
            row = other.get(Document, document.id)
            row.progress_at = datetime.now(UTC) - timedelta(hours=5)
            other.commit()

    tasks.requeue_stalled()
    assert sent == []
    for _ in range(tasks.MAX_RESTARTS + 1):
        let_time_pass()
        tasks.requeue_stalled()
    db.refresh(document)
    assert len(sent) == tasks.MAX_RESTARTS
    assert (document.status, document.error_code) == ("failed", "processing_crashed")


def test_waiting_in_a_busy_queue_does_not_count_as_stalled(db, monkeypatch):
    monkeypatch.setattr(tasks, "enqueue_document", lambda *a: None)
    tasks.redis_client().rpush("cpu", "other work")
    document = make_document(db, status="processing")
    document.progress_at = datetime.now(UTC) - timedelta(hours=5)
    db.commit()
    tasks.requeue_stalled()
    db.refresh(document)
    assert (document.status, document.restarts) == ("processing", 0)


def test_large_document_is_validated_with_few_queries(db):
    document = make_document(db)
    for n in range(60):
        make_invoice(db, document, n)
    db.expire_all()
    queries = []

    def note(connection, cursor, statement, *rest):
        if statement.lstrip().upper().startswith("SELECT"):
            queries.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        validate_document(db, document)
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert len(queries) < 15


def test_spreadsheet_with_two_forms_is_flagged(db, queue):
    book = Workbook()
    for number, total in (("INV-1", 120), ("INV-2", 999)):
        for row in (
            ["Invoice No", number], ["Invoice Date", "2026-03-14"], ["Supplier", "Northwind"],
            ["Currency", "EUR"], ["Total", total], [],
        ):  # fmt: skip
            book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    document = add_document(db, buffer.getvalue(), "xlsx", "forms.xlsx")
    queue.process(document)
    db.refresh(document)
    assert document.status == "needs_review"
    assert "several_invoices" in codes(document.invoices[0])


def test_bad_input_is_refused_cleanly(client, db):
    invoice = make_invoice(db, make_document(db))
    url = f"/api/v1/invoices/{invoice.id}"
    version = invoice.version
    for change in ({"supplier_name": "a\x00b"}, {"line_items": [{"amount": "1e17"}]}):
        assert client.patch(url, json={"version": version, **change}).status_code == 422
    assert client.get("/api/v1/search", params={"q": "a\x00"}).status_code == 422
    page = f"/api/v1/documents/{invoice.document_id}/pages/99999999999"
    assert client.get(page).status_code == 422


def test_upload_body_is_not_read_without_a_session():
    async def receive():
        raise AssertionError("the body was read")

    sent = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http", "method": "POST", "path": "/api/v1/documents", "raw_path": b"",
        "query_string": b"", "headers": [(b"cookie", b"session=forged")], "scheme": "http",
        "server": ("test", 80), "client": ("test", 1), "root_path": "", "http_version": "1.1",
    }  # fmt: skip
    asyncio.run(app(scope, receive, send))
    assert sent[0]["status"] == 401


def test_other_requests_have_a_small_body_limit(anonymous):
    response = anonymous.post("/api/v1/auth/login", content=b"x" * 11_000_000)
    assert response.status_code == 413


def test_logout_ends_the_session_for_copied_cookies(client, anonymous):
    anonymous.cookies.set("session", client.cookies["session"])
    assert anonymous.get("/api/v1/auth/me").status_code == 200
    client.post("/api/v1/auth/logout")
    assert anonymous.get("/api/v1/auth/me").status_code == 401
