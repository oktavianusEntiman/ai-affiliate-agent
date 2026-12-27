import pytest

from app.core.config import Settings
from app.core.exceptions import ConfigurationError


def test_valid_environment_defaults() -> None:
    settings = Settings(APP_ENV="test", TIMEZONE="Asia/Jakarta")
    assert settings.app_name == "ai-affiliate-agent"
    assert settings.timezone == "Asia/Jakarta"
    assert settings.job_max_retries == 3


def test_invalid_timezone_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unsupported timezone"):
        Settings(TIMEZONE="Invalid/Timezone")


def test_missing_required_secrets_raises_configuration_error() -> None:
    settings = Settings(
        GOOGLE_SPREADSHEET_ID=None,
        GOOGLE_SERVICE_ACCOUNT_JSON=None,
        TELEGRAM_BOT_TOKEN=None,
        TELEGRAM_CHAT_ID=None,
    )
    with pytest.raises(ConfigurationError) as exc_info:
        settings.validate_required_secrets(require_google=True, require_telegram=True)

    missing = exc_info.value.details["missing_keys"]
    assert "GOOGLE_SPREADSHEET_ID" in missing
    assert "GOOGLE_SERVICE_ACCOUNT_JSON" in missing
    assert "TELEGRAM_BOT_TOKEN" in missing
    assert "TELEGRAM_CHAT_ID" in missing


def test_valid_secrets_do_not_expose_in_repr() -> None:
    fake_token = "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    settings = Settings(
        GOOGLE_SPREADSHEET_ID="sheet-123",
        GOOGLE_SERVICE_ACCOUNT_JSON='{"type":"service_account"}',
        TELEGRAM_BOT_TOKEN=fake_token,
        TELEGRAM_CHAT_ID="999999",
    )
    settings.validate_required_secrets(require_google=True, require_telegram=True)
    assert fake_token not in repr(settings)
