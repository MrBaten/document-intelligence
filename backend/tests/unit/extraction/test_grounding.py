from datetime import date
from decimal import Decimal

import pytest

from app.core.config import get_settings
from app.extraction.grounding import (
    Sources,
    confirm_lines,
    ground_amount,
    ground_currency,
    ground_date,
    ground_invoice_number,
    ground_line,
    ground_text,
)
from app.extraction.replies import FieldReply, LineReply
from app.schemas.pipeline import ExtractedField
from tests.unit.extraction.helpers import digital, scanned

MINIMUM = get_settings().field_min_confidence


def reply(value, evidence=None, page=1) -> FieldReply:
    return FieldReply(value=value, evidence=evidence or value, page=page)


def on(text: str) -> Sources:
    return Sources([digital(1, text)], set())


def test_evidence_across_lines_and_extra_spaces():
    source = on("Total\n   due:      1,200.00\n")
    field = ground_amount(reply("1,200.00", "Total due: 1,200.00"), source)
    assert (field.value, field.grounded) == (Decimal("1200.00"), True)
    assert field.confidence > 0.9


def test_value_that_the_page_does_not_contain():
    field = ground_amount(reply("999.00", "Total 999.00"), on("Subtotal 100.00\nTotal 120.00"))
    assert field.value == Decimal("999.00")
    assert not field.grounded
    assert field.confidence < MINIMUM


@pytest.mark.parametrize(
    ("page", "value", "evidence"),
    [
        ("Total 1,284.50", "1,234.50", "Total 1,234.50"),
        ("Total 1,234.50", "1,234.60", "Total 1,234.50"),
        ("Total 12,100.00", "100.00", "100.00"),
        ("Total 1 234,56", "234,56", "234,56"),
        ("Total 100.005", "100.00", "Total 100.00"),
        ("Total 1O0.00", "100.00", "Total 100.00"),
        ("Total (100.00)", "100.00", "100.00"),
        ("Total -100.00", "100.00", "Total 100.00"),
        ("VAT 20% on 50.00", "20", "VAT 20"),
    ],
)
def test_wrong_amounts_are_not_grounded(page, value, evidence):
    assert not ground_amount(reply(value, evidence), on(page)).grounded


def test_right_value_with_evidence_from_somewhere_else():
    field = ground_amount(reply("120.00", "Subtotal 100.00"), on("Subtotal 100.00\nTotal 120.00"))
    assert not field.grounded


def test_evidence_must_be_on_the_cited_page():
    pages = [digital(1, "Total 120.00"), digital(2, "Terms")]
    sources = Sources(pages, set())
    assert ground_amount(reply("120.00", page=1), sources).grounded
    assert not ground_amount(reply("120.00", page=2), sources).grounded
    outside = ground_amount(reply("120.00", page=9), sources)
    assert (outside.grounded, outside.page) == (False, None)


def test_a_whole_page_is_not_evidence():
    text = "Item 5.00\n" * 60 + "Total 120.00"
    assert not ground_amount(reply("120.00", text), on(text)).grounded


def test_small_ocr_noise_in_words_is_tolerated_with_lower_confidence():
    page = scanned(1, "T0tal amounl due 1,200.00", 0.9)
    clean = Sources([scanned(1, "Total amount due 1,200.00", 0.9)], set())
    noisy = Sources([page.model_copy(update={"text": "Totai amounl due 1,200.00"})], set())
    wanted = reply("1,200.00", "Total amount due 1,200.00")
    first, second = ground_amount(wanted, clean), ground_amount(wanted, noisy)
    assert first.grounded and second.grounded
    assert second.confidence < first.confidence == 0.9


def test_low_ocr_confidence_lowers_field_confidence():
    source = Sources([scanned(1, "Total 5.00", 0.6)], set())
    field = ground_amount(reply("5.00", "Total 5.00"), source)
    assert field.grounded
    assert field.confidence < MINIMUM


def test_image_pages_are_never_grounded():
    source = Sources([scanned(1, "Total 5.00", 0.4, needs_vision=True)], {1})
    agrees = ground_amount(reply("5.00", "Total 5.00"), source)
    differs = ground_amount(reply("6.00", "Total 6.00"), source)
    assert not agrees.grounded and not differs.grounded
    assert differs.confidence < agrees.confidence < MINIMUM


def test_european_amount_rewritten_by_the_model():
    field = ground_amount(reply("1234.56", "Gesamt 1.234,56"), on("Gesamt 1.234,56 EUR"))
    assert (field.value, field.grounded) == (Decimal("1234.56"), True)


def test_document_style_settles_three_digits_after_a_point():
    settled = ground_amount(reply("1.234", "Total 1.234"), on("Item 2,50\nItem 9,75\nTotal 1.234"))
    assert (settled.value, settled.grounded) == (Decimal(1234), True)
    assert not ground_amount(reply("1.234", "Total 1.234"), on("Total 1.234")).grounded


def test_unreadable_amount_keeps_its_evidence_but_no_value():
    field = ground_amount(reply("1O0.00", "Total 1O0.00"), on("Total 1O0.00"))
    assert (field.value, field.evidence, field.confidence) == (None, "Total 1O0.00", 0)


@pytest.mark.parametrize("nothing", [None, "", "N/A", "null", "-"])
def test_placeholders_are_not_values(nothing):
    field = ground_text(FieldReply(value=nothing, evidence="x", page=1), on("x"))
    assert (field.value, field.evidence, field.confidence) == (None, None, 0)


@pytest.mark.parametrize(
    ("page", "value", "grounded"),
    [
        ("Invoice No: INV-1001", "INV-1001", True),
        ("Invoice No: INV-1001", "inv-1001", True),
        ("Invoice #1001", "#1001", True),
        ("Invoice No: INV-1001", "1001", False),
        ("Invoice No: INV-1001", "INV-100", False),
        ("Invoice No: INV-1001", "INV-1007", False),
        ("Invoice No: INV-1OO1", "INV-1001", False),
        ("Invoice No: INV-1001/B", "INV-1001", False),
    ],
)
def test_invoice_numbers_must_match_exactly(page, value, grounded):
    field = ground_invoice_number(reply(value, f"Invoice No: {value}"), on(page))
    whole_line = ground_invoice_number(reply(value, page), on(page))
    assert whole_line.grounded is grounded
    if not grounded:
        assert not field.grounded


def test_names():
    source = on("ACME   Trading\nLtd\n12 High Street")
    assert ground_text(reply("ACME Trading Ltd"), source).grounded
    assert not ground_text(reply("Apex Trading Ltd"), source).grounded
    assert not ground_text(reply("Acme Holdings", "ACME Trading"), source).grounded


def test_date_order_from_the_rest_of_the_document():
    unsettled = ground_date(reply("03/04/2026"), on("Date 03/04/2026"))
    assert unsettled[1] is True
    field, ambiguous = ground_date(reply("03/04/2026"), on("Date 03/04/2026\nDue 04/28/2026"))
    assert (field.value, field.grounded, ambiguous) == (date(2026, 3, 4), True, False)


def test_model_cannot_hide_an_ambiguous_date():
    field, ambiguous = ground_date(reply("2026-04-03", "03/04/2026"), on("Date 03/04/2026"))
    assert (field.value, field.grounded, ambiguous) == (date(2026, 4, 3), True, True)


def test_date_against_the_order_of_the_document():
    text = "Date 03/04/2026\nDue 28/04/2026"
    field, _ = ground_date(reply("2026-03-04", "Date 03/04/2026"), on(text))
    assert not field.grounded


def test_date_that_is_not_in_the_evidence():
    field, _ = ground_date(reply("2026-04-05", "Date 3 April 2026"), on("Date 3 April 2026"))
    assert not field.grounded


def test_currency_code_and_symbol():
    assert ground_currency(reply("EUR", "Total EUR 5.00"), on("Total EUR 5.00")).value == "EUR"
    pound = ground_currency(reply("£", "£5.00"), on("Total £5.00"))
    assert (pound.value, pound.grounded) == ("GBP", True)


def test_bare_dollar_is_not_us_dollars():
    field = ground_currency(reply("$", "$5.00"), on("Total $5.00"))
    assert (field.value, field.evidence) == (None, "$5.00")
    guessed = ground_currency(reply("USD", "$5.00"), on("Total $5.00"))
    assert (guessed.value, guessed.grounded) == ("USD", False)


def test_dollar_settled_by_one_code_elsewhere():
    field = ground_currency(reply("$", "$5.00"), on("Total $5.00\nAll prices in CAD"))
    assert (field.value, field.evidence, field.grounded) == ("CAD", "prices in CAD", True)
    drawings = on("CAD drawings, 2 sheets  $5.00\nTotal $5.00")
    assert ground_currency(reply("$", "Total $5.00"), drawings).value is None
    both = on("Total $5.00\nPay in CAD or USD")
    assert ground_currency(reply("$", "$5.00"), both).value is None


def line(evidence: str, **values) -> LineReply:
    empty = dict.fromkeys(("description", "quantity", "unit_price", "amount"))
    return LineReply(**(empty | values), evidence=evidence, page=1)


def test_line_item():
    source = on("Description  Qty  Price  Amount\nBlue widget  2 pcs  1,050.00  2,100.00")
    row = "Blue widget 2 pcs 1,050.00 2,100.00"
    good = {"description": "Blue widget", "quantity": "2 pcs", "unit_price": "1,050.00"}
    found = ground_line(line(row, **good, amount="2,100.00"), source)
    assert (found.quantity, found.amount, found.grounded) == (2, Decimal("2100.00"), True)
    assert not ground_line(line(row, **good, amount="2,200.00"), source).grounded
    assert not ground_line(line(row, **(good | {"quantity": "3"})), source).grounded
    assert not ground_line(line(row, **(good | {"description": "Red gadget"})), source).grounded


def test_line_with_single_spaces_between_numbers():
    row = "Widget 2 100.00 200.00"
    values = {"description": "Widget", "quantity": "2", "unit_price": "100.00", "amount": "200.00"}
    assert ground_line(line(row, **values), on(row)).grounded


def test_ocr_spacing_and_marks_inside_numbers():
    text = "Net total      4184,45 EUR\nTax      1  065,80 EUR\nTotal      EUR 2.002.74"
    text += "\nFee      6. 03"
    scan = Sources([scanned(1, text, 0.9)], set())
    assert ground_amount(reply("4 184,45 EUR", "Net total 4 184,45 EUR"), scan).grounded
    assert ground_amount(reply("4 184,45 EUR"), scan).grounded
    assert ground_amount(reply("1 065,80 EUR"), scan).grounded
    assert ground_amount(reply("6.03"), scan).grounded
    assert ground_amount(reply("2,002.74", "Total EUR 2,002.74"), scan).grounded
    assert not ground_amount(reply("2,002.75", "Total EUR 2,002.75"), scan).grounded


def test_wide_gap_separates_two_numbers():
    source = on("Total      2      100.00")
    assert ground_amount(reply("100.00", "Total 2 100.00"), source).grounded
    assert not ground_amount(reply("2100.00", "Total 2 100.00"), source).grounded


def test_name_that_differs_from_the_ocr_text_by_a_letter():
    scan = Sources([scanned(1, "Merrowdale Schoo! District\nPinecrook Ltd", 0.9)], {1})
    assert ground_text(reply("Merrowdale School District"), scan).grounded
    assert not ground_text(reply("Pinebrook Ltd"), scan).grounded


@pytest.mark.parametrize(("subtotal", "confirmed"), [("7.90", True), ("9.90", False)])
def test_lines_are_confirmed_only_if_they_add_up_to_the_subtotal(subtotal, confirmed):
    text = f"Free range eggs 1 2.95 2 95\nCoffee beans 1 4.95 4.95\nNet {subtotal}"
    page = scanned(1, text, 0.9)
    source = Sources([page], {1})
    lines = [
        ground_line(
            line("eggs", description="Free range eggs", quantity="1", amount="2.95"), source
        ),
        ground_line(line("beans", description="Coffee beans", quantity="1", amount="4.95"), source),
    ]
    for item, price in zip(lines, ("2.95", "4.95"), strict=True):
        item.unit_price, item.grounded = Decimal(price), False
    printed = ground_amount(reply(subtotal, f"Net {subtotal}"), source)
    confirm_lines(lines, printed, ExtractedField[Decimal](), source)
    assert [item.grounded for item in lines] == [confirmed, confirmed]


def test_ocr_tolerance_does_not_join_table_cells_or_ignore_signs():
    scan = Sources([scanned(1, "Items      10      98,91\nDiscount      -334.76 EUR", 0.9)], set())
    assert not ground_amount(reply("1098,91"), scan).grounded
    assert not ground_amount(reply("334,76 EUR"), scan).grounded
    assert ground_amount(reply("-334,76 EUR"), scan).grounded


@pytest.mark.parametrize(
    ("text", "trusted"),
    [
        ("Payable by\n2026-12-08", False),
        ("Due date: 2026-12-08", False),
        ("INVOICE DATE   DUE DATE\n2026-12-08   2026-12-30", True),
        ("Dated 2026-12-08\nPayable by 2026-12-30", True),
        ("2026-12-08 14:01   Till 02", True),
    ],
)
def test_a_due_date_is_not_trusted_as_the_invoice_date(text, trusted):
    found, _ = ground_date(reply("2026-12-08"), on(text))
    assert (found.confidence >= get_settings().field_min_confidence) is trusted
