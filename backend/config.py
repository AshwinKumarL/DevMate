"""Backend configuration loaded from environment variables (.env).

Credentials remain strictly in the backend and are never exposed to the Electron renderer.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    devmate_host: str = "127.0.0.1"
    devmate_port: int = 8000
    devmate_log_level: str = "INFO"
    devmate_db_path: Path = Path("devmate.db")

    devmate_llm_provider: str = "openai"
    devmate_llm_model: str = "gpt-4o-mini"
    devmate_llm_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    """Return cached backend settings."""
    return Settings()
