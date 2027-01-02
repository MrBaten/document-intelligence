import logging
from collections.abc import Iterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import CurrentUser, Db
from app.core.config import get_settings
from app.core.rate_limit import enforce
from app.extraction.llm import LlmClient, LlmError
from app.insights.questions import NotAnswerable, ask, find_answer, read_lookup
from app.insights.totals import build_dashboard
from app.schemas.insights import Answer, Dashboard, QuestionRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["insights"])

# Somebody is waiting for the answer, so this gives up sooner than the background jobs do.
QUESTION_TIMEOUT_SECONDS = 12
QUESTION_RETRIES = 1


def get_question_client() -> Iterator[LlmClient]:
    limits = {
        "llm_timeout_seconds": QUESTION_TIMEOUT_SECONDS,
        "llm_max_retries": QUESTION_RETRIES,
    }
    with LlmClient(get_settings().model_copy(update=limits)) as client:
        yield client


@router.get("/dashboard")
def dashboard(db: Db, user: CurrentUser) -> Dashboard:
    return build_dashboard(db)


@router.post("/questions")
def answer_question(
    body: QuestionRequest,
    db: Db,
    user: CurrentUser,
    client: Annotated[LlmClient, Depends(get_question_client)],
) -> Answer:
    enforce("question", str(user.id), get_settings().questions_per_minute)
    # The model takes seconds. Ending the transaction gives the connection back meanwhile.
    db.rollback()
    try:
        reply, usage = ask(body.question, date.today(), client)
    except LlmError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, error.message) from error
    logger.info("Question read by %s for $%s", usage.model, usage.cost_usd)
    try:
        lookup = read_lookup(reply, body.question)
    except NotAnswerable:
        return Answer(answered=False)
    return find_answer(db, lookup)
