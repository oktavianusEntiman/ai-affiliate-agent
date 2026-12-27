from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.core.exceptions import ConfigurationError
from app.pipelines.phase0_pipeline import run_phase0_pipeline


def test_pipeline_requires_integrations_when_flag_enabled() -> None:
    empty_settings = Settings(
        APP_ENV="test",
        GOOGLE_SPREADSHEET_ID=None,
        GOOGLE_SERVICE_ACCOUNT_JSON=None,
        TELEGRAM_BOT_TOKEN=None,
        TELEGRAM_CHAT_ID=None,
    )
    with pytest.raises(ConfigurationError):
        run_phase0_pipeline(empty_settings, require_integrations=True)


def test_pipeline_runs_end_to_end_with_mocked_integrations() -> None:
    settings = Settings(
        APP_ENV="test",
        GOOGLE_SPREADSHEET_ID="sheet-123",
        GOOGLE_SERVICE_ACCOUNT_JSON='{"type":"service_account"}',
        TELEGRAM_BOT_TOKEN="123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
        TELEGRAM_CHAT_ID="999999",
    )
    mock_sheets = MagicMock()
    mock_sheets.read_records.return_value = []
    mock_tg = MagicMock()

    summary = run_phase0_pipeline(
        settings,
        mode="health_check",
        require_integrations=True,
        sheets_client=mock_sheets,
        telegram_client=mock_tg,
    )
    assert summary["status"] == "SUCCESS"
    assert summary["overall_health"] == "HEALTHY"
    assert summary["accounts_validated"] == 6
    assert summary["checks_count"] == 5
    mock_sheets.initialize_worksheets.assert_called_once()
    mock_tg.send_message.assert_called_once()
