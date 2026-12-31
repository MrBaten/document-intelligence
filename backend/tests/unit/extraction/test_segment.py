import time

import pytest

from app.extraction.segment import names_several_invoices, segment_pages
from app.schemas.pipeline import PageContent, ReadMethod


def page(number: int, text: str = "", **extra) -> PageContent:
    return PageContent(page_number=number, method=ReadMethod.DIGITAL, text=text, **extra)


def pages(*texts: str) -> list[PageContent]:
    return [page(i, text) for i, text in enumerate(texts, 1)]


FIRST = "INVOICE\nInvoice No: {0}\nDate: 2026-04-03\nWidget 1 10.00 10.00\n"
MIDDLE = "Description Qty Price Amount\nWidget 1 10.00 10.00\n"
LAST = "Widget 1 10.00 10.00\nSubtotal 30.00\nTotal 30.00\n"


def test_single_page_invoices():
    texts = [FIRST.format(f"INV-{i}") + "Total 10.00" for i in range(3)]
    assert segment_pages(pages(*texts)) == [(1, 1), (2, 2), (3, 3)]


def test_continuation_pages_without_a_header():
    texts = [FIRST.format("A-1"), MIDDLE, LAST, FIRST.format("A-2"), LAST]
    assert segment_pages(pages(*texts)) == [(1, 3), (4, 5)]


def test_header_repeated_on_every_page():
    texts = [FIRST.format("A-1")] * 3 + [FIRST.format("A-2")] * 2
    assert segment_pages(pages(*texts)) == [(1, 3), (4, 5)]


def test_page_counter_without_invoice_numbers():
    texts = ["Page 1 of 2\nx", "Page 2 of 2\nTotal 5.00", "Page 1 of 1\ny", "Page 1 of 2\nz", "w"]
    assert segment_pages(pages(*texts)) == [(1, 2), (3, 3), (4, 5)]


def test_counter_over_the_whole_file_is_ignored():
    texts = [FIRST.format(f"A-{i}") + f"Total 10.00\nPage {i} of 4" for i in range(1, 5)]
    assert segment_pages(pages(*texts)) == [(1, 1), (2, 2), (3, 3), (4, 4)]


def test_one_invoice_with_a_counter():
    texts = [f"{FIRST.format('A-1')}Page {i} of 3" for i in range(1, 4)]
    assert segment_pages(pages(*texts)) == [(1, 3)]


def test_terms_after_the_total_stay_with_the_invoice():
    texts = [FIRST.format("A-1") + LAST, "Terms and conditions\nPayment within 30 days."]
    assert segment_pages(pages(*texts)) == [(1, 2)]


def test_heading_after_a_total_starts_a_receipt_without_a_number():
    receipt = "RECEIPT\nCorner Shop\nTotal 4.50"
    assert segment_pages(pages(receipt, receipt)) == [(1, 1), (2, 2)]


def test_no_signal_continues_the_current_invoice():
    assert segment_pages(pages(FIRST.format("A-1"), "Some annex", "Another annex")) == [(1, 3)]


def test_number_in_a_table_header_on_the_next_line():
    text = "ACME\nInvoice No   Date         Due\n{0}   2026-04-03   2026-05-03\nTotal 10.00"
    assert segment_pages(pages(text.format("77"), text.format("78"))) == [(1, 1), (2, 2)]


def test_number_beside_the_billing_address():
    text = "ACME\nBILL TO      Invoice No: {0}\nBeta Inc\nTotal 10.00"
    assert segment_pages(pages(text.format("X1"), text.format("X2"))) == [(1, 1), (2, 2)]


def test_reference_to_another_invoice_does_not_split():
    second = "Credit for original invoice no: Z-9\nInvoice No: A-1\nTotal 1.00"
    assert segment_pages(pages(FIRST.format("A-1"), second)) == [(1, 2)]


def test_blank_and_failed_pages_join_their_neighbours():
    document = [
        page(1),
        page(2, FIRST.format("A-1") + "Total 10.00"),
        page(3),
        page(4, error="unreadable"),
        page(5, FIRST.format("A-2")),
        page(6),
    ]
    assert segment_pages(document) == [(1, 4), (5, 6)]


def test_document_without_any_content():
    assert segment_pages([page(1), page(2, error="broken")]) == []
    assert segment_pages([]) == []


def test_ocr_confusion_does_not_split_an_invoice():
    first = page(1, FIRST.format("INV-1001"))
    scan = PageContent(
        page_number=2, method=ReadMethod.OCR, text="Invoice No: INV-1OO1\nTotal 5.00"
    )
    assert segment_pages([first, scan]) == [(1, 2)]


def test_unreadable_scans_are_kept_apart():
    scans = [
        PageContent(page_number=i, method=ReadMethod.OCR, needs_vision=True, text="~ ;")
        for i in (1, 2, 3)
    ]
    assert segment_pages(scans) == [(1, 1), (2, 2), (3, 3)]


def test_long_document_with_many_invoices():
    document, expected = [], []
    number = 1
    for i in range(700):
        size = i % 5 + 1
        expected.append((number, number + size - 1))
        header = FIRST.format(f"INV-{10_000 + i}")
        table = MIDDLE * 30
        for part in range(size):
            text = (header if part == 0 else "") + table + (LAST if part == size - 1 else "")
            document.append(page(number, text))
            number += 1
    assert len(document) == 2100
    started = time.process_time()
    assert segment_pages(document) == expected
    assert time.process_time() - started < 60


@pytest.mark.parametrize(
    "heading",
    [
        "Inv. No.   {0}\nDate: 2026-04-03",
        "Northwind Traders          Invoice\nRef  {0}",
        "Northwind Traders\nSales Invoice {0}",
        "Northwind Traders\nOur reference {0}\nDated 3 April 2026\nInvoiced to   Contoso",
    ],
)
def test_common_ways_to_start_an_invoice(heading):
    texts = [f"{heading.format(f'L-{n}')}\nWidget 1 10.00 10.00\nTotal 10.00" for n in (101, 102)]
    assert segment_pages(pages(*texts)) == [(1, 1), (2, 2)]


def test_two_numbers_on_one_page_are_noticed():
    two = page(1, FIRST.format("INV-1") + "Total 10.00\n" + FIRST.format("INV-2"))
    credit = page(1, FIRST.format("INV-1") + "Original invoice no: INV-0")
    assert names_several_invoices([two])
    assert not names_several_invoices([credit])
    assert not names_several_invoices(
        [page(1, FIRST.format("INV-1")), page(2, "Invoice No: INV-1")]
    )
