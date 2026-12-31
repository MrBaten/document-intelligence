"""Run a labelled dataset through the live API, save every prediction, and score them.

Credentials come from EVAL_EMAIL and EVAL_PASSWORD. A run that was interrupted continues
where it stopped when started again with the same --run-name.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from metrics import FIELDS, evaluate
from summary import render

HERE = Path(__file__).parent
DEFAULT_DATASET = HERE / "dataset" / "synthetic"
DEFAULT_RESULTS = HERE / "results"
TERMINAL = {"completed", "needs_review", "failed"}
PAGE_SIZE = 100
MAX_ATTEMPTS = 8


class ApiClient:
    """The few calls the evaluation needs, with retries for rate limits and restarts."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=120, transport=transport)

    def login(self, email: str, password: str) -> None:
        response = self._send("POST", "/auth/login", json={"email": email, "password": password})
        # A Secure cookie is not sent back over plain http, so carry the token ourselves.
        self._http.headers["Cookie"] = f"session={response.cookies['session']}"

    def document_count(self) -> int:
        return self._send("GET", "/documents", params={"limit": 1}).json()["total"]

    def upload(self, path: Path) -> dict[str, Any]:
        content = path.read_bytes()
        return self._send("POST", "/documents", files=[("files", (path.name, content))]).json()

    def status(self, document_id: str) -> dict[str, Any]:
        return self._send("GET", f"/documents/{document_id}/status").json()

    def history(self, document_id: str) -> list[dict[str, Any]]:
        return self._send("GET", f"/documents/{document_id}/history").json()

    def invoices(self, document_id: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        while True:
            params = {"document_id": document_id, "limit": PAGE_SIZE, "offset": len(found)}
            page = self._send("GET", "/invoices", params=params).json()
            found += page["items"]
            if not page["items"] or len(found) >= page["total"]:
                break
        details = [self._send("GET", f"/invoices/{invoice['id']}").json() for invoice in found]
        return sorted(details, key=lambda invoice: invoice["position"])

    def delete(self, document_id: str) -> None:
        self._send("DELETE", f"/documents/{document_id}")

    def _send(self, method: str, path: str, **options: Any) -> httpx.Response:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self._http.request(method, path, **options)
            except httpx.ConnectError:
                # Nothing was sent, so even an upload can be tried again.
                if attempt == MAX_ATTEMPTS:
                    raise
                time.sleep(min(2**attempt, 30))
                continue
            except httpx.TransportError:
                if method != "GET" or attempt == MAX_ATTEMPTS:
                    raise
                time.sleep(min(2**attempt, 30))
                continue
            is_busy = response.status_code == 429
            is_down = method == "GET" and response.status_code >= 500
            if not (is_busy or is_down) or attempt == MAX_ATTEMPTS:
                response.raise_for_status()
                return response
            time.sleep(float(response.headers.get("Retry-After", min(2**attempt, 30))))
        raise AssertionError("unreachable")


class Runner:
    def __init__(
        self,
        client: ApiClient,
        dataset: Path,
        run_dir: Path,
        *,
        poll_seconds: float = 2.0,
        timeout_seconds: float = 3600,
    ) -> None:
        self._client = client
        self._dataset = dataset
        self._predictions = run_dir / "predictions"
        self._uploads = run_dir / "uploads"
        self._poll_seconds = poll_seconds
        self._timeout_seconds = timeout_seconds
        self._print_lock = threading.Lock()
        for folder in (self._predictions, self._uploads):
            folder.mkdir(parents=True, exist_ok=True)

    def run(self, documents: Sequence[dict[str, Any]], concurrency: int) -> None:
        waiting = [d for d in documents if not self._prediction_path(d).exists()]
        done = len(documents) - len(waiting)
        if done:
            print(f"Resuming: {done} of {len(documents)} documents already have a prediction.")
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(self._run_one, waiting))

    def delete_uploads(self) -> None:
        """Leave no copies behind, or the next run would report every invoice as a duplicate."""
        for path in sorted(self._uploads.glob("*.json")):
            document_id = json.loads(path.read_text())["id"]
            try:
                self._client.delete(document_id)
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 404:
                    raise
            path.unlink()

    def _run_one(self, document: dict[str, Any]) -> None:
        try:
            prediction = self._predict(document)
        except (httpx.HTTPError, TimeoutError) as error:
            # Without a saved prediction the document counts as missed, and a resumed run
            # tries it again.
            self._print(f"{document['id']}: no result, {type(error).__name__}: {error}")
            return
        write_json(self._prediction_path(document), prediction)
        self._print(f"{document['id']}: {prediction['outcome']}")

    def _predict(self, document: dict[str, Any]) -> dict[str, Any]:
        upload_path = self._uploads / f"{document['id']}.json"
        if upload_path.exists():
            uploaded = json.loads(upload_path.read_text())
        else:
            result = self._client.upload(self._dataset / document["file"])
            if result["rejected"]:
                refusal = result["rejected"][0]
                return {
                    "id": document["id"],
                    "outcome": "rejected",
                    "error_code": refusal["code"],
                    "error_message": refusal["message"],
                    "document": None,
                    "history": [],
                    "invoices": [],
                }
            uploaded = result["accepted"][0]
            write_json(upload_path, uploaded)
        try:
            final = self._wait(uploaded["id"])
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                # The document was deleted on the server: upload it again next time.
                upload_path.unlink()
            raise
        return {
            "id": document["id"],
            "outcome": final["status"],
            "error_code": final["error_code"],
            "error_message": final["error_message"],
            "document": final,
            "history": self._client.history(final["id"]),
            "invoices": [] if final["status"] == "failed" else self._client.invoices(final["id"]),
        }

    def _wait(self, document_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + self._timeout_seconds
        while time.monotonic() < deadline:
            current = self._client.status(document_id)
            if current["status"] in TERMINAL:
                return current
            time.sleep(self._poll_seconds)
        raise TimeoutError(f"not finished after {self._timeout_seconds:.0f} seconds")

    def _prediction_path(self, document: dict[str, Any]) -> Path:
        return self._predictions / f"{document['id']}.json"

    def _print(self, message: str) -> None:
        with self._print_lock:
            print(message, flush=True)


def write_json(path: Path, value: Any) -> None:
    """Write beside the target and rename, so an interrupted run leaves no half file."""
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    partial.replace(path)


def load_labels(dataset: Path) -> dict[str, Any]:
    return json.loads((dataset / "labels.json").read_text(encoding="utf-8"))


def select(labels: dict[str, Any], split: str) -> list[dict[str, Any]]:
    return [d for d in labels["documents"] if split == "all" or d.get("split") == split]


def git_state() -> tuple[str | None, bool]:
    def git(*arguments: str) -> str | None:
        result = subprocess.run(
            ["git", *arguments], cwd=HERE, capture_output=True, text=True, check=False
        )
        return result.stdout.strip() if result.returncode == 0 else None

    return git("rev-parse", "HEAD"), bool(git("status", "--porcelain", "--", ".."))


def start_run(run_dir: Path, arguments: argparse.Namespace, count: int) -> dict[str, Any]:
    """Create run.json, or check that a resumed run asks for the same thing."""
    path = run_dir / "run.json"
    dataset = os.path.relpath(arguments.dataset.resolve(), HERE.parent)
    if path.exists():
        run = json.loads(path.read_text())
        if (run["dataset"], run["split"]) != (dataset, arguments.split):
            raise SystemExit(
                f"Run {run['name']} used {run['dataset']} ({run['split']}). Choose another name."
            )
        return run
    commit, is_dirty = git_state()
    run = {
        "name": run_dir.name,
        "dataset": dataset,
        "split": arguments.split,
        "documents": count,
        "concurrency": arguments.concurrency,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": commit,
        "uncommitted_changes": is_dirty,
        "machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} CPUs, "
        f"Python {platform.python_version()}",
        "models": [],
        "incomplete": count,
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    write_json(path, run)
    return run


def score(run_dir: Path, dataset: Path) -> dict[str, Any]:
    """Recompute metrics.json and summary.md from the saved predictions."""
    run = json.loads((run_dir / "run.json").read_text())
    labels = load_labels(dataset)
    documents = select(labels, run["split"])
    predictions = {}
    for document in documents:
        path = run_dir / "predictions" / f"{document['id']}.json"
        if path.exists():
            predictions[document["id"]] = json.loads(path.read_text())
    run["documents"] = len(documents)
    run["incomplete"] = len(documents) - len(predictions)
    models = {i["model"] for p in predictions.values() for i in p["invoices"] if i.get("model")}
    run["models"] = sorted(models)
    familiar = {n for d in select(labels, "dev") for n in d.get("layouts", [])}
    metrics = evaluate(
        documents,
        predictions,
        fields=labels.get("labelled_fields", FIELDS),
        familiar_layouts=frozenset(familiar) if run["split"] == "test" else frozenset(),
    )
    write_json(run_dir / "run.json", run)
    write_json(run_dir / "metrics.json", metrics)
    (run_dir / "summary.md").write_text(render(run, metrics), encoding="utf-8")
    return run


def parse_arguments(arguments: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--run-name", default=None)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=3600, help="seconds per document")
    parser.add_argument("--api-url", default="http://localhost:8080/api/v1")
    parser.add_argument(
        "--keep-documents", action="store_true", help="do not delete the uploads afterwards"
    )
    parser.add_argument("--rescore", metavar="RUN", help="only recompute the scores of a run")
    return parser.parse_args(arguments)


def main(
    arguments: Sequence[str] | None = None,
    *,
    make_client: Callable[[str], ApiClient] = ApiClient,
    poll_seconds: float = 2.0,
) -> int:
    options = parse_arguments(arguments)
    if options.rescore:
        run_dir = options.results / options.rescore
        run = json.loads((run_dir / "run.json").read_text())
        score(run_dir, HERE.parent / run["dataset"])
        print(f"Wrote {run_dir / 'summary.md'}")
        return 0

    email, password = os.environ.get("EVAL_EMAIL"), os.environ.get("EVAL_PASSWORD")
    if not email or not password:
        raise SystemExit("Set EVAL_EMAIL and EVAL_PASSWORD.")
    documents = select(load_labels(options.dataset), options.split)
    if not documents:
        raise SystemExit(f"The dataset has no documents in split {options.split}.")
    name = options.run_name or f"{options.split}-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    run_dir = options.results / name

    client = make_client(options.api_url)
    client.login(email, password)
    is_new = not (run_dir / "run.json").exists()
    start_run(run_dir, options, len(documents))
    if is_new and (existing := client.document_count()):
        print(
            f"Warning: the server already holds {existing} documents. Invoices that also "
            "appear there are reported as duplicates.",
            file=sys.stderr,
        )
    runner = Runner(
        client, options.dataset, run_dir,
        poll_seconds=poll_seconds, timeout_seconds=options.timeout,
    )  # fmt: skip
    runner.run(documents, options.concurrency)
    run = score(run_dir, options.dataset)
    print(f"Wrote {run_dir / 'summary.md'}")
    if run["incomplete"]:
        print(f"{run['incomplete']} documents have no result. Run again to continue.")
        return 1
    if not options.keep_documents:
        runner.delete_uploads()
    return 0


if __name__ == "__main__":
    sys.exit(main())
