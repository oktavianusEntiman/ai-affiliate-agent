import json
import time
from collections.abc import Callable
from typing import Any, TypeVar

import gspread
from google.oauth2.service_account import Credentials
from gspread.exceptions import APIError, SpreadsheetNotFound, WorksheetNotFound

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, StorageError
from app.core.logging import configure_logging
from app.integrations.google_sheets.schemas import (
    WORKSHEET_SCHEMAS,
    get_expected_headers,
    validate_headers,
)

T = TypeVar("T")

GOOGLE_SHEETS_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/spreadsheets",
)
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
RATE_LIMIT_BACKOFF_SECONDS: tuple[float, ...] = (5.0, 15.0, 30.0)


def _extract_status_code(exc: APIError) -> int | None:
    """Safely extract HTTP status code from gspread APIError."""
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    return int(status) if isinstance(status, int) else None


class GoogleSheetsClient:
    """Google Sheets client with service account auth, schema validation, and retries.

    Consistency note:
    Google Sheets is NOT a transactional relational database. Concurrent writers
    from separate GitHub Actions runs may race on read-then-append operations.
    Use workflow-level concurrency controls and idempotency checks in Step 0.4.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        max_retries: int = 3,
        base_delay_seconds: float = 1.0,
        rate_limit_backoff_seconds: tuple[float, ...] = RATE_LIMIT_BACKOFF_SECONDS,
        sleep_fn: Callable[[float], None] = time.sleep,
        gspread_client: Any | None = None,
    ) -> None:
        self.settings = settings
        self.max_retries = max_retries
        self.base_delay_seconds = base_delay_seconds
        self.rate_limit_backoff_seconds = rate_limit_backoff_seconds
        self._sleep = sleep_fn
        self._client: Any | None = gspread_client
        self._spreadsheet: Any | None = None
        self._logger = configure_logging(settings.log_level)

    def _run_with_retry(self, operation_name: str, func: Callable[[], T]) -> T:
        """Execute a Google Sheets API call with exponential backoff on 429/5xx."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return func()
            except APIError as exc:
                status_code = _extract_status_code(exc)
                last_error = exc
                if status_code not in RETRYABLE_STATUS_CODES or attempt >= self.max_retries:
                    raise StorageError(
                        f"Google Sheets API error during '{operation_name}' "
                        f"(status={status_code})",
                        details={"operation": operation_name, "status_code": status_code},
                    ) from exc

                if status_code == 429 and self.rate_limit_backoff_seconds:
                    delay = self.rate_limit_backoff_seconds[
                        min(attempt, len(self.rate_limit_backoff_seconds) - 1)
                    ]
                else:
                    delay = self.base_delay_seconds * (2**attempt)
                self._logger.warning(
                    "Retrying Google Sheets operation after transient error",
                    extra={
                        "extra_fields": {
                            "operation": operation_name,
                            "status_code": status_code,
                            "attempt": attempt + 1,
                            "delay_seconds": delay,
                        }
                    },
                )
                self._sleep(delay)

        raise StorageError(
            f"Google Sheets operation '{operation_name}' failed after retries",
            details={"operation": operation_name},
        ) from last_error

    def connect(self) -> Any:
        """Authenticate using GOOGLE_SERVICE_ACCOUNT_JSON and open the spreadsheet."""
        if self._spreadsheet is not None:
            return self._spreadsheet

        self.settings.validate_required_secrets(require_google=True)
        spreadsheet_id = self.settings.google_spreadsheet_id
        assert spreadsheet_id is not None

        if self._client is None:
            secret_json = self.settings.google_service_account_json
            assert secret_json is not None
            try:
                creds_info = json.loads(secret_json.get_secret_value())
            except json.JSONDecodeError as exc:
                raise ConfigurationError(
                    "GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON",
                ) from exc

            try:
                credentials = Credentials.from_service_account_info(
                    creds_info,
                    scopes=list(GOOGLE_SHEETS_SCOPES),
                )
                self._client = gspread.authorize(credentials)
            except Exception as exc:
                raise ConfigurationError(
                    "Failed to initialize Google service account credentials",
                ) from exc

        client = self._client
        assert client is not None

        try:
            self._spreadsheet = self._run_with_retry(
                "open_by_key",
                lambda: client.open_by_key(spreadsheet_id),
            )
        except SpreadsheetNotFound as exc:
            raise StorageError(
                "Google Spreadsheet not found or inaccessible by service account",
                details={"spreadsheet_configured": True},
            ) from exc

        return self._spreadsheet

    def get_worksheet(self, worksheet_name: str, *, validate: bool = True) -> Any:
        """Fetch an existing worksheet and optionally validate its header schema."""
        spreadsheet = self.connect()
        try:
            worksheet = self._run_with_retry(
                f"worksheet:{worksheet_name}",
                lambda: spreadsheet.worksheet(worksheet_name),
            )
        except WorksheetNotFound as exc:
            raise StorageError(
                f"Worksheet '{worksheet_name}' not found",
                details={"worksheet": worksheet_name},
            ) from exc

        if validate:
            headers = self._run_with_retry(
                f"row_values:{worksheet_name}",
                lambda: worksheet.row_values(1),
            )
            validate_headers(worksheet_name, headers)

        return worksheet

    def initialize_worksheets(self) -> list[str]:
        """Ensure all 6 Phase 0 worksheets exist with valid headers."""
        spreadsheet = self.connect()
        initialized: list[str] = []

        for name, headers in WORKSHEET_SCHEMAS.items():
            header_list = list(headers)
            col_count = max(len(header_list), 10)

            def _fetch_ws(ws_name: str = name) -> Any:
                return spreadsheet.worksheet(ws_name)

            def _create_ws(ws_name: str = name, cols: int = col_count) -> Any:
                return spreadsheet.add_worksheet(title=ws_name, rows=100, cols=cols)

            try:
                ws = self._run_with_retry(f"worksheet:{name}", _fetch_ws)

                def _read_header(target_ws: Any = ws) -> list[str]:
                    return target_ws.row_values(1)

                existing_headers = self._run_with_retry(f"row_values:{name}", _read_header)
                if not existing_headers:

                    def _write_header(
                        target_ws: Any = ws, vals: list[str] = header_list
                    ) -> Any:
                        return target_ws.update(range_name="A1", values=[vals])

                    self._run_with_retry(f"init_header:{name}", _write_header)
                else:
                    validate_headers(name, existing_headers)
            except WorksheetNotFound:
                ws = self._run_with_retry(f"add_worksheet:{name}", _create_ws)

                def _init_new_header(
                    target_ws: Any = ws, vals: list[str] = header_list
                ) -> Any:
                    return target_ws.update(range_name="A1", values=[vals])

                self._run_with_retry(f"init_header:{name}", _init_new_header)

            initialized.append(name)

        return initialized

    def read_records(self, worksheet_name: str) -> list[dict[str, Any]]:
        """Read all data rows as list of dicts after validating headers."""
        ws = self.get_worksheet(worksheet_name, validate=True)
        return self._run_with_retry(
            f"get_all_records:{worksheet_name}",
            lambda: ws.get_all_records(),
        )

    def append_row(self, worksheet_name: str, row: dict[str, Any]) -> None:
        """Append a single validated record matching worksheet schema order."""
        headers = get_expected_headers(worksheet_name)
        values = [str(row.get(col, "")) for col in headers]
        ws = self.get_worksheet(worksheet_name, validate=True)
        self._run_with_retry(
            f"append_row:{worksheet_name}",
            lambda: ws.append_row(values, value_input_option="RAW"),
        )

    def update_row(self, worksheet_name: str, row_number: int, row: dict[str, Any]) -> None:
        """Overwrite an existing data row (row_number >= 2) using schema order."""
        if row_number < 2:
            raise StorageError(
                "Cannot overwrite header row (row_number must be >= 2)",
                details={"worksheet": worksheet_name, "row_number": row_number},
            )
        headers = get_expected_headers(worksheet_name)
        values = [str(row.get(col, "")) for col in headers]
        end_col = chr(ord("A") + len(headers) - 1)
        cell_range = f"A{row_number}:{end_col}{row_number}"
        ws = self.get_worksheet(worksheet_name, validate=True)
        self._run_with_retry(
            f"update_row:{worksheet_name}",
            lambda: ws.update(range_name=cell_range, values=[values]),
        )

    def write_records(self, worksheet_name: str, rows: list[dict[str, Any]]) -> None:
        """Replace worksheet body while preserving schema headers."""
        headers = list(get_expected_headers(worksheet_name))
        matrix = [headers] + [[str(r.get(col, "")) for col in headers] for r in rows]
        ws = self.get_worksheet(worksheet_name, validate=False)
        self._run_with_retry(f"clear:{worksheet_name}", lambda: ws.clear())
        self._run_with_retry(
            f"write_records:{worksheet_name}",
            lambda: ws.update(range_name="A1", values=matrix),
        )

