from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import ColumnElement, Select, func, select, text
from sqlalchemy.orm import Session

from app.db.models import Chunk, Invoice
from app.search.embeddings import embed_query

Mode = Literal["keyword", "semantic", "hybrid"]
CANDIDATES = 100
# Standard reciprocal rank fusion constant.
RRF_K = 60


@dataclass(frozen=True)
class Hit:
    chunk_id: UUID
    score: float


def _filtered(statement: Select, conditions: list[ColumnElement[bool]]) -> Select:
    if not conditions:
        return statement
    return statement.join(Invoice, Invoice.id == Chunk.invoice_id).where(*conditions)


def keyword_hits(db: Session, q: str, conditions: list[ColumnElement[bool]]) -> list[Hit]:
    query = func.websearch_to_tsquery("simple", q)
    rank = func.ts_rank_cd(Chunk.tsv, query, 32).label("rank")
    statement = _filtered(select(Chunk.id, rank).where(Chunk.tsv.op("@@")(query)), conditions)
    rows = db.execute(statement.order_by(rank.desc(), Chunk.id).limit(CANDIDATES))
    return [Hit(row.id, float(row.rank)) for row in rows]


def semantic_hits(db: Session, q: str, conditions: list[ColumnElement[bool]]) -> list[Hit]:
    # Without this, a selective filter can leave the vector index with too few rows.
    db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    db.execute(text(f"SET LOCAL hnsw.ef_search = {CANDIDATES}"))
    distance = Chunk.embedding.cosine_distance(embed_query(q)).label("distance")
    statement = _filtered(
        select(Chunk.id, distance).where(Chunk.embedding.is_not(None)), conditions
    )
    rows = db.execute(statement.order_by(distance).limit(CANDIDATES))
    return [Hit(row.id, 1 - float(row.distance)) for row in rows]


def fuse(*rankings: list[Hit]) -> list[Hit]:
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        for position, hit in enumerate(ranking, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0) + 1 / (RRF_K + position)
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return [Hit(chunk_id, score) for chunk_id, score in ordered]


def search_chunks(
    db: Session, q: str, mode: Mode, conditions: list[ColumnElement[bool]], limit: int
) -> list[tuple[Chunk, float]]:
    """Returns the best chunk for each invoice, or for each page outside any invoice."""
    if mode == "keyword":
        hits = keyword_hits(db, q, conditions)
    elif mode == "semantic":
        hits = semantic_hits(db, q, conditions)
    else:
        hits = fuse(keyword_hits(db, q, conditions), semantic_hits(db, q, conditions))

    chunks = {
        chunk.id: chunk
        for chunk in db.scalars(select(Chunk).where(Chunk.id.in_([hit.chunk_id for hit in hits])))
    }
    results: list[tuple[Chunk, float]] = []
    seen: set[object] = set()
    for hit in hits:
        chunk = chunks[hit.chunk_id]
        key = chunk.invoice_id or (chunk.document_id, chunk.page_number)
        if key not in seen:
            seen.add(key)
            results.append((chunk, hit.score))
        if len(results) == limit:
            break
    return results
