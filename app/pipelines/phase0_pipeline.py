import argparse
import uuid
from typing import Any

from app.core.config import Settings, get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.integrations.telegram.client import TelegramClient
from app.models.enums import HealthStatus
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService, build_default_example_accounts
from app.services.audit_service import AuditService
from app.services.health_service import HealthService
from app.services.job_manager import JobManager
from app.services.notification_service import NotificationService


def run_phase0_pipeline(
    settings: Settings | None = None,
    *,
    mode: str = "health_check",
    require_integrations: bool = False,
    sheets_client: GoogleSheetsClient | None = None,
    telegram_client: TelegramClient | None = None,
) -> dict[str, Any]:
    """Execute Phase 0 validation, health monitoring, persistence, and alert pipeline."""
    cfg = settings or get_settings()
    logger = configure_logging(cfg.log_level)

    if require_integrations:
        cfg.validate_required_secrets(require_google=True, require_telegram=True)

    has_google = bool(cfg.google_spreadsheet_id and cfg.google_service_account_json)
    has_telegram = bool(cfg.telegram_bot_token and cfg.telegram_chat_id)

    active_sheets = sheets_client
    if active_sheets is None and has_google:
        active_sheets = GoogleSheetsClient(cfg)

    active_telegram = telegram_client
    if active_telegram is None and has_telegram:
        active_telegram = TelegramClient(cfg)

    accounts, programs = build_default_example_accounts()
    account_service = AccountService()
    for acc in accounts:
        account_service.register_account(acc)
    for prg in programs:
        account_service.register_program(prg)

    repo = SheetsRepository(active_sheets) if active_sheets is not None else None
    audit = AuditService(repository=repo, log_level=cfg.log_level)
    job_manager = JobManager(
        repository=repo,
        audit_service=audit,
        max_retries=cfg.job_max_retries,
        timeout_seconds=float(cfg.job_timeout_seconds),
        log_level=cfg.log_level,
    )

    health_service = HealthService(
        cfg,
        sheets_client=active_sheets,
        telegram_client=active_telegram,
        accounts=account_service.list_accounts(),
    )

    def _task() -> list[dict[str, Any]]:
        if active_sheets is not None:
            active_sheets.initialize_worksheets()

        checks = health_service.run_all()
        if repo is not None:
            for check in checks:
                repo.upsert("SYSTEM_HEALTH", check.model_dump())

        if active_telegram is not None:
            notifier = NotificationService(active_telegram, log_level=cfg.log_level)
            notifier.send_health_report(checks)

        return [c.model_dump() for c in checks]

    idem_key = f"phase0:{mode}:{uuid.uuid4().hex[:12]}"
    job, results = job_manager.run_job(
        job_type=f"phase0_{mode}",
        idempotency_key=idem_key,
        task=_task,
        actor="github_actions" if require_integrations else "local_cli",
    )

    overall = HealthStatus.HEALTHY.value
    if results:
        statuses = {r["status"] for r in results}
        if HealthStatus.UNHEALTHY.value in statuses:
            overall = HealthStatus.UNHEALTHY.value
        elif HealthStatus.DEGRADED.value in statuses:
            overall = HealthStatus.DEGRADED.value

    summary: dict[str, Any] = {
        "job_id": job.job_id,
        "status": job.status.value,
        "overall_health": overall,
        "accounts_validated": len(accounts),
        "checks_count": len(results or []),
    }
    logger.info("Phase 0 pipeline completed", extra={"extra_fields": summary})
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run ai-affiliate-agent Phase 0 pipeline")
    parser.add_argument(
        "--mode",
        choices=("health_check", "init_sheets"),
        default="health_check",
    )
    parser.add_argument(
        "--require-integrations",
        action="store_true",
        help="Fail immediately if Google Sheets or Telegram secrets are missing",
    )
    args = parser.parse_args()

    try:
        run_phase0_pipeline(
            mode=args.mode,
            require_integrations=args.require_integrations,
        )
    except AffiliateAgentError as exc:
        logger = configure_logging("ERROR")
        logger.error(
            "Phase 0 pipeline failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
