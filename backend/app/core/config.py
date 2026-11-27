"""Application configuration loaded from environment variables."""

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_DEV_JWT_SECRET = "replace-with-a-secure-random-64-char-secret-for-local-dev"
_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def _normalize_postgres_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    """Strongly typed runtime settings for Nexus-CrimeNet."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Nexus-CrimeNet"
    app_version: str = "2.0.0"
    api_v1_prefix: str = "/api/v1"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = Field(
        default="postgresql+psycopg://nexus:nexus_dev_password_change_me@localhost:5432/nexus_crimenet"
    )
    direct_database_url: str | None = None
    db_use_null_pool: bool = Field(
        default_factory=lambda: os.getenv("VERCEL") == "1"
        or os.getenv("SERVERLESS", "").lower() in {"1", "true", "yes"}
    )
    sql_echo: bool = False
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=300)
    db_pool_recycle_seconds: int = Field(default=1800, ge=30, le=86400)

    jwt_secret_key: str = _DEFAULT_DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)

    seed_analyst_password: str | None = None
    seed_supervisor_password: str | None = None
    seed_admin_password: str | None = None
    seed_demo_password: str | None = None
    dev_credentials_file: str = ".dev-credentials.json"

    rate_limit_enabled: bool = True
    login_rate_limit_attempts: int = Field(default=5, ge=1, le=1000)
    login_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    @model_validator(mode="after")
    def validate_runtime_safety(self) -> "Settings":
        """Normalize DB URLs and enforce safe defaults for logging, CORS, and production secrets."""
        self.database_url = _normalize_postgres_url(self.database_url)
        if self.direct_database_url:
            self.direct_database_url = _normalize_postgres_url(self.direct_database_url)

        if self.log_level.upper() not in _VALID_LOG_LEVELS:
            raise ValueError(f"Unsupported LOG_LEVEL '{self.log_level}'")

        if self.environment == "production":
            if self.jwt_secret_key == _DEFAULT_DEV_JWT_SECRET or len(self.jwt_secret_key) < 32:
                raise ValueError(
                    "Production environment requires a unique JWT_SECRET_KEY of at least 32 characters"
                )
            if not self.cors_origins:
                raise ValueError("Production environment requires at least one explicit CORS_ORIGINS entry")
            if any(origin.strip() == "*" for origin in self.cors_origins):
                raise ValueError(
                    "Production CORS_ORIGINS cannot contain wildcard '*' when credentials are enabled"
                )
            if self.sql_echo:
                raise ValueError("SQL_ECHO must be disabled in production")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
