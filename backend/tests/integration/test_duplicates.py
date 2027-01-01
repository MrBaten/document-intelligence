import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event

from app.db.models import Invoice
from app.db.session import engine
from app.validation.duplicates import find_duplicates, later_documents
from tests.integration.factories import make_document

START = datetime(2026, 1, 1, tzinfo=UTC)


def add_invoices(db, document, rows):
    names = ("supplier_key", "number_key", "invoice_date", "total", "currency")
    invoices = [
        Invoice(
            document_id=document.id,
            position=position,
            page_start=1,
            page_end=1,
            invoice_number=row[1],
            extraction={},
            **dict(zip(names, row, strict=True)),
        )
        for position, row in enumerate(rows)
    ]
    db.add_all(invoices)
    db.commit()
    return invoices


def register(size, first=0):
    day = date(2026, 3, 14)
    return [("northwind", f"R{first + n}", day, Decimal(first + n + 1), "EUR") for n in range(size)]


def messages(found):
    return {invoice_id: [issue.message for issue in issues] for invoice_id, issues in found.items()}


@pytest.fixture
def statements():
    sent = []

    def note(connection, cursor, statement, parameters, *rest):
        sent.append((statement, len(parameters)))

    event.listen(engine, "before_cursor_execute", note)
    yield sent
    event.remove(engine, "before_cursor_execute", note)


def test_statements_do_not_grow_with_the_register(db, statements):
    """One value list for a register of 5,000 invoices once took the database server down."""
    first = make_document(db, filename="first.xlsx", created_at=START)
    add_invoices(db, first, register(300))
    second = make_document(db, created_at=START + timedelta(days=1))
    invoices = add_invoices(db, second, register(300, first=290))

    statements.clear()
    found = find_duplicates(db, second, invoices)
    later = later_documents(db, first)

    text = "This supplier's invoice number already exists in first.xlsx."
    assert messages(found) == {invoice.id: [text] for invoice in invoices[:10]}
    assert later == [second.id]
    assert max(count for _, count in statements) < 20
    assert max(len(statement) for statement, _ in statements) < 3000


def expected_duplicates(documents, document, invoices):
    """The rule written out: the earliest invoice before this one with the same values."""
    stored = [
        ((other.created_at, other.id, row.position), other, row)
        for other, rows in documents
        for row in rows
    ]
    stored.sort(key=lambda item: item[0])

    def earliest(invoice, *names):
        values = [getattr(invoice, name) for name in names]
        own = (document.created_at, document.id, invoice.position)
        for place, other, row in stored:
            if place < own and values == [getattr(row, name) for name in names]:
                return other, row
        return None

    expected = {}
    for invoice in invoices:
        if invoice.supplier_key and invoice.number_key:
            if match := earliest(invoice, "supplier_key", "number_key"):
                text = f"This supplier's invoice number already exists in {match[0].filename}."
                expected[invoice.id] = [text]
                continue
        if invoice.supplier_key and invoice.invoice_date and invoice.total:
            if match := earliest(invoice, "supplier_key", "invoice_date", "total", "currency"):
                name = match[1].invoice_number or "without a number"
                text = f"Same supplier, date and total as invoice {name} in {match[0].filename}."
                expected[invoice.id] = [text]
    return expected


def expected_later(documents, document, invoices):
    def keys(invoice):
        found = set()
        if invoice.supplier_key and invoice.number_key:
            found.add((invoice.supplier_key, invoice.number_key))
        if invoice.supplier_key and invoice.invoice_date and invoice.total:
            found.add((invoice.supplier_key, invoice.invoice_date, invoice.total))
        return found

    own = set().union(*map(keys, invoices))
    return sorted(
        other.id
        for other, rows in documents
        if (other.created_at, other.id) > (document.created_at, document.id)
        and any(own & keys(row) for row in rows)
    )


@pytest.mark.parametrize("seed", range(3))
def test_varied_invoices_follow_the_rule(db, seed):
    pick = random.Random(seed)  # noqa: S311
    documents = []
    for n in range(12):
        # Some documents share a time, so that their id decides.
        created = START + timedelta(days=pick.randrange(8))
        document = make_document(db, filename=f"{n}.xlsx", created_at=created)
        rows = [
            (
                pick.choice(["northwind", "fabrikam", "contoso", None]),
                pick.choice([f"N{pick.randrange(60)}", None]),
                pick.choice([date(2026, 3, 1), date(2026, 3, 2), None]),
                pick.choice([*map(Decimal, range(4)), None]),
                pick.choice(["EUR", "USD", None]),
            )
            for _ in range([1, 2, 8, 20][n % 4])
        ]
        documents.append((document, add_invoices(db, document, rows)))

    kinds = set()
    for document, invoices in documents:
        expected = expected_duplicates(documents, document, invoices)
        found = find_duplicates(db, document, invoices)
        assert messages(found) == expected
        kinds.update(issue.code for issues in found.values() for issue in issues)
        for invoice in invoices:
            alone = messages(find_duplicates(db, document, [invoice]))
            assert alone == {k: v for k, v in expected.items() if k == invoice.id}
        assert later_documents(db, document) == expected_later(documents, document, invoices)
    assert kinds == {"duplicate_invoice", "possible_duplicate"}


@pytest.mark.parametrize("whole_document", [False, True])
def test_changes_that_are_not_saved_yet_are_checked(db, whole_document):
    first = make_document(db, filename="first.xlsx", created_at=START)
    add_invoices(db, first, register(2))
    second = make_document(db, created_at=START + timedelta(days=1))
    invoices = add_invoices(db, second, register(2, first=10))
    invoices[1].number_key = "R0"
    found = find_duplicates(db, second, invoices if whole_document else invoices[1:])
    text = "This supplier's invoice number already exists in first.xlsx."
    assert messages(found) == {invoices[1].id: [text]}
    assert later_documents(db, first) == [second.id]


@pytest.mark.parametrize("size", [1, 2])
@pytest.mark.parametrize(
    ("day", "total"), [(date(2026, 3, 14), Decimal(0)), (date(2026, 3, 14), None), (None, 120)]
)
def test_zero_or_missing_values_do_not_make_a_match(db, size, day, total):
    documents = []
    for n in range(2):
        document = make_document(db, created_at=START + timedelta(days=n))
        rows = [("northwind", None, day, total, "EUR")] * size
        documents.append((document, add_invoices(db, document, rows)))
    (first, _), (second, invoices) = documents
    assert find_duplicates(db, second, invoices) == {}
    assert later_documents(db, first) == []


@pytest.mark.parametrize("size", [1, 3])
@pytest.mark.parametrize(
    ("first_type", "second_type", "flagged"),
    [
        ("pdf", "xlsx", False),
        ("csv", "jpg", False),
        ("pdf", "pdf", True),
        ("png", "pdf", True),
        ("xlsx", "csv", True),
    ],
)
@pytest.mark.parametrize("numbered", [True, False])
def test_a_register_row_is_not_a_copy_of_the_invoice_it_lists(
    db, first_type, second_type, flagged, size, numbered
):
    rows = [(row[0], row[1] if numbered else None, *row[2:]) for row in register(size)]
    first = make_document(db, file_type=first_type, created_at=START)
    add_invoices(db, first, rows)
    second = make_document(db, file_type=second_type, created_at=START + timedelta(days=1))
    invoices = add_invoices(db, second, rows)
    found = find_duplicates(db, second, invoices)
    assert set(found) == ({invoice.id for invoice in invoices} if flagged else set())
    assert later_documents(db, first) == ([second.id] if flagged else [])


def test_a_register_between_two_copies_does_not_hide_the_first(db):
    documents = []
    for day, file_type in enumerate(("pdf", "xlsx", "pdf")):
        name = f"{day}.{file_type}"
        document = make_document(
            db, filename=name, file_type=file_type, created_at=START + timedelta(days=day)
        )
        documents.append((document, add_invoices(db, document, register(2))))
    (first, _), _, (last, invoices) = documents
    text = "This supplier's invoice number already exists in 0.pdf."
    assert messages(find_duplicates(db, last, invoices)) == {i.id: [text] for i in invoices}
    assert later_documents(db, first) == [last.id]
