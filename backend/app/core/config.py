from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    postgres_host: str = "localhost"
    postgres_port: int = 5433
    postgres_user: str = "docintel"
    postgres_password: SecretStr
    postgres_db: str = "docintel"
    redis_url: str = "redis://localhost:6380/0"
    storage_dir: Path = Path("storage")

    secret_key: SecretStr
    session_hours: int = 12
    cookie_secure: bool = False
    allowed_origins: list[str] = ["http://localhost:3000"]
    admin_email: str | None = None
    admin_password: SecretStr | None = None
    login_attempts_per_minute: int = 10
    login_attempts_per_minute_per_peer: int = 200
    uploads_per_minute: int = 60
    questions_per_minute: int = 20

    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = ""
    llm_vision_model: str = ""
    llm_timeout_seconds: float = 90
    llm_max_retries: int = 3

    max_upload_bytes: int = 200 * 1024 * 1024
    max_files_per_upload: int = 50
    max_upload_request_bytes: int = 256 * 1024 * 1024
    max_request_bytes: int = 10 * 1024 * 1024
    max_pdf_pages: int = 2000
    max_image_pixels: int = 80_000_000
    max_unpacked_bytes: int = 500 * 1024 * 1024
    max_sheet_rows: int = 200_000
    page_batch_size: int = 20
    parser_timeout_seconds: int = 300
    stalled_after_seconds: int = 900

    ocr_languages: str = "eng"
    ocr_dpi: int = 300
    ocr_min_confidence: float = 0.70
    field_min_confidence: float = 0.75

    embedding_model: str = "BAAI/bge-small-en-v1.5"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
