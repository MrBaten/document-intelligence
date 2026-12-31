from collections.abc import Callable
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Invoice, Page
from app.search.embeddings import embed_passages

CHUNK_CHARACTERS = 1200


def split_text(text: str, limit: int = CHUNK_CHARACTERS) -> list[str]:
    """Splits on line ends so that a table row is never cut unless it exceeds the limit."""
    chunks: list[str] = []
    current = ""
    for line in text.splitlines():
        line = line.rstrip()
        while len(line) > limit:
            if current.strip():
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if current and len(current) + len(line) + 1 > limit:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current.strip():
        chunks.append(current)
    return chunks


def describe_invoice(invoice: Invoice) -> str:
    parts = [
        ("Invoice", invoice.invoice_number),
        ("Supplier", invoice.supplier_name),
        ("Customer", invoice.customer_name),
        ("Date", invoice.invoice_date),
        ("Total", f"{invoice.total.normalize():f} {invoice.currency or ''}".strip())
        if invoice.total is not None
        else ("Total", None),
    ]
    lines = [f"{label}: {value}" for label, value in parts if value]
    items = [item.description for item in invoice.line_items[:30] if item.description]
    if items:
        lines.append("Items: " + "; ".join(items))
    return "\n".join(lines)[: CHUNK_CHARACTERS * 2]


def index_document(
    db: Session, document_id: UUID, on_progress: Callable[[], None] | None = None
) -> int:
    invoices = db.scalars(
        select(Invoice).where(Invoice.document_id == document_id).order_by(Invoice.position)
    ).all()
    owner: dict[int, UUID | None] = {}
    for invoice in invoices:
        for page in range(invoice.page_start, invoice.page_end + 1):
            # A page shared by several invoices, such as a register, belongs to none of them.
            owner[page] = None if page in owner else invoice.id
    rows: list[tuple[UUID | None, int, bool, str]] = [
        (invoice.id, invoice.page_start, True, text)
        for invoice in invoices
        if (text := describe_invoice(invoice))
    ]
    pages = db.execute(
        select(Page.page_number, Page.text)
        .where(Page.document_id == document_id)
        .order_by(Page.page_number)
    )
    for number, text in pages:
        rows.extend((owner.get(number), number, False, chunk) for chunk in split_text(text))

    vectors = embed_passages([text for *_, text in rows], on_progress)
    db.execute(delete(Chunk).where(Chunk.document_id == document_id))
    db.add_all(
        Chunk(
            document_id=document_id,
            invoice_id=invoice_id,
            page_number=page,
            is_summary=is_summary,
            text=text,
            embedding=vector,
        )
        for (invoice_id, page, is_summary, text), vector in zip(rows, vectors, strict=True)
    )
    return len(rows)


def index_summary(db: Session, invoice: Invoice) -> None:
    """Brings the description of one invoice up to date after a correction."""
    db.execute(delete(Chunk).where(Chunk.invoice_id == invoice.id, Chunk.is_summary))
    if text := describe_invoice(invoice):
        [vector] = embed_passages([text])
        db.add(
            Chunk(
                document_id=invoice.document_id,
                invoice_id=invoice.id,
                page_number=invoice.page_start,
                is_summary=True,
                text=text,
                embedding=vector,
            )
        )
