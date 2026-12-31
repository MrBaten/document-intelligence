"""Creates the first account from ADMIN_EMAIL and ADMIN_PASSWORD."""

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import User
from app.db.session import SessionLocal


def main() -> None:
    settings = get_settings()
    if not settings.admin_email or not settings.admin_password:
        print("ADMIN_EMAIL or ADMIN_PASSWORD is not set; no account created.")
        return
    email = settings.admin_email.lower()
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            return
        password = settings.admin_password.get_secret_value()
        db.add(User(email=email, password_hash=hash_password(password)))
        db.commit()
        print(f"Created account {email}.")


if __name__ == "__main__":
    main()
