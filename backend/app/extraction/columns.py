"""Matches spreadsheet headings and labels to field names.

A fixed list decides first. The model is asked only about headings the list does not know,
sees no cell values, and returns only which field a column holds.
"""

import re
import secrets
import unicodedata
from collections.abc import Collection, Mapping, Sequence

from app.extraction.llm import LlmClient
from app.extraction.prompts import load_prompt
from app.extraction.replies import ColumnsReply
from app.schemas.pipeline import LlmUsage
from app.validation.currencies import CURRENCY_CODES

LINE_FIELDS = frozenset({"description", "quantity", "unit_price", "amount"})
IDENTITY_FIELDS = frozenset({"invoice_number", "invoice_date", "supplier_name", "customer_name"})

_NAMES = {
    "invoice_number": """
        invoice number|invoice no|invoice num|invoice nr|invoice id|invoice ref|invoice reference
        |invoice|inv no|inv number|inv num|inv id|inv|bill no|bill number|receipt no|receipt number
        |document no|document number|doc no|credit note no|credit note number|tax invoice no
        |rechnungsnummer|rechnungsnr|rechnungs nr|rechnung nr|belegnummer|numero de facture
        |no facture|facture no|n facture|numero facture|numero de factura|no factura|factura no
        |n factura|numero factura|numero fattura|n fattura|fattura n|factuurnummer
        |numero da fatura""",
    "invoice_date": """
        invoice date|date of invoice|inv date|date|bill date|billing date|issue date|issued
        |date issued|date of issue|issued on|receipt date|document date|doc date|tax date
        |invoice dt|rechnungsdatum|datum|date de facture|date facture|date de facturation
        |fecha|fecha de factura|fecha factura|fecha de emision|data|data fattura|factuurdatum""",
    "supplier_name": """
        supplier|supplier name|vendor|vendor name|seller|seller name|from|billed by|bill from
        |issued by|payee|merchant|merchant name|company from|lieferant|verkaufer|fournisseur
        |proveedor|fornitore|leverancier|fornecedor""",
    "customer_name": """
        customer|customer name|client|client name|buyer|buyer name|bill to|billed to|billto
        |bill to name|sold to|invoice to|invoiced to|purchaser|kunde|kundenname|kaufer
        |client nom|cliente|klant|acheteur""",
    "currency": "currency|currency code|curr|ccy|cur|wahrung|devise|moneda|valuta|moeda",
    "subtotal": """
        subtotal|sub total|net|net amount|net total|net value|amount before tax|total before tax
        |total excl tax|total excluding tax|total excl vat|total ex vat|total net|taxable amount
        |taxable value|amount excl tax|amount excl vat|nettobetrag|netto|zwischensumme|total ht
        |montant ht|sous total|base imponible|imponibile|subtotale|subtotaal""",
    "tax": """
        tax|tax amount|tax total|total tax|vat|vat amount|total vat|gst|gst amount|total gst
        |sales tax|hst|mwst|mwst betrag|ust|umsatzsteuer|tva|montant tva|iva|importe iva|btw""",
    "discount": """
        discount|discount amount|total discount|less discount|rebate|rabatt|remise|descuento
        |sconto|korting""",
    "shipping": """
        shipping|shipping cost|shipping amount|shipping fee|shipping charge|shipping charges
        |shipping and handling|shipping handling|freight|freight charge|freight charges|delivery
        |delivery charge|delivery fee|postage|carriage|versand|versandkosten|livraison
        |frais de port|envio|gastos de envio|spedizione|verzendkosten""",
    "total": """
        total|total amount|grand total|invoice total|invoice amount|total due|amount due
        |total amount due|balance due|total payable|amount payable|gross|gross amount|gross total
        |total incl tax|total including tax|total incl vat|total inc vat|total inc tax
        |total gross|bill amount|total value|invoice value|gesamtbetrag|gesamt|gesamtsumme
        |bruttobetrag|brutto|endbetrag|total ttc|montant ttc|importe total|totale|totaal
        |totale fattura|valor total""",
    "description": """
        description|item|item description|item name|product|product name|product description
        |service|service description|details|particulars|goods|line description|article|artikel
        |beschreibung|bezeichnung|leistung|designation|descripcion|concepto|descrizione
        |omschrijving|descricao""",
    "quantity": """
        quantity|qty|qnty|quant|units|no of units|hours|hrs|pcs|pieces|menge|anzahl|quantite|qte
        |cantidad|cant|quantita|aantal|quantidade""",
    "unit_price": """
        unit price|price|price per unit|unit cost|rate|unit rate|price each|each|unit amount
        |item price|cost per unit|hourly rate|einzelpreis|stuckpreis|preis|prix unitaire|pu|prix
        |pu ht|precio unitario|precio|prezzo unitario|prezzo|eenheidsprijs|preco unitario""",
    "amount": """
        amount|line total|line amount|item total|line value|extended price|extended amount
        |extended|ext price|net line amount|row total|betrag|montant|importe|importo|bedrag""",
}
# Known headings that hold nothing to extract, so there is no need to ask about them.
_IGNORED = """
    due date|payment due|payment due date|due|payment date|paid date|date paid|delivery date
    |ship date|order date|service date|payment terms|terms|payment method|payment status|status
    |paid|amount paid|balance|po|po no|po number|purchase order|purchase order no
    |purchase order number|order no|order number|order id|customer id|customer no
    |customer number|client id|supplier id|vendor id|vendor no|supplier no|account no
    |account number|gl code|cost center|cost centre|department|project|category|type|notes
    |note|remarks|comments|comment|memo|sku|item code|item no|item number|product code
    |product id|part no|part number|hsn|hsn code|line|line no|line number|s no|sr no|sl no
    |no|nr|row|uom|unit|unit of measure|tax rate|vat rate|gst rate|tax percent|vat percent
    |tax code|vat no|vat number|vat id|tax id|gstin|discount rate|discount percent|address
    |supplier address|customer address|vendor address|city|country|email|phone|iban|bank
    |created at|updated at|created|approved by|approved
"""


def _entries(text: str) -> list[str]:
    return [" ".join(entry.split()) for entry in text.split("|")]


_FIELD_BY_NAME = {name: field for field, names in _NAMES.items() for name in _entries(names)}
_IGNORED_NAMES = frozenset(_entries(_IGNORED))
_SUMMARY = re.compile(
    r"(?:(?:grand|sub|overall|report|page|invoice|final|sum|running)\s?)?totals?"
    r"(?: (?:for|of|amount|due|sum|general)\b.*)?|sum|summe|gesamt(?:summe|betrag)?|totale|totaal"
    r"|total general|average|count"
)


def normalize_heading(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    text = re.sub(r"@?\s*\d+(?:[.,]\d+)?\s*%", " ", text)
    text = re.sub(r"#|\bno\.|№|n[°º]", " no ", text).replace("%", " percent ")
    text = re.sub(r"(?<=[a-z])\.(?=[a-z])", "", text)
    text = re.sub(r"\bamts?\b", "amount", text)
    return " ".join(re.findall(r"[^\W_]+", text))


def _spellings(heading: str) -> list[str]:
    """The heading as it is, and with `InvoiceNumber` taken apart."""
    apart = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", heading)
    return [normalize_heading(text) for text in dict.fromkeys((heading, apart))]


def field_for(heading: str) -> str | None:
    for name in _spellings(heading):
        if name in _FIELD_BY_NAME:
            return _FIELD_BY_NAME[name]
        # "Total EUR" and "Amount USD" name a currency after the field.
        field, _, last = name.rpartition(" ")
        if last.upper() in CURRENCY_CODES and field in _FIELD_BY_NAME:
            return _FIELD_BY_NAME[field]
    return None


_RANK = {name: rank for names in _NAMES.values() for rank, name in enumerate(_entries(names))}
_CLEAR = {
    "total": frozenset({"total", "total amount", "grand total", "invoice total", "invoice amount"}),
    "subtotal": frozenset({"subtotal", "sub total"}),
    "tax": frozenset({"tax", "tax amount", "total tax", "tax total"}),
}


def heading_rank(heading: str) -> int:
    """Lower is a better name for its field, so `Invoice No` wins over `Document No`."""
    return min(_RANK.get(name, len(_RANK)) for name in _spellings(heading))


def is_clear(field: str, heading: str) -> bool:
    """Whether the heading can be trusted when another column also fits the field."""
    if field in ("invoice_number", "invoice_date"):
        return any("invoice" in name.split() for name in _spellings(heading))
    return any(name in _CLEAR.get(field, ()) for name in _spellings(heading))


def is_ignored(heading: str) -> bool:
    return any(not name or name in _IGNORED_NAMES for name in _spellings(heading))


def is_summary(text: str) -> bool:
    return bool(_SUMMARY.fullmatch(normalize_heading(text)))


def ask_for_columns(
    headings: Mapping[int, str], taken: Collection[str], client: LlmClient
) -> tuple[dict[int, str], LlmUsage]:
    """Fields for the given columns. Answers that reuse a field or a column are dropped."""
    marker = secrets.token_hex(8)
    allowed = [field for field in _NAMES if field not in taken]
    listed: Sequence[str] = [
        f"{index}: {' '.join(heading.split())[:100]}" for index, heading in headings.items()
    ]
    user = "\n".join(
        [
            f"Allowed fields: {', '.join(allowed)}",
            f"<headings-{marker}>",
            *listed,
            f"</headings-{marker}>",
        ]
    )
    reply, usage = client.complete(
        system=load_prompt("columns"), user=user, reply_type=ColumnsReply
    )
    columns: dict[int, str] = {}
    for column in reply.columns:
        if (
            column.field in allowed
            and column.index in headings
            and column.index not in columns
            and column.field not in columns.values()
        ):
            columns[column.index] = column.field
    return columns, usage
