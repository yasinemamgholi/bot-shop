from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings.

    Two env files with disjoint variables: `.env.example` (committed, non-secret store
    settings) and `.env.local` (git-ignored: TOKEN, OWNER, DATABASE_URL, REDIS_URL).
    Real environment variables override both.
    """

    model_config = SettingsConfigDict(
        env_file=(_PROJECT_ROOT / ".env.example", _PROJECT_ROOT / ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    bot_token: SecretStr = Field(alias="TOKEN")
    owner_id: int = Field(alias="OWNER", gt=0)

    database_url: str = "postgresql+asyncpg://shop:shop@localhost:5435/shop"
    redis_url: str = "redis://localhost:6379/0"

    store_timezone: str = "Asia/Tehran"
    payment_timeout_minutes: int = Field(default=120, gt=0)
    max_admins: int = Field(default=5, ge=0)
    cart_max_lines: int = Field(default=20, ge=1, le=20)
    cart_max_quantity: int = Field(default=10, ge=1, le=1000)
    max_open_orders: int = Field(default=3, ge=1, le=20)
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
