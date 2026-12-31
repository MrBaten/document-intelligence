import csv
import io
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import event

from app.db.session import engine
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


def neighbours(client, invoice_id):
    response = client.get(f"{URL}/{invoice_id}/neighbours")
    assert response.status_code == 200, response.text
    return response.json()


def test_neighbours_follow_the_review_list(client, db):
    start = datetime(2026, 3, 1, tzinfo=UTC)
    everything = []
    # Two documents share each time, and the positions are not stored in order.
    for number in range(8):
        document = make_document(db, created_at=start + timedelta(hours=number // 2))
        for position in (2, 0, 3, 1)[: number % 4 + 1]:
            waiting = (number + position) % 3 != 0
            everything.append(make_invoice(db, document, position, needs_review=waiting).id)
    page = client.get(URL, params={"needs_review": True, "limit": 200}).json()
    ids = [item["id"] for item in page["items"]]
    assert 10 < len(ids) == page["total"] < len(everything)

    for index, invoice_id in enumerate(ids):
        assert neighbours(client, invoice_id) == {
            "previous": ids[index - 1] if index > 0 else None,
            "next": ids[index + 1] if index + 1 < len(ids) else None,
            "position": index + 1,
            "total": len(ids),
        }
    outside = {"previous": None, "next": ids[0], "position": None, "total": len(ids)}
    for invoice_id in {str(found) for found in everything} - set(ids) | {str(uuid4())}:
        assert neighbours(client, invoice_id) == outside


def test_neighbours_in_an_empty_or_single_review_list(client, db):
    document = make_document(db)
    approved = make_invoice(db, document, 0)
    nothing = {"previous": None, "next": None, "position": None, "total": 0}
    assert neighbours(client, approved.id) == nothing
    only = make_invoice(db, document, 1, needs_review=True)
    assert neighbours(client, only.id) == {**nothing, "position": 1, "total": 1}


def test_neighbours_need_a_session(anonymous):
    assert anonymous.get(f"{URL}/{uuid4()}/neighbours").status_code == 401


def test_export_neutralises_formulas_but_keeps_negative_amounts(client, db):
    make_invoice(
        db, make_document(db), supplier_name='=HYPERLINK("http://x")', total=Decimal("-12.50")
    )
    response = client.get(f"{URL}/export")
    [row] = csv.DictReader(io.StringIO(response.text))
    assert row["supplier_name"].startswith("'=")
    assert row["total"] == "-12.5"


def test_export_does_not_load_the_extraction(client, db):
    make_invoice(db, make_document(db))
    statements = []

    def record(connection, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get(f"{URL}/export")
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.text.splitlines() == [
        "document,invoice_number,invoice_date,supplier_name,customer_name,currency,"
        "subtotal,tax,discount,shipping,total,needs_review",
        "invoice.pdf,INV-1,2026-03-14,Northwind Traders,Contoso,EUR,100,20,,,120,False",
    ]
    [export] = [statement for statement in statements if "FROM invoices" in statement]
    assert "extraction" not in export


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
