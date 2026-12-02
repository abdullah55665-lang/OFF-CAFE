"""Runtime settings, read from environment variables (see deploy/.env.example)."""
from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SALMA_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://salma:salma@localhost:5432/salma_dev"
    environment: str = "development"  # development | production | test
    timezone: str = "Asia/Dubai"
    upload_dir: str = "./data/uploads"
    public_url: str = "http://localhost:8000"

    # Sessions
    session_hours: int = 14
    staff_idle_minutes: int = 15
    max_pin_attempts: int = 5
    lockout_minutes: int = 15
    require_owner_mfa: bool = True

    # Notifications
    telegram_bot_token: str = ""
    telegram_chat_ids: str = ""  # comma separated; also editable in settings table

    # Loyverse
    loyverse_token: str = ""
    loyverse_webhook_secret: str = ""
    loyverse_base_url: str = "https://api.loyverse.com/v1.0"
    loyverse_poll_seconds: int = 180

    # AI (optional)
    ai_api_key: str = ""
    ai_model: str = ""

    # Background jobs
    run_jobs: bool = True
    job_interval_seconds: int = 60

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def is_test(self) -> bool:
        return self.environment == "test"


@lru_cache
def get_settings() -> Settings:
    return Settings()
