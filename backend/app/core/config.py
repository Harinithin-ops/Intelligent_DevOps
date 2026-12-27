from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRETS = {
    "",
    "replace-with-a-long-random-local-secret",
    "local-development-secret-change-before-deploy",
    "replace-with-a-long-random-webhook-secret",
    "changeme",
    "secret",
}

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "production", "test"] = Field(default="development", alias="APP_ENV")
    database_url: str = Field(
        default="postgresql+asyncpg://intellideploy:local_dev_only_change_me@localhost:5432/intellideploy",
        alias="DATABASE_URL",
    )
    cors_origins: str = Field(default="http://localhost:3000", alias="CORS_ORIGINS")
    github_webhook_secret: str = Field(default="", alias="GITHUB_WEBHOOK_SECRET")
    docker_connection_key: str = Field(default="", alias="DOCKER_CONNECTION_KEY", repr=False)
    vercel_connection_key: str = Field(default="", alias="VERCEL_CONNECTION_KEY", repr=False)
    github_app_slug: str = Field(default="", alias="GITHUB_APP_SLUG")
    github_app_client_id: str = Field(default="", alias="GITHUB_APP_CLIENT_ID")
    github_app_client_secret: str = Field(default="", alias="GITHUB_APP_CLIENT_SECRET")
    github_app_private_key_base64: str = Field(default="", alias="GITHUB_APP_PRIVATE_KEY_BASE64")
    github_app_callback_url: str = Field(default="", alias="GITHUB_APP_CALLBACK_URL")
    github_connect_app_slug: str = ""
    github_connect_client_id: str = ""
    github_connect_client_secret: str = Field(default="", repr=False)
    github_connect_callback_url: str = ""
    vercel_integration_slug: str = ""
    vercel_integration_client_id: str = ""
    vercel_integration_client_secret: str = Field(default="", repr=False)
    vercel_integration_callback_url: str = ""
    session_secret: str = Field(
        default="local-development-secret-change-before-deploy",
        alias="SESSION_SECRET",
    )
    session_ttl_seconds: int = Field(default=86400, ge=300, le=2592000, alias="SESSION_TTL_SECONDS")
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    csrf_protection_enabled: bool = Field(default=True, alias="CSRF_PROTECTION_ENABLED")
    auth_rate_limit_max_attempts: int = Field(default=10, ge=3, le=200, alias="AUTH_RATE_LIMIT_MAX_ATTEMPTS")
    auth_rate_limit_window_seconds: int = Field(default=300, ge=30, le=3600, alias="AUTH_RATE_LIMIT_WINDOW_SECONDS")
    auth_lockout_seconds: int = Field(default=300, ge=30, le=86400, alias="AUTH_LOCKOUT_SECONDS")
    auto_run_migrations: bool = Field(default=True, alias="AUTO_RUN_MIGRATIONS")
    health_probe_allowed_urls: str = Field(default="", alias="HEALTH_PROBE_ALLOWED_URLS")
    uptime_scheduler_secret: str = Field(default="", alias="UPTIME_SCHEDULER_SECRET", repr=False)
    enable_docker_inspection: bool = Field(default=False, alias="ENABLE_DOCKER_INSPECTION")
    docker_api_url: str = Field(default="", alias="DOCKER_API_URL")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="", alias="LLM_MODEL")

    @field_validator("database_url")
    @classmethod
    def normalize_postgres_url(cls, value: str) -> str:
        if value.startswith(("postgres://", "postgresql://")):
            return "postgresql+psycopg://" + value.split("://", 1)[1]
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_cookie_secure(self) -> bool:
        return True if self.app_env == "production" else self.cookie_secure

    def validate_startup(self) -> None:
        if self.app_env == "production":
            if self.session_secret in PLACEHOLDER_SECRETS or len(self.session_secret) < 32:
                raise RuntimeError(
                    "Production startup blocked: SESSION_SECRET must be explicitly configured with at least 32 random characters."
                )
            if not self.cors_origin_list:
                raise RuntimeError("Production startup blocked: CORS_ORIGINS must be explicitly configured.")
            if not self.cookie_secure:
                raise RuntimeError("Production startup blocked: COOKIE_SECURE must be true over HTTPS.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
