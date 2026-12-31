import redis
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import extract, func, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import CurrentUser, Db
from app.core.rate_limit import redis_client
from app.db.models import Document, DocumentStatus

router = APIRouter(tags=["system"])


@router.get("/health")
def health(db: Db) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
        redis_client.ping()
    except (SQLAlchemyError, redis.RedisError) as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Database or queue is unavailable."
        ) from error
    return {"status": "ok"}


@router.get("/metrics")
def metrics(db: Db, user: CurrentUser) -> dict:
    counts = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    seconds = extract("epoch", Document.finished_at - Document.started_at)
    average = db.scalar(select(func.avg(seconds)).where(Document.finished_at.is_not(None)))
    return {
        "documents": {name.value: counts.get(name.value, 0) for name in DocumentStatus},
        "average_processing_seconds": round(float(average), 2) if average is not None else None,
    }
