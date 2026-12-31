import json
import time
from datetime import date
from decimal import Decimal

import pytest

from app.core.config import get_settings
from app.extraction.columns import field_for, is_ignored, is_summary
from app.extraction.llm import LlmError
from app.extraction.spreadsheet import extract_tables
from app.schemas.pipeline import SheetTable
from app.validation.rules import InvoiceValues, needs_review, validate_invoice
from tests.unit.extraction.helpers import answer, failure, field, invoice_reply

D = Decimal


def sheet(rows: list[list[str]], page: int = 1) -> SheetTable:
    return SheetTable(page_number=page, sheet_name=f"Sheet{page}", rows=rows)


def read(*tables: list[list[str]], client=None):
    return extract_tables([sheet(rows, page) for page, rows in enumerate(tables, 1)], client)[0]


def codes(invoice) -> list[str]:
    return [i.code for i in validate_invoice(InvoiceValues.from_extraction(invoice))]


REGISTER = [
    ["Invoice No", "Invoice Date", "Vendor", "Customer", "Currency", "Net", "VAT", "Total"],
    ["INV-1", "2026-04-03", "Acme Ltd", "Beta Inc", "EUR", "100.00", "20.00", "120.00"],
    ["INV-2", "2026-04-04", "Acme Ltd", "Beta Inc", "EUR", "200.00", "40.00", "240.00"],
]
LINES = [
    ["Invoice #", "Date", "Supplier", "Item", "Qty", "Unit Price", "Line Total", "Currency"],
    ["A-1", "2026-04-03", "Acme", "Bolt", "2", "5.00", "10.00", "EUR"],
    ["A-2", "2026-04-04", "Acme", "Saw", "1", "9.00", "9.00", "EUR"],
    ["A-1", "2026-04-03", "Acme", "Nut", "4", "1.50", "6.00", "EUR"],
]
FORM = [
    ["ACME Ltd", "", "", "INVOICE"],
    ["Invoice No:", "INV-9", "", "Date: 2026-04-03"],
    ["Supplier", "Acme Ltd", "Bill To", "Beta Inc"],
    [],
    ["Description", "Qty", "Unit Price", "Amount"],
    ["Widget", "2", "10.00", "20.00"],
    ["Bolt", "1", "5.00", "5.00"],
    [],
    ["", "", "Subtotal", "25.00"],
    ["", "", "VAT 20%", "5.00"],
    ["", "", "Total (EUR)", "30.00"],
]


# Register


def test_register_with_title_and_total_row():
    rows = [
        ["Purchase register 2026"],
        [],
        *REGISTER,
        [],
        ["Total", "", "", "", "", "300.00", "60.00", "360.00"],
    ]
    invoices = read(rows)
    assert [i.invoice_number.value for i in invoices] == ["INV-1", "INV-2"]
    first = invoices[0]
    assert first.invoice_date.value == date(2026, 4, 3)
    assert first.supplier_name.value == "Acme Ltd"
    assert (first.subtotal.value, first.tax.value, first.total.value) == (100, 20, 120)
    assert (first.total.evidence, first.total.page, first.total.grounded) == ("120.00", 1, True)
    assert codes(first) == ["missing_line_items"]


def test_total_row_without_a_label_is_not_an_invoice():
    assert len(read([*REGISTER, ["", "", "", "", "", "300.00", "60.00", "360.00"]])) == 2


def test_invoice_from_a_supplier_called_total_is_kept():
    row = ["INV-3", "2026-04-05", "Total", "Beta Inc", "EUR", "1.00", "0.20", "1.20"]
    assert len(read([*REGISTER, row])) == 3


def test_heading_row_repeated_for_printing_is_skipped():
    assert len(read([*REGISTER, REGISTER[0], *REGISTER[1:]])) == 4


def test_empty_cells_stay_empty_and_broken_ones_are_reported():
    rows = [
        REGISTER[0],
        ["INV-1", "31/02/2026", "", "Beta Inc", "EUR", "100.00", "#REF!", "abc"],
    ]
    invoice = read(rows)[0]
    assert (invoice.supplier_name.value, invoice.supplier_name.evidence) == (None, None)
    assert (invoice.total.value, invoice.total.evidence) == (None, "abc")
    issues = validate_invoice(InvoiceValues.from_extraction(invoice))
    assert {i.field for i in issues if i.code == "invalid_value"} == {
        "invoice_date",
        "tax",
        "total",
    }


def test_amount_column_of_a_register_is_the_total():
    invoices = read([["Invoice", "Date", "Supplier", "Amount"], ["7", "2026-04-03", "S", "9.50"]])
    assert invoices[0].total.value == D("9.50")
    assert invoices[0].line_items == []


def test_date_order_is_settled_by_the_column():
    rows = [["Invoice No", "Date", "Total"], ["1", "03/04/2026", "1.00"]]
    assert read(rows)[0].date_ambiguous
    settled = read([*rows, ["2", "28/04/2026", "2.00"]])[0]
    assert (settled.invoice_date.value, settled.date_ambiguous) == (date(2026, 4, 3), False)


def test_european_numbers():
    rows = [
        ["Rechnungsnummer", "Rechnungsdatum", "Lieferant", "Währung", "Netto", "MwSt", "Brutto"],
        ["R-1", "15.03.2026", "Müller GmbH", "EUR", "1.000,00", "190,00", "1.190,00"],
        ["R-2", "16.03.2026", "Müller GmbH", "EUR", "2.000", "380", "2.380"],
    ]
    invoices = read(rows)
    assert invoices[0].total.value == 1190
    assert invoices[1].subtotal.value == 2000
    assert codes(invoices[1]) == ["missing_field", "missing_line_items"]


@pytest.mark.parametrize(
    ("heading", "cell", "expected"),
    [
        ("Total (EUR)", "5.00", "EUR"),
        ("Total GBP", "5.00", "GBP"),
        ("Total", "€5.00", "EUR"),
        ("Total", "$5.00", None),
        ("Total (USD)", "$5.00", "USD"),
        ("Total (EUR)", "$5.00", None),
        ("Total", "5.00", None),
    ],
)
def test_currency_without_a_currency_column(heading, cell, expected):
    invoice = read([["Invoice No", "Date", heading], ["1", "2026-04-03", cell]])[0]
    assert invoice.total.value == 5
    assert invoice.currency.value == expected


# Lines


def test_line_rows_are_grouped_by_invoice():
    invoices = read([*LINES, ["Total", "", "", "", "", "", "25.00", ""]])
    assert [i.invoice_number.value for i in invoices] == ["A-1", "A-2"]
    first = invoices[0]
    assert [(line.description, line.amount) for line in first.line_items] == [
        ("Bolt", 10),
        ("Nut", 6),
    ]
    assert first.line_items[0].evidence == "A-1 | 2026-04-03 | Acme | Bolt | 2 | 5.00 | 10.00 | EUR"
    assert first.supplier_name.value == "Acme"
    assert first.total.value is None


def test_same_number_from_two_suppliers_is_two_invoices():
    other = ["A-1", "2026-04-09", "Zenith", "Oil", "1", "3.00", "3.00", "EUR"]
    assert len(read([*LINES, other])) == 3


def test_empty_number_continues_the_invoice_above():
    rows = [LINES[0], LINES[1], ["", "", "", "Nut", "4", "1.50", "6.00", ""]]
    invoices = read(rows)
    assert len(invoices) == 1
    assert len(invoices[0].line_items) == 2


def test_total_column_beside_quantity_and_price_is_the_line_amount():
    rows = [
        ["Invoice No", "Product", "Quantity", "Price", "Total"],
        ["1", "Bolt", "2", "5.00", "10.00"],
        ["1", "Nut", "4", "1.50", "6.00"],
    ]
    invoice = read(rows)[0]
    assert [line.amount for line in invoice.line_items] == [10, 6]
    assert invoice.total.value is None


def test_invoice_total_repeated_on_every_line():
    rows = [
        ["Invoice No", "Product", "Quantity", "Price", "Amount", "Invoice Total"],
        ["1", "Bolt", "2", "5.00", "10.00", "16.00"],
        ["1", "Nut", "4", "1.50", "6.00", "16.00"],
    ]
    invoice = read(rows)[0]
    assert (invoice.total.value, invoice.total.grounded) == (16, True)
    rows[2][5] = "17.00"
    conflicting = read(rows)[0]
    assert not conflicting.total.grounded
    assert conflicting.total.confidence < get_settings().field_min_confidence


def test_tax_row_inside_the_lines_is_not_an_item():
    rows = [
        ["Invoice No", "Description", "Qty", "Unit Price", "Amount"],
        ["1", "Bolt", "2", "5.00", "10.00"],
        ["1", "VAT", "", "", "2.00"],
        ["1", "Total", "", "", "12.00"],
    ]
    invoice = read(rows)[0]
    assert len(invoice.line_items) == 1
    assert (invoice.tax.value, invoice.total.value) == (2, 12)


# Form


def test_form_with_items():
    invoice = read(FORM)[0]
    assert invoice.invoice_number.value == "INV-9"
    assert invoice.invoice_date.value == date(2026, 4, 3)
    assert (invoice.supplier_name.value, invoice.customer_name.value) == ("Acme Ltd", "Beta Inc")
    assert invoice.currency.value == "EUR"
    assert [line.amount for line in invoice.line_items] == [20, 5]
    assert codes(invoice) == []


def test_form_without_items_and_values_below_labels():
    rows = [
        ["Invoice Number", "Invoice Date"],
        ["INV-5", "2026-04-03"],
        ["Supplier", "Acme Ltd", "Customer", "Beta Inc"],
        ["Total", "EUR 12.00"],
    ]
    invoice = read(rows)[0]
    assert invoice.invoice_number.value == "INV-5"
    assert len(read(rows)) == 1


def test_labels_beside_values_only():
    rows = [
        ["Supplier", "Acme Ltd", "Customer", "Beta Inc"],
        ["Invoice No", "INV-5", "Date", "2026-04-03"],
        ["Tax", "20%", "2.00"],
        ["Total", "", "EUR 12.00"],
    ]
    invoice = read(rows)[0]
    assert invoice.supplier_name.value == "Acme Ltd"
    assert (invoice.tax.value, invoice.total.value) == (2, 12)
    assert invoice.currency.value == "EUR"


def test_unlabelled_sender_is_proposed_for_review():
    rows = [["Quill Services LLC", "", "Invoice"], *[r for r in FORM[1:] if r[:1] != ["Supplier"]]]
    invoice = read(rows)[0]
    assert invoice.supplier_name.value == "Quill Services LLC"
    issues = validate_invoice(InvoiceValues.from_extraction(invoice))
    assert ("low_confidence", "supplier_name") in [(i.code, i.field) for i in issues]
    titled = read([["INVOICE"], *rows[1:]])[0]
    assert titled.supplier_name.value is None


def test_one_form_per_sheet():
    second = [[cell.replace("INV-9", "INV-10") for cell in row] for row in FORM]
    invoices = read(FORM, second)
    assert [(i.invoice_number.value, i.page_start) for i in invoices] == [
        ("INV-9", 1),
        ("INV-10", 2),
    ]


# Several sheets


def test_lines_on_another_sheet():
    lines = [
        ["Invoice No", "Description", "Quantity", "Unit Price", "Amount"],
        ["inv 1", "Bolt", "2", "50.00", "100.00"],
        ["INV-2", "Saw", "4", "50.00", "200.00"],
        ["INV-8", "Oil", "1", "1.00", "1.00"],
    ]
    for tables in ([REGISTER, lines], [lines, REGISTER]):
        invoices = {i.invoice_number.value: i for i in read(*tables)}
        assert set(invoices) == {"INV-1", "INV-2", "INV-8"}
        assert codes(invoices["INV-1"]) == []
        assert (invoices["INV-1"].page_start, invoices["INV-1"].page_end) == (1, 2)
        assert invoices["INV-8"].total.value is None


def test_lines_without_a_number_join_the_only_invoice():
    header = [["Invoice No", "INV-5"], ["Date", "2026-04-03"], ["Total", "EUR 12.00"]]
    lines = [["Description", "Qty", "Unit Price", "Amount"], ["Bolt", "1", "12.00", "12.00"]]
    invoices = read(header, lines)
    assert len(invoices) == 1
    assert len(invoices[0].line_items) == 1


def test_lines_without_a_number_are_not_given_to_one_of_several_invoices():
    lines = [["Description", "Qty", "Unit Price", "Amount"], ["Bolt", "1", "12.00", "12.00"]]
    invoices = read(REGISTER, lines)
    assert [len(i.line_items) for i in invoices] == [0, 0, 1]
    assert invoices[2].invoice_number.value is None


def test_empty_and_unrelated_sheets():
    notes = [["Remember to call Bob"]]
    assert read([], [["", ""]], notes) == []
    assert len(read(REGISTER, notes)) == 2


# Headings the list does not know


UNKNOWN = [
    ["Invoice No", "Invoice Date", "Trading Partner", "Currency", "Payable Sum", "Batch"],
    ["INV-1", "2026-04-03", "Acme Ltd", "EUR", "120.00", "7"],
]


def test_known_headings_do_not_use_the_model(client, route):
    invoices, usage = extract_tables([sheet(REGISTER)], client)
    assert (len(invoices), usage) == (2, None)
    assert not route.called


def test_model_names_unknown_columns_and_never_sees_or_gives_values(client, route):
    columns = [
        {"index": 2, "field": "supplier_name"},
        {"index": 4, "field": "total"},
        {"index": 5, "field": None},
    ]
    route.return_value = answer({"columns": columns})
    invoices, usage = extract_tables([sheet(UNKNOWN)], client)
    sent = json.loads(route.calls[0].request.content)["messages"][1]["content"]
    assert "Trading Partner" in sent
    assert "Acme Ltd" not in sent and "120.00" not in sent
    assert "Invoice Date" not in sent
    invoice = invoices[0]
    assert (invoice.supplier_name.value, invoice.total.value) == ("Acme Ltd", 120)
    assert invoice.total.confidence < invoice.invoice_number.confidence
    assert usage.model == "test/text"


def test_model_cannot_take_over_columns_or_reuse_fields(client, route):
    columns = [
        {"index": 0, "field": "total"},
        {"index": 2, "field": "invoice_number"},
        {"index": 4, "field": "total"},
        {"index": 5, "field": "total"},
        {"index": 99, "field": "tax"},
    ]
    route.return_value = answer({"columns": columns})
    invoice = extract_tables([sheet(UNKNOWN)], client)[0][0]
    assert invoice.invoice_number.value == "INV-1"
    assert invoice.total.value == 120
    assert invoice.supplier_name.value is None


def test_unknown_columns_without_a_model_are_left_out():
    invoice = read(UNKNOWN)[0]
    assert invoice.invoice_number.value == "INV-1"
    assert invoice.total.value is None
    issues = validate_invoice(InvoiceValues.from_extraction(invoice))
    assert needs_review(issues)


def test_table_in_an_unknown_language(client, route):
    rows = [["Numeris", "Data israsymo", "Tiekejas", "Suma"], ["S-1", "2026-04-03", "UAB", "5.00"]]
    names = ["invoice_number", "invoice_date", "supplier_name", "total"]
    route.return_value = answer(
        {"columns": [{"index": i, "field": name} for i, name in enumerate(names)]}
    )
    invoice = extract_tables([sheet(rows)], client)[0][0]
    assert (invoice.invoice_number.value, invoice.total.value) == ("S-1", 5)


def test_model_failure_is_passed_on(client, route):
    route.return_value = failure(401)
    with pytest.raises(LlmError):
        extract_tables([sheet(UNKNOWN)], client)


# Headings


@pytest.mark.parametrize(
    ("heading", "field"),
    [
        ("Invoice #", "invoice_number"),
        ("INVOICE_NO.", "invoice_number"),
        ("InvoiceNumber", "invoice_number"),
        ("N° facture", "invoice_number"),
        ("Total (incl. VAT)", "total"),
        ("VAT 20%", "tax"),
        ("MwSt", "tax"),
        ("Prix unitaire", "unit_price"),
        ("Due Date", None),
        ("VAT %", None),
        ("PO Number", None),
    ],
)
def test_headings(heading, field):
    assert field_for(heading) == field


def test_ignored_and_summary_words():
    assert is_ignored("Due Date") and is_ignored("VAT %") and not is_ignored("Trading Partner")
    assert is_summary("Grand Total:") and is_summary("Totals") and is_summary("Sub-total")
    assert not is_summary("Total Care Ltd") and not is_summary("Count Dracula")


# Size


def test_ten_thousand_rows():
    rows = [
        [f"INV-{n // 2}", "2026-04-03", "Acme", f"Part {n}", "2", "1,250.00", "2,500.00", "EUR"]
        for n in range(10_000)
    ]
    started = time.process_time()
    invoices = read([LINES[0], *rows])
    assert time.process_time() - started < 60
    assert len(invoices) == 5000
    assert sum(len(i.line_items) for i in invoices) == 10_000
    assert invoices[-1].line_items[-1].description == "Part 9999"


def test_the_most_specific_heading_wins():
    rows = [
        ["Document No", "Date", "Invoice No", "Invoice Date", "Supplier", "Amount Due", "Total"],
        ["5100001", "2026-04-30", "INV-77", "2026-03-14", "Northwind", "40.00", "120.00"],
    ]
    [invoice] = read(rows)
    assert invoice.invoice_number.value == "INV-77"
    assert invoice.invoice_date.value.isoformat() == "2026-03-14"
    assert str(invoice.total.value) == "120.00"
    assert invoice.total.grounded


def test_unclear_headings_with_different_values_go_to_review():
    header = ["Invoice No", "Date", "Supplier", "Amount Due", "Balance Due"]
    [differs] = read([header, ["INV-1", "2026-03-14", "Northwind", "40.00", "120.00"]])
    [same] = read([header, ["INV-1", "2026-03-14", "Northwind", "40.00", "40.00"]])
    assert not differs.total.grounded
    assert same.total.grounded


def test_unknown_amount_headings_are_found_because_they_add_up():
    header = ["Bill no", "Date", "Supplier", "Currency", "Before levy", "GST", "To settle"]
    rows = [
        ["A-1", "2026-03-14", "Northwind", "EUR", "100.00", "20.00", "120.00"],
        ["A-2", "2026-03-15", "Northwind", "EUR", "50.00", "0.00", "50.00"],
        ["A-3", "2026-03-16", "Contoso", "EUR", "10.00", "2.00", "12.00"],
        ["A-4", "2026-03-17", "Contoso", "EUR", "30.00", "6.00", "36.00"],
        ["A-5", "2026-03-18", "Contoso", "EUR", "30.00", "6.00", "36.00"],
        ["A-6", "2026-03-19", "Contoso", "EUR", "30.00", "6.00", "37.00"],
    ]
    invoices = read([header, *rows])
    assert [str(i.subtotal.value) for i in invoices] == [row[4] for row in rows]
    assert [str(i.total.value) for i in invoices] == [row[6] for row in rows]
    assert ["total_mismatch" in codes(i) for i in invoices] == [False] * 5 + [True]


def test_amount_headings_that_do_not_add_up_stay_unknown():
    header = ["Bill no", "Date", "Supplier", "Currency", "Before levy", "GST", "Credit limit"]
    rows = [
        [f"A-{n}", "2026-03-14", "Northwind", "EUR", "100.00", "20.00", "5000"] for n in range(5)
    ]
    assert all(i.total.value is None and i.subtotal.value is None for i in read([header, *rows]))


def test_total_row_that_counts_the_documents_is_not_an_invoice():
    rows = [*REGISTER, ["Total (2 documents)", "", "", "", "", "300.00", "60.00", "360.00"]]
    assert [i.invoice_number.value for i in read(rows)] == ["INV-1", "INV-2"]


def test_form_with_unknown_labels_is_read_like_a_page(client, route):
    form = [
        ["Northwind Traders", "Tax invoice"],
        ["Billed to", "Our reference", "40761"],
        ["Contoso", "Dated", "2026-03-14"],
        ["To settle", "", "EUR 120.00"],
    ]
    route.return_value = answer(
        invoice_reply(
            invoice_number=field("40761", "Our reference 40761"),
            invoice_date=field("2026-03-14", "Dated 2026-03-14"),
            supplier_name=field("Northwind Traders"),
            customer_name=field("Contoso", "Contoso Dated"),
            currency=field("EUR", "EUR 120.00"),
            total=field("EUR 120.00", "To settle EUR 120.00"),
        )
    )
    [invoice] = read(form, client=client)
    assert (invoice.invoice_number.value, invoice.customer_name.value) == ("40761", "Contoso")
    assert invoice.invoice_number.grounded and invoice.customer_name.grounded
