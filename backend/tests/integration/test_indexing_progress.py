"""Indexing a large document can take longer than a silent document is given."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import OperationalError

from app.db.models import Chunk, Document
from app.db.session import SessionLocal, engine
from app.search import embeddings
from app.workers import pipeline, tasks
from tests.integration.factories import make_document, make_invoice

PAGES = 12
WORDS = "bolts paint paper toner brush cable lamps glass steel wood tiles pumps".split()


class SlowModel:
    """Calls `between` before each vector, in place of the time a real one would take."""

    def __init__(self, between):
        self.between = between

    def passage_embed(self, texts, batch_size):
        for _ in texts:
            self.between()
            yield np.ones(384)


@pytest.fixture
def document(db):
    document = make_document(db, status="processing", stage="validate", pages=PAGES)
    for page, word in zip(document.pages, WORDS, strict=True):
        page.text = word
    make_invoice(db, document)
    return document


@pytest.fixture
def restarts(monkeypatch):
    sent = []
    monkeypatch.setattr(tasks, "enqueue_document", lambda *a: sent.append(a))
    return sent


@pytest.fixture
def between_vectors(monkeypatch):
    monkeypatch.setattr(pipeline, "PROGRESS_SECONDS", 0)
    return lambda step: monkeypatch.setattr(embeddings, "_model", lambda: SlowModel(step))


def let_ten_minutes_pass():
    with SessionLocal() as db:
        db.execute(
            update(Document).values(progress_at=Document.progress_at - timedelta(minutes=10))
        )
        db.commit()
    tasks.requeue_stalled()


def chunks(db):
    return db.scalar(select(func.count()).select_from(Chunk))


def test_document_that_is_still_being_indexed_is_not_restarted(
    db, document, restarts, between_vectors
):
    between_vectors(let_ten_minutes_pass)
    pipeline.finish(document.id, 1)
    db.refresh(document)
    assert (len(restarts), document.restarts) == (0, 0)
    assert (document.status, document.error_code) == ("completed", None)
    assert chunks(db) == PAGES + 1


def test_document_whose_worker_died_while_indexing_is_restarted(
    db, document, restarts, between_vectors
):
    vectors = iter(range(3))

    def die_after_three():
        let_ten_minutes_pass()
        if next(vectors, None) is None:
            raise KeyboardInterrupt

    between_vectors(die_after_three)
    with pytest.raises(KeyboardInterrupt):
        pipeline.finish(document.id, 1)
    assert restarts == []
    let_ten_minutes_pass()
    assert restarts == [(document.id, 1)]

    between_vectors(lambda: None)
    pipeline.finish(document.id, 1)
    db.refresh(document)
    assert (document.status, document.restarts) == ("completed", 1)


def test_an_old_attempt_does_not_make_a_new_one_look_alive(db, document, between_vectors):
    silent_since = datetime.now(UTC) - timedelta(hours=1)

    def start_again():
        with SessionLocal() as other:
            other.execute(update(Document).values(attempt=2, progress_at=silent_since))
            other.commit()

    between_vectors(start_again)
    pipeline.finish(document.id, 1)
    db.refresh(document)
    assert (document.attempt, document.progress_at) == (2, silent_since)


@pytest.fixture
def marks():
    """The statements that only record progress. They fail if `marks.fail` is set."""

    class Marks(list):
        fail = False

    seen = Marks()

    def note(connection, cursor, statement, *rest):
        if statement.startswith("UPDATE documents SET progress_at") and "attempt =" in statement:
            seen.append(statement)
            if seen.fail:
                raise OperationalError(statement, {}, Exception("connection lost"))

    event.listen(engine, "before_cursor_execute", note)
    yield seen
    event.remove(engine, "before_cursor_execute", note)


def test_index_is_kept_when_progress_cannot_be_recorded(db, document, between_vectors, marks):
    marks.fail = True
    between_vectors(lambda: None)
    pipeline.finish(document.id, 1)
    db.refresh(document)
    assert len(marks) == PAGES + 1
    assert document.status == "completed"
    assert chunks(db) == PAGES + 1


def test_quick_indexing_records_no_progress(db, document, between_vectors, marks, monkeypatch):
    between_vectors(lambda: None)
    monkeypatch.setattr(pipeline, "PROGRESS_SECONDS", 30)
    pipeline.finish(document.id, 1)
    assert marks == []
    assert chunks(db) == PAGES + 1
