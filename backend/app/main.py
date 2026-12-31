from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import auth
from app.core.config import get_settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

app = FastAPI(title="Document Intelligence API", version="1.0.0")


@app.middleware("http")
async def check_origin_and_set_headers(request: Request, call_next):
    origin = request.headers.get("origin")
    if (
        request.method not in SAFE_METHODS
        and origin
        and origin not in get_settings().allowed_origins
    ):
        return JSONResponse({"detail": "Origin not allowed."}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


app.include_router(auth.router, prefix="/api/v1")
