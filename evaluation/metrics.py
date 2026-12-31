"""Scores saved predictions against labels. Pure functions, no network and no files.

Comparison rules
- Amounts: equal as Decimal, so 10.5 equals 10.50. No tolerance. A discount is compared
  without its sign, because some invoices print it with a minus and others do not.
- Dates: the same day. Where the printed date can be read as day-month or month-day, both
  readings are accepted and the expected issue is `date_ambiguous`.
- Invoice numbers: case, white space and a leading "#" are ignored. Everything else counts.
- Names: Unicode NFKC, case, punctuation and repeated spaces are ignored. Accents and legal
  forms count, so "Acme" is not "Acme Ltd". The exact-string rate is reported beside it.
- Currency: the same ISO code.
- Line items: a predicted line is right only if quantity, unit price and amount are equal and
  the descriptions are equal under the rule for names. Order does not matter.

A document that failed or has no prediction counts all its labelled values as missed.
Confidence intervals treat values as independent. Values from one document are not, so the
true uncertainty is somewhat larger than the interval says.
"""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "currency",
    "subtotal",
    "tax",
    "discount",
    "shipping",
    "total",
)
AMOUNTS = frozenset({"subtotal", "tax", "discount", "shipping", "total"})
TEXTS = ("invoice_number", "supplier_name", "customer_name")
REQUIRED = frozenset({"invoice_number", "invoice_date", "supplier_name", "currency", "total"})

PLANTED_ISSUES = ("line_amount_mismatch", "line_sum_mismatch", "total_mismatch", "date_ambiguous")
DUPLICATE_ISSUES = frozenset({"duplicate_file", "duplicate_invoice", "possible_duplicate"})

FINISHED = frozenset({"completed", "needs_review"})
SPREADSHEETS = frozenset({"xlsx", "xls", "csv"})
REFUSED = frozenset({"failed", "rejected"})

type Label = dict[str, Any]
type Prediction = dict[str, Any]
type LineKey = tuple[str | None, Decimal | None, Decimal | None, Decimal | None]


class Outcome(StrEnum):
    CORRECT = "correct"
    WRONG = "wrong"
    MISSED = "missed"
    INVENTED = "invented"
    CORRECTLY_EMPTY = "correctly_empty"


@dataclass
class InvoiceResult:
    """One labelled invoice, one unlabelled prediction, or a matched pair of them."""

    document: Label
    label: Label | None
    prediction: Prediction | None
    outcomes: dict[str, Outcome] = field(default_factory=dict)

    @property
    def is_match(self) -> bool:
        return self.label is not None and self.prediction is not None

    @property
    def is_right(self) -> bool:
        good = {Outcome.CORRECT, Outcome.CORRECTLY_EMPTY}
        return self.is_match and all(outcome in good for outcome in self.outcomes.values())


def to_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def normalise_number(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold().lstrip("#")


def normalise_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold()
    kept = "".join(" " if unicodedata.category(c)[0] in "PZC" else c for c in text)
    return " ".join(kept.split())


def values_equal(name: str, label: Label, predicted: Any) -> bool:
    expected = label[name]
    if expected is None or predicted is None:
        return expected is predicted
    if name in AMOUNTS:
        left, right = to_decimal(expected), to_decimal(predicted)
        if left is None or right is None:
            return False
        return abs(left) == abs(right) if name == "discount" else left == right
    if name == "invoice_date":
        return str(predicted) in (label.get("acceptable_dates") or [expected])
    if name == "currency":
        return str(predicted).strip().upper() == expected
    if name == "invoice_number":
        return normalise_number(str(predicted)) == normalise_number(expected)
    return normalise_text(str(predicted)) == normalise_text(expected)


def field_outcome(name: str, label: Label, predicted: Any) -> Outcome:
    if isinstance(predicted, str) and not predicted.strip():
        predicted = None
    if label[name] is None:
        return Outcome.CORRECTLY_EMPTY if predicted is None else Outcome.INVENTED
    if predicted is None:
        return Outcome.MISSED
    return Outcome.CORRECT if values_equal(name, label, predicted) else Outcome.WRONG


MATCH_WEIGHTS = {
    "invoice_number": 4,
    "total": 2,
    "invoice_date": 2,
    "supplier_name": 1,
    "customer_name": 1,
}


def match_invoices(
    labels: Sequence[Label], predictions: Sequence[Prediction]
) -> list[tuple[int | None, int | None]]:
    """Pair labelled and predicted invoices of one document, best agreement first.

    A shared first page counts only when it identifies one invoice on each side; in a
    register every invoice starts on page 1. One label and one prediction always pair up,
    so a completely misread invoice counts as wrong and not as missed plus invented.
    """
    if len(labels) == len(predictions) == 1:
        return [(0, 0)]
    label_pages = Counter(label.get("page_start") for label in labels)
    predicted_pages = Counter(prediction.get("page_start") for prediction in predictions)
    scored = []
    for i, label in enumerate(labels):
        for j, prediction in enumerate(predictions):
            score = sum(
                weight
                for name, weight in MATCH_WEIGHTS.items()
                if label.get(name) is not None and values_equal(name, label, prediction.get(name))
            )
            page = label.get("page_start")
            if page == prediction.get("page_start") and label_pages[page] == 1:
                score += predicted_pages[page] == 1
            if score:
                scored.append((-score, abs(i - j), i, j))
    pairs: list[tuple[int | None, int | None]] = []
    free_labels, free_predictions = set(range(len(labels))), set(range(len(predictions)))
    for _, _, i, j in sorted(scored):
        if i in free_labels and j in free_predictions:
            pairs.append((i, j))
            free_labels.remove(i)
            free_predictions.remove(j)
    pairs += [(i, None) for i in sorted(free_labels)]
    pairs += [(None, j) for j in sorted(free_predictions)]
    return pairs


def compare_document(
    document: Label, prediction: Prediction | None, fields: Sequence[str] = FIELDS
) -> list[InvoiceResult]:
    labels = document["invoices"]
    predicted = prediction["invoices"] if prediction else []
    results = []
    for i, j in match_invoices(labels, predicted):
        label = labels[i] if i is not None else None
        found = predicted[j] if j is not None else None
        result = InvoiceResult(document, label, found)
        for name in fields:
            if label is None:
                if found and found.get(name) is not None:
                    result.outcomes[name] = Outcome.INVENTED
            elif found is not None:
                result.outcomes[name] = field_outcome(name, label, found.get(name))
            elif label[name] is not None:
                result.outcomes[name] = Outcome.MISSED
        results.append(result)
    return results


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    share = successes / n
    centre = share + z * z / (2 * n)
    spread = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return max(0.0, (centre - spread) / scale), min(1.0, (centre + spread) / scale)


def rate(successes: int, n: int) -> dict[str, Any]:
    interval = wilson(successes, n)
    return {
        "value": round(successes / n, 4) if n else None,
        "count": successes,
        "n": n,
        "ci95": [round(bound, 4) for bound in interval] if interval else None,
    }


def percentile(values: Iterable[float], share: float) -> float | None:
    """Linear interpolation between the closest ranks."""
    ordered = sorted(values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * share
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def distribution(values: Sequence[float]) -> dict[str, Any]:
    median, p95 = percentile(values, 0.5), percentile(values, 0.95)
    return {
        "median": None if median is None else round(median, 3),
        "p95": None if p95 is None else round(p95, 3),
        "n": len(values),
    }


def precision_recall(found: int, predicted: int, labelled: int) -> dict[str, Any]:
    f1 = 2 * found / (predicted + labelled) if predicted + labelled else None
    return {
        "precision": rate(found, predicted),
        "recall": rate(found, labelled),
        "f1": None if f1 is None else round(f1, 4),
    }


def field_scores(results: Sequence[InvoiceResult], names: Sequence[str]) -> dict[str, Any]:
    """Accuracy is the share of printed values that were read correctly."""
    counts: Counter[Outcome] = Counter()
    surplus = 0
    for result in results:
        for name in names:
            outcome = result.outcomes.get(name)
            if outcome is None:
                continue
            if result.label is None:
                surplus += 1
            else:
                counts[outcome] += 1
    correct, wrong = counts[Outcome.CORRECT], counts[Outcome.WRONG]
    printed = correct + wrong + counts[Outcome.MISSED]
    invented = counts[Outcome.INVENTED]
    return {
        "accuracy": rate(correct, printed),
        "wrong": rate(wrong, printed),
        "missed": rate(counts[Outcome.MISSED], printed),
        "precision": rate(correct, correct + wrong + invented + surplus),
        "invented": rate(invented, invented + counts[Outcome.CORRECTLY_EMPTY]),
        "values_on_unlabelled_invoices": surplus,
    }


def exact_text_rate(results: Sequence[InvoiceResult], name: str) -> dict[str, Any]:
    labelled = [r for r in results if r.label and r.label[name] is not None]
    exact = sum(
        r.prediction is not None and r.prediction.get(name) == r.label[name]
        for r in labelled
        if r.label
    )
    return rate(exact, len(labelled))


def line_key(line: Label, *, with_description: bool = True) -> LineKey:
    description = line.get("description")
    return (
        normalise_text(description) if with_description and description else None,
        to_decimal(line.get("quantity")),
        to_decimal(line.get("unit_price")),
        to_decimal(line.get("amount")),
    )


def line_item_scores(
    results: Sequence[InvoiceResult], *, with_description: bool = True
) -> dict[str, Any]:
    """Invoices whose label has `line_items: null` were not annotated and are left out."""
    found = predicted = labelled = 0
    for result in results:
        if result.label and result.label.get("line_items") is None:
            continue
        expected = Counter(
            line_key(line, with_description=with_description)
            for line in (result.label or {}).get("line_items", [])
        )
        actual = Counter(
            line_key(line, with_description=with_description)
            for line in (result.prediction or {}).get("line_items", [])
        )
        found += (expected & actual).total()
        predicted += actual.total()
        labelled += expected.total()
    return precision_recall(found, predicted, labelled)


def issue_scores(results: Sequence[InvoiceResult]) -> dict[str, Any]:
    """Planted problems, duplicates and missing fields that should have been reported.

    Codes about reading quality, such as `low_confidence`, are not problems of the document
    and are not scored. A misread amount that raises an arithmetic issue is a false alarm.
    """
    tally: dict[str, list[int]] = {}

    def add(code: str, found: int, predicted: int, labelled: int) -> None:
        row = tally.setdefault(code, [0, 0, 0])
        for index, value in enumerate((found, predicted, labelled)):
            row[index] += value

    for code in PLANTED_ISSUES:
        for result in results:
            expected = code in _codes(result.label, "expected_issues")
            actual = code in _codes(result.prediction, "issues")
            add(code, expected and actual, actual, expected)
    for result in results:
        expected_fields = _missing(result.label, "expected_issues")
        actual_fields = _missing(result.prediction, "issues")
        add(
            "missing_field",
            len(expected_fields & actual_fields),
            len(actual_fields),
            len(expected_fields),
        )
    found, predicted, labelled = _duplicate_counts(results)
    add("duplicate", found, predicted, labelled)

    planted = [tally[code] for code in (*PLANTED_ISSUES, "duplicate")]
    totals = [sum(row[index] for row in planted) for index in range(3)]
    return {
        "planted": precision_recall(*totals),
        "by_code": {code: precision_recall(*row) for code, row in tally.items()},
    }


def _codes(invoice: Label | None, key: str) -> set[str]:
    return {issue["code"] for issue in (invoice or {}).get(key) or []}


def _missing(invoice: Label | None, key: str) -> set[str]:
    issues = (invoice or {}).get(key) or []
    return {i["field"] for i in issues if i["code"] == "missing_field" and i["field"] in FIELDS}


def _duplicate_counts(results: Sequence[InvoiceResult]) -> tuple[int, int, int]:
    """A group of n copies holds n - 1 duplicates, whichever copy was processed first."""
    groups: dict[str, list[bool]] = defaultdict(list)
    false_alarms = 0
    for result in results:
        flagged = bool(_codes(result.prediction, "issues") & DUPLICATE_ISSUES)
        group = (result.label or {}).get("duplicate_group")
        if group:
            groups[group].append(flagged)
        else:
            false_alarms += flagged
    labelled = sum(len(flags) - 1 for flags in groups.values())
    found = sum(min(sum(flags), len(flags) - 1) for flags in groups.values())
    return found, found + false_alarms, labelled


def review_scores(results: Sequence[InvoiceResult]) -> dict[str, Any]:
    """Whether the review flag points people to the invoices that need them."""
    matched = [r for r in results if r.is_match and r.prediction]
    flagged = [r for r in matched if r.prediction and r.prediction["needs_review"]]
    unflagged = [r for r in matched if r.prediction and not r.prediction["needs_review"]]

    def count(rows: Sequence[InvoiceResult], *kinds: Outcome) -> int:
        return sum(outcome in kinds for row in rows for outcome in row.outcomes.values())

    bad = (Outcome.WRONG, Outcome.INVENTED)
    right = [r for r in flagged if r.is_right]
    return {
        "flagged_invoices": rate(len(flagged), len(matched)),
        "wrong_values_flagged": rate(count(flagged, *bad), count(matched, *bad)),
        "missed_values_flagged": rate(
            count(flagged, Outcome.MISSED), count(matched, Outcome.MISSED)
        ),
        "flagged_but_right": rate(len(right), len(flagged)),
        "flagged_without_reason": rate(
            sum(not _deserves_review(r.label) for r in right), len(flagged)
        ),
        "unflagged_with_error": rate(sum(not r.is_right for r in unflagged), len(unflagged)),
    }


def _deserves_review(label: Label | None) -> bool:
    """The document itself has a problem, however well it was read."""
    if not label:
        return False
    if label.get("duplicate_group"):
        return True
    return bool(
        _codes(label, "expected_issues") & set(PLANTED_ISSUES)
        or _missing(label, "expected_issues") & REQUIRED
    )


def document_scores(
    documents: Sequence[Label], predictions: dict[str, Prediction]
) -> dict[str, Any]:
    valid = [d for d in documents if not d.get("expected_failure")]
    invalid = [d for d in documents if d.get("expected_failure")]
    outcomes = Counter(_outcome(d, predictions) for d in valid)
    refused = [d for d in invalid if _outcome(d, predictions) in REFUSED]
    return {
        "processed": rate(sum(outcomes[name] for name in FINISHED), len(valid)),
        "outcomes": dict(sorted(outcomes.items())),
        "failed": [
            {
                "id": d["id"],
                "outcome": _outcome(d, predictions),
                "error_code": (predictions.get(d["id"]) or {}).get("error_code"),
            }
            for d in valid
            if _outcome(d, predictions) not in FINISHED
        ],
        "invalid_files_refused": rate(len(refused), len(invalid)),
        "invalid_files_right_code": rate(
            sum(predictions[d["id"]].get("error_code") == d["expected_failure"] for d in refused),
            len(invalid),
        ),
    }


def _outcome(document: Label, predictions: dict[str, Prediction]) -> str:
    prediction = predictions.get(document["id"])
    return prediction["outcome"] if prediction else "no_prediction"


def invoice_scores(results: Sequence[InvoiceResult]) -> dict[str, Any]:
    labelled = [r for r in results if r.label]
    paged = [
        r
        for r in labelled
        if r.document.get("type") not in SPREADSHEETS and r.label and "page_end" in r.label
    ]
    return {
        "found": rate(sum(r.is_match for r in labelled), len(labelled)),
        "all_fields_right": rate(sum(r.is_right for r in labelled), len(labelled)),
        "right_page_range": rate(sum(_same_pages(r) for r in paged), len(paged)),
        "surplus": sum(r.label is None for r in results),
    }


def _same_pages(result: InvoiceResult) -> bool:
    if not (result.label and result.prediction):
        return False
    return all(result.label[k] == result.prediction.get(k) for k in ("page_start", "page_end"))


def timing_scores(documents: Sequence[Label], predictions: dict[str, Prediction]) -> dict[str, Any]:
    """Seconds, for valid documents that finished. Waiting in the queue is kept apart."""
    processing: dict[str, list[float]] = defaultdict(list)
    per_page: list[float] = []
    queue: list[float] = []
    costs: list[Decimal] = []
    stages: dict[str, list[float]] = defaultdict(list)
    for document in documents:
        prediction = predictions.get(document["id"])
        if not prediction or document.get("expected_failure"):
            continue
        times = prediction.get("document") or {}
        started, finished = _time(times.get("started_at")), _time(times.get("finished_at"))
        created = _time(times.get("created_at"))
        if prediction["outcome"] not in FINISHED or not started or not finished:
            continue
        seconds = (finished - started).total_seconds()
        processing["all"].append(seconds)
        processing[document["type"]].append(seconds)
        pages = times.get("pages_total") or document.get("page_count")
        if pages:
            per_page.append(seconds / pages)
        if times.get("llm_cost_usd") is not None:
            costs.append(Decimal(times["llm_cost_usd"]))
        if created:
            queue.append((started - created).total_seconds())
        per_stage: Counter[str] = Counter()
        for event in prediction.get("history") or []:
            per_stage[event["stage"]] += event.get("duration_ms") or 0
        for stage, milliseconds in per_stage.items():
            stages[stage].append(milliseconds / 1000)
    return {
        "processing_seconds": distribution(processing.pop("all", [])),
        "processing_seconds_per_page": distribution(per_page),
        "queue_seconds": distribution(queue),
        "cost_usd": {"total": str(sum(costs)), "documents": len(costs)},
        "processing_seconds_by_type": {k: distribution(v) for k, v in sorted(processing.items())},
        "work_seconds_by_stage": {k: distribution(v) for k, v in stages.items()},
    }


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def invoice_layout(result: InvoiceResult) -> str:
    layouts = result.document.get("layouts") or ["unknown"]
    invoices = result.document["invoices"]
    if len(layouts) == len(invoices):
        position = next(i for i, label in enumerate(invoices) if label is result.label)
        return layouts[position]
    return layouts[0]


def invoice_severity(result: InvoiceResult) -> str:
    """The worst page of the invoice, from 1 (light) to 3 (heavy)."""
    pages = result.document.get("degradation") or []
    label = result.label or {}
    used = pages[label.get("page_start", 1) - 1 : label.get("page_end", len(pages))]
    worst = max((page["severity"] for page in used if page), default=0)
    return f"severity {worst}" if worst else "clean"


def breakdown(
    results: Sequence[InvoiceResult],
    fields: Sequence[str],
    key: Callable[[InvoiceResult], str],
) -> dict[str, Any]:
    groups: dict[str, list[InvoiceResult]] = defaultdict(list)
    for result in results:
        if result.label:
            groups[key(result)].append(result)
    return {
        name: {
            "invoices": len(rows),
            "field_accuracy": field_scores(rows, fields)["accuracy"],
            "line_item_f1": line_item_scores(rows)["f1"],
        }
        for name, rows in sorted(groups.items())
    }


def evaluate(
    documents: Sequence[Label],
    predictions: dict[str, Prediction],
    *,
    fields: Sequence[str] = FIELDS,
    familiar_layouts: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """`fields` lists what the labels cover; a dataset without tax labels leaves tax out.

    `familiar_layouts` are the designs seen in the dev split. When given, accuracy is also
    split into known and new layouts.
    """
    results = [
        result
        for document in documents
        for result in compare_document(document, predictions.get(document["id"]), fields)
    ]
    groups: dict[str, Callable[[InvoiceResult], str]] = {
        "type": lambda r: r.document["type"],
        "layout": invoice_layout,
        "image_quality": invoice_severity,
    }
    if familiar_layouts:
        groups["layout_seen_in_dev"] = lambda r: (
            "seen" if invoice_layout(r) in familiar_layouts else "new"
        )
    # Code copies spreadsheet cells, so they say little about reading a page.
    on_paper = [r for r in results if r.document["type"] not in SPREADSHEETS]
    return {
        "documents": document_scores(documents, predictions),
        "invoices": invoice_scores(results),
        "fields": {
            "all": field_scores(results, fields),
            **{name: field_scores(results, [name]) for name in fields},
        },
        "fields_without_spreadsheets": field_scores(on_paper, fields),
        "exact_text": {n: exact_text_rate(results, n) for n in TEXTS if n in fields},
        "line_items": line_item_scores(results),
        "line_items_numbers_only": line_item_scores(results, with_description=False),
        "issues": issue_scores(results),
        "review": review_scores(results),
        "timing": timing_scores(documents, predictions),
        "breakdown": {name: breakdown(results, fields, key) for name, key in groups.items()},
    }
