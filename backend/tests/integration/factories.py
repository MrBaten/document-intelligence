from datetime import date
from decimal import Decimal
from uuid import uuid4

from app.db.models import Document, Invoice, LineItem, Page

FIELDS = (
    "invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
    "subtotal", "tax", "discount", "shipping", "total",
)  # fmt: skip


def make_document(db, status="completed", pages=1, **values) -> Document:
    document = Document(
        **{
            "filename": "invoice.pdf",
            "stored_name": uuid4().hex,
            "file_type": "pdf",
            "size_bytes": 10,
            "sha256": uuid4().hex * 2,
            "status": status,
            "pages_total": pages,
            "pages_done": pages,
            **values,
        }
    )
    document.pages = [
        Page(page_number=n, method="digital", text=f"text of page {n}") for n in range(1, pages + 1)
    ]
    db.add(document)
    db.commit()
    return document


def make_invoice(db, document, position=0, page=1, **values) -> Invoice:
    data = {
        "invoice_number": f"INV-{position + 1}",
        "invoice_date": date(2026, 3, 14),
        "supplier_name": "Northwind Traders",
        "customer_name": "Contoso",
        "currency": "EUR",
        "subtotal": Decimal("100"),
        "tax": Decimal("20"),
        "total": Decimal("120"),
        **values,
    }
    data.setdefault("needs_review", False)
    extraction = {
        name: {
            "value": str(data[name]) if data.get(name) is not None else None,
            "evidence": str(data[name]) if data.get(name) is not None else None,
            "page": page,
            "confidence": 0.95,
            "grounded": data.get(name) is not None,
        }
        for name in FIELDS
    } | {"page_start": page, "page_end": page}
    invoice = Invoice(
        document_id=document.id,
        position=position,
        page_start=page,
        page_end=page,
        supplier_key=data["supplier_name"] and data["supplier_name"].lower(),
        number_key=data["invoice_number"] and data["invoice_number"].replace("-", ""),
        extraction=extraction,
        line_items=[
            LineItem(
                position=0,
                description="Steel bolts",
                quantity=Decimal("10"),
                unit_price=Decimal("10"),
                amount=Decimal("100"),
            )
        ],
        **data,
    )
    db.add(invoice)
    db.commit()
    return invoice
