from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from sqlalchemy import select

from app.api.deps import SESSION_COOKIE, CurrentUser, Db, find_user
from app.core.config import get_settings
from app.core.rate_limit import enforce
from app.core.security import create_session_token, verify_password
from app.db.models import User
from app.schemas.api import LoginRequest, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, request: Request, response: Response, db: Db) -> User:
    settings = get_settings()
    email = body.email.lower()
    peer = request.client.host if request.client else "unknown"
    enforce("login-peer", peer, settings.login_attempts_per_minute_per_peer)
    enforce("login", email, settings.login_attempts_per_minute)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id, user.session_version),
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response, db: Db, session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None
) -> None:
    user = find_user(db, session)
    if user is not None:
        # Ends every session of this user, so that a copied cookie stops working too.
        user.session_version += 1
        db.commit()
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user
