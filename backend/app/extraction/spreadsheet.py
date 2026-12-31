"""Reads invoices from worksheets. Code copies the values of tables; the model only
names columns that code cannot. A form with fields missing is read like a digital page.

Four layouts are recognised, on one sheet or spread over several:
- a register, with one row per invoice;
- line rows that carry an invoice number, grouped by that number;
- a form, with labels beside or above their values and an optional table of line items;
- a register sheet plus a sheet of line rows, joined by invoice number.

A sheet holds one table, or one form. Rows that only show totals are not invoices or items.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import cached_property

from app.extraction.columns import (
    IDENTITY_FIELDS,
    LINE_FIELDS,
    ask_for_columns,
    field_for,
    heading_rank,
    is_clear,
    is_ignored,
    is_summary,
)
from app.extraction.extract import extract_invoice, signed_discount
from app.extraction.llm import LlmClient, add_usage
from app.extraction.parsing import (
    DecimalMark,
    choose_date,
    clean_text,
    currencies_for_symbol,
    detect_day_first,
    detect_decimal_mark,
    find_currencies,
    find_dates,
    parse_amount,
    parse_currency,
)
from app.extraction.segment import is_document_title
from app.schemas.pipeline import (
    ExtractedField,
    ExtractedInvoice,
    ExtractedLineItem,
    LlmUsage,
    PageContent,
    ReadMethod,
    SheetTable,
)
from app.validation.normalize import number_key, supplier_key
from app.validation.rules import AMOUNT_FIELDS, FIELDS, REQUIRED_FIELDS

_COPIED_CONFIDENCE = 0.99
# The column was matched by the model, so the value is real but its meaning is less certain.
_MODEL_COLUMN_CONFIDENCE = 0.85
# The sender's name at the top of a form has no label, so a person should confirm it.
_LETTERHEAD_CONFIDENCE = 0.6
_UNSURE_CONFIDENCE = 0.4
_HEADER_SEARCH_ROWS = 200
_MIN_ROWS_TO_INFER = 3
_INFER_SHARE = 0.8
_SAMPLE_ROWS = 50
_MAX_INVOICE_NUMBER = 128
_NUMBER_FIELDS = frozenset({*AMOUNT_FIELDS, "quantity", "unit_price", "amount"})
_DIGIT_FIELDS = _NUMBER_FIELDS | {"invoice_number", "invoice_date"}
_LINE_NUMBERS = frozenset({"quantity", "unit_price", "amount"})


@dataclass(frozen=True)
class _Cell:
    text: str
    page: int
    confidence: float = _COPIED_CONFIDENCE
    heading: str = ""


@dataclass
class _Draft:
    """One invoice while its cells are being collected."""

    page: int
    cells: dict[str, _Cell] = field(default_factory=dict)
    conflicts: set[str] = field(default_factory=set)
    lines: list[ExtractedLineItem] = field(default_factory=list)
    pages: set[int] = field(default_factory=set)
    several: bool = False

    def add(self, name: str, cell: _Cell) -> None:
        known = self.cells.setdefault(name, cell)
        if known.text != cell.text:
            self.conflicts.add(name)

    @property
    def number(self) -> str | None:
        cell = self.cells.get("invoice_number")
        return number_key(cell.text) if cell else None

    @property
    def supplier(self) -> str | None:
        cell = self.cells.get("supplier_name")
        return supplier_key(cell.text) if cell else None


@dataclass
class _Sheet:
    page: int
    rows: list[list[str]]
    header: int | None = None
    columns: dict[int, str] = field(default_factory=dict)
    model_columns: frozenset[int] = frozenset()
    # Other columns that could be meant for a field whose own heading is not clear.
    rivals: dict[int, str] = field(default_factory=dict)

    @property
    def fields(self) -> set[str]:
        return set(self.columns.values())

    @property
    def data(self) -> list[list[str]]:
        return [] if self.header is None else self.rows[self.header + 1 :]

    @cached_property
    def decimal_mark(self) -> DecimalMark | None:
        numbers = {i for i, name in self.columns.items() if name in _NUMBER_FIELDS}
        if not numbers or len(numbers) < 2:
            return detect_decimal_mark(_joined(self.rows))
        return detect_decimal_mark(
            "\n".join(row[i] for row in self.data for i in numbers if i < len(row))
        )

    @cached_property
    def day_first(self) -> bool | None:
        dates = [i for i, name in self.columns.items() if name == "invoice_date"]
        if not dates:
            return detect_day_first(_joined(self.rows))
        return detect_day_first(
            "\n".join(row[dates[0]] for row in self.data if dates[0] < len(row))
        )

    def disputed(self, row: Sequence[str]) -> set[str]:
        """Fields for which another column of this row holds a different value."""
        own = {name: row[i] for i, name in self.columns.items() if i < len(row)}
        return {
            name
            for i, name in self.rivals.items()
            if i < len(row) and row[i] and row[i] != own.get(name)
        }

    def cells(self, row: Sequence[str]) -> dict[str, _Cell]:
        found = {}
        headings = self.rows[self.header or 0]
        for i, name in self.columns.items():
            if i < len(row) and row[i]:
                sure = i not in self.model_columns
                confidence = _COPIED_CONFIDENCE if sure else _MODEL_COLUMN_CONFIDENCE
                found[name] = _Cell(row[i], self.page, confidence, headings[i])
        return found


def extract_tables(
    tables: list[SheetTable], client: LlmClient | None
) -> tuple[list[ExtractedInvoice], LlmUsage | None]:
    """Without a client, headings that are not recognised are left out."""
    usage: LlmUsage | None = None
    sheets = []
    for table in tables:
        rows = [[" ".join(clean_text(cell).split()) for cell in row] for row in table.rows]
        if not any(any(row) for row in rows):
            continue
        sheet = _Sheet(table.page_number, rows)
        more = _find_columns(sheet, client)
        if more is not None:
            usage = add_usage(usage, more) if usage else more
        sheets.append(sheet)

    by_page = {sheet.page: sheet for sheet in sheets}
    drafts: list[_Draft] = []
    loose_lines: list[_Draft] = []
    read_as_page: list[ExtractedInvoice] = []
    for sheet in sheets:
        if _is_form(sheet):
            draft = _read_form(sheet)
            if client is not None and draft.cells and not _is_complete(draft):
                invoice, more = _read_as_page(sheet, client)
                usage = add_usage(usage, more) if usage else more
                read_as_page.append(invoice)
                continue
            (drafts if draft.cells else loose_lines).append(draft)
        elif _has_line_rows(sheet):
            grouped = _read_line_rows(sheet)
            (drafts if "invoice_number" in sheet.fields else loose_lines).extend(grouped)
        else:
            drafts.extend(_read_register(sheet))
    drafts = _join(drafts)
    _attach_loose_lines(drafts, loose_lines)
    return [*(_finish(draft, by_page) for draft in drafts), *read_as_page], usage


def _is_complete(draft: _Draft) -> bool:
    return {*REQUIRED_FIELDS, "customer_name"} <= draft.cells.keys() and all(
        cell.confidence >= _MODEL_COLUMN_CONFIDENCE for cell in draft.cells.values()
    )


def _read_as_page(sheet: _Sheet, client: LlmClient) -> tuple[ExtractedInvoice, LlmUsage]:
    """Forms have as many designs as printed invoices, so they get the same treatment."""
    text = "\n".join("\t".join(cell for cell in row if cell) for row in sheet.rows if any(row))
    page = PageContent(page_number=sheet.page, method=ReadMethod.SPREADSHEET, text=text)
    return extract_invoice([page], {}, client)


def _joined(rows: Iterable[Sequence[str]]) -> str:
    return "\n".join("\t".join(row) for row in rows)


# Columns


def _find_columns(sheet: _Sheet, client: LlmClient | None) -> LlmUsage | None:
    sheet.header = _find_header(sheet.rows)
    guessed = sheet.header is None
    if guessed:
        if client is None or _label_pairs(sheet.rows):
            return None
        sheet.header = _first_text_row(sheet.rows)
        if sheet.header is None:
            return None
    headings = {i: text for i, text in enumerate(sheet.rows[sheet.header]) if text}
    unknown = {}
    candidates: dict[str, list[int]] = {}
    for i, text in headings.items():
        name = field_for(text)
        if name is not None:
            candidates.setdefault(name, []).append(i)
        elif not is_ignored(text):
            unknown[i] = text
    for name, columns in candidates.items():
        best = min(columns, key=lambda i: heading_rank(headings[i]))
        sheet.columns[best] = name
        same = [i for i in columns if i != best]
        clear = is_clear(name, headings[best])
        sheet.rivals.update(
            {
                i: name
                for i in same
                if not clear or heading_rank(headings[i]) == heading_rank(headings[best])
            }
        )
    _settle_amount_columns(sheet)
    _infer_amount_columns(sheet, unknown)

    usage = None
    if unknown and client is not None and _is_incomplete(sheet):
        found, usage = ask_for_columns(unknown, sheet.fields, client)
        sheet.columns.update(found)
        sheet.model_columns = frozenset(found)
    if guessed and not sheet.columns:
        sheet.header = None
    return usage


def _find_header(rows: Sequence[Sequence[str]]) -> int | None:
    best, best_score = None, 1
    for i, row in enumerate(rows[:_HEADER_SEARCH_ROWS]):
        columns = {c: name for c, cell in enumerate(row) if cell and (name := field_for(cell))}
        score = len(set(columns.values()))
        if score > best_score and _heads_a_table(row, columns, rows[i + 1 : i + 11]):
            best, best_score = i, score
    return best


def _heads_a_table(
    row: Sequence[str], columns: Mapping[int, str], below: Sequence[Sequence[str]]
) -> bool:
    """Headings have no digits and stand above their values. Labels stand beside them."""
    if any(ch.isdigit() for cell in row for ch in cell):
        return False
    first = next((later for later in below if any(later)), None)
    if first is None:
        return False
    values = {name: first[c] for c, name in columns.items() if c < len(first) and first[c]}
    if any(field_for(value) for value in values.values()):
        return False
    if not set(columns.values()) & LINE_FIELDS and any(
        field_for(cell) in IDENTITY_FIELDS for later in below if later != row for cell in later
    ):
        return False
    return any(_suits(name, value) for name, value in values.items() if name in _DIGIT_FIELDS)


def _first_text_row(rows: Sequence[Sequence[str]]) -> int | None:
    for i, row in enumerate(rows[:_HEADER_SEARCH_ROWS]):
        filled = [cell for cell in row if cell]
        if len(filled) >= 3 and not any(ch.isdigit() for cell in filled for ch in cell):
            return i
    return None


def _is_incomplete(sheet: _Sheet) -> bool:
    if sheet.fields & LINE_FIELDS:
        return not {"invoice_number", "description", "quantity", "unit_price", "amount"} <= (
            sheet.fields
        )
    return not set(REQUIRED_FIELDS) <= sheet.fields


def _settle_amount_columns(sheet: _Sheet) -> None:
    """`Amount` and `Total` mean the line or the invoice depending on the other columns."""
    position = {name: i for i, name in sheet.columns.items()}
    has_lines = bool({"quantity", "unit_price"} & position.keys())
    if not has_lines:
        if "amount" in position and "total" not in position and "invoice_number" in position:
            if "description" not in position or _numbers_are_unique(sheet, position):
                sheet.columns[position["amount"]] = "total"
        return
    if "amount" in position:
        return
    for name in ("total", "subtotal"):
        if name in position and _is_line_product(sheet, position, position[name]):
            sheet.columns[position[name]] = "amount"
            return


def _infer_amount_columns(sheet: _Sheet, unknown: dict[int, str]) -> None:
    """Finds the subtotal or total under a heading nobody listed, because it adds up:
    subtotal + tax = total in nearly every row. Found columns are taken out of `unknown`."""
    position = {name: i for i, name in sheet.columns.items()}
    if "tax" not in position or sheet.fields & LINE_FIELDS:
        return
    subtotals = [position["subtotal"]] if "subtotal" in position else list(unknown)
    totals = [position["total"]] if "total" in position else list(unknown)
    fits = [
        (subtotal, total)
        for subtotal in subtotals
        for total in totals
        if subtotal != total and _adds_up(sheet, position, subtotal, total)
    ]
    if len(fits) != 1:
        return
    for name, column in zip(("subtotal", "total"), fits[0], strict=True):
        if column in unknown:
            sheet.columns[column] = name
            del unknown[column]


def _adds_up(sheet: _Sheet, position: Mapping[str, int], subtotal: int, total: int) -> bool:
    mark = detect_decimal_mark(_joined(sheet.data[:_SAMPLE_ROWS]))
    checked = matching = 0
    for row in sheet.data[:_SAMPLE_ROWS]:

        def number(column: int | None, cells: Sequence[str] = row) -> Decimal | None:
            cell = cells[column] if column is not None and column < len(cells) else ""
            parsed = parse_amount(cell, mark) if cell else None
            return parsed.value if parsed else None

        net, tax, gross = number(subtotal), number(position["tax"]), number(total)
        # Without tax the two columns are equal, which says nothing about which is which.
        if net is None or gross is None or not tax:
            continue
        less = number(position.get("discount")) or Decimal(0)
        extra = number(position.get("shipping")) or Decimal(0)
        checked += 1
        matching += net - abs(less) + extra + tax == gross
    return checked >= _MIN_ROWS_TO_INFER and matching >= _INFER_SHARE * checked


def _numbers_are_unique(sheet: _Sheet, position: Mapping[str, int]) -> bool:
    column = position["invoice_number"]
    numbers = [row[column] for row in sheet.data if column < len(row) and row[column]]
    return len(numbers) == len(set(numbers))


def _is_line_product(sheet: _Sheet, position: Mapping[str, int], column: int) -> bool:
    if not {"quantity", "unit_price"} <= position.keys():
        return "invoice_number" not in position
    mark = detect_decimal_mark(_joined(sheet.data[:_SAMPLE_ROWS]))
    checked = matching = 0
    for row in sheet.data[:_SAMPLE_ROWS]:
        cells = [
            row[i] if i < len(row) else ""
            for i in (position["quantity"], position["unit_price"], column)
        ]
        numbers = [parse_amount(cell, mark) for cell in cells]
        if any(number is None for number in numbers):
            continue
        quantity, price, amount = (number.value for number in numbers if number)
        checked += 1
        matching += abs(quantity * price - amount) <= max(Decimal("0.05"), abs(amount) / 1000)
    return checked > 0 and 2 * matching >= checked


# Layouts


def _is_form(sheet: _Sheet) -> bool:
    """No table, or a table of items without invoice numbers under labelled fields."""
    if sheet.header is None:
        return True
    if "invoice_number" in sheet.fields or not sheet.fields & LINE_FIELDS:
        return False
    return bool(_label_pairs(sheet.rows[: sheet.header]))


def _has_line_rows(sheet: _Sheet) -> bool:
    if sheet.fields & _LINE_NUMBERS:
        return True
    return "description" in sheet.fields and not (
        sheet.fields & {"total", "subtotal"} or "invoice_number" not in sheet.fields
    )


def _is_total_row(row: Sequence[str]) -> bool:
    return any(is_summary(cell) for cell in row if cell and not cell[0].isdigit())


def _is_repeated_header(sheet: _Sheet, row: Sequence[str]) -> bool:
    return sheet.header is not None and row == sheet.rows[sheet.header]


def _read_register(sheet: _Sheet) -> list[_Draft]:
    drafts = []
    for row in sheet.data:
        cells = sheet.cells(row)
        if not cells.keys() & IDENTITY_FIELDS or _is_repeated_header(sheet, row):
            continue
        number = cells.get("invoice_number")
        if number and is_summary(number.text):
            continue
        if _is_total_row(row) and not (number and any(ch.isdigit() for ch in number.text)):
            continue
        draft = _Draft(sheet.page, pages={sheet.page})
        draft.cells = {name: cell for name, cell in cells.items() if name not in LINE_FIELDS}
        draft.conflicts = sheet.disputed(row)
        drafts.append(draft)
    return drafts


def _read_line_rows(sheet: _Sheet) -> list[_Draft]:
    """An empty invoice number repeats the one above, as in sheets with merged cells."""
    drafts: dict[tuple[str | None, str | None], _Draft] = {}
    current: _Draft | None = None
    for row in sheet.data:
        cells = sheet.cells(row)
        if not cells or _is_repeated_header(sheet, row):
            continue
        number = cells.get("invoice_number")
        summary = _is_total_row(row)
        if number and is_summary(number.text):
            continue
        if summary and not number:
            continue
        if number or current is None:
            supplier = cells.get("supplier_name")
            key = (
                number_key(number.text) if number else None,
                supplier_key(supplier.text) if supplier else None,
            )
            if supplier is None and current is not None and current.number == key[0]:
                key = (key[0], current.supplier)
            current = drafts.setdefault(key, _Draft(sheet.page, pages={sheet.page}))
        for name, cell in cells.items():
            if name not in LINE_FIELDS and not summary:
                current.add(name, cell)
        current.conflicts |= sheet.disputed(row)
        if _add_summary_value(current, cells):
            continue
        if not summary and cells.keys() & LINE_FIELDS:
            current.lines.append(_line(cells, row, sheet))
    return list(drafts.values())


def _add_summary_value(draft: _Draft, cells: Mapping[str, _Cell]) -> bool:
    """A row such as `Tax | | | 20.00` inside the lines of an invoice is not an item."""
    label, amount = cells.get("description"), cells.get("amount")
    if label is None or amount is None or cells.keys() & {"quantity", "unit_price"}:
        return False
    name = field_for(label.text)
    if name not in AMOUNT_FIELDS:
        return False
    draft.cells.setdefault(name, amount)
    return True


def _line(cells: Mapping[str, _Cell], row: Sequence[str], sheet: _Sheet) -> ExtractedLineItem:
    values: dict[str, Decimal | None] = {}
    certain = True
    for name in ("quantity", "unit_price", "amount"):
        cell = cells.get(name)
        parsed = parse_amount(cell.text, sheet.decimal_mark) if cell else None
        values[name] = parsed.value if parsed else None
        if cell and (parsed is None or parsed.ambiguous):
            certain = False
    description = cells.get("description")
    return ExtractedLineItem(
        description=description.text if description else None,
        **values,
        evidence=" | ".join(cell for cell in row if cell),
        page=sheet.page,
        grounded=certain,
    )


def _label_pairs(rows: Sequence[Sequence[str]]) -> dict[str, tuple[str, str]]:
    """Label and value of each field. The value is in the same cell after a colon, else in the
    cell to the right, else in the cell below."""
    found: dict[str, tuple[str, str]] = {}
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if not cell:
                continue
            label, colon, inline = cell.partition(":")
            name = field_for(label)
            if name is None or name in LINE_FIELDS or name in found:
                continue
            value = inline.strip() if colon else ""
            if not value:
                value = _value_beside(name, row[c + 1 :])
            if not value and r + 1 < len(rows) and c < len(rows[r + 1]):
                # A title such as `Invoice` is not the label of what stands below it.
                below = rows[r + 1][c]
                if label.casefold() != "invoice" and not _is_label(below):
                    value = below
            if value and _suits(name, value):
                found[name] = (label, value)
    return found


def _has_several_numbers(rows: Sequence[Sequence[str]]) -> bool:
    """Two forms on one sheet show as two different invoice numbers."""
    numbers = set()
    for row in rows:
        found = _label_pairs([row]).get("invoice_number")
        if found:
            numbers.add(number_key(found[1]))
    return len(numbers) > 1


def _value_beside(name: str, cells: Sequence[str]) -> str:
    """The first filled cell before the next label. For amounts the last one, since a rate
    or a count may come first."""
    values = []
    for cell in cells:
        if _is_label(cell):
            break
        if cell and not (name in AMOUNT_FIELDS and cell.endswith("%")):
            values.append(cell)
    if not values:
        return ""
    return values[-1] if name in AMOUNT_FIELDS else values[0]


def _is_label(text: str) -> bool:
    label = text.partition(":")[0]
    return any(ch.isalpha() for ch in label) and (field_for(label) is not None or is_ignored(label))


def _suits(name: str, value: str) -> bool:
    if name == "invoice_number":
        has_digit = any(ch.isdigit() for ch in value)
        return has_digit and len(value.split()) <= 3 and not find_dates(value)
    if name in _DIGIT_FIELDS:
        return any(ch.isdigit() for ch in value)
    return any(ch.isalpha() for ch in value) or name == "currency"


def _read_form(sheet: _Sheet) -> _Draft:
    draft = _Draft(sheet.page, pages={sheet.page}, several=_has_several_numbers(sheet.rows))
    if sheet.header is None:
        pairs = _label_pairs(sheet.rows)
    else:
        pairs = _label_pairs(sheet.rows[: sheet.header])
        end = len(sheet.data)
        for i, row in enumerate(sheet.data):
            cells = sheet.cells(row)
            if not any(row):
                following = next((later for later in sheet.data[i + 1 :] if any(later)), [])
                if not sheet.cells(following).keys() & _LINE_NUMBERS or _ends_items(following):
                    end = i
                    break
                continue
            if _ends_items(row) and not cells.keys() & {"quantity", "unit_price"}:
                end = i
                break
            if cells.keys() & LINE_FIELDS and not _is_repeated_header(sheet, row):
                draft.lines.append(_line(cells, row, sheet))
        for name, pair in _label_pairs(sheet.data[end:]).items():
            pairs.setdefault(name, pair)
    draft.cells = {
        name: _Cell(value, sheet.page, heading=label) for name, (label, value) in pairs.items()
    }
    if draft.cells and "supplier_name" not in draft.cells:
        letterhead = _letterhead(sheet)
        if letterhead is not None:
            draft.cells["supplier_name"] = letterhead
    return draft


def _letterhead(sheet: _Sheet) -> _Cell | None:
    """The first text of a form, if it is not a title or a label."""
    first = next((cell for row in sheet.rows for cell in row if cell), "")
    if not any(ch.isalpha() for ch in first) or is_document_title(first) or _is_label(first):
        return None
    return _Cell(first, sheet.page, _LETTERHEAD_CONFIDENCE)


def _ends_items(row: Sequence[str]) -> bool:
    """A row such as `Subtotal | 100.00` below the items."""
    first = next((cell for cell in row if cell), "")
    return is_summary(first) or field_for(first.partition(":")[0]) in AMOUNT_FIELDS


# Several sheets


def _join(drafts: list[_Draft]) -> list[_Draft]:
    """Adds the lines of an invoice on one sheet to its record on another sheet."""
    records = [draft for draft in drafts if not draft.lines]
    by_number: dict[str, list[_Draft]] = defaultdict(list)
    for draft in records:
        if draft.number:
            by_number[draft.number].append(draft)
    result = list(records)
    for draft in drafts:
        if not draft.lines:
            continue
        matches = [
            record
            for record in by_number.get(draft.number or "", [])
            if record.page != draft.page
            and (not record.supplier or not draft.supplier or record.supplier == draft.supplier)
        ]
        if not matches:
            result.append(draft)
            continue
        # Of two records with the same number, the first gets the lines.
        record = matches[0]
        record.lines += draft.lines
        record.pages |= draft.pages
        for name, cell in draft.cells.items():
            record.cells.setdefault(name, cell)
        if draft.conflicts:
            record.conflicts |= {n for n in draft.conflicts if record.cells[n] == draft.cells[n]}
    return sorted(result, key=lambda draft: draft.page)


def _attach_loose_lines(drafts: list[_Draft], loose: list[_Draft]) -> None:
    """Lines without an invoice number belong to the only invoice, if there is just one."""
    for lines in loose:
        if not lines.lines:
            continue
        if len(drafts) == 1 and not drafts[0].lines:
            drafts[0].lines = lines.lines
            drafts[0].pages |= lines.pages
        else:
            drafts.append(lines)


# Values


def _finish(draft: _Draft, sheets: Mapping[int, _Sheet]) -> ExtractedInvoice:
    fields: dict[str, ExtractedField] = {}
    date_ambiguous = False
    for name in FIELDS:
        cell = draft.cells.get(name)
        if cell is None:
            continue
        sheet = sheets[cell.page]
        certain = name not in draft.conflicts
        value: str | Decimal | date | None = cell.text
        if name in AMOUNT_FIELDS:
            parsed = parse_amount(cell.text, sheet.decimal_mark)
            value = parsed.value if parsed else None
            certain &= parsed is not None and not parsed.ambiguous
        elif name == "invoice_date":
            options = find_dates(cell.text)
            chosen = choose_date(options[0], sheet.day_first) if len(options) == 1 else None
            value = chosen.value if chosen else None
            date_ambiguous = chosen is not None and chosen.ambiguous
        elif name == "currency":
            value = parse_currency(cell.text)
        elif name == "invoice_number":
            value = cell.text.lstrip("# ")
            value = value if 0 < len(value) <= _MAX_INVOICE_NUMBER else None
        fields[name] = _field(value, cell, certain=certain)

    if "currency" not in fields or fields["currency"].value is None:
        found = _currency(draft)
        if found is not None:
            fields["currency"] = found
    if "discount" in fields and fields["discount"].value is not None:
        base = next((fields[n].value for n in ("subtotal", "total") if n in fields), None)
        fields["discount"].value = signed_discount(fields["discount"].value, base)
    return ExtractedInvoice(
        page_start=min(draft.pages),
        page_end=max(draft.pages),
        **{name: found.model_dump() for name, found in fields.items()},
        line_items=draft.lines,
        date_ambiguous=date_ambiguous,
        several_invoices=draft.several,
    )


def _field(
    value: str | Decimal | date | None, cell: _Cell, *, certain: bool = True
) -> ExtractedField:
    if value is None:
        return ExtractedField(evidence=cell.text, page=cell.page)
    return ExtractedField(
        value=value,
        evidence=cell.text,
        page=cell.page,
        confidence=cell.confidence if certain else _UNSURE_CONFIDENCE,
        grounded=certain,
    )


def _currency(draft: _Draft) -> ExtractedField | None:
    """The currency in an amount's own cell or its heading, such as `Total (EUR)`."""
    shared: _Cell | None = None
    named: dict[str, _Cell] = {}
    places = []
    for name in ("currency", "total", "subtotal", "tax"):
        cell = draft.cells.get(name)
        if cell is not None:
            places += [cell, _Cell(cell.heading, cell.page)]
    for place in places:
        codes, symbols = find_currencies(place.text)
        for code in codes:
            named.setdefault(code, place)
        if symbols and shared is None:
            shared = place
    if len(named) == 1:
        code = next(iter(named))
        if shared is None or all(
            code in currencies_for_symbol(symbol) for symbol in find_currencies(shared.text)[1]
        ):
            return _field(code, named[code])
    return _field(None, shared) if shared else None
