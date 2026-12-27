import json
import uuid
from typing import Any

from app.core.logging import configure_logging, redact_secrets
from app.models.audit import AuditLogEntry
from app.repositories.sheets_repository import SheetsRepository


class AuditService:
    """Records structured audit trail entries locally and optionally to Google Sheets."""

    def __init__(
        self,
        *,
        repository: SheetsRepository | None = None,
        log_level: str = "INFO",
    ) -> None:
        self._repository = repository
        self._logger = configure_logging(log_level)
        self._entries: list[AuditLogEntry] = []

    def record(
        self,
        *,
        actor: str,
        action: str,
        resource_type: str,
        resource_id: str,
        result: str,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        """Create, log, and optionally persist an audit entry with secret redaction."""
        raw_meta = json.dumps(metadata or {}, ensure_ascii=False)
        safe_meta = redact_secrets(raw_meta)

        entry = AuditLogEntry(
            audit_id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
            actor=actor,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            result=result,
            metadata=safe_meta,
        )
        self._entries.append(entry)

        self._logger.info(
            "Audit event recorded",
            extra={
                "extra_fields": {
                    "audit_id": entry.audit_id,
                    "actor": entry.actor,
                    "action": entry.action,
                    "resource_type": entry.resource_type,
                    "resource_id": entry.resource_id,
                    "result": entry.result,
                }
            },
        )

        if self._repository is not None:
            self._repository.insert_unique("AUDIT_LOG", entry.model_dump())

        return entry

    def list_entries(self) -> list[AuditLogEntry]:
        """Return a shallow copy of in-memory audit entries."""
        return list(self._entries)
