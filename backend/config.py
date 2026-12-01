"""Application settings, loaded from environment variables and `.env`."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration. Secrets come from `.env`, never from code."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    youtube_api_key: str = Field(default="", description="YouTube Data API v3 key.")
    database_url: str = Field(default="sqlite:///./data/app.db")

    # Browser origins allowed to call the API (the React dashboard's dev server).
    cors_origins: list[str] = Field(default=["http://localhost:5173", "http://localhost:3000"])

    # Quota: every API call costs 1 unit; above this, serve cached data only.
    # The quota day resets at midnight Pacific time (fixed by YouTube, not configurable).
    quota_soft_limit: int = Field(default=8000, ge=0)

    # Caching / refresh windows.
    channel_refresh_hours: int = Field(default=24, ge=0)
    analysis_ttl_hours: int = Field(default=24, ge=0)

    # Per-request caps.
    max_videos_per_period: int = Field(default=50, ge=1)
    max_threads_per_video: int = Field(default=2000, ge=1)

    # Sentiment model batch size (CPU). The model and keyword rules are fixed in backend/analysis/.
    sentiment_batch_size: int = Field(default=32, ge=1)

    # Level for the backend's own server logs (case-insensitive). INFO shows one line per YouTube API call.
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings (cached; clear with `get_settings.cache_clear()`)."""
    return Settings()
