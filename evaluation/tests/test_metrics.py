"""Hand-worked examples. Every expected number below was computed on paper."""

from typing import Any

import pytest

import metrics
from metrics import Outcome, evaluate


def invoice(**values: Any) -> dict[str, Any]:
    base = {
        "page_start": 1,
        "page_end": 1,
        "invoice_number": "INV-1",
        "invoice_date": "2025-03-14",
        "supplier_name": "Acme Ltd.",
        "customer_name": "Bolt & Sons",
        "currency": "EUR",
        "subtotal": "100",
        "tax": "20",
        "discount": None,
        "shipping": None,
        "total": "120",
        "line_items": [],
    }
    return base | values


def labelled(**values: Any) -> dict[str, Any]:
    return invoice(**({"expected_issues": [], "duplicate_group": None} | values))


def predicted(**values: Any) -> dict[str, Any]:
    return invoice(**({"issues": [], "needs_review": False, "model": "m"} | values))


def document(*labels: dict[str, Any], name: str = "d1", **values: Any) -> dict[str, Any]:
    return {
        "id": name, "type": "digital_pdf", "page_count": 1, "layouts": ["classic"],
        "degradation": [None], "expected_failure": None, "invoices": list(labels),
    } | values  # fmt: skip


def prediction(*invoices: dict[str, Any], outcome: str = "completed", **values: Any):
    return {
        "outcome": outcome, "error_code": None, "document": None, "history": [],
        "invoices": list(invoices),
    } | values  # fmt: skip


def outcome_of(name: str, expected: Any, actual: Any, **label_values: Any) -> Outcome:
    return metrics.field_outcome(name, labelled(**{name: expected}, **label_values), actual)


@pytest.mark.parametrize(
    ("name", "expected", "actual", "result"),
    [
        ("total", "10.5", "10.50", Outcome.CORRECT),
        ("total", "10.50", "10.51", Outcome.WRONG),
        ("total", "10", "-10", Outcome.WRONG),
        ("discount", "5", "-5", Outcome.CORRECT),
        ("total", "10", None, Outcome.MISSED),
        ("discount", None, "0", Outcome.INVENTED),
        ("tax", "0", "0", Outcome.CORRECT),
        ("discount", None, None, Outcome.CORRECTLY_EMPTY),
        ("invoice_number", "RE-001", " re - 001", Outcome.CORRECT),
        ("invoice_number", "RE-001", "RE001", Outcome.WRONG),
        ("invoice_number", "4711", "#4711", Outcome.CORRECT),
        ("supplier_name", "Acme Ltd.", "ACME  LTD", Outcome.CORRECT),
        ("supplier_name", "Acme Ltd.", "Acme", Outcome.WRONG),
        ("supplier_name", "Müller AG", "Muller AG", Outcome.WRONG),
        ("customer_name", "O'Dwyer-Quill", "O’Dwyer Quill", Outcome.CORRECT),
        ("customer_name", None, "  ", Outcome.CORRECTLY_EMPTY),
        ("currency", "EUR", "eur", Outcome.CORRECT),
        ("currency", "EUR", "USD", Outcome.WRONG),
    ],
)
def test_comparison_rules(name, expected, actual, result):
    assert outcome_of(name, expected, actual) is result


def test_both_readings_of_an_ambiguous_date_are_accepted():
    dates = ["2025-04-03", "2025-03-04"]
    assert outcome_of("invoice_date", dates[0], dates[1], acceptable_dates=dates) == "correct"
    assert outcome_of("invoice_date", dates[0], "2025-04-04", acceptable_dates=dates) == "wrong"
    assert outcome_of("invoice_date", dates[0], dates[1]) == "wrong"


def test_wilson_interval_matches_published_values():
    # 8 of 10: the textbook interval is 0.490 to 0.943.
    low, high = metrics.wilson(8, 10)
    assert (round(low, 3), round(high, 3)) == (0.490, 0.943)
    low, high = metrics.wilson(0, 20)
    assert low == 0
    assert round(high, 3) == 0.161
    assert metrics.wilson(0, 0) is None


def test_percentile_interpolates():
    assert metrics.percentile([4, 1, 3, 2], 0.5) == 2.5
    assert metrics.percentile(range(1, 21), 0.95) == pytest.approx(19.05)
    assert metrics.percentile([7], 0.95) == 7
    assert metrics.percentile([], 0.5) is None


def test_matching_ignores_order_and_leaves_strangers_unpaired():
    labels = [
        labelled(invoice_number="A", total="1", supplier_name="X", customer_name=None),
        labelled(invoice_number="B", total="2", supplier_name="X", customer_name=None),
        labelled(invoice_number="C", total="3", supplier_name="X", customer_name=None),
    ]
    found = [
        predicted(invoice_number="B", total="2", supplier_name="X", customer_name=None),
        predicted(invoice_number="A", total="9", supplier_name="X", customer_name=None),
        predicted(
            invoice_number="Total", total="6", supplier_name=None, customer_name=None,
            invoice_date=None,
        ),
    ]  # fmt: skip
    pairs = metrics.match_invoices(labels, found)
    assert sorted(p for p in pairs if None not in p) == [(0, 1), (1, 0)]
    assert (2, None) in pairs
    assert (None, 2) in pairs


def test_a_misread_invoice_is_paired_by_its_own_page():
    nothing = {"invoice_number": "?", "invoice_date": None, "supplier_name": "?",
               "customer_name": None, "total": "0"}  # fmt: skip
    labels = [labelled(page_start=1), labelled(page_start=2, invoice_number="INV-2")]
    found = [predicted(page_start=2, **nothing), predicted(page_start=1)]
    assert sorted(metrics.match_invoices(labels, found)) == [(0, 1), (1, 0)]


def test_single_invoice_with_nothing_right_is_wrong_not_invented():
    label = labelled(discount=None)
    wrong = predicted(
        invoice_number="x", invoice_date="1999-01-01", supplier_name="x", customer_name="x",
        currency="USD", subtotal="1", tax="1", total="1",
    )  # fmt: skip
    scores = evaluate([document(label)], {"d1": prediction(wrong)})
    assert scores["fields"]["all"]["wrong"]["count"] == 8
    assert scores["fields"]["all"]["missed"]["count"] == 0
    assert scores["fields"]["all"]["values_on_unlabelled_invoices"] == 0


def test_field_rates():
    # Eight printed values and two empty ones. One wrong, one missed, one invented.
    found = predicted(total="121", tax=None, discount="3")
    scores = evaluate([document(labelled())], {"d1": prediction(found)})["fields"]["all"]
    assert (scores["accuracy"]["count"], scores["accuracy"]["n"]) == (6, 8)
    assert scores["wrong"]["count"] == 1
    assert scores["missed"]["count"] == 1
    assert (scores["invented"]["count"], scores["invented"]["n"]) == (1, 2)
    # Six right values out of the eight that were returned.
    assert (scores["precision"]["count"], scores["precision"]["n"]) == (6, 8)


def test_values_on_an_invoice_that_does_not_exist_lower_precision_only():
    extra = predicted(
        page_start=3, invoice_number="Total", invoice_date=None, supplier_name=None,
        customer_name=None, currency=None, subtotal=None, tax=None, total="999",
    )  # fmt: skip
    scores = evaluate([document(labelled())], {"d1": prediction(predicted(), extra)})
    assert scores["invoices"]["surplus"] == 1
    assert scores["fields"]["all"]["accuracy"]["value"] == 1
    assert (scores["fields"]["all"]["precision"]["n"]) == 10
    assert scores["fields"]["all"]["invented"]["count"] == 0


@pytest.mark.parametrize("result", [None, prediction(outcome="failed", error_code="x")])
def test_failed_and_absent_documents_count_as_missed(result):
    lines = [{"description": "a", "quantity": "1", "unit_price": "2", "amount": "2"}]
    documents = [
        document(labelled(line_items=lines), name="ok"),
        document(
            labelled(line_items=lines, expected_issues=[{"code": "total_mismatch", "field": None}]),
            name="bad",
        ),
    ]
    predictions = {"ok": prediction(predicted(line_items=lines))}
    if result:
        predictions["bad"] = result
    scores = evaluate(documents, predictions)
    assert (scores["documents"]["processed"]["count"], scores["documents"]["processed"]["n"]) == (
        1,
        2,
    )
    assert [f["id"] for f in scores["documents"]["failed"]] == ["bad"]
    accuracy = scores["fields"]["all"]["accuracy"]
    assert (accuracy["count"], accuracy["n"]) == (8, 16)
    # An unread document says nothing about inventing values: only the read one counts.
    assert scores["fields"]["all"]["invented"]["n"] == 2
    assert (scores["line_items"]["recall"]["count"], scores["line_items"]["recall"]["n"]) == (1, 2)
    assert scores["issues"]["planted"]["recall"] == metrics.rate(0, 1)
    assert scores["invoices"]["all_fields_right"]["n"] == 2


def test_line_items_are_compared_as_a_multiset():
    line = {"description": "Bolt, M10", "quantity": "2", "unit_price": "1.50", "amount": "3"}
    other = {"description": "Nut", "quantity": None, "unit_price": None, "amount": "4"}
    label = labelled(line_items=[line, line, other])
    found = predicted(
        line_items=[
            other,
            line | {"description": "bolt M10", "amount": "3.00"},
            line | {"amount": "3.01"},
            line | {"description": "Bolt M1O"},
        ]
    )
    scores = evaluate([document(label)], {"d1": prediction(found)})
    strict = scores["line_items"]
    assert (strict["precision"]["count"], strict["precision"]["n"]) == (2, 4)
    assert (strict["recall"]["count"], strict["recall"]["n"]) == (2, 3)
    assert strict["f1"] == pytest.approx(4 / 7, abs=1e-4)
    # Without descriptions the misread "M1O" line is right as well.
    assert scores["line_items_numbers_only"]["recall"]["count"] == 3


def test_unannotated_line_items_are_not_scored():
    lines = [{"description": "a", "quantity": None, "unit_price": None, "amount": "2"}]
    scores = evaluate(
        [document(labelled(line_items=None))], {"d1": prediction(predicted(line_items=lines))}
    )
    assert scores["line_items"]["precision"]["n"] == 0
    assert scores["line_items"]["f1"] is None


def test_only_labelled_fields_are_scored():
    scores = evaluate(
        [document(labelled())], {"d1": prediction(predicted(tax="99"))}, fields=("total",)
    )
    assert scores["fields"]["all"]["accuracy"]["n"] == 1
    assert scores["invoices"]["all_fields_right"]["value"] == 1


def issue(code: str, field: str | None = None) -> dict[str, Any]:
    return {"code": code, "field": field}


def test_issue_detection():
    documents = [
        document(labelled(expected_issues=[issue("total_mismatch")]), name="a"),
        document(labelled(expected_issues=[issue("date_ambiguous", "invoice_date")]), name="b"),
        document(
            labelled(tax=None, subtotal=None, expected_issues=[
                issue("missing_field", "tax"), issue("missing_field", "subtotal"),
            ]), name="c",
        ),
    ]  # fmt: skip
    predictions = {
        "a": prediction(predicted(issues=[issue("total_mismatch", "total")] * 2)),
        "b": prediction(predicted(issues=[issue("line_sum_mismatch"), issue("low_confidence")])),
        "c": prediction(predicted(tax=None, issues=[issue("missing_field", "tax")])),
    }
    scores = evaluate(documents, predictions)["issues"]
    # Found the total, missed the date, raised one false alarm about the sum.
    assert scores["planted"]["precision"] == metrics.rate(1, 2)
    assert scores["planted"]["recall"] == metrics.rate(1, 2)
    assert scores["by_code"]["missing_field"]["recall"] == metrics.rate(1, 2)
    assert scores["by_code"]["missing_field"]["precision"] == metrics.rate(1, 1)


@pytest.mark.parametrize(
    ("flags", "found", "predicted_count"),
    [
        ([True, False, False], 1, 1),
        ([False, True, False], 1, 1),
        ([True, True, False], 1, 1),
        ([False, False, False], 0, 0),
        ([True, False, True], 1, 2),
    ],
)
def test_either_copy_may_be_reported_as_the_duplicate(flags, found, predicted_count):
    groups = ["g", "g", None]
    documents = [
        document(labelled(duplicate_group=group), name=str(index))
        for index, group in enumerate(groups)
    ]
    predictions = {
        str(index): prediction(predicted(issues=[issue("possible_duplicate")] if flag else []))
        for index, flag in enumerate(flags)
    }
    scores = evaluate(documents, predictions)["issues"]["by_code"]["duplicate"]
    assert scores["recall"] == metrics.rate(found, 1)
    assert scores["precision"] == metrics.rate(found, predicted_count)


def test_review_flag():
    planted = [issue("line_sum_mismatch")]
    documents = [
        document(labelled(), name="flagged-wrong"),
        document(labelled(), name="flagged-right"),
        document(labelled(expected_issues=planted), name="flagged-for-a-reason"),
        document(labelled(), name="silent-wrong"),
        document(labelled(), name="silent-right"),
    ]
    predictions = {
        "flagged-wrong": prediction(
            predicted(total="1", discount="2", tax=None, needs_review=True)
        ),
        "flagged-right": prediction(predicted(needs_review=True)),
        "flagged-for-a-reason": prediction(predicted(needs_review=True)),
        "silent-wrong": prediction(predicted(customer_name="Nobody")),
        "silent-right": prediction(predicted()),
    }
    scores = evaluate(documents, predictions)["review"]
    assert scores["flagged_invoices"] == metrics.rate(3, 5)
    assert scores["wrong_values_flagged"] == metrics.rate(2, 3)
    assert scores["missed_values_flagged"] == metrics.rate(1, 1)
    assert scores["flagged_but_right"] == metrics.rate(2, 3)
    assert scores["flagged_without_reason"] == metrics.rate(1, 3)
    assert scores["unflagged_with_error"] == metrics.rate(1, 2)


def test_invalid_files():
    documents = [
        document(name=name, expected_failure="corrupted_file") for name in ("a", "b", "c", "d")
    ]
    predictions = {
        "a": prediction(outcome="rejected", error_code="corrupted_file"),
        "b": prediction(outcome="failed", error_code="internal_error"),
        "c": prediction(predicted()),
    }
    scores = evaluate(documents, predictions)
    assert scores["documents"]["invalid_files_refused"] == metrics.rate(2, 4)
    assert scores["documents"]["invalid_files_right_code"] == metrics.rate(1, 4)
    assert scores["documents"]["processed"]["n"] == 0
    assert scores["invoices"]["surplus"] == 1


def test_time_excludes_the_queue_and_unfinished_documents():
    times = {
        "created_at": "2026-01-01T10:00:00+00:00",
        "started_at": "2026-01-01T10:00:30Z",
        "finished_at": "2026-01-01T10:00:42.5+00:00",
        "pages_total": 5,
    }
    history = [
        {"stage": "read", "duration_ms": 2000},
        {"stage": "read", "duration_ms": 1000},
        {"stage": "extract", "duration_ms": None},
    ]
    documents = [document(labelled(), name="a"), document(labelled(), name="b")]
    predictions = {
        "a": prediction(predicted(), document=times, history=history),
        "b": prediction(outcome="failed", document=times),
    }
    timing = evaluate(documents, predictions)["timing"]
    assert timing["processing_seconds"] == {"median": 12.5, "p95": 12.5, "n": 1}
    assert timing["processing_seconds_per_page"]["median"] == 2.5
    assert timing["queue_seconds"]["median"] == 30
    assert timing["work_seconds_by_stage"]["read"]["median"] == 3


def test_breakdown_uses_the_layout_and_pages_of_each_invoice():
    settings = {"severity": 2}
    mixed = document(
        labelled(page_start=1, page_end=1),
        labelled(page_start=2, page_end=3, invoice_number="INV-2"),
        layouts=["classic", "gst"],
        degradation=[None, None, settings],
    )
    found = prediction(predicted(), predicted(page_start=2, invoice_number="bad", total="1"))
    scores = evaluate([mixed], {"d1": found}, familiar_layouts=frozenset({"classic"}))
    groups = scores["breakdown"]
    assert groups["layout_seen_in_dev"]["seen"]["field_accuracy"]["value"] == 1
    assert groups["layout_seen_in_dev"]["new"]["field_accuracy"]["count"] == 6
    assert groups["image_quality"]["clean"]["invoices"] == 1
    assert groups["image_quality"]["severity 2"]["field_accuracy"]["count"] == 6


def test_spreadsheets_are_left_out_of_the_page_reading_score():
    documents = [
        document(labelled(), name="sheet", type="csv"),
        document(labelled(), name="page"),
    ]
    predictions = {
        "sheet": prediction(predicted()),
        "page": prediction(predicted(total="1", discount="5")),
    }
    scores = evaluate(documents, predictions)
    assert scores["fields"]["all"]["accuracy"] == metrics.rate(15, 16)
    assert scores["fields_without_spreadsheets"]["accuracy"] == metrics.rate(7, 8)
    assert scores["fields_without_spreadsheets"]["invented"] == metrics.rate(1, 2)
