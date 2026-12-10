"""Configuration read from environment variables (and a local .env file)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    telegram_bot_token: str = ""
    # Random string; Telegram sends it back in a header so only Telegram can call the webhook.
    telegram_webhook_secret: str = ""
    public_url: str = ""  # e.g. https://scamchecker.onrender.com; Render sets the next one
    render_external_url: str = ""
    sentry_dsn: str = ""

    llm_primary: str = "gemini"
    llm_fallback: str = "groq"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-lite"
    gemini_escalate_model: str = "gemini-2.5-flash"  # used when the first answer is unsure
    gemini_schema_style: str = "response_format"  # or "legacy" (responseMimeType + schema)
    llm_daily_budget: int = 400  # max LLM calls per day, kept under free-tier quotas
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    llm_timeout_seconds: float = 6.0

    google_safe_browsing_api_key: str = ""
    lookup_timeout_seconds: float = 4.0
    network_lookups: bool = True  # Safe Browsing, RDAP, link expansion

    database_url: str = "sqlite:///./scamchecker.db"
    turso_auth_token: str = ""

    # Salt for hashing Telegram user ids. Set a long random value in production.
    user_hash_salt: str = "dev-only-salt-change-me"
    checks_per_hour: int = 20
    max_message_chars: int = 4000
    # Comma-separated Telegram user ids the bot ignores (abuse block list).
    blocked_user_ids: str = ""

    @property
    def blocked_ids(self) -> frozenset[int]:
        return frozenset(int(x) for x in self.blocked_user_ids.split(",") if x.strip().isdigit())

    scamchecker_live_tests: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
