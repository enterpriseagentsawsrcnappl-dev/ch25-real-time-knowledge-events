"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EVENTS_", extra="ignore")

    database_url: str | None = None          # None: in-memory store (tests, local demo)
    model_provider: str = "offline"          # "offline" or "bedrock"
    bedrock_model_id: str = "anthropic.claude-3-5-haiku-20241022-v1:0"
    aws_region: str = "us-east-1"
    warn_minutes: int = 30                   # PRD: warn when the index is older than 30 minutes
    ingest_sla_minutes: int = 5              # PRD: event to searchable within 5 minutes (checked in tests)


@lru_cache
def get_settings() -> Settings:
    return Settings()
