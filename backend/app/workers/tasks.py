import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import UUID

import redis
from celery import Task
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import update

from app.core.config import get_settings
from app.db.models import Document, DocumentStatus
from app.db.session import SessionLocal
from app.extraction.llm import LlmClient, LlmError
from app.schemas.pipeline import DocumentError
from app.workers import pipeline
from app.workers.celery_app import celery, enqueue_document

logger = logging.getLogger(__name__)
settings = get_settings()

RETRY_DELAYS = (15, 60, 180, 300)
MAX_DELIVERIES = 3
SOFT_LIMIT = settings.parser_timeout_seconds
HARD_LIMIT = SOFT_LIMIT + 30
TOO_SLOW = DocumentError("processing_timeout", "The document took too long to process.")
CRASHED = DocumentError("processing_crashed", "The document could not be processed safely.")
UNEXPECTED = DocumentError("internal_error", "Something went wrong. Try processing it again.")


@lru_cache
def llm_client() -> LlmClient:
    return LlmClient()


@lru_cache
def redis_client() -> redis.Redis:
    return redis.Redis.from_url(settings.redis_url)


def delivered_too_often(task: Task) -> bool:
    """A file that crashes the process would otherwise be delivered again for ever."""
    key = f"deliveries:{task.request.id}:{task.request.retries}"
    with redis_client().pipeline() as pipe:
        count, _ = pipe.incr(key).expire(key, 86_400).execute()
    return count > MAX_DELIVERIES


def guarded(task: Task, document_id: UUID, attempt: int, step: Callable[[], None]) -> None:
    """Runs a step. Temporary AI errors are retried; anything else fails the document."""
    try:
        if delivered_too_often(task):
            raise CRASHED
        step()
    except SoftTimeLimitExceeded:
        pipeline.fail_document(document_id, attempt, TOO_SLOW)
    except LlmError as error:
        if error.transient and task.request.retries < len(RETRY_DELAYS):
            raise task.retry(countdown=RETRY_DELAYS[task.request.retries], exc=error) from error
        pipeline.fail_document(document_id, attempt, error)
    except DocumentError as error:
        pipeline.fail_document(document_id, attempt, error)
    except Exception:
        logger.exception("Document %s: %s failed", document_id, task.name)
        pipeline.fail_document(document_id, attempt, UNEXPECTED)


@celery.task(bind=True, name="start_document", soft_time_limit=SOFT_LIMIT, time_limit=HARD_LIMIT)
def start_document(self: Task, document_id: str, attempt: int) -> None:
    key = UUID(document_id)
    guarded(self, key, attempt, lambda: pipeline.start(key, attempt))


@celery.task(bind=True, name="read_batch", soft_time_limit=SOFT_LIMIT, time_limit=HARD_LIMIT)
def read_batch(self: Task, document_id: str, attempt: int, first: int, last: int) -> None:
    key = UUID(document_id)

    def step() -> None:
        try:
            if delivered_too_often(self):
                raise SoftTimeLimitExceeded
            pipeline.read_batch(key, attempt, first, last)
        except SoftTimeLimitExceeded:
            # One bad page must not cost the others: read them singly, then give up on it.
            if first < last:
                for number in range(first, last + 1):
                    pipeline.send("read_batch", key, attempt, number, number)
            else:
                message = "This page could not be read in the time allowed."
                pipeline.skip_page(key, attempt, first, message)

    try:
        step()
    except DocumentError as error:
        pipeline.fail_document(key, attempt, error)
    except Exception:
        logger.exception("Document %s: read_batch failed", document_id)
        pipeline.fail_document(key, attempt, UNEXPECTED)


@celery.task(bind=True, name="plan_extraction", soft_time_limit=SOFT_LIMIT, time_limit=HARD_LIMIT)
def plan_extraction(self: Task, document_id: str, attempt: int) -> None:
    key = UUID(document_id)
    guarded(self, key, attempt, lambda: pipeline.plan_extraction(key, attempt))


@celery.task(bind=True, name="extract_segment", max_retries=len(RETRY_DELAYS))
def extract_segment(
    self: Task, document_id: str, attempt: int, position: int, first: int, last: int
) -> None:
    key = UUID(document_id)
    guarded(
        self,
        key,
        attempt,
        lambda: pipeline.extract_segment(key, attempt, position, first, last, llm_client()),
    )


@celery.task(bind=True, name="extract_sheets", max_retries=len(RETRY_DELAYS))
def extract_sheets(self: Task, document_id: str, attempt: int) -> None:
    key = UUID(document_id)
    # Known column names need no AI, so spreadsheets work without a key.
    client = llm_client() if settings.openrouter_api_key and settings.llm_model else None
    guarded(self, key, attempt, lambda: pipeline.extract_sheets(key, attempt, client))


@celery.task(bind=True, name="finish_document")
def finish_document(self: Task, document_id: str, attempt: int) -> None:
    key = UUID(document_id)
    guarded(self, key, attempt, lambda: pipeline.finish(key, attempt))


@celery.task(name="requeue_stalled")
def requeue_stalled() -> None:
    """Restarts documents whose messages were lost, for example when a machine went down."""
    if any(redis_client().llen(queue) for queue in ("cpu", "llm")):
        return
    limit = datetime.now(UTC) - timedelta(seconds=settings.stalled_after_seconds)
    with SessionLocal() as db:
        stalled = db.execute(
            update(Document)
            .where(
                Document.status.in_([DocumentStatus.QUEUED, DocumentStatus.PROCESSING]),
                Document.progress_at < limit,
            )
            .values(progress_at=datetime.now(UTC))
            .returning(Document.id, Document.attempt)
        ).all()
        db.commit()
    for document_id, attempt in stalled:
        logger.warning("Document %s stalled, starting it again", document_id)
        enqueue_document(document_id, attempt)
