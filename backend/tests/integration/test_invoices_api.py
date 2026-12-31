import csv
import io
from decimal import Decimal

from tests.integration.factories import make_document, make_invoice

URL = "/api/v1/invoices"


def test_detail_shows_amounts_as_text_with_their_sources(client, db):
    invoice = make_invoice(db, make_document(db), total=Decimal("1234567890.1234"))
    body = client.get(f"{URL}/{invoice.id}").json()
    assert body["total"] == "1234567890.1234"
    assert body["subtotal"] == "100"
    assert body["sources"]["invoice_number"]["evidence"] == "INV-1"
    assert body["line_items"][0]["description"] == "Steel bolts"


def test_list_filters(client, db):
    document = make_document(db)
    make_invoice(db, document, 0, needs_review=True)
    make_invoice(db, document, 1, supplier_name="Desk Supply", total=Decimal("5"))
    assert client.get(URL, params={"needs_review": True}).json()["total"] == 1
    assert client.get(URL, params={"supplier": "desk"}).json()["total"] == 1
    assert client.get(URL, params={"total_max": "10"}).json()["total"] == 1
    assert client.get(URL, params={"document_id": document.id}).json()["total"] == 2


def test_export_neutralises_formulas_but_keeps_negative_amounts(client, db):
    make_invoice(
        db, make_document(db), supplier_name='=HYPERLINK("http://x")', total=Decimal("-12.50")
    )
    response = client.get(f"{URL}/export")
    [row] = csv.DictReader(io.StringIO(response.text))
    assert row["supplier_name"].startswith("'=")
    assert row["total"] == "-12.5"


def test_comparison_lists_differences_and_missing_invoices(client, db):
    left, right = make_document(db), make_document(db, filename="register.xlsx", file_type="xlsx")
    for position in range(3):
        make_invoice(db, left, position)
    make_invoice(db, right, 0)
    make_invoice(db, right, 1, total=Decimal("999"))
    request = {"left_document_id": str(left.id), "right_document_id": str(right.id)}
    created = client.post("/api/v1/reconciliations", json=request)
    assert created.status_code == 201, created.text
    body = client.get(f"/api/v1/reconciliations/{created.json()['id']}").json()
    assert body == created.json()
    assert body["counts"] == {
        "matched": 1, "mismatched": 1, "missing_left": 0, "missing_right": 1,
    }  # fmt: skip
    assert body["items"][1]["differences"] == {"total": {"left": "120", "right": "999"}}


def test_comparison_needs_two_finished_documents(client, db):
    done, running = make_document(db), make_document(db, status="processing")
    url = "/api/v1/reconciliations"
    same = {"left_document_id": str(done.id), "right_document_id": str(done.id)}
    early = {"left_document_id": str(done.id), "right_document_id": str(running.id)}
    assert client.post(url, json=same).status_code == 422
    assert client.post(url, json=early).status_code == 409


def test_health_and_metrics(client, anonymous, db):
    make_document(db, status="failed")
    assert anonymous.get("/api/v1/health").json() == {"status": "ok"}
    assert client.get("/api/v1/metrics").json()["documents"]["failed"] == 1
