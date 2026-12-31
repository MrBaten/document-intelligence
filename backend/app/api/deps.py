from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import read_session_token
from app.db.models import User
from app.db.session import get_db

SESSION_COOKIE = "session"
Db = Annotated[Session, Depends(get_db)]


def find_user(db: Session, token: str | None) -> User | None:
    claims = read_session_token(token) if token else None
    if claims is None:
        return None
    user_id, version = claims
    user = db.get(User, user_id)
    return user if user and user.session_version == version else None


def get_current_user(
    db: Db, session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None
) -> User:
    user = find_user(db, session)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
