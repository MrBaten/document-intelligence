"""Nine page designs. Three of them are used only in the test split."""

from collections.abc import Callable
from decimal import Decimal

from synth.companies import COUNTRIES
from synth.invoices import Invoice, Line
from synth.page import SIZES, Column, Page, Table, TableStyle

GREY = "#666666"


class Sheets:
    """The pages of one invoice, with the parts that several designs share."""

    def __init__(self, invoice: Invoice, *, margin: float = 48, paper: str | None = None) -> None:
        self.invoice = invoice
        self.margin = margin
        self.width, self.height = SIZES[paper or COUNTRIES[invoice.country].paper]
        self.pages: list[Page] = []
        self.add()

    def add(self) -> Page:
        self.pages.append(Page(self.width, self.height))
        return self.pages[-1]

    @property
    def right(self) -> float:
        return self.width - self.margin

    def seller_lines(self) -> list[str]:
        seller = self.invoice.supplier
        lines = [*seller.address, seller.phone]
        # The address of the mailbox would give away a name that was left out on purpose.
        if self.invoice.supplier_name:
            lines.append(seller.email)
        return [*lines, seller.tax_id]

    def customer_lines(self) -> list[str]:
        if not self.invoice.customer_name:
            return []
        return [self.invoice.customer_name, *self.invoice.customer.address]

    def meta(self) -> list[tuple[str, str]]:
        invoice, words = self.invoice, self.invoice.style.words
        rows = []
        if invoice.invoice_number:
            rows.append((words["number"], invoice.invoice_number))
        if invoice.invoice_date:
            rows.append((words["date"], invoice.date(invoice.invoice_date)))
        if invoice.due_date:
            rows.append((words["due"], invoice.date(invoice.due_date)))
        if invoice.purchase_order:
            rows.append(("PO number", invoice.purchase_order))
        return rows

    def columns(self, width: float, *, numbered: bool = False) -> list[Column]:
        """Item columns that fill `width`; the description takes what is left."""
        invoice, style = self.invoice, self.invoice.style
        words = style.words
        others: list[Column] = []
        if not style.lump_sum:
            others.append(Column(words["quantity"], 50, "right", self._quantity))
            if style.show_unit:
                others.append(Column("Unit", 40, "left", lambda _, line: line.unit))
            others.append(Column(words["unit_price"], 72, "right", self._unit_price))
        others.append(
            Column(words["amount"], 80, "right", lambda _, line: invoice.number(line.amount))
        )
        first: list[Column] = []
        if numbered:
            first.append(Column("#", 24, "right", lambda index, _: str(index + 1)))
        if style.show_sku:
            first.append(Column("Code", 58, "left", lambda _, line: line.sku))
        used = sum(column.width for column in [*first, *others])
        text = Column(words["description"], width - used, "left", lambda _, line: line.description)
        return [*first, text, *others]

    def _quantity(self, _: int, line: Line) -> str:
        return "" if line.quantity is None else self.invoice.quantity(line.quantity)

    def _unit_price(self, _: int, line: Line) -> str:
        return "" if line.unit_price is None else self.invoice.number(line.unit_price)

    def items(
        self,
        y: float,
        columns: list[Column],
        style: TableStyle,
        *,
        x: float | None = None,
        continued: Callable[[Page], float] | None = None,
        bottom_margin: float = 80,
    ) -> tuple[Page, float]:
        def next_page() -> tuple[Page, float]:
            page = self.add()
            return page, continued(page) if continued else self.margin

        table = Table(
            columns, style, x or self.margin, self.height - bottom_margin, new_page=next_page
        )
        return table.draw(self.pages[-1], y, self.invoice.lines)

    def room_for(self, page: Page, y: float, height: float) -> tuple[Page, float]:
        if y + height > self.height - 60:
            return self.add(), self.margin + 10
        return page, y

    def totals(
        self, page: Page, y: float, *, left: float, right: float,
        font: str = "Helvetica", bold: str = "Helvetica-Bold", total_fill: str | None = None,
    ) -> float:  # fmt: skip
        for name, amount, is_total in self.invoice.total_rows():
            color = "#111111"
            if is_total and total_fill:
                page.rect(left - 6, y - 12, right - left + 12, 18, fill=total_fill)
                color = "#ffffff"
            face = bold if is_total else font
            page.text(left, y, name, font=face, size=10 if is_total else 9, color=color)
            page.text(
                right, y, amount, font=face, size=10 if is_total else 9, align="right", color=color
            )
            y += 20 if is_total else 15
        return y

    def finish(self, *, font: str = "Helvetica") -> list[Page]:
        count = len(self.pages)
        if count > 1:
            for number, page in enumerate(self.pages, start=1):
                page.text(
                    self.right, self.height - 22, f"Page {number} of {count}",
                    font=font, size=7.5, align="right", color=GREY,
                )  # fmt: skip
        if self.invoice.paid_stamp:
            self.pages[-1].stamp(self.width * 0.42, self.height * 0.72, "PAID", 14, "#b02020")
        return self.pages


def classic(invoice: Invoice) -> list[Page]:
    """Logo and supplier on the left, title and details on the right, ruled table."""
    sheets, words = Sheets(invoice), invoice.style.words
    page, left, right = sheets.pages[0], sheets.margin, sheets.right
    page.rect(left, 44, 30, 30, fill=invoice.style.accent)
    page.rect(left + 9, 53, 12, 12, fill="#ffffff")
    if invoice.supplier_name:
        page.text(left + 40, 58, invoice.supplier_name, font="Helvetica-Bold", size=13)
    page.block(left + 40, 72, sheets.seller_lines(), leading=11, size=8.5, color=GREY)
    page.text(right, 62, words["title"], font="Helvetica-Bold", size=22, align="right")
    y = 92.0
    for name, value in sheets.meta():
        page.text(right - 85, y, name + ":", align="right", color=GREY)
        page.text(right, y, value, align="right")
        y += 14
    if invoice.customer_name:
        page.text(left, 160, words["customer"], font="Helvetica-Bold", size=9)
        page.block(left, 174, sheets.customer_lines(), size=9.5)
    if invoice.ship_to:
        page.text(left + 230, 160, "Ship to", font="Helvetica-Bold", size=9)
        page.block(left + 230, 174, [invoice.ship_to.name, *invoice.ship_to.address], size=9.5)
    style = TableStyle(header_fill="#e4e4e4", row_lines="#bbbbbb", column_lines="#bbbbbb")
    page, y = sheets.items(232, sheets.columns(right - left), style)
    page, y = sheets.room_for(page, y + 22, 110)
    y = sheets.totals(page, y, left=right - 200, right=right - 4)
    page.text(left, y + 18, "Thank you for your business.", size=8.5, color=GREY)
    page.text(left, y + 30, "Please quote the document number with your payment.", size=8.5)
    return sheets.finish()


def modern(invoice: Invoice) -> list[Page]:
    """Coloured band, details in a strip, striped rows without rules."""
    sheets, style = Sheets(invoice), invoice.style
    page, left, right = sheets.pages[0], sheets.margin, sheets.right
    page.rect(0, 0, sheets.width, 84, fill=style.accent)
    if invoice.supplier_name:
        page.text(left, 50, invoice.supplier_name, font="Helvetica-Bold", size=17, color="#ffffff")
    page.text(right, 50, style.words["title"].title(), size=15, align="right", color="#ffffff")
    x, step = left, (right - left) / 4
    for name, value in sheets.meta():
        page.text(x, 112, name.upper(), size=7, color=GREY)
        page.text(x, 126, value, font="Helvetica-Bold", size=10)
        x += step
    if invoice.customer_name:
        page.text(left, 160, style.words["customer"].upper(), size=7, color=GREY)
        page.block(left, 174, sheets.customer_lines(), size=9.5)
    page.text(right - 170, 160, "FROM", size=7, color=GREY)
    page.block(right - 170, 174, sheets.seller_lines(), size=9)
    table = TableStyle(header_color=style.accent, zebra="#f1f3f5", size=9, padding=5)
    page, y = sheets.items(250, sheets.columns(right - left), table)
    page, y = sheets.room_for(page, y + 28, 120)
    sheets.totals(page, y, left=right - 210, right=right - 6, total_fill=style.accent)
    page.line(left, sheets.height - 48, right, sheets.height - 48, "#cccccc")
    page.text(
        left, sheets.height - 34, "Bank transfer: Example Bank, account 0000 0000 0000",
        size=7.5, color=GREY,
    )  # fmt: skip
    return sheets.finish()


def letter(invoice: Invoice) -> list[Page]:
    """Business letter with an address window and a sentence before the items."""
    sheets, words = Sheets(invoice, margin=62), invoice.style.words
    page, left, right = sheets.pages[0], sheets.margin, sheets.right
    seller = invoice.supplier
    if invoice.supplier_name:
        page.text(right, 56, invoice.supplier_name, font="Helvetica-Bold", size=14, align="right")
        sender = " · ".join([invoice.supplier_name, *seller.address])
        page.text(left, 132, sender, size=6.5, color=GREY)
        page.line(left, 135, left + 235, 135, "#999999", 0.3)
    page.block(left, 150, sheets.customer_lines(), leading=13, size=10)
    y = 150.0
    for name, value in sheets.meta()[1 if invoice.invoice_number else 0 :]:
        page.text(right - 170, y, name, size=9)
        page.text(right, y, value, size=9, align="right")
        y += 14
    title = words["title"].title()
    heading = f"{title} {invoice.invoice_number}" if invoice.invoice_number else title
    page.text(left, 252, heading, font="Helvetica-Bold", size=13)
    page.text(left, 276, "Dear Sir or Madam,", size=9.5)
    page.text(left, 290, "we thank you for your order and charge you as follows:", size=9.5)
    table = TableStyle(size=9, padding=4, row_lines="#dddddd")
    page, y = sheets.items(306, sheets.columns(right - left, numbered=True), table)
    page, y = sheets.room_for(page, y + 20, 140)
    y = sheets.totals(page, y, left=right - 220, right=right - 4)
    page.text(left, y + 20, "Payable without deduction to the account below.", size=9.5)
    foot = sheets.height - 58
    page.line(left, foot - 12, right, foot - 12, "#999999", 0.3)
    page.block(left, foot, [*seller.address, seller.phone], leading=9, size=7, color=GREY)
    page.block(
        left + 190, foot, ["Example Bank", "IBAN XX00 0000 0000 0000 00", seller.tax_id],
        leading=9, size=7, color=GREY,
    )  # fmt: skip
    return sheets.finish()


def receipt(invoice: Invoice) -> list[Page]:
    """Narrow till receipt."""
    width = 226.0
    height = 262 + 25 * len(invoice.lines) + 14 * len(invoice.total_rows())
    page = Page(width, height)
    middle, left, right, font = width / 2, 14, width - 14, "Courier"
    y = 30.0
    if invoice.supplier_name:
        size = 11 if len(invoice.supplier_name) < 26 else 9.5
        page.text(middle, y, invoice.supplier_name, font="Courier-Bold", size=size, align="center")
        y += 14
    seller = invoice.supplier
    for line in [*seller.address, seller.phone, seller.tax_id]:
        page.text(middle, y, line, font=font, size=8, align="center")
        y += 10
    y += 8
    words = invoice.style.words
    if invoice.invoice_number:
        page.text(left, y, f"{words['number']} {invoice.invoice_number}", font=font, size=8.5)
        y += 11
    if invoice.invoice_date:
        serial = int("".join(c for c in invoice.supplier.phone if c.isdigit())[-4:])
        time = f"{8 + serial % 11:02}:{serial % 60:02}"
        page.text(left, y, f"{invoice.date(invoice.invoice_date)} {time}", font=font, size=8.5)
        page.text(right, y, "Till 02", font=font, size=8.5, align="right")
        y += 8
    y = _dashes(page, y, left, right)
    for line in invoice.lines:
        page.text(left, y, line.description, font=font, size=8.5)
        y += 10
        if line.quantity is not None and line.unit_price is not None:
            count = f"  {invoice.quantity(line.quantity)} x {invoice.number(line.unit_price)}"
            page.text(left, y, count, font=font, size=8.5)
        page.text(right, y, invoice.number(line.amount), font=font, size=8.5, align="right")
        y += 13
    y = _dashes(page, y - 6, left, right)
    for name, amount, is_total in invoice.total_rows():
        face, size = ("Courier-Bold", 11) if is_total else (font, 8.5)
        page.text(left, y, name, font=face, size=size)
        page.text(right, y, amount, font=face, size=size, align="right")
        y += 14
    if invoice.total is not None:
        cash = (invoice.total // 20 + 1) * 20
        for name, value in [("Cash", cash), ("Change", cash - invoice.total)]:
            page.text(left, y, name, font=font, size=8.5)
            page.text(right, y, invoice.number(value), font=font, size=8.5, align="right")
            y += 11
    page.text(middle, y + 18, "Thank you, see you soon!", font=font, size=8.5, align="center")
    return [page]


def _dashes(page: Page, y: float, left: float, right: float) -> float:
    page.text((left + right) / 2, y + 6, "-" * 38, font="Courier", size=8.5, align="center")
    return y + 18


def ledger(invoice: Invoice) -> list[Page]:
    """Pre-printed form: boxes with small captions, typewriter values."""
    sheets, words, font = Sheets(invoice, margin=40), invoice.style.words, "Courier"
    page, left, right = sheets.pages[0], sheets.margin, sheets.right
    width, half = right - left, (right - left) / 2

    def box(x: float, y: float, w: float, h: float, caption: str, values: list[str]) -> None:
        page.rect(x, y, w, h, stroke="#222222")
        page.text(x + 4, y + 9, caption, size=6.5, color="#333333")
        page.block(x + 6, y + 22, values, leading=11.5, font=font, size=9)

    name = [invoice.supplier_name] if invoice.supplier_name else []
    box(left, 40, half, 92, "Seller", [*name, *sheets.seller_lines()])
    page.rect(left + half, 40, half, 32, stroke="#222222", fill="#eeeeee")
    page.text(
        left + half * 1.5, 62, words["title"].upper(),
        font="Courier-Bold", size=15, align="center",
    )  # fmt: skip
    cells = sheets.meta()[:4]
    for index, (caption, value) in enumerate(cells):
        column, row = index % 2, index // 2
        box(left + half + column * half / 2, 72 + row * 30, half / 2, 30, caption, [value])
    customer = sheets.customer_lines()
    box(left, 132, half, 62, words["customer"] if customer else "Remarks", customer)
    ship = [invoice.ship_to.name, *invoice.ship_to.address] if invoice.ship_to else ["-"]
    box(left + half, 132, half, 62, "Place of delivery", ship)
    table = TableStyle(
        font=font, bold="Courier-Bold", size=8, column_lines="#222222", row_lines="#999999"
    )
    page, y = sheets.items(206, sheets.columns(width, numbered=True), table)
    page, y = sheets.room_for(page, y + 10, 110)
    for caption, amount, is_total in invoice.total_rows():
        face = "Courier-Bold" if is_total else font
        page.rect(right - 250, y, 130, 17, stroke="#222222")
        page.rect(right - 120, y, 120, 17, stroke="#222222")
        page.text(right - 246, y + 12, caption, font=face, size=8.5)
        page.text(right - 5, y + 12, amount, font=face, size=9, align="right")
        y += 17
    page.text(left, y + 14, "Goods remain our property until paid in full.", font=font, size=7.5)
    return sheets.finish(font=font)


def minimal(invoice: Invoice) -> list[Page]:
    """Serif type, large total at the top, hairlines only."""
    sheets, words = Sheets(invoice, margin=70), invoice.style.words
    page, left, right, font = sheets.pages[0], sheets.margin, sheets.right, "Times-Roman"
    if invoice.supplier_name:
        page.text(left, 70, invoice.supplier_name, font="Times-Bold", size=18)
    page.text(left, 86, "   ".join(sheets.seller_lines()[:3]), font=font, size=8.5, color=GREY)
    y = 124.0
    for name, value in sheets.meta():
        page.text(left, y, name, font="Times-Italic", size=10.5, color=GREY)
        page.text(left + 100, y, value, font=font, size=10.5)
        y += 15
    if invoice.customer_name:
        page.text(left, y, words["customer"], font="Times-Italic", size=10.5, color=GREY)
        page.block(left + 100, y, sheets.customer_lines(), leading=13, font=font, size=10.5)
    if invoice.total is not None:
        page.text(right, 130, words["total"], font="Times-Italic", size=11, align="right")
        page.text(right, 156, invoice.money(invoice.total), font=font, size=24, align="right")
    table = TableStyle(font=font, bold="Times-Bold", size=10, padding=5, row_lines="#dddddd")
    page, y = sheets.items(244, sheets.columns(right - left), table)
    page, y = sheets.room_for(page, y + 24, 110)
    sheets.totals(page, y, left=right - 210, right=right - 5, font=font, bold="Times-Bold")
    page.text(
        sheets.width / 2, sheets.height - 40, "Payment within the agreed term, net.",
        font="Times-Italic", size=9, align="center", color=GREY,
    )  # fmt: skip
    return sheets.finish(font=font)


def sidebar(invoice: Invoice) -> list[Page]:
    """Dark column with both parties and the details; items beside it."""
    sheets, style = Sheets(invoice, margin=30), invoice.style
    words, bar = style.words, 168.0
    left, right = bar + 20, sheets.right

    def paint_bar(page: Page) -> float:
        page.rect(0, 0, bar, sheets.height, fill=style.accent)
        return 50

    page = sheets.pages[0]
    paint_bar(page)
    y = 60.0

    def section(caption: str, values: list[str]) -> None:
        nonlocal y
        page.text(20, y, caption, font="Helvetica-Bold", size=8, color="#d9d9d9")
        y = page.block(20, y + 13, values, leading=12, size=9, color="#ffffff") + 14

    name = _wrap_name(invoice.supplier_name)
    section("From", [*name, *sheets.seller_lines()])
    if invoice.customer_name:
        section(words["customer"], [*_wrap_name(invoice.customer_name), *invoice.customer.address])
    for caption, value in sheets.meta():
        section(caption, [value])
    page.text(left, 68, words["title"], font="Helvetica-Bold", size=24, color=style.accent)
    table = TableStyle(size=8, header_fill="#ececec", row_lines="#e0e0e0")
    page, y = sheets.items(96, sheets.columns(right - left), table, x=left, continued=paint_bar)
    if y + 130 > sheets.height - 60:
        page = sheets.add()
        y = paint_bar(page)
    page.line(left, y + 14, right, y + 14, style.accent, 1.2)
    sheets.totals(page, y + 32, left=left + 130, right=right - 4)
    return sheets.finish()


def _wrap_name(name: str | None) -> list[str]:
    if not name:
        return []
    lines, current = [], ""
    for word in name.split():
        if len(current) + len(word) > 25:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    return [*lines, current]


def commercial(invoice: Invoice) -> list[Page]:
    """Export invoice with exporter and consignee boxes, weights and origin."""
    sheets = Sheets(invoice, margin=36)
    page, left, right = sheets.pages[0], sheets.margin, sheets.right
    middle = left + (right - left) / 2
    font, bold = "Times-Roman", "Times-Bold"
    page.text(sheets.width / 2, 48, "COMMERCIAL INVOICE", font=bold, size=15, align="center")

    def box(x: float, y: float, w: float, h: float, caption: str, values: list[str]) -> None:
        page.rect(x, y, w, h, stroke="#444444")
        page.text(x + 5, y + 11, caption, font="Times-Italic", size=8.5, color=GREY)
        page.block(x + 8, y + 25, values, leading=12, font=font, size=10)

    half = middle - left
    name = [invoice.supplier_name] if invoice.supplier_name else []
    box(left, 62, half, 96, "Exporter", [*name, *sheets.seller_lines()])
    box(left, 158, half, 66, "Consignee", sheets.customer_lines() or ["To order"])
    row = 62.0
    details = [*sheets.meta()[:4], ("Terms of delivery", "FCA, Incoterms 2020")]
    for caption, value in details[:5]:
        box(middle, row, half, 32.4, caption, [value])
        row += 32.4
    weight = sum((line.quantity or Decimal(1) for line in invoice.lines), Decimal(0)) * 2
    page.text(
        left, 242, f"Gross weight: {invoice.quantity(weight)} kg    Packages: {len(invoice.lines)}"
        f"    Country of origin: {invoice.country}", font=font, size=9,
    )  # fmt: skip
    table = TableStyle(font=font, bold=bold, size=9, column_lines="#444444", row_lines="#cccccc")
    page, y = sheets.items(252, sheets.columns(right - left, numbered=True), table)
    page, y = sheets.room_for(page, y + 20, 150)
    y = sheets.totals(page, y, left=right - 220, right=right - 4, font=font, bold=bold)
    page.text(left, y + 24, "We certify that this invoice is true and correct.", font=font, size=9)
    page.line(right - 170, y + 62, right, y + 62)
    page.text(right - 170, y + 73, "Name and signature", font=font, size=8)
    return sheets.finish(font=font)


def gst(invoice: Invoice) -> list[Page]:
    """Indian tax invoice: framed page, tax shown as two halves and as a sum."""
    sheets, words = Sheets(invoice, margin=34), invoice.style.words
    page, left, right = sheets.pages[0], sheets.margin, sheets.right
    width = right - left
    page.text(sheets.width / 2, 44, "TAX INVOICE", font="Helvetica-Bold", size=12, align="center")
    page.text(right, 44, "(Original for recipient)", size=7, align="right")
    page.rect(left, 52, width, 84, stroke="#000000")
    if invoice.supplier_name:
        page.text(left + 6, 68, invoice.supplier_name, font="Helvetica-Bold", size=12)
    page.block(left + 6, 82, sheets.seller_lines(), leading=11, size=8.5)
    y = 68.0
    for name, value in sheets.meta():
        page.text(right - 190, y, name, size=8.5)
        page.text(right - 95, y, ": " + value, font="Helvetica-Bold", size=8.5)
        y += 15
    page.rect(left, 136, width, 58, stroke="#000000")
    if invoice.customer_name:
        page.text(left + 6, 149, words["customer"], size=8, color=GREY)
        page.block(left + 6, 162, sheets.customer_lines(), size=9)
    page.text(right - 190, 149, "Place of supply", size=8, color=GREY)
    page.text(right - 190, 162, invoice.customer.address[-1], size=9)
    table = TableStyle(size=8, column_lines="#000000", row_lines="#aaaaaa", header_fill="#f0f0f0")
    page, y = sheets.items(194, sheets.columns(width, numbered=True), table)
    page.line(left, y, right, y, "#000000")
    page, y = sheets.room_for(page, y + 18, 150)
    for name, amount, is_total in invoice.total_rows():
        if invoice.tax and amount == invoice.money(invoice.tax) and not is_total:
            half = (invoice.tax / 2).quantize(Decimal("0.01"))
            for part, share in [("CGST", half), ("SGST", invoice.tax - half)]:
                page.text(right - 230, y, f"{part} 9%", size=8.5)
                page.text(right - 5, y, invoice.number(share), size=8.5, align="right")
                y += 13
            name = "Total GST"
        face = "Helvetica-Bold" if is_total else "Helvetica"
        page.text(right - 230, y, name, font=face, size=9)
        page.text(right - 5, y, amount, font=face, size=9, align="right")
        y += 16
    page.line(left, y, right, y, "#000000")
    page.text(left, y + 14, "E. & O.E. Subject to local jurisdiction.", size=7.5)
    signer = f"For {invoice.supplier_name}" if invoice.supplier_name else "For the company"
    page.text(right, y + 18, signer, size=8.5, align="right")
    page.text(right, y + 56, "Authorised signatory", size=8, align="right")
    return sheets.finish()


def cover_letter(invoice: Invoice) -> Page:
    """A page that is not an invoice and must not become one."""
    page = Page(*SIZES[COUNTRIES[invoice.country].paper])
    page.text(62, 80, invoice.supplier.name, font="Helvetica-Bold", size=13)
    page.block(62, 96, [*invoice.supplier.address, invoice.supplier.phone], size=9)
    page.block(62, 170, [invoice.customer.name, *invoice.customer.address], size=10)
    text = [
        "Dear customer,",
        "",
        "please find enclosed the documents for your recent orders.",
        "If anything is unclear, our accounts team is available on weekdays",
        "between 9 am and 4 pm. Kindly check the delivery address on file",
        "and let us know about any change before your next order.",
        "",
        "Kind regards,",
        "Accounts department",
    ]
    page.block(62, 250, text, leading=15, size=10.5)
    return page


def terms_page(invoice: Invoice) -> Page:
    page = Page(*SIZES[COUNTRIES[invoice.country].paper])
    page.text(56, 70, "General terms and conditions", font="Helvetica-Bold", size=13)
    clauses = [
        "Offers are not binding until confirmed in writing by the seller.",
        "Delivery dates are estimates. Partial deliveries are permitted.",
        "Prices are those valid on the day of the order and exclude packing.",
        "Invoices are payable within the period stated on their first page.",
        "Late payments bear interest at the statutory rate from the due date.",
        "Goods remain the property of the seller until they are fully paid.",
        "Visible defects must be reported within 7 days of receipt.",
        "Liability for slight negligence is limited to the value of the goods.",
        "The courts at the registered office of the seller have jurisdiction.",
    ]
    y = 100.0
    for number, clause in enumerate(clauses, start=1):
        page.text(56, y, f"{number}. {clause}", size=9)
        y += 24
    return page


LAYOUTS: dict[str, Callable[[Invoice], list[Page]]] = {
    "classic": classic,
    "modern": modern,
    "letter": letter,
    "receipt": receipt,
    "ledger": ledger,
    "minimal": minimal,
    "sidebar": sidebar,
    "commercial": commercial,
    "gst": gst,
}
TEST_ONLY_LAYOUTS = {"sidebar", "commercial", "gst"}
