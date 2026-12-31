"""Keys for finding the same supplier or invoice number written in different ways."""

import re
import unicodedata

_LEGAL_SUFFIXES = frozenset(
    """
    ab ag aps as asa bhd bv bvba co company corp corporation cv eg eirl gbr gmbh inc
    incorporated kft kg kgaa lda limited llc llp lp ltd ltda mbh nv oy oyj ohg plc private pte
    pty pvt sa sab sarl sas sasu sdn se sl slu sp spa spk spzoo srl srls sro ug
    """.split()
)
_JOINERS = frozenset({"and", "und", "et", "y"})


def supplier_key(name: str | None) -> str | None:
    """Ignores case, accents, punctuation and trailing legal forms such as Ltd or GmbH."""
    if not name:
        return None
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = re.sub(r"\b(\w)\.\s+(?=\w\.)", r"\1", text.replace("&", " and "))
    text = re.sub(r"[.'’`]|(?<=\b\w)/(?=\w\b)", "", text)
    text = re.sub(r"\bsp z oo\b", "spzoo", text)
    words = re.findall(r"\w+", text.replace("_", " "))
    while len(words) > 1 and words[-1] in _LEGAL_SUFFIXES:
        words.pop()
        if len(words) > 1 and words[-1] in _JOINERS:
            words.pop()
    return " ".join(words) or None


def number_key(number: str | None) -> str | None:
    """Letters and digits only, upper case. Leading zeros stay: 007 and 7 are different."""
    if not number:
        return None
    text = unicodedata.normalize("NFKC", number).upper()
    return "".join(ch for ch in text if ch.isalnum()) or None
