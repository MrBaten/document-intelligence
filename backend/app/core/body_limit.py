from http.cookies import CookieError, SimpleCookie

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.security import read_session_token

UPLOAD_PATH = "/api/v1/documents"
SESSION_COOKIE = "session"


class BodyTooLarge(Exception):
    pass


def has_session(headers: dict[bytes, bytes]) -> bool:
    try:
        cookie = SimpleCookie(headers.get(b"cookie", b"").decode("latin-1")).get(SESSION_COOKIE)
    except CookieError:
        return False
    return cookie is not None and read_session_token(cookie.value) is not None


class BodyLimitMiddleware:
    """Limits request bodies while they arrive, with or without Content-Length.

    Uploads may be large, and a form is read before the route checks the user. So the session
    is checked here first; otherwise anyone could fill the disk.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        headers = dict(scope["headers"])
        max_bytes = settings.max_request_bytes
        if scope["method"] == "POST" and scope["path"].rstrip("/") == UPLOAD_PATH:
            if not has_session(headers):
                refusal = JSONResponse({"detail": "Sign in to continue."}, status_code=401)
                await refusal(scope, receive, send)
                return
            max_bytes = settings.max_upload_request_bytes

        too_large = JSONResponse({"detail": "The upload is too large."}, status_code=413)
        declared = headers.get(b"content-length", b"0")
        if declared.isdigit() and int(declared) > max_bytes:
            await too_large(scope, receive, send)
            return

        received = 0
        started = False

        async def counted_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > max_bytes:
                raise BodyTooLarge
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, tracked_send)
        except BodyTooLarge:
            if not started:
                await too_large(scope, receive, send)
