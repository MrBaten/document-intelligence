import io
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from pydantic import ValidationError

from app.api.insights import get_question_client
from app.core.config import get_settings
from app.db.models import ValidationIssue
from app.extraction.llm import LlmError
from app.insights.questions import QuestionReply
from app.main import app
from app.schemas.pipeline import LlmUsage
from tests.integration.factories import make_document, make_invoice

REPLY = {
    "answerable": True, "operation": "sum", "measure": "total", "group_by": "none",
    "order": "highest", "limit": 0, "supplier": "", "customer": "", "invoice_number": "",
    "currency": "", "date_from": "", "date_to": "", "total_min": "", "total_max": "",
    "review": "any",
}  # fmt: skip


class Interpreter:
    """Stands in for the model: returns the lookup the test expects it to make."""

    def __init__(self, **values):
        self.values, self.seen = values, []

    def complete(self, *, system, user, reply_type, images=()):
        self.seen.append(user)
        if error := self.values.get("error"):
            raise error
        return QuestionReply(**REPLY | self.values), LlmUsage(model="test/model")


@pytest.fixture
def ask(client):
    def send(question="How much?", **values):
        interpreter = Interpreter(**values)
        app.dependency_overrides[get_question_client] = lambda: interpreter
        response = client.post("/api/v1/questions", json={"question": question})
        response.seen = interpreter.seen
        return response

    yield send
    app.dependency_overrides.clear()


def figures(response):
    assert response.status_code == 200, response.text
    body = response.json()
    return [
        (row["label"], part["currency"], row["value"], row["invoices"])
        for part in body["parts"]
        for row in part["rows"]
    ]


def fill(db):
    """Two suppliers, two currencies, three months."""
    document = make_document(db)
    for position, (supplier, currency, day, total) in enumerate(
        [
            ("Northwind Traders", "EUR", date(2026, 1, 5), "100.10"),
            ("Northwind Traders", "EUR", date(2026, 2, 5), "200.20"),
            ("Desk Supply Ltd", "EUR", date(2026, 2, 9), "50"),
            ("Desk Supply Ltd", "JPY", date(2026, 3, 1), "9000"),
        ]
    ):
        make_invoice(
            db, document, position, supplier_name=supplier, currency=currency, invoice_date=day,
            total=Decimal(total), needs_review=position == 2,
        )  # fmt: skip
    return document


def test_dashboard_of_an_empty_system(client):
    body = client.get("/api/v1/dashboard").json()
    assert body["invoices"] == body["needs_review"] == 0
    assert body["currencies"] == body["issues"] == []
    assert body["ai_cost_usd"] == "0"


def test_dashboard_keeps_currencies_apart(client, db):
    fill(db)
    make_document(db, status="failed")
    body = client.get("/api/v1/dashboard").json()
    assert body["documents"]["completed"] == body["documents"]["failed"] == 1
    assert (body["invoices"], body["needs_review"], body["copies"]) == (4, 1, 0)
    euro, yen = body["currencies"]
    assert (euro["currency"], euro["total"], euro["invoices"]) == ("EUR", "350.3", 3)
    assert euro["suppliers"] == [
        {"label": "Northwind Traders", "total": "300.3", "invoices": 2},
        {"label": "Desk Supply Ltd", "total": "50", "invoices": 1},
    ]
    assert [(row["label"], row["total"]) for row in euro["months"]] == [
        ("2026-01", "100.1"),
        ("2026-02", "250.2"),
    ]
    assert (yen["currency"], yen["total"]) == ("JPY", "9000")


def test_an_invoice_that_is_also_in_a_register_counts_once(client, db, ask):
    make_invoice(db, make_document(db), total=Decimal("120"))
    register = make_document(db, filename="register.xlsx", file_type="xlsx")
    make_invoice(db, register, total=Decimal("999"), needs_review=True)
    # Without a number nothing shows that two invoices are the same one.
    make_invoice(db, register, 1, invoice_number=None, total=Decimal("1"))
    make_invoice(db, register, 2, invoice_number=None, total=Decimal("1"))
    body = client.get("/api/v1/dashboard").json()
    assert (body["invoices"], body["copies"]) == (4, 1)
    assert body["currencies"][0]["total"] == "122"
    answer = ask()
    assert figures(answer) == [(None, "EUR", "122", 3)]
    assert answer.json()["parts"][0]["copies"] == 1


def test_an_amount_filter_does_not_bring_back_the_wrong_copy(db, ask):
    make_invoice(db, make_document(db), total=Decimal("120"))
    make_invoice(db, make_document(db), total=Decimal("999"), needs_review=True)
    body = ask("Spent on invoices over 500", total_min="500").json()
    assert body["parts"] == []
    waiting = ask("How many need review?", operation="count", review="needed")
    assert figures(waiting) == [(None, None, "1", 1)]


def test_numbers_that_start_again_each_year_are_different_invoices(client, db):
    document = make_document(db)
    for position, (year, total) in enumerate([(2025, "100"), (2026, "700")]):
        make_invoice(
            db, document, position,
            invoice_number="1", invoice_date=date(year, 1, 5), total=Decimal(total),
        )  # fmt: skip
    body = client.get("/api/v1/dashboard").json()
    assert (body["currencies"][0]["total"], body["copies"]) == ("800", 0)


def test_dashboard_reports_what_it_left_out(client, db):
    document = make_document(db)
    make_invoice(db, document, 0, currency=None)
    second = make_invoice(db, document, 1, total=None)
    for code, accepted in (("missing_field", False), ("total_mismatch", True)):
        issue = ValidationIssue(
            invoice_id=second.id, code=code, severity="error", message="", accepted=accepted
        )
        db.add(issue)
    db.commit()
    body = client.get("/api/v1/dashboard").json()
    assert body["without_amount"] == 2
    assert body["currencies"] == []
    assert body["issues"] == [{"code": "missing_field", "severity": "error", "invoices": 1}]


def test_dashboard_and_questions_need_a_session(anonymous):
    assert anonymous.get("/api/v1/dashboard").status_code == 401
    assert anonymous.post("/api/v1/questions", json={"question": "How many?"}).status_code == 401


def test_sum_is_given_for_each_currency(db, ask):
    fill(db)
    answer = ask("How much did we spend?")
    assert figures(answer) == [(None, "EUR", "350.3", 3), (None, "JPY", "9000", 1)]
    body = answer.json()
    assert body["kind"] == "amount"
    assert [(part["needs_review"], len(part["invoices"])) for part in body["parts"]] == [
        (1, 3),
        (0, 1),
    ]


def test_best_supplier_with_the_invoices_behind_it(db, ask):
    fill(db)
    answer = ask("Which supplier cost most in EUR?", group_by="supplier", limit=1, currency="EUR")
    assert figures(answer) == [("Northwind Traders", "EUR", "300.3", 2)]
    [part] = answer.json()["parts"]
    assert [invoice["total"] for invoice in part["invoices"]] == ["200.2", "100.1"]
    assert answer.json()["understood"] == [
        "Sum of total by supplier", "currency EUR", "highest first", "only the first one",
    ]  # fmt: skip


def test_months_in_order_and_date_limits(db, ask):
    fill(db)
    answer = ask(
        "Spending by month from February", group_by="month", order="oldest", date_from="2026-02-01"
    )
    assert figures(answer) == [("2026-02", "EUR", "250.2", 2), ("2026-03", "JPY", "9000", 1)]


def test_count_ignores_the_currency(db, ask):
    fill(db)
    assert figures(ask("How many?", operation="count")) == [(None, None, "4", 4)]
    by_supplier = ask("How many by supplier?", operation="count", group_by="supplier")
    assert figures(by_supplier) == [
        ("Desk Supply Ltd", None, "2", 2),
        ("Northwind Traders", None, "2", 2),
    ]


@pytest.mark.parametrize("group", ["customer", "year", "currency"])
def test_average_by_other_groups(db, ask, group):
    fill(db)
    answer = ask("Average?", operation="average", group_by=group, currency="EUR")
    label = {"customer": "Contoso", "year": "2026", "currency": "EUR"}[group]
    assert figures(answer) == [(label, "EUR", "116.77", 3)]


def test_largest_invoices_are_listed_one_currency_at_a_time(db, ask):
    fill(db)
    body = ask("The two largest?", operation="list", limit=2).json()
    euro, yen = body["parts"]
    assert (euro["currency"], euro["rows"], euro["total_invoices"]) == ("EUR", [], 3)
    assert [invoice["total"] for invoice in euro["invoices"]] == ["200.2", "100.1"]
    assert [invoice["total"] for invoice in yen["invoices"]] == ["9000"]
    assert body["understood"][-1] == "only the first 2"


def test_the_order_of_currencies_does_not_depend_on_the_groups_shown(db, ask):
    document = make_document(db)
    for position, (supplier, currency) in enumerate(
        [("A", "EUR"), ("B", "EUR"), ("C", "EUR"), ("D", "AUD"), ("D", "AUD")]
    ):
        make_invoice(db, document, position, supplier_name=supplier, currency=currency)
    parts = ask("Best supplier?", group_by="supplier", limit=1).json()["parts"]
    assert [(part["currency"], part["total_invoices"]) for part in parts] == [
        ("EUR", 1),
        ("AUD", 2),
    ]


def test_every_currency_keeps_its_invoices_when_there_are_many(db, ask, monkeypatch):
    from app.insights import questions

    fill(db)
    monkeypatch.setattr(questions, "MAX_INVOICES", 1)
    parts = ask("How much?").json()["parts"]
    assert [len(part["invoices"]) for part in parts] == [1, 1]
    assert [part["total_invoices"] for part in parts] == [3, 1]


def test_groups_that_are_cut_off_are_mentioned_unless_a_number_was_asked_for(db, ask, monkeypatch):
    from app.insights import questions

    fill(db)
    monkeypatch.setattr(questions, "MAX_ROWS", 1)
    everything = ask("By supplier", group_by="supplier").json()
    assert everything["understood"][-1] == "only the first 1 shown"
    assert (
        ask("Best", group_by="supplier", limit=1).json()["understood"][-1] == "only the first one"
    )


def test_list_of_invoices_to_review(db, ask):
    fill(db)
    body = ask(
        "What from desk supply needs review?",
        operation="list", order="newest", supplier="desk supply", review="needed",
    ).json()  # fmt: skip
    [part] = body["parts"]
    assert part["currency"] is None
    assert [invoice["supplier_name"] for invoice in part["invoices"]] == ["Desk Supply Ltd"]
    assert (part["total_invoices"], part["needs_review"]) == (1, 1)


def test_nothing_found_is_not_a_zero_amount(db, ask):
    fill(db)
    body = ask("How much to Acme?", supplier="Acme").json()
    assert (body["answered"], body["parts"]) == (True, [])


def test_invoices_without_the_amount_are_reported(db, ask):
    document = make_document(db)
    make_invoice(db, document, 0, tax=None)
    make_invoice(db, document, 1, tax=Decimal("7"))
    answer = ask("How much tax?", measure="tax")
    assert figures(answer) == [(None, "EUR", "7", 1)]
    assert answer.json()["without_amount"] == 1


@pytest.mark.parametrize(
    "values",
    [
        {"answerable": False},
        {"supplier": "Northwind"},
        {"currency": "ZZZ"},
        {"date_from": "2026-03-01", "date_to": "2026-02-01"},
    ],
    ids=lambda values: "-".join(values),
)
def test_a_lookup_that_cannot_be_trusted_gives_no_answer(db, ask, values):
    fill(db)
    body = ask("How much did we spend?", **values).json()
    assert body["answered"] is False
    assert body["parts"] == []


@pytest.mark.parametrize(
    "values",
    [
        {"date_from": "last week"},
        {"date_to": "2026-02-30"},
        {"total_min": "lots"},
        {"total_max": "NaN"},
        {"total_max": "1e30"},
        {"total_min": "1e-20000"},
    ],
    ids=lambda values: "-".join(values),
)
def test_unreadable_values_make_the_reply_invalid(values):
    with pytest.raises(ValidationError):
        QuestionReply(**REPLY | values)


def test_the_model_gets_the_question_and_the_date_but_no_invoice(db, ask):
    fill(db)
    [seen] = ask("How much did we spend?").seen
    assert "How much did we spend?" in seen
    assert date.today().isoformat() in seen
    assert "Northwind" not in seen


def test_a_busy_model_is_reported(ask):
    response = ask(error=LlmError("llm_unavailable", "The AI service is busy.", transient=True))
    assert (response.status_code, response.json()["detail"]) == (503, "The AI service is busy.")


def test_questions_are_limited(ask, monkeypatch):
    monkeypatch.setattr(get_settings(), "questions_per_minute", 1)
    assert ask().status_code == 200
    assert ask().status_code == 429


@pytest.mark.parametrize("question", ["", "  a ", "x" * 301, "how\x00many"])
def test_unusable_questions_are_refused(ask, question):
    assert ask(question).status_code == 422


def test_excel_export_holds_numbers_dates_and_line_items(client, db):
    document = make_document(db)
    name = '=HYPERLINK("http://x")\x07\uffff'
    make_invoice(db, document, 0, supplier_name=name, needs_review=True)
    make_invoice(db, document, 1, supplier_name="Desk Supply", discount=None)
    response = client.get("/api/v1/invoices/export", params={"format": "xlsx", "supplier": "h"})
    assert response.headers["content-disposition"] == 'attachment; filename="invoices.xlsx"'
    book = load_workbook(io.BytesIO(response.content))
    heading, row = book["Invoices"].iter_rows()
    values = dict(zip([cell.value for cell in heading], row, strict=True))
    assert values["Supplier"].value == '=HYPERLINK("http://x")'
    assert values["Supplier"].data_type != "f"
    assert values["Total"].value == 120
    assert values["Invoice date"].value.date() == date(2026, 3, 14)
    assert values["Discount"].value is None
    assert values["Needs review"].value == "Yes"
    _, line = book["Line items"].iter_rows(values_only=True)
    assert line[4:] == (1, "Steel bolts", 10, 10, 100)


def test_long_sheets_continue_on_another_one(monkeypatch):
    from app.insights import workbook

    monkeypatch.setattr(workbook, "MAX_ROWS", 3)
    file = workbook.write_workbook([("Rows", [("Number", 10)], ([n] for n in range(5)))])
    book = load_workbook(file)
    assert book.sheetnames == ["Rows", "Rows 2", "Rows 3"]
    assert [row[0] for row in book["Rows 2"].values] == ["Number", 2, 3]
