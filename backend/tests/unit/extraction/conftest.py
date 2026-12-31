from collections.abc import Iterator

import pytest
import respx

from app.core.config import Settings
from app.extraction.llm import LlmClient
from tests.unit.extraction.helpers import URL


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        postgres_password="unused",
        secret_key="unused",
        openrouter_api_key="secret-key",
        openrouter_base_url="https://openrouter.test/api/v1",
        llm_model="test/text",
        llm_vision_model="test/vision",
        llm_max_retries=2,
        llm_timeout_seconds=5,
    )


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Seconds the client would have slept."""
    recorded: list[float] = []
    monkeypatch.setattr("app.extraction.llm.time.sleep", recorded.append)
    return recorded


@pytest.fixture
def client(settings: Settings, waits: list[float]) -> Iterator[LlmClient]:
    with LlmClient(settings) as client:
        yield client


@pytest.fixture
def route() -> Iterator[respx.Route]:
    with respx.mock(assert_all_called=False) as router:
        yield router.post(URL)
