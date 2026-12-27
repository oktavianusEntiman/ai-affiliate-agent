from unittest.mock import MagicMock

import pytest
import requests

from app.core.config import Settings
from app.core.exceptions import NotificationError
from app.integrations.telegram.client import TelegramClient
from app.models.enums import HealthStatus
from app.models.health import SystemHealthCheck
from app.services.notification_service import NotificationService


def _make_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        TELEGRAM_BOT_TOKEN="123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
        TELEGRAM_CHAT_ID="999999",
    )


def _mock_response(status_code: int, json_body: dict[str, object] | None = None, text: str = "") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_body or {}
    return resp


def test_send_message_success() -> None:
    session = MagicMock()
    session.post.return_value = _mock_response(200, {"ok": True, "result": {"message_id": 1}})
    client = TelegramClient(_make_settings(), session=session)

    res = client.send_message("Halo dunia")
    assert res["ok"] is True
    session.post.assert_called_once()


def test_invalid_telegram_token_401_redacts_token() -> None:
    token = "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    session = MagicMock()
    session.get.return_value = _mock_response(401, text=f"Unauthorized for {token}")
    client = TelegramClient(_make_settings(), max_retries=0, session=session)

    with pytest.raises(NotificationError) as exc_info:
        client.get_me()

    assert token not in str(exc_info.value)
    assert "[REDACTED_TELEGRAM_TOKEN]" in str(exc_info.value)


def test_network_failure_retries_then_raises() -> None:
    session = MagicMock()
    session.post.side_effect = requests.ConnectionError("connection reset")
    sleeps: list[float] = []
    client = TelegramClient(
        _make_settings(),
        max_retries=2,
        base_delay_seconds=0.5,
        sleep_fn=sleeps.append,
        session=session,
    )

    with pytest.raises(NotificationError, match="network error"):
        client.send_message("test")

    assert sleeps == [0.5, 1.0]


def test_notification_service_formats_health_report_and_error_alert() -> None:
    mock_client = MagicMock()
    service = NotificationService(mock_client)

    checks = [
        SystemHealthCheck(
            check_id="CHK-001",
            component="app",
            status=HealthStatus.HEALTHY,
            response_time_ms=1.0,
        ),
        SystemHealthCheck(
            check_id="CHK-002",
            component="telegram",
            status=HealthStatus.DEGRADED,
            response_time_ms=5.0,
            error_message="token=supersecret",
        ),
    ]
    assert service.send_health_report(checks) is True
    sent_text = mock_client.send_message.call_args[0][0]
    assert "DEGRADED" in sent_text
    assert "supersecret" not in sent_text

    assert service.send_error_alert(
        component="google_sheets",
        error_code="STORAGE_ERROR",
        message="Failed with token=abc123",
    ) is True
    alert_text = mock_client.send_message.call_args[0][0]
    assert "ERROR ALERT" in alert_text
    assert "abc123" not in alert_text
