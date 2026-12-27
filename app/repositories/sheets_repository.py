import re
from typing import Any

from app.core.exceptions import StorageError, ValidationError
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.integrations.google_sheets.schemas import PRIMARY_KEYS

_FORBIDDEN_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
    re.compile(r'"type"\s*:\s*"service_account"'),
)


def _assert_no_secrets(worksheet_name: str, row: dict[str, Any]) -> None:
    """Block obvious credentials from ever being persisted to Google Sheets."""
    for key, value in row.items():
        text = str(value)
        for pattern in _FORBIDDEN_SECRET_PATTERNS:
            if pattern.search(text):
                raise ValidationError(
                    "Refusing to persist secret-like value to Google Sheets",
                    details={"worksheet": worksheet_name, "field": key},
                )


class SheetsRepository:
    """Safe CRUD repository backed by GoogleSheetsClient."""

    def __init__(self, client: GoogleSheetsClient) -> None:
        self._client = client

    def list_all(self, worksheet_name: str) -> list[dict[str, Any]]:
        return self._client.read_records(worksheet_name)

    def find_by_id(
        self, worksheet_name: str, record_id: str
    ) -> tuple[int, dict[str, Any]] | None:
        """Return (row_number, record) if found, otherwise None."""
        pk = PRIMARY_KEYS[worksheet_name]
        records = self._client.read_records(worksheet_name)
        for idx, record in enumerate(records, start=2):
            if str(record.get(pk, "")) == str(record_id):
                return idx, record
        return None

    def insert_unique(self, worksheet_name: str, row: dict[str, Any]) -> None:
        """Append a record only if its primary key does not already exist."""
        _assert_no_secrets(worksheet_name, row)
        pk = PRIMARY_KEYS[worksheet_name]
        record_id = str(row.get(pk, "")).strip()
        if not record_id:
            raise ValidationError(
                f"Primary key '{pk}' is required for worksheet '{worksheet_name}'",
                details={"worksheet": worksheet_name, "primary_key": pk},
            )

        if self.find_by_id(worksheet_name, record_id) is not None:
            raise StorageError(
                f"Duplicate record ID '{record_id}' in '{worksheet_name}'",
                details={"worksheet": worksheet_name, "record_id": record_id},
            )

        self._client.append_row(worksheet_name, row)

    def upsert(self, worksheet_name: str, row: dict[str, Any]) -> str:
        """Update existing record by primary key, or append if absent."""
        _assert_no_secrets(worksheet_name, row)
        pk = PRIMARY_KEYS[worksheet_name]
        record_id = str(row.get(pk, "")).strip()
        if not record_id:
            raise ValidationError(
                f"Primary key '{pk}' is required for worksheet '{worksheet_name}'",
                details={"worksheet": worksheet_name, "primary_key": pk},
            )

        existing = self.find_by_id(worksheet_name, record_id)
        if existing is not None:
            row_number, _ = existing
            self._client.update_row(worksheet_name, row_number, row)
            return "UPDATED"

        self._client.append_row(worksheet_name, row)
        return "INSERTED"
