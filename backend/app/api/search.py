from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import CurrentUser, Db
from app.db.models import Document, Invoice
from app.schemas.api import InvoiceSummary, SearchHit, Text
from app.search.filters import InvoiceFilters
from app.search.query import Mode, search_chunks

router = APIRouter(tags=["search"])

SNIPPET_CHARACTERS = 240


class SearchParams(InvoiceFilters):
    q: Annotated[Text, Query(min_length=1, max_length=500)]
    mode: Mode = "keyword"
    limit: Annotated[int, Query(ge=1, le=100)] = 20


def make_snippet(text: str, q: str) -> str:
    flat = " ".join(text.split())
    lowered = flat.lower()
    positions = [found for word in q.lower().split() if (found := lowered.find(word)) >= 0]
    start = max(0, min(positions, default=0) - 60)
    snippet = flat[start : start + SNIPPET_CHARACTERS]
    return f"{'…' if start else ''}{snippet}{'…' if start + SNIPPET_CHARACTERS < len(flat) else ''}"


@router.get("/search", response_model=list[SearchHit])
def search(params: Annotated[SearchParams, Query()], db: Db, user: CurrentUser) -> list[SearchHit]:
    results = search_chunks(db, params.q, params.mode, params.conditions(), params.limit)
    invoice_ids = {chunk.invoice_id for chunk, _ in results if chunk.invoice_id}
    document_ids = {chunk.document_id for chunk, _ in results}
    invoices = {i.id: i for i in db.scalars(select(Invoice).where(Invoice.id.in_(invoice_ids)))}
    filenames = dict(
        db.execute(
            select(Document.id, Document.filename).where(Document.id.in_(document_ids))
        ).all()
    )
    return [
        SearchHit(
            invoice=InvoiceSummary.model_validate(invoices[chunk.invoice_id])
            if chunk.invoice_id
            else None,
            document_id=chunk.document_id,
            filename=filenames[chunk.document_id],
            page_number=chunk.page_number,
            snippet=make_snippet(chunk.text, params.q),
            score=round(score, 4),
        )
        for chunk, score in results
    ]
