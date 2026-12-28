from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.exceptions import ConfigurationError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = Field(default="ai-affiliate-agent", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    timezone: str = Field(default="Asia/Jakarta", alias="TIMEZONE")

    google_spreadsheet_id: str | None = Field(default=None, alias="GOOGLE_SPREADSHEET_ID")
    google_service_account_json: SecretStr | None = Field(
        default=None, alias="GOOGLE_SERVICE_ACCOUNT_JSON"
    )
    telegram_bot_token: SecretStr | None = Field(default=None, alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str | None = Field(default=None, alias="TELEGRAM_CHAT_ID")

    gemini_api_key: SecretStr | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")

    job_max_retries: int = Field(default=3, ge=0, alias="JOB_MAX_RETRIES")
    job_timeout_seconds: int = Field(default=120, gt=0, alias="JOB_TIMEOUT_SECONDS")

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
        require_gemini: bool = False,
    ) -> None:
        missing: list[str] = []
        if require_google:
            if not self.google_spreadsheet_id:
                missing.append("GOOGLE_SPREADSHEET_ID")
            if not self.google_service_account_json or not self.google_service_account_json.get_secret_value().strip():
                missing.append("GOOGLE_SERVICE_ACCOUNT_JSON")
        if require_telegram:
            if not self.telegram_bot_token or not self.telegram_bot_token.get_secret_value().strip():
                missing.append("TELEGRAM_BOT_TOKEN")
            if not self.telegram_chat_id:
                missing.append("TELEGRAM_CHAT_ID")
        if require_gemini and (
            not self.gemini_api_key or not self.gemini_api_key.get_secret_value().strip()
        ):
            missing.append("GEMINI_API_KEY")

        if missing:
            raise ConfigurationError(
                f"Missing required environment variables: {', '.join(missing)}",
                details={"missing_keys": missing},
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

