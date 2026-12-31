from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import read_session_token
from app.db.models import User
from app.db.session import get_db

SESSION_COOKIE = "session"
Db = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: Db, session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None
) -> User:
    user_id = read_session_token(session) if session else None
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
