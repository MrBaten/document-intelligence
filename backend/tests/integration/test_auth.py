from alembic.config import Config

from alembic import command
from tests.integration.conftest import EMAIL, PASSWORD

LOGIN = "/api/v1/auth/login"


def test_login_sets_a_protected_cookie(anonymous, user):
    response = anonymous.post(LOGIN, json={"email": EMAIL.upper(), "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert response.status_code == 200
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert anonymous.get("/api/v1/auth/me").json()["email"] == EMAIL


def test_wrong_password_and_unknown_user_look_the_same(anonymous, user):
    wrong = anonymous.post(LOGIN, json={"email": EMAIL, "password": "nope"})
    unknown = anonymous.post(LOGIN, json={"email": "nobody@example.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_requests_without_a_valid_session_are_refused(anonymous):
    assert anonymous.get("/api/v1/auth/me").status_code == 401
    anonymous.cookies.set("session", "forged")
    assert anonymous.get("/api/v1/auth/me").status_code == 401


def test_login_is_rate_limited(anonymous, user):
    codes = [
        anonymous.post(LOGIN, json={"email": EMAIL, "password": "nope"}).status_code
        for _ in range(25)
    ]
    assert codes[0] == 401
    assert codes[-1] == 429
    other = anonymous.post(LOGIN, json={"email": "colleague@example.com", "password": "nope"})
    assert other.status_code == 401


def test_foreign_origin_is_refused(anonymous, user):
    response = anonymous.post(
        LOGIN,
        json={"email": EMAIL, "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_migrations_match_the_models():
    command.check(Config("alembic.ini"))
