import time
import uuid

from app.core.config import Settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import redact_secrets
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.integrations.telegram.client import TelegramClient
from app.models.account import AccountProfile
from app.models.enums import HealthStatus
from app.models.health import SystemHealthCheck


class HealthService:
    """Runs Phase 0 health checks across core, config, storage, Telegram, and accounts."""

    def __init__(
        self,
        settings: Settings,
        *,
        sheets_client: GoogleSheetsClient | None = None,
        telegram_client: TelegramClient | None = None,
        accounts: list[AccountProfile] | None = None,
    ) -> None:
        self.settings = settings
        self.sheets_client = sheets_client
        self.telegram_client = telegram_client
        self.accounts = accounts or []

    def _new_check(
        self,
        component: str,
        status: HealthStatus,
        started: float,
        error_message: str = "",
    ) -> SystemHealthCheck:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return SystemHealthCheck(
            check_id=f"CHK-{uuid.uuid4().hex[:10].upper()}",
            component=component,
            status=status,
            response_time_ms=round(elapsed_ms, 2),
            error_message=redact_secrets(error_message),
        )

    def check_app(self) -> SystemHealthCheck:
        started = time.perf_counter()
        return self._new_check("app", HealthStatus.HEALTHY, started)

    def check_config(self) -> SystemHealthCheck:
        started = time.perf_counter()
        try:
            self.settings.validate_required_secrets(require_google=True, require_telegram=True)
            return self._new_check("config", HealthStatus.HEALTHY, started)
        except AffiliateAgentError as exc:
            return self._new_check("config", HealthStatus.DEGRADED, started, exc.message)

    def check_google_sheets(self) -> SystemHealthCheck:
        started = time.perf_counter()
        if self.sheets_client is None:
            return self._new_check(
                "google_sheets",
                HealthStatus.DEGRADED,
                started,
                "GoogleSheetsClient not initialized",
            )
        try:
            self.sheets_client.connect()
            return self._new_check("google_sheets", HealthStatus.HEALTHY, started)
        except AffiliateAgentError as exc:
            return self._new_check("google_sheets", HealthStatus.UNHEALTHY, started, exc.message)
        except Exception as exc:  # noqa: BLE001
            return self._new_check("google_sheets", HealthStatus.UNHEALTHY, started, str(exc))

    def check_telegram(self) -> SystemHealthCheck:
        started = time.perf_counter()
        if self.telegram_client is None:
            return self._new_check(
                "telegram",
                HealthStatus.DEGRADED,
                started,
                "TelegramClient not initialized",
            )
        try:
            self.telegram_client.get_me()
            return self._new_check("telegram", HealthStatus.HEALTHY, started)
        except AffiliateAgentError as exc:
            return self._new_check("telegram", HealthStatus.UNHEALTHY, started, exc.message)
        except Exception as exc:  # noqa: BLE001
            return self._new_check("telegram", HealthStatus.UNHEALTHY, started, str(exc))

    def check_accounts(self) -> SystemHealthCheck:
        started = time.perf_counter()
        if not self.accounts:
            return self._new_check(
                "accounts",
                HealthStatus.DEGRADED,
                started,
                "No account profiles configured",
            )
        seen_ids: set[str] = set()
        for acc in self.accounts:
            if acc.account_id in seen_ids:
                return self._new_check(
                    "accounts",
                    HealthStatus.UNHEALTHY,
                    started,
                    f"Duplicate account_id detected: {acc.account_id}",
                )
            seen_ids.add(acc.account_id)
        return self._new_check("accounts", HealthStatus.HEALTHY, started)

    def run_all(self) -> list[SystemHealthCheck]:
        return [
            self.check_app(),
            self.check_config(),
            self.check_google_sheets(),
            self.check_telegram(),
            self.check_accounts(),
        ]
