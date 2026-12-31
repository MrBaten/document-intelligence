from uuid import UUID

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery = Celery("docintel", broker=settings.redis_url, include=["app.workers.tasks"])
celery.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600},
    task_default_queue="cpu",
    task_routes={"extract_segment": {"queue": "llm"}, "extract_sheets": {"queue": "llm"}},
    beat_schedule={"requeue-stalled": {"task": "requeue_stalled", "schedule": 60}},
)


def enqueue_document(document_id: UUID, attempt: int) -> None:
    celery.send_task("start_document", args=[str(document_id), attempt])
