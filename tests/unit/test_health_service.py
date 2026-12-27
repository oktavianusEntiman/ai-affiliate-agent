from unittest.mock import MagicMock

from app.core.config import Settings
from app.core.exceptions import NotificationError, StorageError
from app.models.account import AccountProfile
from app.models.enums import HealthStatus, Platform
from app.services.health_service import HealthService


def _valid_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        GOOGLE_SPREADSHEET_ID="sheet-123",
        GOOGLE_SERVICE_ACCOUNT_JSON='{"type":"service_account"}',
        TELEGRAM_BOT_TOKEN="123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
        TELEGRAM_CHAT_ID="999999",
    )


def _sample_account(account_id: str = "ACC-TT-GADGET") -> AccountProfile:
    return AccountProfile(
        account_id=account_id,
        account_name="Gadget ID",
        platform=Platform.TIKTOK,
        niche_id="gadget",
        niche_name="Gadget",
    )


def test_health_service_all_healthy() -> None:
    sheets = MagicMock()
    tg = MagicMock()
    service = HealthService(
        _valid_settings(),
        sheets_client=sheets,
        telegram_client=tg,
        accounts=[_sample_account()],
    )
    results = {c.component: c.status for c in service.run_all()}
    assert results == {
        "app": HealthStatus.HEALTHY,
        "config": HealthStatus.HEALTHY,
        "google_sheets": HealthStatus.HEALTHY,
        "telegram": HealthStatus.HEALTHY,
        "accounts": HealthStatus.HEALTHY,
    }


def test_health_service_handles_unhealthy_and_duplicate_accounts() -> None:
    sheets = MagicMock()
    sheets.connect.side_effect = StorageError("sheet missing")
    tg = MagicMock()
    tg.get_me.side_effect = NotificationError("invalid token")

    service = HealthService(
        Settings(
            APP_ENV="test",
            GOOGLE_SPREADSHEET_ID=None,
            GOOGLE_SERVICE_ACCOUNT_JSON=None,
            TELEGRAM_BOT_TOKEN=None,
            TELEGRAM_CHAT_ID=None,
        ),
        sheets_client=sheets,
        telegram_client=tg,
        accounts=[_sample_account("ACC-TT-GADGET"), _sample_account("ACC-TT-GADGET")],
    )
    results = {c.component: c.status for c in service.run_all()}
    assert results["config"] == HealthStatus.DEGRADED
    assert results["google_sheets"] == HealthStatus.UNHEALTHY
    assert results["telegram"] == HealthStatus.UNHEALTHY
    assert results["accounts"] == HealthStatus.UNHEALTHY
