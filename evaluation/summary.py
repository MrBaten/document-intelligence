"""Renders metrics.json as Markdown."""

from decimal import Decimal
from typing import Any


def percent(entry: dict[str, Any], *, interval: bool = False) -> str:
    if entry["value"] is None:
        return "n/a (n=0)"
    text = f"{entry['value']:.1%} ({entry['count']}/{entry['n']})"
    if interval:
        low, high = entry["ci95"]
        text += f", 95% CI {low:.1%} to {high:.1%}"
    return text


def table(headers: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(headers) + " |",
        "|" + "---|" * len(headers),
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
    ]


def seconds(entry: dict[str, Any]) -> list[str]:
    if entry["n"] == 0:
        return ["n/a", "n/a", "0"]
    return [f"{entry['median']:.2f}", f"{entry['p95']:.2f}", str(entry["n"])]


def score_row(name: str, entry: dict[str, Any]) -> list[str]:
    f1 = "n/a" if entry["f1"] is None else f"{entry['f1']:.3f}"
    return [name, percent(entry["precision"]), percent(entry["recall"]), f1]


def render(run: dict[str, Any], metrics: dict[str, Any]) -> str:
    documents, invoices = metrics["documents"], metrics["invoices"]
    fields, review, timing = metrics["fields"], metrics["review"], metrics["timing"]
    everything, on_paper = fields["all"], metrics["fields_without_spreadsheets"]
    headline = [
        ("Documents processed", documents["processed"]),
        ("Invoices found", invoices["found"]),
        ("Invoices with every header field right", invoices["all_fields_right"]),
        ("Printed header values read correctly", everything["accuracy"]),
        ("The same, without spreadsheets", on_paper["accuracy"]),
        ("Empty fields filled with an invented value", everything["invented"]),
        ("The same, without spreadsheets", on_paper["invented"]),
        ("Line items, precision", metrics["line_items"]["precision"]),
        ("Line items, recall", metrics["line_items"]["recall"]),
        ("Planted problems detected (recall)", metrics["issues"]["planted"]["recall"]),
        ("Wrong values on invoices flagged for review", review["wrong_values_flagged"]),
        ("Invalid files refused", documents["invalid_files_refused"]),
    ]
    lines = [
        f"# Evaluation run {run['name']}",
        "",
        f"- Dataset: `{run['dataset']}`, split `{run['split']}`, {run['documents']} documents",
        f"- Model: {', '.join(run['models']) or 'none reported'}",
        f"- Commit: `{run['commit'] or 'none'}`"
        + (" with uncommitted changes" if run["uncommitted_changes"] else ""),
        f"- Started: {run['started_at']}, concurrency {run['concurrency']}",
        f"- Machine: {run['machine']}",
        "",
    ]
    if run["incomplete"]:
        lines += [
            f"**Incomplete:** {run['incomplete']} documents have no prediction. "
            "They are counted as missed below.",
            "",
        ]
    lines += ["## Headline", ""]
    lines += table(["Measure", "Result"], [[n, percent(e, interval=True)] for n, e in headline])
    lines += ["## Header fields", ""]
    lines += table(
        ["Field", "Correct", "Wrong", "Missed", "Precision", "Invented when absent"],
        [
            [name.replace("_", " "), *(percent(entry[k]) for k in FIELD_COLUMNS)]
            for name, entry in fields.items()
        ],
    )
    lines += ["Exact string match, including case and punctuation:", ""]
    lines += [f"- {n.replace('_', ' ')}: {percent(e)}" for n, e in metrics["exact_text"].items()]
    lines += ["", "## Line items", ""]
    lines += table(
        ["Rule", "Precision", "Recall", "F1"],
        [
            score_row("Description and numbers", metrics["line_items"]),
            score_row("Numbers only", metrics["line_items_numbers_only"]),
        ],
    )
    lines += ["## Problems in the documents", ""]
    lines += table(
        ["Problem", "Precision", "Recall", "F1"],
        [
            score_row("All planted problems", metrics["issues"]["planted"]),
            *(score_row(f"`{c}`", e) for c, e in metrics["issues"]["by_code"].items()),
        ],
    )
    lines += ["## Review flag", ""]
    lines += [f"- {text}: {percent(review[key])}" for key, text in REVIEW_TEXT.items()]
    lines += ["", "## Time in seconds", ""]
    lines += table(
        ["Measure", "Median", "p95", "n"],
        [
            ["Processing, per document", *seconds(timing["processing_seconds"])],
            ["Processing, per page", *seconds(timing["processing_seconds_per_page"])],
            ["Waiting in the queue", *seconds(timing["queue_seconds"])],
            *(
                [f"Processing, {kind}", *seconds(entry)]
                for kind, entry in timing["processing_seconds_by_type"].items()
            ),
        ],
    )
    cost = timing["cost_usd"]
    if cost["documents"]:
        average = Decimal(cost["total"]) / cost["documents"]
        lines += [
            f"AI cost: ${Decimal(cost['total']):.4f} for {cost['documents']} documents, "
            f"${average:.5f} each.",
            "",
        ]
    for name, groups in metrics["breakdown"].items():
        lines += [f"## By {name.replace('_', ' ')}", ""]
        lines += table(
            ["Group", "Invoices", "Printed values correct", "Line item F1"],
            [
                [
                    group,
                    str(entry["invoices"]),
                    percent(entry["field_accuracy"]),
                    "n/a" if entry["line_item_f1"] is None else f"{entry['line_item_f1']:.3f}",
                ]
                for group, entry in groups.items()
            ],
        )
    lines += ["## Documents that did not finish", ""]
    lines += [
        f"- `{f['id']}`: {f['outcome']}, {f['error_code'] or 'no code'}"
        for f in documents["failed"]
    ] or ["None."]
    lines += [
        "",
        f"Invoices reported that do not exist: {invoices['surplus']}. "
        f"Right page range: {percent(invoices['right_page_range'])}. "
        f"Invalid files with the expected error code: "
        f"{percent(documents['invalid_files_right_code'])}.",
        "",
    ]
    return "\n".join(lines)


FIELD_COLUMNS = ["accuracy", "wrong", "missed", "precision", "invented"]

REVIEW_TEXT = {
    "flagged_invoices": "Invoices flagged",
    "wrong_values_flagged": "Wrong or invented values that sit on a flagged invoice",
    "missed_values_flagged": "Missed values that sit on a flagged invoice",
    "flagged_but_right": "Flagged invoices whose header fields were all right",
    "flagged_without_reason": "Flagged invoices that were right and had no problem to report",
    "unflagged_with_error": "Unflagged invoices with at least one wrong field",
}
