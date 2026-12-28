import re
from dataclasses import dataclass

from app.core.config import Settings
from app.core.exceptions import ValidationError

DEFAULT_TENANT_ID = "default"
_TENANT_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")


def normalize_tenant_id(raw_tenant_id: str | None) -> str:
    """Normalize and validate a tenant identifier."""
    if raw_tenant_id is None or not raw_tenant_id.strip():
        return DEFAULT_TENANT_ID
    normalized = raw_tenant_id.strip().lower()
    if not _TENANT_ID_PATTERN.match(normalized):
        raise ValidationError(
            f"Invalid tenant_id '{raw_tenant_id}'. Use 2-40 lowercase alphanumeric characters, '-' or '_'.",
            details={"tenant_id": raw_tenant_id},
        )
    return normalized


@dataclass(frozen=True)
class TenantContext:
    """Immutable runtime context isolating resources per tenant."""

    tenant_id: str = DEFAULT_TENANT_ID
    spreadsheet_id: str = ""
    telegram_chat_id: str = ""
    timezone: str = "Asia/Jakarta"

    @property
    def is_default(self) -> bool:
        return self.tenant_id == DEFAULT_TENANT_ID

    def scoped_key(self, key: str) -> str:
        """Return a tenant-namespaced key while keeping default tenant keys backward-compatible."""
        clean_key = key.strip()
        if self.is_default:
            return clean_key
        return f"{self.tenant_id}:{clean_key}"


def resolve_tenant_context(
    settings: Settings,
    *,
    tenant_id: str | None = None,
) -> TenantContext:
    """Build a TenantContext from current Settings without breaking single-tenant defaults."""
    resolved_id = normalize_tenant_id(tenant_id)
    return TenantContext(
        tenant_id=resolved_id,
        spreadsheet_id=settings.google_spreadsheet_id or "",
        telegram_chat_id=settings.telegram_chat_id or "",
        timezone=settings.timezone,
    )
