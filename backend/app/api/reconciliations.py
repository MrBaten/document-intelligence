from collections import Counter
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.api.deps import CurrentUser, Db
from app.api.documents import get_document
from app.db.models import Document, DocumentStatus, Invoice, Reconciliation, ReconciliationItem
from app.reconciliation.matching import match_invoices
from app.schemas.api import (
    DocumentOut,
    InvoiceSummary,
    ReconciliationItemOut,
    ReconciliationOut,
    ReconciliationRequest,
)

router = APIRouter(prefix="/reconciliations", tags=["reconciliations"])

FINISHED = {DocumentStatus.COMPLETED, DocumentStatus.NEEDS_REVIEW}
RESULTS = ("matched", "mismatched", "missing_left", "missing_right")


def snapshot(invoice: Invoice | None) -> dict | None:
    return InvoiceSummary.model_validate(invoice).model_dump(mode="json") if invoice else None


def to_response(db: Db, record: Reconciliation) -> ReconciliationOut:
    items = [
        ReconciliationItemOut(
            result=item.result,
            matched_by=item.matched_by,
            left=item.left_values,
            right=item.right_values,
            left_available=item.left_invoice_id is not None,
            right_available=item.right_invoice_id is not None,
            differences=item.differences,
            not_compared=item.not_compared,
        )
        for item in record.items
    ]
    items.sort(key=lambda i: (RESULTS.index(i.result), (i.left or i.right).position))
    counts = Counter(item.result for item in items)
    return ReconciliationOut(
        id=record.id,
        left_document=DocumentOut.model_validate(db.get(Document, record.left_document_id)),
        right_document=DocumentOut.model_validate(db.get(Document, record.right_document_id)),
        created_at=record.created_at,
        counts={result: counts[result] for result in RESULTS},
        items=items,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_reconciliation(
    body: ReconciliationRequest, db: Db, user: CurrentUser
) -> ReconciliationOut:
    if body.left_document_id == body.right_document_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose two documents.")
    documents = [get_document(db, i) for i in (body.left_document_id, body.right_document_id)]
    if any(document.status not in FINISHED for document in documents):
        raise HTTPException(status.HTTP_409_CONFLICT, "Both documents must be processed first.")
    record = Reconciliation(
        left_document_id=documents[0].id, right_document_id=documents[1].id, created_by=user.id
    )
    record.items = [
        ReconciliationItem(
            result=match.result,
            matched_by=match.matched_by,
            left_invoice_id=match.left.id if match.left else None,
            right_invoice_id=match.right.id if match.right else None,
            left_values=snapshot(match.left),
            right_values=snapshot(match.right),
            differences=match.differences,
            not_compared=match.not_compared,
        )
        for match in match_invoices(documents[0].invoices, documents[1].invoices)
    ]
    db.add(record)
    db.commit()
    return to_response(db, record)


@router.get("/{reconciliation_id}")
def read_reconciliation(reconciliation_id: UUID, db: Db, user: CurrentUser) -> ReconciliationOut:
    record = db.get(Reconciliation, reconciliation_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comparison not found.")
    return to_response(db, record)
