from datetime import date
from decimal import Decimal

import pytest

from app.search.embeddings import embed_passages, meaningful_words
from app.search.indexing import index_document, split_text
from tests.integration.factories import make_document, make_invoice


@pytest.fixture
def indexed(db):
    document = make_document(db, pages=2)
    document.pages[0].text = "Annual maintenance of rooftop air conditioning units\nTotal 500.00"
    document.pages[1].text = "Printer paper and toner cartridges\nTotal 42.10"
    make_invoice(
        db, document, 0, 1, invoice_number="HV-2026-17", supplier_name="Polar Climate",
        total=Decimal("500"), invoice_date=date(2026, 1, 5),
    )  # fmt: skip
    make_invoice(
        db, document, 1, 2, invoice_number="ST-88", supplier_name="Desk Supply",
        total=Decimal("42.10"), currency="USD",
    )  # fmt: skip
    index_document(db, document.id)
    db.commit()
    return document


def search(client, **params):
    response = client.get("/api/v1/search", params=params)
    assert response.status_code == 200, response.text
    return [hit["invoice"]["invoice_number"] for hit in response.json()]


def test_keyword_search_finds_exact_terms_once_per_invoice(client, indexed):
    assert search(client, q="HV-2026-17") == ["HV-2026-17"]
    assert search(client, q="toner") == ["ST-88"]
    assert search(client, q="submarine") == []


def test_semantic_search_finds_meaning_without_shared_words(client, indexed):
    assert search(client, q="HVAC cooling repair", mode="keyword") == []
    assert search(client, q="HVAC cooling repair", mode="semantic")[0] == "HV-2026-17"
    assert search(client, q="office stationery", mode="hybrid")[0] == "ST-88"


def test_filters_apply_to_every_mode(client, indexed):
    for mode in ("keyword", "semantic", "hybrid"):
        assert search(client, q="total", mode=mode, currency="usd") == ["ST-88"]
        assert search(client, q="total", mode=mode, date_to="2026-01-31") == ["HV-2026-17"]
        assert search(client, q="total", mode=mode, total_min=100) == ["HV-2026-17"]


def test_punctuation_in_the_query_is_harmless(client, indexed):
    for q in ("'; DROP TABLE invoices;--", "((", '"unclosed', "&|!"):
        search(client, q=q)


def test_reindexing_replaces_old_chunks(client, db, indexed):
    first = index_document(db, indexed.id)
    db.commit()
    assert index_document(db, indexed.id) == first
    db.commit()
    assert search(client, q="toner") == ["ST-88"]


def test_split_text_keeps_rows_whole_and_loses_nothing():
    lines = [f"row {n} " + "x" * 50 for n in range(100)]
    chunks = split_text("\n".join(lines))
    assert "\n".join(chunks).splitlines() == lines
    assert all(len(chunk) <= 1200 for chunk in chunks)
    assert "".join(split_text("y" * 3000)) == "y" * 3000


def test_embedded_text_keeps_words_and_drops_numbers():
    text = "INV-20417 Levi's Délices\t250\t1.86\nBoxes 400x300 boxes"
    assert meaningful_words(text) == "INV Levi's Délices Boxes"
    assert embed_passages(["12.50 99", "Boxes 1", "Boxes 2"])[0] is None


def test_repeated_text_is_embedded_once(monkeypatch):
    first, second, other = embed_passages(["Boxes 1", "Boxes 2", "Paint"])
    assert first == second != other
