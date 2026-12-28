import pytest

from app.core.config import get_settings
from app.integrations.google_sheets.client import GoogleSheetsClient


def test_real_google_sheets_connection_if_configured() -> None:
    settings = get_settings()
    if not settings.google_spreadsheet_id or not settings.google_service_account_json:
        pytest.skip("Real Google Sheets credentials not configured in environment.")

    client = GoogleSheetsClient(settings)
    initialized = client.initialize_worksheets()
    assert len(initialized) == 9
