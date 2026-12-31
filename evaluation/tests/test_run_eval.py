"""The runner against a small fake server that speaks the documented API."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

import run_eval

FIELDS = {
    "invoice_number": "A-1", "invoice_date": "2025-05-20", "supplier_name": "Acme",
    "customer_name": None, "currency": "EUR", "subtotal": "10", "tax": "2", "discount": None,
    "shipping": None, "total": "12",
}  # fmt: skip


class FakeServer:
    """Accepts files, finishes them after two polls, and returns 60 invoices per page."""

    def __init__(self) -> None:
        self.documents: dict[str, dict[str, Any]] = {}
        self.polls: dict[str, int] = {}
        self.uploads: list[str] = []
        self.deleted: list[str] = []
        self.busy_answers = 0
        self.broken: set[str] = set()
        self.stuck: set[str] = set()
        self.invoice_count = 1

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        if path == "/auth/login":
            if json.loads(request.content)["password"] != "secret":
                return httpx.Response(401, json={"detail": "Wrong email or password."})
            cookie = "session=token; HttpOnly; Secure; SameSite=strict"
            return httpx.Response(200, json={"id": "u"}, headers={"Set-Cookie": cookie})
        if request.headers.get("cookie") != "session=token":
            return httpx.Response(401, json={"detail": "Sign in to continue."})
        if self.busy_answers:
            self.busy_answers -= 1
            return httpx.Response(429, json={"detail": "Too many"}, headers={"Retry-After": "0"})
        if path == "/documents" and request.method == "POST":
            return self._upload(request)
        if path == "/documents":
            return httpx.Response(200, json={"items": [], "total": len(self.documents)})
        if path == "/invoices":
            return self._list_invoices(request)
        kind, identifier, *rest = path.strip("/").split("/")
        if kind == "invoices":
            return httpx.Response(200, json=self._invoice(identifier))
        if identifier not in self.documents:
            return httpx.Response(404, json={"detail": "Not found."})
        if request.method == "DELETE":
            del self.documents[identifier]
            self.deleted.append(identifier)
            return httpx.Response(204)
        if rest == ["history"]:
            return httpx.Response(200, json=[{"stage": "read", "duration_ms": 1500}])
        return self._status(identifier)

    def _upload(self, request: httpx.Request) -> httpx.Response:
        name = request.content.split(b'filename="')[1].split(b'"')[0].decode()
        if name in self.broken:
            raise httpx.ReadError("connection lost")
        self.uploads.append(name)
        if name.startswith("bad"):
            refusal = {"filename": name, "code": "corrupted_file", "message": "Damaged."}
            return httpx.Response(202, json={"accepted": [], "rejected": [refusal]})
        identifier = f"doc{len(self.uploads)}"
        self.documents[identifier] = {
            "id": identifier, "filename": name, "status": "queued", "pages_total": 2,
            "error_code": None, "error_message": None,
            "created_at": "2026-01-01T00:00:00Z", "started_at": "2026-01-01T00:00:05Z",
            "finished_at": "2026-01-01T00:00:15Z",
        }  # fmt: skip
        body = {"accepted": [self.documents[identifier]], "rejected": []}
        return httpx.Response(202, json=body)

    def _status(self, identifier: str) -> httpx.Response:
        document = self.documents[identifier]
        self.polls[identifier] = self.polls.get(identifier, 0) + 1
        if document["filename"] in self.stuck:
            return httpx.Response(200, json=document | {"status": "processing"})
        if self.polls[identifier] >= 3:
            failed = document["filename"].startswith("fail")
            document["status"] = "failed" if failed else "completed"
            document["error_code"] = "extraction_failed" if failed else None
        return httpx.Response(200, json=document)

    def _list_invoices(self, request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        identifier = request.url.params["document_id"]
        names = [f"{identifier}.{n}" for n in range(self.invoice_count)][offset : offset + 60]
        body = {"items": [{"id": name} for name in names], "total": self.invoice_count}
        return httpx.Response(200, json=body)

    def _invoice(self, identifier: str) -> dict[str, Any]:
        position = int(identifier.split(".")[1])
        return FIELDS | {
            "id": identifier, "position": self.invoice_count - position, "page_start": 1,
            "page_end": 1, "needs_review": False, "model": "vendor/model-1", "issues": [],
            "line_items": [],
        }  # fmt: skip


@pytest.fixture
def server(monkeypatch) -> FakeServer:
    monkeypatch.setenv("EVAL_EMAIL", "eval@example.com")
    monkeypatch.setenv("EVAL_PASSWORD", "secret")
    return FakeServer()


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    label = FIELDS | {
        "page_start": 1, "page_end": 1, "line_items": [], "expected_issues": [],
        "duplicate_group": None,
    }  # fmt: skip

    def entry(name: str, split: str, failure: str | None = None) -> dict[str, Any]:
        (folder / f"{name}.pdf").write_bytes(name.encode())
        return {
            "id": name, "file": f"{name}.pdf", "split": split, "type": "digital_pdf",
            "page_count": 2, "layouts": ["classic"], "degradation": [None, None],
            "expected_failure": failure, "invoices": [] if failure else [label],
        }  # fmt: skip

    folder = tmp_path / "data"
    folder.mkdir()
    documents = [
        entry("good1", "dev"), entry("good2", "dev"), entry("fail1", "dev"),
        entry("bad1", "dev", "corrupted_file"), entry("other", "test"),
    ]  # fmt: skip
    (folder / "labels.json").write_text(json.dumps({"documents": documents}))
    return folder


def start(server: FakeServer, dataset: Path, *extra: str) -> int:
    arguments = [
        "--dataset", str(dataset), "--results", str(dataset.parent / "results"),
        "--run-name", "r1", *extra,
    ]  # fmt: skip
    return run_eval.main(
        arguments,
        make_client=lambda url: run_eval.ApiClient(url, transport=httpx.MockTransport(server)),
        poll_seconds=0,
    )


def saved(dataset: Path, name: str) -> dict[str, Any]:
    return json.loads((dataset.parent / "results" / "r1" / name).read_text())


def test_a_run_saves_predictions_metrics_and_provenance(server, dataset):
    assert start(server, dataset) == 0
    assert sorted(server.uploads) == ["bad1.pdf", "fail1.pdf", "good1.pdf", "good2.pdf"]
    assert saved(dataset, "predictions/bad1.json")["outcome"] == "rejected"
    assert saved(dataset, "predictions/fail1.json")["error_code"] == "extraction_failed"

    metrics = saved(dataset, "metrics.json")
    assert metrics["documents"]["processed"]["count"] == 2
    assert metrics["documents"]["processed"]["n"] == 3
    assert metrics["documents"]["invalid_files_right_code"]["value"] == 1
    assert metrics["fields"]["all"]["accuracy"]["count"] == 14
    assert metrics["fields"]["all"]["accuracy"]["n"] == 21
    assert metrics["timing"]["processing_seconds"]["median"] == 10
    assert metrics["timing"]["queue_seconds"]["median"] == 5

    run = saved(dataset, "run.json")
    assert run["models"] == ["vendor/model-1"]
    assert run["incomplete"] == 0
    assert {"commit", "started_at", "machine"} <= run.keys()
    summary = (dataset.parent / "results" / "r1" / "summary.md").read_text()
    assert "66.7% (14/21)" in summary
    assert "vendor/model-1" in summary


def test_uploads_are_deleted_so_that_a_later_run_sees_no_duplicates(server, dataset):
    start(server, dataset)
    assert len(server.deleted) == 3
    assert not server.documents


def test_uploads_can_be_kept(server, dataset):
    start(server, dataset, "--keep-documents")
    assert len(server.documents) == 3


def test_an_interrupted_run_continues_without_uploading_again(server, dataset):
    server.broken = {"good2.pdf"}
    assert start(server, dataset) == 1
    assert saved(dataset, "run.json")["incomplete"] == 1
    # The document without a result counts as missed, not as absent.
    assert saved(dataset, "metrics.json")["fields"]["all"]["accuracy"]["n"] == 21
    assert not server.deleted

    server.broken = set()
    assert start(server, dataset) == 0
    assert sorted(server.uploads) == ["bad1.pdf", "fail1.pdf", "good1.pdf", "good2.pdf"]
    assert saved(dataset, "run.json")["incomplete"] == 0


def test_a_document_still_processing_is_polled_again_not_uploaded_twice(server, dataset):
    server.stuck = {"good1.pdf"}
    assert start(server, dataset, "--timeout", "0.05") == 1
    server.stuck = set()
    assert start(server, dataset) == 0
    assert server.uploads.count("good1.pdf") == 1


def test_a_document_deleted_on_the_server_is_uploaded_again(server, dataset):
    server.stuck = {"good1.pdf"}
    start(server, dataset, "--timeout", "0.05")
    server.stuck = set()
    server.documents.clear()
    assert start(server, dataset) == 1
    assert start(server, dataset) == 0
    assert server.uploads.count("good1.pdf") == 2


def test_rate_limits_are_waited_out(server, dataset):
    server.busy_answers = 5
    assert start(server, dataset, "--concurrency", "1") == 0


def test_all_pages_of_invoices_are_fetched_in_document_order(server, dataset):
    server.invoice_count = 130
    start(server, dataset)
    invoices = saved(dataset, "predictions/good1.json")["invoices"]
    assert [i["position"] for i in invoices] == list(range(1, 131))


def test_rescore_needs_no_server(server, dataset, monkeypatch):
    start(server, dataset)
    path = dataset.parent / "results" / "r1" / "predictions" / "good1.json"
    prediction = json.loads(path.read_text())
    prediction["invoices"][0]["total"] = "13"
    path.write_text(json.dumps(prediction))
    monkeypatch.delenv("EVAL_PASSWORD")

    results = str(dataset.parent / "results")
    assert run_eval.main(["--results", results, "--rescore", "r1"]) == 0
    assert saved(dataset, "metrics.json")["fields"]["total"]["wrong"]["count"] == 1


def test_a_run_name_cannot_be_reused_for_another_split(server, dataset):
    start(server, dataset)
    with pytest.raises(SystemExit, match="Choose another name"):
        start(server, dataset, "--split", "test")


def test_wrong_password_stops_the_run(server, dataset, monkeypatch):
    monkeypatch.setenv("EVAL_PASSWORD", "wrong")
    with pytest.raises(httpx.HTTPStatusError):
        start(server, dataset)
    assert not server.uploads
