"""Application settings, read from environment variables and an optional .env file."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Folio API"
    app_version: str = "0.1.0"
    environment: Literal["local", "test", "dev", "prod"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Origins allowed to call the API from a browser. Read from env as JSON
    # CORS_ORIGINS = '["https://localhost:3000"]'
    cors_origins: list[str] = ["http://localhost:3000"]

    # Set to an empty string to hide /docs, /redoc and /openapi.json
    openapi_url: str = "/openapi.json"

    # SecretStr hides the password in repr() and logs; call .get_secret_value() to use it.
    database_url: SecretStr = SecretStr("postgresql+asyncpg://folio:folio@localhost:5432/folio")
    database_echo: bool = False  # log every SQL statement
    database_pool_size: int = 5
    database_max_overflow: int = 10

    # --- Async physics lab ---
    enable_lab: bool = False


@lru_cache
def get_settings() -> Settings:
    """
    Builds Settings once per process; every later call returns the cached object.
    """
    return Settings()
