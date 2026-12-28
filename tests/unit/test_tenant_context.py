import pytest

from app.core.config import Settings
from app.core.exceptions import ValidationError
from app.core.tenant import (
    DEFAULT_TENANT_ID,
    TenantContext,
    normalize_tenant_id,
    resolve_tenant_context,
)


def test_normalize_tenant_id_defaults_and_valid_values() -> None:
    assert normalize_tenant_id(None) == DEFAULT_TENANT_ID
    assert normalize_tenant_id("") == DEFAULT_TENANT_ID
    assert normalize_tenant_id("   ") == DEFAULT_TENANT_ID
    assert normalize_tenant_id("Toko-Berjaya_01") == "toko-berjaya_01"


@pytest.mark.parametrize("bad_id", ["a", "has space", "bad/id", "-leading", "x" * 41])
def test_normalize_tenant_id_rejects_invalid_values(bad_id: str) -> None:
    with pytest.raises(ValidationError):
        normalize_tenant_id(bad_id)


def test_tenant_context_scoped_key_is_backward_compatible() -> None:
    default_ctx = TenantContext()
    assert default_ctx.is_default is True
    assert default_ctx.scoped_key("telegram_last_update_id") == "telegram_last_update_id"

    saas_ctx = TenantContext(tenant_id="client_alpha")
    assert saas_ctx.is_default is False
    assert (
        saas_ctx.scoped_key("telegram_last_update_id")
        == "client_alpha:telegram_last_update_id"
    )


def test_resolve_tenant_context_from_settings() -> None:
    settings = Settings(
        google_spreadsheet_id="sheet-abc",
        telegram_chat_id="12345",
        timezone="Asia/Jakarta",
    )
    ctx = resolve_tenant_context(settings, tenant_id="brand-a")
    assert ctx.tenant_id == "brand-a"
    assert ctx.spreadsheet_id == "sheet-abc"
    assert ctx.telegram_chat_id == "12345"
    assert ctx.timezone == "Asia/Jakarta"
