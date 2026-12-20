from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SEARCH_BASE_URL = "https://api.deepseek.com/v1/tools"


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
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    agent_max_steps: int = Field(default=6, ge=1, le=20)
    agent_max_history_messages: int = Field(default=20, ge=1, le=20)
    search_provider: str | None = None
    search_base_url: str | None = None
    search_api_key: str | None = None
    search_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    session_ttl_days: int = Field(default=90, ge=1)
    rate_limit_per_minute: int = Field(default=60, ge=1)
    external_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    external_read_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    external_max_attempts: int = Field(default=2, ge=1, le=5)
    external_retry_backoff_seconds: float = Field(default=0.2, ge=0, le=5)
    web_fetch_max_bytes: int = Field(default=1_000_000, ge=1)
    web_fetch_max_redirects: int = Field(default=3, ge=0, le=10)

    @property
    def effective_llm_provider(self) -> str:
        """Return the configured LLM provider or the V1 DeepSeek default."""

        value = self.llm_provider
        return value.strip() if value and value.strip() else "deepseek"

    @property
    def effective_llm_model(self) -> str | None:
        """Return the configured LLM model name when present."""

        value = self.llm_model
        return value.strip() if value and value.strip() else None

    @property
    def effective_llm_base_url(self) -> str:
        """Return the OpenAI-compatible DeepSeek API base URL."""

        value = self.llm_base_url
        return value.strip().rstrip("/") if value and value.strip() else "https://api.deepseek.com"

    @property
    def effective_llm_api_key(self) -> str | None:
        """Return the configured DeepSeek API key when present."""

        value = self.llm_api_key
        return value.strip() if value and value.strip() else None

    @property
    def effective_search_provider(self) -> str:
        """Return the configured search provider or the T009 default."""

        value = self.search_provider
        return value.strip() if value and value.strip() else "deepseek-search-api"

    @property
    def effective_search_base_url(self) -> str:
        """Return the DeepSeek Search API base, including its path prefix."""

        value = self.search_base_url
        return value.strip().rstrip("/") if value and value.strip() else DEFAULT_SEARCH_BASE_URL

    @property
    def effective_search_api_key(self) -> str | None:
        """Use a dedicated search key when present, otherwise the DeepSeek LLM key."""

        for value in (self.search_api_key, self.llm_api_key):
            if value and value.strip():
                return value.strip()
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""

    return Settings()
