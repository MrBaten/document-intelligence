import io

import pytest
from reportlab.pdfgen.canvas import Canvas

from app.core import storage
from app.core.config import get_settings
from app.db.models import Document
from tests.integration.factories import make_document, make_invoice

URL = "/api/v1/documents"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    queued = []
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path)
    monkeypatch.setattr("app.api.documents.enqueue_document", lambda *args: queued.append(args))
    return queued


def pdf_bytes(text="Invoice INV-1") -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(72, 700, text)
    canvas.save()
    return buffer.getvalue()


def test_upload_keeps_good_files_and_explains_rejected_ones(client, db, isolated, tmp_path):
    files = [
        ("files", ("a.pdf", pdf_bytes(), "application/pdf")),
        ("files", ("b.csv", b"invoice,total\nINV-1,10\n", "text/csv")),
        ("files", ("fake.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")),
        ("files", ("empty.csv", b"", "text/csv")),
    ]
    body = client.post(URL, files=files).json()
    assert [d["filename"] for d in body["accepted"]] == ["a.pdf", "b.csv"]
    assert [r["filename"] for r in body["rejected"]] == ["fake.pdf", "empty.csv"]
    assert all(r["message"] for r in body["rejected"])
    assert len(isolated) == 2
    assert sum(p.is_file() for p in tmp_path.rglob("*")) == 2


def test_uploaded_name_never_reaches_the_file_system(client, db, tmp_path):
    files = [("files", ("../../etc/passwd.csv", b"a,b\n1,2\n", "text/csv"))]
    [accepted] = client.post(URL, files=files).json()["accepted"]
    assert accepted["filename"] == "passwd.csv"
    stored = db.get(Document, accepted["id"]).stored_name
    assert storage.stored_path(stored).resolve().is_relative_to(tmp_path.resolve())


def test_file_over_the_limit_is_rejected_and_removed(client, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 100)
    body = client.post(URL, files=[("files", ("a.pdf", pdf_bytes(), "application/pdf"))]).json()
    assert body["rejected"][0]["code"] == "file_too_large"
    assert not any(p.is_file() for p in tmp_path.rglob("*"))


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", URL),
        ("post", URL),
        ("get", "/api/v1/invoices"),
        ("get", "/api/v1/invoices/export"),
        ("get", "/api/v1/search?q=a"),
        ("get", "/api/v1/metrics"),
    ],
)
def test_data_needs_a_login(anonymous, method, path):
    kwargs = {"files": [("files", ("a.csv", b"a,b", "text/csv"))]} if method == "post" else {}
    assert getattr(anonymous, method)(path, **kwargs).status_code == 401


def test_list_filters_and_pages(client, db):
    for n in range(3):
        make_document(db, filename=f"march_{n}.pdf")
    make_document(db, filename="april.pdf", status="failed")
    page = client.get(URL, params={"q": "march_", "limit": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    assert client.get(URL, params={"status": "failed"}).json()["total"] == 1
    assert client.get(URL, params={"q": "%"}).json()["total"] == 0


def test_failed_document_resumes_and_keeps_finished_pages(client, db, isolated):
    document = make_document(db, status="failed", pages=3, error_code="llm_unavailable")
    body = client.post(f"{URL}/{document.id}/reprocess").json()
    assert (body["status"], body["attempt"], body["error_code"]) == ("queued", 2, None)
    assert body["pages_done"] == 3
    assert isolated == [(document.id, 2)]


def test_finished_document_starts_over(client, db):
    document = make_document(db, pages=2)
    make_invoice(db, document)
    url = f"{URL}/{document.id}/reprocess"
    assert client.post(url).status_code == 409
    body = client.post(url, params={"from_start": True}).json()
    assert body["pages_done"] == 0
    invoices = client.get("/api/v1/invoices", params={"document_id": document.id})
    assert invoices.json()["total"] == 0


@pytest.mark.parametrize("status", ["queued", "processing"])
def test_active_document_cannot_be_started_twice(client, db, isolated, status):
    document = make_document(db, status=status)
    assert client.post(f"{URL}/{document.id}/reprocess").status_code == 409
    assert isolated == []


def test_delete_removes_the_file_and_the_rows(client, db, tmp_path):
    files = [("files", ("a.pdf", pdf_bytes(), "application/pdf"))]
    [accepted] = client.post(URL, files=files).json()["accepted"]
    assert client.delete(f"{URL}/{accepted['id']}").status_code == 204
    assert client.get(f"{URL}/{accepted['id']}").status_code == 404
    assert not any(p.is_file() for p in tmp_path.rglob("*"))


def test_page_image_and_missing_pages(client, db):
    files = [("files", ("a.pdf", pdf_bytes(), "application/pdf"))]
    [accepted] = client.post(URL, files=files).json()["accepted"]
    document = db.get(Document, accepted["id"])
    document.pages_total = 1
    db.commit()
    image = client.get(f"{URL}/{document.id}/pages/1/image")
    assert image.headers["content-type"] == "image/jpeg" and image.content[:2] == b"\xff\xd8"
    assert client.get(f"{URL}/{document.id}/pages/2/image").status_code == 404
    assert client.get(f"{URL}/{document.id}/pages/9").status_code == 404
