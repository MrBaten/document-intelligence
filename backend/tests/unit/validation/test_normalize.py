import pytest

from app.validation.normalize import number_key, supplier_key


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Acme Ltd", "ACME LIMITED"),
        ("Acme, Inc.", "acme"),
        ("Müller GmbH & Co. KG", "MULLER"),
        ("Société Générale S.A.", "Societe Generale SA"),
        ("Foo S. A.", "Foo"),
        ("Smith & Sons", "Smith and Sons"),
        ("Nordic Foods A/S", "Nordic Foods"),
        ("Budowa Sp. z o.o.", "Budowa"),
        ("J.P. Morgan", "JP Morgan"),
    ],
)
def test_same_supplier_written_differently(left, right):
    assert supplier_key(left) == supplier_key(right)


@pytest.mark.parametrize(
    ("left", "right"),
    [("Acme North", "Acme South"), ("Studio 54", "Studio 55"), ("SA Foods", "Foods")],
)
def test_different_suppliers_keep_different_keys(left, right):
    assert supplier_key(left) != supplier_key(right)


def test_a_name_made_only_of_a_legal_form_is_kept():
    assert supplier_key("Limited") == "limited"


@pytest.mark.parametrize("empty", [None, "", "  ", "-"])
def test_nothing_usable_gives_no_key(empty):
    assert supplier_key(empty) is None
    assert number_key(empty) is None


def test_number_key_ignores_case_and_punctuation_only():
    assert number_key("inv-2026/001") == number_key("INV 2026 001") == "INV2026001"
    assert number_key("007") != number_key("7")
    assert number_key("INV-100") != number_key("INV-1000")
