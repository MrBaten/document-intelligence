from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.schemas.pipeline import ExtractedField, ExtractedInvoice, ExtractedLineItem, Severity
from app.validation.rules import InvoiceValues, LineValues, needs_review, validate_invoice

D = Decimal


def line(quantity, unit_price, amount, **extra):
    def number(value):
        return None if value is None else D(value)

    return LineValues(
        description="Item",
        quantity=number(quantity),
        unit_price=number(unit_price),
        amount=number(amount),
        **extra,
    )


def invoice(**changes) -> InvoiceValues:
    values = {
        "invoice_number": "INV-1",
        "invoice_date": datetime.now(UTC).date() - timedelta(days=30),
        "supplier_name": "Acme Ltd",
        "customer_name": "Beta Inc",
        "currency": "EUR",
        "subtotal": D("100.00"),
        "tax": D("20.00"),
        "total": D("120.00"),
        "line_items": [line("2", "30.00", "60.00"), line("1", "40.00", "40.00")],
    }
    return InvoiceValues(**(values | changes))


def codes(values: InvoiceValues) -> list[str]:
    return [issue.code for issue in validate_invoice(values)]


def find(values: InvoiceValues, code: str):
    return next(issue for issue in validate_invoice(values) if issue.code == code)


def test_a_correct_invoice_has_no_issues():
    assert validate_invoice(invoice()) == []


@pytest.mark.parametrize(
    "name", ["invoice_number", "invoice_date", "supplier_name", "currency", "total"]
)
def test_missing_required_field_is_an_error(name):
    issue = find(invoice(**{name: None}), "missing_field")
    assert (issue.field, issue.severity) == (name, Severity.ERROR)


@pytest.mark.parametrize("name", ["customer_name", "tax", "subtotal"])
def test_other_missing_field_is_a_warning(name):
    values = invoice(**{name: None}, line_items=[], total=D("100.00"))
    issue = find(values, "missing_field")
    assert (issue.field, issue.severity) == (name, Severity.WARNING)


def test_blank_text_counts_as_missing():
    assert find(invoice(supplier_name="  "), "missing_field").field == "supplier_name"


def test_no_line_items_is_only_a_warning():
    issues = validate_invoice(invoice(line_items=[]))
    assert [i.code for i in issues] == ["missing_line_items"]
    assert not needs_review(issues)


# Dates


def test_future_date():
    future = datetime.now(UTC).date() + timedelta(days=10)
    issue = find(invoice(invoice_date=future), "date_in_future")
    assert issue.actual == future.isoformat()


def test_tomorrow_is_allowed_for_other_time_zones():
    assert codes(invoice(invoice_date=datetime.now(UTC).date() + timedelta(days=1))) == []


def test_implausibly_old_date():
    assert codes(invoice(invoice_date=date(1926, 5, 1))) == ["date_implausible"]


def test_ambiguous_date_needs_review():
    issues = validate_invoice(invoice(date_ambiguous=True))
    assert [i.code for i in issues] == ["date_ambiguous"]
    assert needs_review(issues)


# Currency


def test_unknown_currency():
    assert find(invoice(currency="EUX"), "currency_unknown").actual == "EUX"


def test_yen_has_no_decimals():
    yen = invoice(
        currency="JPY",
        subtotal=D("1000"),
        tax=D("100"),
        total=D("1100"),
        line_items=[line("3", "333", "1000")],
    )
    assert codes(yen) == []
    assert "amount_precision" in codes(yen.model_copy(update={"total": D("1100.50")}))


def test_dinar_has_three_decimals():
    values = invoice(
        currency="KWD",
        subtotal=D("10.125"),
        tax=D("0.505"),
        total=D("10.630"),
        line_items=[line("1", "10.125", "10.125")],
    )
    assert codes(values) == []


# Lines


def test_line_amount_mismatch_shows_both_numbers():
    values = invoice(line_items=[line("2", "30.00", "66.00"), line("1", "34.00", "34.00")])
    issue = find(values, "line_amount_mismatch")
    assert (issue.expected, issue.actual) == ("60.00", "66.00")
    assert issue.message.startswith("Line 1")


def test_rounded_unit_price_with_large_quantity_is_accepted():
    # 0.333 x 1000 = 333.00 is printed, while the real price is 0.3333.
    values = invoice(
        line_items=[line("1000", "0.333", "333.30")],
        subtotal=D("333.30"),
        tax=D("0"),
        total=D("333.30"),
    )
    assert codes(values) == []


def test_tolerance_does_not_hide_a_real_difference_on_a_large_line():
    values = invoice(
        line_items=[line("1000", "10.00", "10100.00")],
        subtotal=D("10100.00"),
        tax=D("0"),
        total=D("10100.00"),
    )
    assert codes(values) == ["line_amount_mismatch"]


def test_database_scale_does_not_change_the_tolerance():
    stored = invoice(
        line_items=[line("1000.0000", "0.3330", "333.3000")],
        subtotal=D("333.3000"),
        tax=D("0.0000"),
        total=D("333.3000"),
    )
    assert codes(stored) == []


def test_lines_do_not_add_up():
    values = invoice(line_items=[line("1", "60.00", "60.00")])
    issue = find(values, "line_sum_mismatch")
    assert (issue.expected, issue.actual) == ("60.00", "100.00")


def test_line_prices_including_tax_are_accepted():
    values = invoice(line_items=[line("2", "36.00", "72.00"), line("1", "48.00", "48.00")])
    assert codes(values) == []


def test_net_unit_price_beside_gross_amount_is_accepted():
    values = invoice(line_items=[line("2", "30.00", "72.00"), line("1", "40.00", "48.00")])
    assert codes(values) == []


def test_receipt_with_tax_inside_the_prices_and_no_subtotal():
    values = invoice(
        subtotal=None, line_items=[line("1", "120.00", "120.00")], customer_name="Walk-in"
    )
    assert codes(values) == ["missing_field"]


def test_missing_line_amount_skips_the_sum():
    values = invoice(line_items=[line("2", "30.00", None), line("1", "40.00", "40.00")])
    assert codes(values) == ["missing_line_amount"]


def test_text_only_lines_are_notes():
    note = LineValues(description="Delivered in two parts")
    assert codes(invoice(line_items=[*invoice().line_items, note])) == []


def test_many_bad_lines_are_summarised():
    bad = [line("1", "1.00", "9.00") for _ in range(500)]
    issues = [
        i for i in validate_invoice(invoice(line_items=bad)) if i.code == "line_amount_mismatch"
    ]
    assert len(issues) == 21
    assert issues[-1].message.startswith("480 more")


# Totals


def test_total_mismatch_shows_both_numbers():
    issue = find(invoice(total=D("125.00")), "total_mismatch")
    assert (issue.field, issue.expected, issue.actual) == ("total", "120.00", "125.00")


def test_a_cent_of_rounding_is_accepted_but_a_unit_is_not():
    assert codes(invoice(total=D("120.01"))) == []
    big = invoice(
        subtotal=D("1000000.00"),
        tax=D("200000.00"),
        total=D("1200001.00"),
        line_items=[line("1", "1000000.00", "1000000.00")],
    )
    assert codes(big) == ["total_mismatch"]


def test_discount_and_shipping():
    values = invoice(discount=D("10.00"), shipping=D("5.00"), total=D("115.00"))
    assert codes(values) == []
    assert "total_mismatch" in codes(invoice(discount=D("10.00"), total=D("120.00")))


def test_subtotal_printed_after_the_discount():
    values = invoice(subtotal=D("90.00"), discount=D("10.00"), tax=D("18.00"), total=D("108.00"))
    assert codes(values) == []


def test_unread_tax_shows_up_as_a_total_mismatch():
    assert codes(invoice(tax=None)) == ["missing_field", "total_mismatch"]


def test_subtotal_that_includes_tax_is_only_a_warning():
    values = invoice(subtotal=D("120.00"), line_items=[line("1", "120.00", "120.00")])
    issues = validate_invoice(values)
    assert [i.code for i in issues] == ["tax_included"]
    assert not needs_review(issues)


def test_credit_note_with_negative_amounts():
    values = invoice(
        subtotal=D("-100.00"),
        tax=D("-20.00"),
        total=D("-120.00"),
        line_items=[line("-2", "30.00", "-60.00"), line("1", "40.00", "-40.00")],
    )
    assert codes(values) == []


def test_credit_note_with_a_discount():
    values = invoice(
        subtotal=D("-100.00"),
        discount=D("-10.00"),
        tax=D("-18.00"),
        total=D("-108.00"),
        line_items=[],
    )
    assert codes(values) == ["missing_line_items"]


def test_tax_with_the_wrong_sign():
    values = invoice(tax=D("-20.00"), total=D("80.00"))
    assert codes(values) == ["sign_mismatch"]


def test_amount_that_does_not_fit_the_database():
    values = invoice(total=D("1E+15"), subtotal=None, tax=None, line_items=[])
    assert "amount_out_of_range" in codes(values)


def test_zero_total_is_a_warning():
    values = invoice(subtotal=D(0), tax=D(0), total=D(0), line_items=[])
    assert codes(values) == ["missing_line_items", "zero_total"]


# How the values were read


def extraction(**changes) -> ExtractedInvoice:
    def read(value, extra=None):
        defaults = {"evidence": str(value), "page": 1, "confidence": 0.99, "grounded": True}
        return ExtractedField(**({"value": value} | defaults | (extra or {}))).model_dump()

    values = invoice()
    fields = {
        name: read(getattr(values, name))
        for name in (
            "invoice_number",
            "invoice_date",
            "supplier_name",
            "customer_name",
            "currency",
            "subtotal",
            "tax",
            "total",
        )
    }
    lines = [
        ExtractedLineItem(**item.model_dump(exclude={"grounded"}), grounded=True)
        for item in values.line_items
    ]
    for name, change in changes.items():
        if name in fields:
            fields[name] = read(getattr(values, name), change)
    return ExtractedInvoice(
        page_start=1, page_end=1, line_items=changes.get("line_items", lines), **fields
    )


def test_clean_extraction_needs_no_review():
    issues = validate_invoice(InvoiceValues.from_extraction(extraction()))
    assert issues == []
    assert not needs_review(issues)


def test_low_confidence_and_ungrounded_values_need_review():
    low = validate_invoice(InvoiceValues.from_extraction(extraction(total={"confidence": 0.6})))
    assert [(i.code, i.field) for i in low] == [("low_confidence", "total")]
    assert needs_review(low)

    invented = extraction(supplier_name={"grounded": False, "confidence": 0.3})
    issues = validate_invoice(InvoiceValues.from_extraction(invented))
    assert [(i.code, i.field) for i in issues] == [("ungrounded_value", "supplier_name")]
    assert needs_review(issues)


def test_ungrounded_lines_are_reported_once():
    lines = [ExtractedLineItem(quantity=1, unit_price=50, amount=50) for _ in range(2)]
    issues = validate_invoice(InvoiceValues.from_extraction(extraction(line_items=lines)))
    assert [i.code for i in issues] == ["ungrounded_line_items"]
    assert needs_review(issues)


def test_value_that_is_there_but_unreadable():
    total = {"value": None, "evidence": "Total 1O0.O0", "grounded": False}
    issue = find(InvoiceValues.from_extraction(extraction(total=total)), "invalid_value")
    assert (issue.field, issue.actual) == ("total", "Total 1O0.O0")


def test_bare_dollar_is_reported_as_ambiguous():
    dollar = {"value": None, "evidence": "$", "grounded": False}
    values = InvoiceValues.from_extraction(extraction(currency=dollar))
    assert codes(values) == ["currency_ambiguous"]


# Corrections


def test_corrected_field_counts_as_confirmed():
    values = InvoiceValues.from_extraction(
        extraction(total={"confidence": 0.2, "grounded": False}, currency={"confidence": 0.1})
    )
    fixed = values.corrected({"total": D("120.00")})
    assert [(i.code, i.field) for i in validate_invoice(fixed)] == [("low_confidence", "currency")]


def test_correcting_the_date_settles_its_order():
    values = invoice(date_ambiguous=True)
    assert codes(values.corrected({"invoice_date": values.invoice_date})) == []


def test_corrected_lines_are_confirmed_and_still_checked():
    values = invoice(line_items=[line("2", "30.00", "60.00", grounded=False)])
    good = values.corrected(
        {
            "line_items": [
                {"description": "Item", "quantity": "1", "unit_price": "100.00", "amount": "100.00"}
            ]
        }
    )
    assert codes(good) == []
    bad = values.corrected({"line_items": [line("1", "90.00", "100.00")]})
    assert codes(bad) == ["line_amount_mismatch"]


def test_a_wrong_correction_is_still_an_error():
    assert codes(invoice().corrected({"total": D("99.00")})) == ["total_mismatch"]


def test_clearing_a_field():
    assert codes(invoice().corrected({"customer_name": None})) == []
    assert codes(invoice().corrected({"invoice_number": None})) == ["missing_field"]


def test_unknown_field_is_rejected():
    with pytest.raises(ValueError, match="unknown"):
        invoice().corrected({"colour": "red"})
