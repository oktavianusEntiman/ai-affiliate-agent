from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.exceptions import ConfigurationError
from app.core.timezone import DEFAULT_TIMEZONE


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="ai-affiliate-agent", alias="APP_NAME")
    app_env: Literal["development", "staging", "production", "test"] = Field(
        default="development", alias="APP_ENV"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", alias="LOG_LEVEL"
    )
    timezone: str = Field(default=DEFAULT_TIMEZONE, alias="TIMEZONE")

    # External integrations (validated explicitly when needed)
    google_spreadsheet_id: str | None = Field(default=None, alias="GOOGLE_SPREADSHEET_ID")
    google_service_account_json: SecretStr | None = Field(
        default=None, alias="GOOGLE_SERVICE_ACCOUNT_JSON"
    )
    telegram_bot_token: SecretStr | None = Field(default=None, alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str | None = Field(default=None, alias="TELEGRAM_CHAT_ID")

    # Job defaults
    job_max_retries: int = Field(default=3, ge=0, le=10, alias="JOB_MAX_RETRIES")
    job_timeout_seconds: int = Field(default=120, ge=5, le=3600, alias="JOB_TIMEOUT_SECONDS")

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unsupported timezone: {value}") from exc
        return value

    def validate_required_secrets(
        self,
        *,
        require_google: bool = False,
        require_telegram: bool = False,
    ) -> None:
        """Validate required integration secrets without exposing their values."""
        missing: list[str] = []

        if require_google:
            if not self.google_spreadsheet_id or not self.google_spreadsheet_id.strip():
                missing.append("GOOGLE_SPREADSHEET_ID")
            if (
                self.google_service_account_json is None
                or not self.google_service_account_json.get_secret_value().strip()
            ):
                missing.append("GOOGLE_SERVICE_ACCOUNT_JSON")

        if require_telegram:
            if (
                self.telegram_bot_token is None
                or not self.telegram_bot_token.get_secret_value().strip()
            ):
                missing.append("TELEGRAM_BOT_TOKEN")
            if not self.telegram_chat_id or not self.telegram_chat_id.strip():
                missing.append("TELEGRAM_CHAT_ID")

        if missing:
            raise ConfigurationError(
                f"Missing required environment variables: {', '.join(missing)}",
                details={"missing_keys": missing},
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
