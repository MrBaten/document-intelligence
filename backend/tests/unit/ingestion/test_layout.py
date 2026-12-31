from app.ingestion.layout import Word, words_to_text


def word(text: str, left: float, top: float, height: float = 10) -> Word:
    return Word(text, left, top, left + 6 * len(text), top + height)


def test_words_are_ordered_by_row_then_column():
    words = [
        word("Total", 200, 21),
        word("5.00", 300, 0),
        word("Bolt", 0, 1),
        word("5.00", 300, 20),
    ]
    assert [line.split() for line in words_to_text(words).splitlines()] == [
        ["Bolt", "5.00"],
        ["Total", "5.00"],
    ]


def test_a_tall_word_does_not_merge_the_rows_beside_it():
    words = [word("INVOICE", 0, 0, height=30), word("Number", 200, 0), word("Date", 200, 20)]
    lines = words_to_text(words).splitlines()
    assert not any("Number" in line and "Date" in line for line in lines)


def test_gap_width_shows_columns_and_is_limited():
    assert words_to_text([word("Net", 0, 0), word("sum", 22, 0)]) == "Net sum"
    text = words_to_text([word("a", 0, 0), word("b", 60, 0), word("c", 5000, 0)])
    assert "a" + " " * 9 + "b" in text
    assert len(text) < 60


def test_an_amount_broken_at_the_decimal_point_is_joined():
    assert words_to_text([word("9", 0, 0), word(".99", 8, 0)]) == "9.99"
    assert words_to_text([word("12", 0, 0), word("9.99", 16, 0)]) == "12 9.99"


def test_characters_the_database_cannot_store_are_removed():
    text = words_to_text([word("A\x00B\ud800", 0, 0)])
    assert text == "AB"
    text.encode()
