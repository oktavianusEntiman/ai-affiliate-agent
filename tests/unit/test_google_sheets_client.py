from unittest.mock import MagicMock

import pytest
from gspread.exceptions import APIError, SpreadsheetNotFound, WorksheetNotFound

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, StorageError, ValidationError
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.integrations.google_sheets.schemas import WORKSHEET_SCHEMAS, validate_headers
from app.repositories.sheets_repository import SheetsRepository


def _make_settings(**overrides: object) -> Settings:
    data: dict[str, object] = {
        "APP_ENV": "test",
        "GOOGLE_SPREADSHEET_ID": "sheet-test-id",
        "GOOGLE_SERVICE_ACCOUNT_JSON": '{"type":"service_account","project_id":"demo"}',
    }
    data.update(overrides)
    return Settings(**data)  # type: ignore[arg-type]


def _make_api_error(status_code: int) -> APIError:
    response = MagicMock()
    response.status_code = status_code
    response.text = f"HTTP {status_code}"
    response.json.return_value = {"error": {"code": status_code, "message": "err"}}
    return APIError(response)


def test_invalid_service_account_json_raises_config_error() -> None:
    settings = _make_settings(GOOGLE_SERVICE_ACCOUNT_JSON="not-valid-json")
    client = GoogleSheetsClient(settings)
    with pytest.raises(ConfigurationError, match="not valid JSON"):
        client.connect()


def test_missing_spreadsheet_raises_storage_error() -> None:
    mock_gspread = MagicMock()
    mock_gspread.open_by_key.side_effect = SpreadsheetNotFound()
    client = GoogleSheetsClient(_make_settings(), gspread_client=mock_gspread)
    with pytest.raises(StorageError, match="not found or inaccessible"):
        client.connect()


def test_missing_worksheet_raises_storage_error() -> None:
    mock_spreadsheet = MagicMock()
    mock_spreadsheet.worksheet.side_effect = WorksheetNotFound("NO_SUCH_TAB")
    mock_gspread = MagicMock()
    mock_gspread.open_by_key.return_value = mock_spreadsheet
    client = GoogleSheetsClient(_make_settings(), gspread_client=mock_gspread)
    with pytest.raises(StorageError, match="not found"):
        client.get_worksheet("SYSTEM_CONFIG")


def test_initialize_worksheets_creates_missing_tabs() -> None:
    mock_spreadsheet = MagicMock()
    mock_spreadsheet.worksheet.side_effect = WorksheetNotFound("missing")
    mock_ws = MagicMock()
    mock_spreadsheet.add_worksheet.return_value = mock_ws
    mock_gspread = MagicMock()
    mock_gspread.open_by_key.return_value = mock_spreadsheet

    client = GoogleSheetsClient(_make_settings(), gspread_client=mock_gspread)
    initialized = client.initialize_worksheets()

    assert set(initialized) == set(WORKSHEET_SCHEMAS.keys())
    assert mock_spreadsheet.add_worksheet.call_count == 9


def test_retry_on_rate_limit_429_then_succeeds() -> None:
    mock_ws = MagicMock()
    mock_ws.row_values.return_value = list(WORKSHEET_SCHEMAS["SYSTEM_CONFIG"])
    mock_ws.get_all_records.side_effect = [
        _make_api_error(429),
        [{"config_key": "env", "config_value": "test"}],
    ]
    mock_spreadsheet = MagicMock()
    mock_spreadsheet.worksheet.return_value = mock_ws
    mock_gspread = MagicMock()
    mock_gspread.open_by_key.return_value = mock_spreadsheet

    sleeps: list[float] = []
    client = GoogleSheetsClient(
        _make_settings(),
        max_retries=2,
        base_delay_seconds=0.5,
        sleep_fn=sleeps.append,
        gspread_client=mock_gspread,
    )
    records = client.read_records("SYSTEM_CONFIG")
    assert records == [{"config_key": "env", "config_value": "test"}]
    assert sleeps == [5.0]


def test_validate_headers_mismatch_raises_validation_error() -> None:
    with pytest.raises(ValidationError, match="Header mismatch"):
        validate_headers("SYSTEM_CONFIG", ["wrong_col"])


def test_repository_blocks_duplicate_and_secret_values() -> None:
    mock_ws = MagicMock()
    mock_ws.row_values.return_value = list(WORKSHEET_SCHEMAS["SYSTEM_CONFIG"])
    mock_ws.get_all_records.return_value = [
        {"config_key": "mode", "config_value": "manual", "description": "", "updated_at": ""}
    ]
    mock_spreadsheet = MagicMock()
    mock_spreadsheet.worksheet.return_value = mock_ws
    mock_gspread = MagicMock()
    mock_gspread.open_by_key.return_value = mock_spreadsheet

    repo = SheetsRepository(GoogleSheetsClient(_make_settings(), gspread_client=mock_gspread))

    with pytest.raises(StorageError, match="Duplicate record ID"):
        repo.insert_unique(
            "SYSTEM_CONFIG",
            {"config_key": "mode", "config_value": "auto", "description": "", "updated_at": ""},
        )

    with pytest.raises(ValidationError, match="secret-like value"):
        repo.insert_unique(
            "SYSTEM_CONFIG",
            {
                "config_key": "bot_tok",
                "config_value": "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
                "description": "",
                "updated_at": "",
            },
        )


def test_retry_uses_rate_limit_backoff_on_429() -> None:
    from unittest.mock import MagicMock

    import gspread
    from gspread.exceptions import APIError

    from app.core.config import Settings
    from app.integrations.google_sheets.client import (
        RATE_LIMIT_BACKOFF_SECONDS,
        GoogleSheetsClient,
    )

    sleeps: list[float] = []
    settings = Settings(
        google_spreadsheet_id="sheet-123",
        google_service_account_json='{"type":"service_account"}',
    )
    client = GoogleSheetsClient(
        settings,
        max_retries=3,
        base_delay_seconds=1.0,
        rate_limit_backoff_seconds=RATE_LIMIT_BACKOFF_SECONDS,
        sleep_fn=sleeps.append,
        gspread_client=MagicMock(spec=gspread.Client),
    )

    resp = MagicMock()
    resp.status_code = 429
    resp.text = "Quota exceeded"
    resp.json.return_value = {"error": {"code": 429, "message": "Quota exceeded"}}
    api_err = APIError(resp)

    attempts = 0

    def _flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 4:
            raise api_err
        return "ok"

    assert client._run_with_retry("test_op", _flaky) == "ok"
    assert sleeps == [5.0, 15.0, 30.0]

