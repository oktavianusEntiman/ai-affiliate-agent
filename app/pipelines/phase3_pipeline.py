import argparse
from datetime import date
from typing import Any

from app.core.config import Settings, get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.core.tenant import DEFAULT_TENANT_ID, resolve_tenant_context
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.integrations.telegram.client import TelegramClient
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService
from app.services.audit_service import AuditService
from app.services.content_service import ContentService
from app.services.notification_service import NotificationService
from app.services.scheduler_service import (
    DEFAULT_DAILY_SLOTS,
    ScheduleAssignment,
    SchedulerService,
)


def run_auto_schedule(
    *,
    scheduler: SchedulerService,
    notification_service: NotificationService | None = None,
    telegram_client: TelegramClient | None = None,
    tenant_id: str = DEFAULT_TENANT_ID,
    start_date: date | None = None,
    max_items: int | None = None,
    notify: bool = False,
) -> dict[str, Any]:
    """Run auto-scheduling for APPROVED unscheduled content and optionally notify Telegram."""
    assignments: list[ScheduleAssignment] = scheduler.auto_schedule_approved(
        start_date=start_date,
        max_items=max_items,
        actor=f"phase3_pipeline:{tenant_id}",
    )
    summary = scheduler.format_schedule_summary(assignments)
    notified = False
    if notify and assignments:
        message = f"[ai-affiliate-agent | tenant={tenant_id}]\n{summary}"
        if telegram_client is not None:
            telegram_client.send_message(message)
            notified = True
    return {
        "tenant_id": tenant_id,
        "scheduled_count": len(assignments),
        "assignments": assignments,
        "summary": summary,
        "notified": notified,
    }


def run_send_due(
    *,
    scheduler: SchedulerService,
    telegram_client: TelegramClient | None = None,
    tenant_id: str = DEFAULT_TENANT_ID,
    window_minutes: int = 60,
    notify: bool = False,
) -> dict[str, Any]:
    """Find APPROVED items due within window_minutes and optionally send reminders to Telegram."""
    due_items = scheduler.find_due_items(window_minutes=window_minutes)
    sent_count = 0
    for item in due_items:
        msg = scheduler.format_due_reminder(item, tenant_id=tenant_id)
        if notify and telegram_client is not None:
            telegram_client.send_message(msg)
            sent_count += 1
        else:
            print(msg)
            print("-" * 40)
    return {
        "tenant_id": tenant_id,
        "due_count": len(due_items),
        "sent_count": sent_count,
    }


def _build_services(
    settings: Settings,
    *,
    daily_slots: tuple[str, ...] = DEFAULT_DAILY_SLOTS,
    require_telegram: bool = False,
) -> dict[str, Any]:
    settings.validate_required_secrets(require_google=True, require_telegram=require_telegram)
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

    scheduler = SchedulerService(
        content_service=content_service,
        repository=repo,
        audit_service=audit,
        daily_slots=daily_slots,
    )

    tg_client: TelegramClient | None = None
    notifier: NotificationService | None = None
    if settings.telegram_bot_token and settings.telegram_chat_id:
        tg_client = TelegramClient(settings)
        notifier = NotificationService(tg_client, log_level=settings.log_level)

    return {
        "scheduler": scheduler,
        "tg_client": tg_client,
        "notifier": notifier,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="ai-affiliate-agent Phase 3 scheduling pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    auto = sub.add_parser("auto-schedule", help="Assign WIB slots to APPROVED unscheduled content")
    auto.add_argument("--tenant-id", default=DEFAULT_TENANT_ID)
    auto.add_argument("--start-date", default=None, help="YYYY-MM-DD (default: today WIB)")
    auto.add_argument("--max-items", type=int, default=None)
    auto.add_argument(
        "--slots",
        default=",".join(DEFAULT_DAILY_SLOTS),
        help="Comma-separated HH:MM slots in WIB (e.g. 09:00,13:00,19:00)",
    )
    auto.add_argument("--notify", action="store_true")

    lst = sub.add_parser("list-schedule", help="List upcoming scheduled content")
    lst.add_argument("--tenant-id", default=DEFAULT_TENANT_ID)

    due = sub.add_parser("send-due", help="Send Telegram reminders for items due soon")
    due.add_argument("--tenant-id", default=DEFAULT_TENANT_ID)
    due.add_argument("--window-minutes", type=int, default=60)
    due.add_argument("--notify", action="store_true")

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        tenant_ctx = resolve_tenant_context(settings, tenant_id=args.tenant_id)
        if args.command == "auto-schedule":
            slots = tuple(s.strip() for s in args.slots.split(",") if s.strip())
            start_dt = date.fromisoformat(args.start_date) if args.start_date else None
            svcs = _build_services(settings, daily_slots=slots, require_telegram=args.notify)
            result = run_auto_schedule(
                scheduler=svcs["scheduler"],
                notification_service=svcs["notifier"],
                telegram_client=svcs["tg_client"],
                tenant_id=tenant_ctx.tenant_id,
                start_date=start_dt,
                max_items=args.max_items,
                notify=args.notify,
            )
            print(f"[tenant={result['tenant_id']}] {result['summary']}")
        elif args.command == "list-schedule":
            svcs = _build_services(settings, require_telegram=False)
            upcoming = svcs["scheduler"].list_upcoming_schedule()
            print(f"[tenant={tenant_ctx.tenant_id}] {svcs['scheduler'].format_schedule_summary(upcoming)}")
        elif args.command == "send-due":
            svcs = _build_services(settings, require_telegram=args.notify)
            result = run_send_due(
                scheduler=svcs["scheduler"],
                telegram_client=svcs["tg_client"],
                tenant_id=tenant_ctx.tenant_id,
                window_minutes=args.window_minutes,
                notify=args.notify,
            )
            print(
                f"[tenant={result['tenant_id']}] Due={result['due_count']} | Sent={result['sent_count']}"
            )
    except AffiliateAgentError as exc:
        logger.error(
            "phase3_pipeline failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())