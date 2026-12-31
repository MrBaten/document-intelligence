import time

import redis
from fastapi import HTTPException, status

from app.core.config import get_settings

WINDOW_SECONDS = 60

redis_client = redis.Redis.from_url(get_settings().redis_url)


def enforce(action: str, subject: str, limit: int) -> None:
    """Counts by account or peer. Forwarded-for headers are not used: callers can forge them."""
    key = f"rate:{action}:{subject}:{int(time.time() // WINDOW_SECONDS)}"
    with redis_client.pipeline() as pipe:
        count, _ = pipe.incr(key).expire(key, WINDOW_SECONDS).execute()
    if count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests. Try again shortly.",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )
