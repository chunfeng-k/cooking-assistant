from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Cooking Assistant"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    frontend_origin: str = "http://localhost:5173"
    database_url: str | None = None
    session_ttl_days: int = Field(default=90, ge=1)
    rate_limit_per_minute: int = Field(default=60, ge=1)
    external_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    external_read_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    external_max_attempts: int = Field(default=2, ge=1, le=5)
    external_retry_backoff_seconds: float = Field(default=0.2, ge=0, le=5)
    web_fetch_max_bytes: int = Field(default=1_000_000, ge=1)
    web_fetch_max_redirects: int = Field(default=3, ge=0, le=10)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""

    return Settings()
