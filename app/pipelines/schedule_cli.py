import argparse
from datetime import date

from app.core.config import get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService
from app.services.audit_service import AuditService
from app.services.content_service import ContentService
from app.services.scheduler_service import DEFAULT_DAILY_SLOTS, SchedulerService


def main() -> int:
    parser = argparse.ArgumentParser(description="ai-affiliate-agent content scheduler CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("auto-schedule", help="Assign WIB slots to APPROVED unscheduled content")
    run_cmd.add_argument("--start-date", default=None, help="YYYY-MM-DD (default: today WIB)")
    run_cmd.add_argument("--max-items", type=int, default=None)
    run_cmd.add_argument(
        "--slots",
        default=",".join(DEFAULT_DAILY_SLOTS),
        help="Comma-separated HH:MM slots in WIB (e.g. 09:00,13:00,19:00)",
    )

    sub.add_parser("list", help="List all scheduled content items")

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        settings.validate_required_secrets(require_google=True, require_telegram=False)
        sheets_client = GoogleSheetsClient(settings)
        repo = SheetsRepository(sheets_client)
        audit = AuditService(repository=repo, log_level=settings.log_level)

        account_service = AccountService(repository=repo, audit_service=audit)
        account_service.load_from_repository()

        content_service = ContentService(
            account_service=account_service,
            repository=repo,
            audit_service=audit,
        )
        content_service.load_from_repository()

        if args.command == "auto-schedule":
            start_dt = date.fromisoformat(args.start_date) if args.start_date else None
            slots = tuple(s.strip() for s in args.slots.split(",") if s.strip())
            scheduler = SchedulerService(
                content_service=content_service,
                repository=repo,
                audit_service=audit,
                daily_slots=slots,
            )
            scheduled = scheduler.auto_schedule_approved(
                start_date=start_dt,
                max_items=args.max_items,
                actor="schedule_cli",
            )
            print(scheduler.format_schedule_summary(scheduled))
        elif args.command == "list":
            scheduler = SchedulerService(content_service=content_service)
            upcoming = scheduler.list_upcoming_schedule()
            print(scheduler.format_schedule_summary(upcoming))
    except AffiliateAgentError as exc:
        logger.error(
            "schedule_cli failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
