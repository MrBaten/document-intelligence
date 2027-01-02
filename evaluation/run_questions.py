"""Measures how often the model turns a question into the right lookup. Costs about $0.01.

Run from `backend`: uv run python ../evaluation/run_questions.py test my-run
The `development` questions were used to write the prompt, the `test` questions were not.
"""

import json
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "backend"))

from app.extraction.llm import LlmClient, LlmError  # noqa: E402
from app.insights.questions import NotAnswerable, QuestionReply, ask, read_lookup  # noqa: E402

# What a question means if it says nothing about these.
OPEN = {
    "answerable": True, "measure": "total", "group_by": "none", "limit": 0, "supplier": "",
    "customer": "", "invoice_number": "", "currency": "", "date_from": "", "date_to": "",
    "total_min": "", "total_max": "", "review": "any",
}  # fmt: skip


def differences(reply: QuestionReply, question: str, expected: dict) -> dict:
    """Fields that differ, after the same checks the application makes."""
    try:
        read_lookup(reply, question)
        answerable = True
    except NotAnswerable:
        answerable = False
    wanted = OPEN | expected
    if not wanted["answerable"] or not answerable:
        if answerable == wanted["answerable"]:
            return {}
        return {"answerable": {"expected": wanted["answerable"], "got": answerable}}
    got = reply.model_dump()
    return {
        name: {"expected": value, "got": got[name]}
        for name, value in wanted.items()
        if name != "answerable" and str(got[name]).casefold() != str(value).casefold()
    }


def main() -> None:
    split, run_name = sys.argv[1:]
    data = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    today = date.fromisoformat(data["today"])
    results, cost, model = [], Decimal(0), ""
    with LlmClient() as client:
        for item in data[split]:
            started = time.monotonic()
            try:
                reply, usage = ask(item["question"], today, client)
            except LlmError as error:
                wrong = {"error": error.code}
            else:
                cost, model = cost + usage.cost_usd, usage.model
                wrong = differences(reply, item["question"], item["expected"])
            seconds = round(time.monotonic() - started, 1)
            results.append({"question": item["question"], "seconds": seconds, "wrong": wrong})
            print(
                "ok  " if not wrong else "FAIL", f"{seconds:5.1f} s", item["question"], wrong or ""
            )
    times = sorted(result["seconds"] for result in results)
    summary = {
        "model": model,
        "split": split,
        "questions": len(results),
        "right": sum(not result["wrong"] for result in results),
        "median_seconds": times[len(times) // 2],
        "slowest_seconds": times[-1],
        "cost_usd": str(cost),
    }
    print(json.dumps(summary, indent=2))
    path = HERE / "results" / f"questions-{run_name}.json"
    path.write_text(
        json.dumps({"summary": summary, "results": results}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
