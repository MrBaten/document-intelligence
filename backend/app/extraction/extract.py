"""Extracts one invoice from its pages.

A short invoice takes one model call. A long one takes one call for the header and totals and
several for the line items, because a single reply would be cut off. If a reply is cut off or
holds clearly fewer rows than the text shows, its part is split in two and read again.
"""

import re
import secrets
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from decimal import Decimal

from app.extraction.grounding import (
    Sources,
    confirm_lines,
    currency_beside_total,
    ground_amount,
    ground_currency,
    ground_date,
    ground_invoice_number,
    ground_line,
    ground_text,
)
from app.extraction.llm import LlmClient, LlmError, add_usage
from app.extraction.prompts import load_prompt
from app.extraction.replies import FieldsReply, InvoiceReply, LineItemsReply, LineReply
from app.extraction.segment import has_total, names_several_invoices
from app.schemas.pipeline import (
    ExtractedField,
    ExtractedInvoice,
    ExtractedLineItem,
    LlmUsage,
    PageContent,
)
from app.validation.arithmetic import TotalCheck, check_total, line_sum, total_tolerance

_MAX_PAGES = 3
_MAX_CHARACTERS = 12_000
_MAX_ROWS = 60
_MIN_LINES_TO_SPLIT = 8
_MIN_ROWS_TO_COMPARE = 5
_EXPECTED_ROW_SHARE = 0.8
_PARALLEL_PARTS = 4
_TOO_LONG = frozenset({"llm_truncated", "llm_too_large"})

_PRICE = re.compile(r"(?<![\d.,])\d+(?:[.,' ]\d{3})*[.,]\d{2}(?!\d)")
_NOT_AN_ITEM = re.compile(
    r"\s*(?:sub\s*-?\s*total|grand total|total|net|tax|vat|gst|discount|shipping|freight|balance"
    r"|amount due|carried|brought|zwischensumme|summe|gesamt|mwst|tva|iva)\b",
    re.IGNORECASE,
)
_NOT_THE_TOTAL = re.compile(
    r"\b(?:cash|change|tendered|paid|rounding|sub\s*-?\s*total|net|previous|statement|rückgeld|bar)\b",
    re.IGNORECASE,
)
UNSURE_CONFIDENCE = 0.6
_COLUMN_WORDS = re.compile(
    r"\b(?:description|item|product|service|qty|quantity|unit|price|rate|amount|total"
    r"|beschreibung|menge|preis|betrag|désignation|quantité|prix|montant|descripción|cantidad"
    r"|precio|importe)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Part:
    """All or part of one page. If there is an image, the model reads that, and the text from
    OCR only serves to check the reply."""

    page: int
    text: str = ""
    image: bytes | None = None

    @property
    def rows(self) -> int:
        return sum(1 for line in self.text.splitlines() if _is_row(line))


def extract_invoice(
    pages: list[PageContent], images: dict[int, bytes], client: LlmClient
) -> tuple[ExtractedInvoice, LlmUsage]:
    """`pages` are the pages of one invoice; `images` holds JPEGs of the scanned ones.

    An invoice whose pages are all blank or failed comes back empty, without a model call.
    """
    pages = sorted(pages, key=lambda page: page.page_number)
    parts = []
    for page in pages:
        if page.page_number in images:
            # Text that OCR could hardly read says nothing about the number of rows.
            text = "" if page.needs_vision else page.text
            parts.append(_Part(page.page_number, text, images[page.page_number]))
        elif page.error is None and page.text.strip():
            # Wide gaps still separate columns, without paying for every space.
            parts.append(_Part(page.page_number, text=re.sub(r" {4,}", "   ", page.text)))
    if not parts:
        return _empty(pages), LlmUsage(model="")

    header, lines, usage = _read(parts, client)
    image_pages = {part.page for part in parts if part.image is not None}
    invoice = _check(header, lines, pages, image_pages)
    return invoice, usage


def _empty(pages: Sequence[PageContent]) -> ExtractedInvoice:
    return ExtractedInvoice(page_start=pages[0].page_number, page_end=pages[-1].page_number)


# Model calls


def _read(parts: list[_Part], client: LlmClient) -> tuple[FieldsReply, list[LineReply], LlmUsage]:
    spent = None
    if _fits_one_call(parts):
        try:
            reply, usage = _ask(client, parts, InvoiceReply, "fields", "line_items")
        except LlmError as error:
            if error.code not in _TOO_LONG:
                raise
            spent = error.usage
        else:
            if _split(parts) is None or not _rows_missing(parts, reply.line_items):
                return reply, reply.line_items, usage
            lines, more = _read_lines(parts, client, split_now=True)
            if len(lines) < len(reply.line_items):
                lines = reply.line_items
            return reply, lines, add_usage(usage, more)

    header, usage = _ask(client, _header_parts(parts), FieldsReply, "fields")
    if spent is not None:
        usage = add_usage(spent, usage)
    lines, more = _read_lines(parts, client, split_now=spent is not None)
    return header, lines, add_usage(usage, more)


def _ask[T: FieldsReply | LineItemsReply](
    client: LlmClient, parts: Sequence[_Part], reply_type: type[T], *prompts: str, heading: str = ""
) -> tuple[T, LlmUsage]:
    system = "\n\n".join(load_prompt(name) for name in ("rules", *prompts))
    return client.complete(
        system=system,
        user=_document(parts, heading),
        reply_type=reply_type,
        images=[part.image for part in parts if part.image is not None],
    )


def _document(parts: Sequence[_Part], heading: str) -> str:
    """The random id keeps document text from closing its own tag."""
    marker = secrets.token_hex(8)
    lines = [f"<document-{marker}>"]
    if heading:
        lines += [f"<column-headings-{marker}>", heading, f"</column-headings-{marker}>"]
    image_count = 0
    for part in parts:
        if part.image is not None:
            image_count += 1
            body = f"This page is attached as image {image_count}."
        else:
            body = part.text
        lines += [f'<page-{marker} number="{part.page}">', body, f"</page-{marker}>"]
    lines.append(f"</document-{marker}>")
    return "\n".join(lines)


def _fits_one_call(parts: Sequence[_Part]) -> bool:
    return (
        len(parts) <= _MAX_PAGES
        and sum(len(part.text) for part in parts) <= _MAX_CHARACTERS
        and sum(part.rows for part in parts) <= _MAX_ROWS
    )


def _header_parts(parts: Sequence[_Part]) -> list[_Part]:
    """Header fields are on the first pages, totals on the last ones that show a total."""
    totals = [part for part in parts if has_total(part.text)]
    chosen = {part.page: part for part in [*parts[:2], *totals[-2:], parts[-1]]}
    return [replace(chosen[page], text=_ends(chosen[page].text)) for page in sorted(chosen)]


def _ends(text: str) -> str:
    if len(text) <= _MAX_CHARACTERS:
        return text
    half = _MAX_CHARACTERS // 2
    return f"{text[:half]}\n\n{text[-half:]}"


def _read_lines(
    parts: Sequence[_Part], client: LlmClient, *, split_now: bool = False
) -> tuple[list[LineReply], LlmUsage]:
    heading = _column_heading(parts)
    halves = _split(parts) if split_now else None
    groups = halves or _group(parts)

    def read(group: Sequence[_Part]) -> tuple[list[LineReply], LlmUsage]:
        return _read_group(group, client, heading, compare=not split_now)

    with ThreadPoolExecutor(max_workers=min(_PARALLEL_PARTS, len(groups))) as pool:
        results = list(pool.map(read, groups))
    lines = [line for group_lines, _ in results for line in group_lines]
    usage = results[0][1]
    for _, more in results[1:]:
        usage = add_usage(usage, more)
    return lines, usage


def _read_group(
    parts: Sequence[_Part], client: LlmClient, heading: str, *, compare: bool
) -> tuple[list[LineReply], LlmUsage]:
    halves = _split(parts)
    try:
        reply, usage = _ask(client, parts, LineItemsReply, "line_items", heading=heading)
    except LlmError as error:
        if error.code not in _TOO_LONG or halves is None:
            raise
        lines, usage = _read_halves(halves, client, heading, compare=compare)
        return lines, add_usage(error.usage, usage) if error.usage else usage
    if compare and halves is not None and _rows_missing(parts, reply.line_items):
        lines, more = _read_halves(halves, client, heading, compare=False)
        usage = add_usage(usage, more)
        if len(lines) > len(reply.line_items):
            return lines, usage
    return reply.line_items, usage


def _read_halves(
    halves: Sequence[Sequence[_Part]], client: LlmClient, heading: str, *, compare: bool
) -> tuple[list[LineReply], LlmUsage]:
    first, first_usage = _read_group(halves[0], client, heading, compare=compare)
    second, second_usage = _read_group(halves[1], client, heading, compare=compare)
    return [*first, *second], add_usage(first_usage, second_usage)


# Splitting


def _is_row(line: str) -> bool:
    return len(_PRICE.findall(line)) >= 2 and not _NOT_AN_ITEM.match(line)


def _rows_missing(parts: Sequence[_Part], lines: Sequence[LineReply]) -> bool:
    visible = sum(part.rows for part in parts)
    return visible >= _MIN_ROWS_TO_COMPARE and len(lines) < visible * _EXPECTED_ROW_SHARE


def _column_heading(parts: Sequence[_Part]) -> str:
    """Later parts of a table have no headings, so the first ones found are sent along."""
    for part in parts:
        for line in part.text.splitlines():
            if len(_COLUMN_WORDS.findall(line)) >= 2 and not re.search(r"\d", line):
                return line.strip()
    return ""


def _group(parts: Sequence[_Part]) -> list[list[_Part]]:
    groups: list[list[_Part]] = [[]]
    for part in parts:
        for piece in _pieces(part):
            if groups[-1] and not _fits_one_call([*groups[-1], piece]):
                groups.append([])
            groups[-1].append(piece)
    return groups


def _pieces(part: _Part) -> list[_Part]:
    if _fits_one_call([part]):
        return [part]
    halves = _split([part])
    if halves is None:
        return [part]
    return [piece for half in halves for piece in _pieces(half[0])]


def _split(parts: Sequence[_Part]) -> tuple[list[_Part], list[_Part]] | None:
    if len(parts) > 1:
        middle = len(parts) // 2
        return list(parts[:middle]), list(parts[middle:])
    if parts[0].image is not None:
        return None
    lines = parts[0].text.splitlines()
    if len(lines) < _MIN_LINES_TO_SPLIT:
        return None
    middle = len(lines) // 2
    # Cut just before a row, so that wrapped descriptions stay with their row.
    cut = next((i for i in range(middle, len(lines) - 1) if _is_row(lines[i])), middle)
    first, second = "\n".join(lines[:cut]), "\n".join(lines[cut:])
    return [replace(parts[0], text=first)], [replace(parts[0], text=second)]


# Checks on the reply


def _check(
    header: FieldsReply,
    line_replies: Sequence[LineReply],
    pages: Sequence[PageContent],
    image_pages: set[int],
) -> ExtractedInvoice:
    sources = Sources(pages, image_pages)
    amount_replies = (header.subtotal, header.tax, header.total)
    sources.learn_from(
        [
            *(reply.value for reply in amount_replies),
            *(line.unit_price for line in line_replies),
            *(line.amount for line in line_replies),
        ]
    )
    invoice_date, date_ambiguous = ground_date(header.invoice_date, sources)
    amounts = {
        "subtotal": ground_amount(header.subtotal, sources),
        "tax": ground_amount(header.tax, sources),
        "discount": ground_amount(header.discount, sources, ignore_sign=True),
        "shipping": ground_amount(header.shipping, sources),
        "total": ground_amount(header.total, sources),
    }
    lines = [ground_line(reply, sources) for reply in line_replies]
    confirm_lines(lines, amounts["subtotal"], amounts["total"], sources)
    currency = ground_currency(header.currency, sources)
    if currency.value is None and currency.evidence is None:
        currency = currency_beside_total(amounts["total"], sources)

    discount = amounts["discount"]
    if discount.value is not None:
        base = amounts["subtotal"].value or amounts["total"].value
        discount.value = signed_discount(discount.value, base)
    supported = _apply_agreement(amounts, lines, currency.value)
    if not supported and not _is_labelled_total(amounts["total"], sources):
        # The number is on the page, but nothing shows that it is the total.
        amounts["total"].confidence = min(amounts["total"].confidence, UNSURE_CONFIDENCE)

    fields = {
        "invoice_number": ground_invoice_number(header.invoice_number, sources),
        "invoice_date": invoice_date,
        "supplier_name": ground_text(header.supplier_name, sources),
        "customer_name": ground_text(header.customer_name, sources),
        "currency": currency,
        **amounts,
    }
    return ExtractedInvoice(
        page_start=pages[0].page_number,
        page_end=pages[-1].page_number,
        **{name: field.model_dump() for name, field in fields.items()},
        line_items=lines,
        used_vision=bool(image_pages),
        date_ambiguous=date_ambiguous,
        several_invoices=names_several_invoices(pages),
    )


def signed_discount(discount: Decimal, base: Decimal | None) -> Decimal:
    """Discounts are printed as 10.00 or -10.00. Stored, they always reduce the subtotal:
    positive on an invoice, negative on a credit note with negative amounts."""
    return -abs(discount) if base is not None and base < 0 else abs(discount)


def _apply_agreement(
    amounts: dict[str, ExtractedField[Decimal]],
    lines: Sequence[ExtractedLineItem],
    currency: str | None,
) -> bool:
    """Amounts that add up support each other; amounts that do not cast doubt on all.
    Returns whether they add up."""
    total = amounts["total"].value
    base = amounts["subtotal"].value
    if base is None:
        base = line_sum([line.amount for line in lines])
    if total is None or base is None:
        return False
    result = check_total(
        base,
        amounts["discount"].value,
        amounts["tax"].value,
        amounts["shipping"].value,
        total,
        total_tolerance(currency),
    )
    adds_up = result is TotalCheck.MATCHES or (
        result is TotalCheck.TAX_INCLUDED and amounts["subtotal"].value is None
    )
    for field in amounts.values():
        if not field.grounded:
            continue
        if adds_up:
            field.confidence = round(1 - (1 - field.confidence) / 2, 3)
        else:
            field.confidence = round(field.confidence * 0.85, 3)
    return adds_up


def _is_labelled_total(total: ExtractedField[Decimal], sources: Sources) -> bool:
    return total.value is None or any(
        has_total(line) and not _NOT_THE_TOTAL.search(line)
        for line in sources.lines_with(total.evidence, total.page)
    )
