import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from alembic import command
from app.core import rate_limit
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import Base, User
from app.db.session import SessionLocal, engine
from app.main import app
from app.workers import pipeline
from tests.integration.harness import FakeClient, Queue

EMAIL = "reviewer@example.com"
PASSWORD = "correct-horse"


def pytest_collection_modifyitems(items):
    for item in items:
        if "/integration/" in str(item.path):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session", autouse=True)
def database():
    url = get_settings().database_url
    assert url.database.endswith("_test")
    admin = create_engine(url.set(database="docintel"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {url.database} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {url.database}"))
    command.upgrade(Config("alembic.ini"), "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_state():
    rate_limit.redis_client.flushdb()
    yield
    tables = ", ".join(Base.metadata.tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def user(db):
    account = User(email=EMAIL, password_hash=hash_password(PASSWORD))
    db.add(account)
    db.commit()
    return account


@pytest.fixture
def anonymous():
    return TestClient(app)


@pytest.fixture
def client(user):
    signed_in = TestClient(app)
    response = signed_in.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    return signed_in


@pytest.fixture
def client_llm():
    return FakeClient()


@pytest.fixture
def queue(tmp_path, monkeypatch, client_llm):
    queue = Queue(client_llm)
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path)
    monkeypatch.setattr(pipeline, "send", queue.send)
    return queue
