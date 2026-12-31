from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

ALGORITHM = "HS256"
_hasher = PasswordHasher()
# Verified when the account does not exist, so both cases take the same time.
_UNKNOWN_USER_HASH = _hasher.hash("unknown-user")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _UNKNOWN_USER_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def create_session_token(user_id: UUID, version: int) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expires = now + timedelta(hours=settings.session_hours)
    claims = {"sub": str(user_id), "ver": version, "iat": now, "exp": expires}
    return jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm=ALGORITHM)


def read_session_token(token: str) -> tuple[UUID, int] | None:
    """The user and session version. The version still has to be compared with the user's."""
    try:
        claims = jwt.decode(
            token,
            get_settings().secret_key.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "ver"]},
        )
        return UUID(claims["sub"]), int(claims["ver"])
    except (jwt.InvalidTokenError, TypeError, ValueError):
        return None
