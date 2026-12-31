import time

import redis
from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_client = redis.Redis.from_url(get_settings().redis_url)


def enforce(request: Request, action: str, limit: int, window_seconds: int = 60) -> None:
    caller = request.client.host if request.client else "unknown"
    key = f"rate:{action}:{caller}:{int(time.time() // window_seconds)}"
    with _client.pipeline() as pipe:
        count, _ = pipe.incr(key).expire(key, window_seconds).execute()
    if count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests. Try again shortly.",
            headers={"Retry-After": str(window_seconds)},
        )
