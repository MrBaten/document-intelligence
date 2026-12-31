from datetime import date
from decimal import Decimal

import pytest

from app.extraction.parsing import (
    DecimalMark,
    detect_day_first,
    detect_decimal_mark,
    find_amounts,
    find_currencies,
    parse_amount,
    parse_currency,
    parse_date,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,234.56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("1 234,56", "1234.56"),
        ("1\u202f234,56", "1234.56"),
        ("1'234.50", "1234.50"),
        ("1,23,456.00", "123456.00"),
        ("12.345.678,90", "12345678.90"),
        ("(12.00)", "-12.00"),
        ("12.00-", "-12.00"),
        ("−12.00", "-12.00"),
        ("$1,234.00", "1234.00"),
        ("-€5.00", "-5.00"),
        ("€ -5,00", "-5.00"),
        ("Rs. 500.00", "500.00"),
        ("12.00 USD", "12.00"),
        ("12,-", "12"),
        ("0.250", "0.250"),
        (".50", "0.50"),
        ("1,234", "1234"),
        ("1.234.567", "1234567"),
    ],
)
def test_amounts(text, expected):
    parsed = parse_amount(text)
    assert parsed.value == Decimal(expected)
    assert not parsed.ambiguous


@pytest.mark.parametrize(
    "text", ["", "-", "abc", "20%", "1O0.00", "2 10.00", "1.234.56", "1,2,3", "(5", "5 kg", "USD"]
)
def test_text_that_is_not_one_amount(text):
    assert parse_amount(text) is None


def test_three_digits_after_a_point_depend_on_the_document():
    assert parse_amount("1.234").ambiguous
    assert parse_amount("1.234", DecimalMark.COMMA).value == 1234
    assert parse_amount("1.234", DecimalMark.POINT).value == Decimal("1.234")
    assert parse_amount("1,234", DecimalMark.COMMA).value == Decimal("1.234")


def test_decimal_mark_of_a_document():
    assert detect_decimal_mark("Net 1.200,00 VAT 228,00 dated 03.04.2026") is DecimalMark.COMMA
    assert detect_decimal_mark("Net 1,200.00 VAT 228.00") is DecimalMark.POINT
    assert detect_decimal_mark("Net 1.200 dated 03.04.26") is None
    assert detect_decimal_mark("10,00 and 10.00") is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Total 1 234,56 EUR", ["1234.56"]),
        ("VAT 20% 40.00", ["40.00"]),
        ("Discount -10.00", ["-10.00"]),
        ("Refund (12.00)", ["-12.00"]),
        ("Total: -$10.00", ["-10.00"]),
        ("Consulting - 10.00", ["10.00"]),
        ("INV-100 INV200", []),
        ("due 03/04/2026", []),
        ("Total\t2\t100.00", ["2", "100.00"]),
        ("2 100.00", ["2100.00"]),
    ],
)
def test_amounts_inside_text(text, expected):
    assert [a.value for a in find_amounts(text)] == [Decimal(e) for e in expected]


def test_table_cells_joined_by_a_space_can_be_read_apart():
    values = {a.value for a in find_amounts("2 100.00 200.00", split_spaces=True)}
    assert {Decimal(2), Decimal(100), Decimal(200)} <= values


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-04-03", date(2026, 4, 3)),
        ("2026-04-03 00:00:00", date(2026, 4, 3)),
        ("15/04/2026", date(2026, 4, 15)),
        ("04/15/2026", date(2026, 4, 15)),
        ("15.03.26", date(2026, 3, 15)),
        ("3 April 2026", date(2026, 4, 3)),
        ("April 3rd, 2026", date(2026, 4, 3)),
        ("03-Apr-26", date(2026, 4, 3)),
        ("15. März 2026", date(2026, 3, 15)),
        ("3 de abril de 2026", date(2026, 4, 3)),
        ("2026年4月3日", date(2026, 4, 3)),
        ("05/05/2026", date(2026, 5, 5)),
    ],
)
def test_dates_with_one_reading(text, expected):
    parsed = parse_date(text)
    assert (parsed.value, parsed.ambiguous) == (expected, False)


@pytest.mark.parametrize("text", ["31/02/2026", "Mar 2026", "", "01/02/2026 and 05/06/2026"])
def test_text_that_is_not_one_date(text):
    assert parse_date(text) is None


def test_day_and_month_that_could_be_swapped():
    assert parse_date("03/04/2026").ambiguous
    settled = parse_date("03/04/2026", day_first=False)
    assert (settled.value, settled.ambiguous) == (date(2026, 3, 4), False)


def test_another_date_in_the_document_settles_the_order():
    assert detect_day_first("Date 03/04/2026 Due 25/04/2026") is True
    assert detect_day_first("Date 03/04/2026 Due 04/25/2026") is False
    assert detect_day_first("Date 03/04/2026 Due 05/04/2026") is None
    assert detect_day_first("25/04/2026 and 04/25/2026") is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("EUR", "EUR"),
        ("usd", "USD"),
        ("€", "EUR"),
        ("US$ 10", "USD"),
        ("A$", "AUD"),
        ("$10.00 CAD", "CAD"),
        ("zł", "PLN"),
        ("$", None),
        ("¥", None),
        ("kr", None),
        ("Rs.", None),
        ("EUR/USD", None),
        ("dollars", None),
    ],
)
def test_currency_is_never_guessed(text, expected):
    assert parse_currency(text) == expected


def test_words_are_not_taken_for_currency_codes():
    assert find_currencies("please try all of our cups at the top shop") == (set(), set())
