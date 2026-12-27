import pytest

from app.core.config import get_settings
from app.integrations.telegram.client import TelegramClient


def test_real_telegram_get_me_if_configured() -> None:
    settings = get_settings()
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        pytest.skip("Real Telegram credentials not configured in environment.")

    client = TelegramClient(settings)
    result = client.get_me()
    assert result.get("ok") is True
