import argparse
from typing import Any

from app.core.config import Settings, get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.integrations.telegram.client import TelegramClient
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService
from app.services.analytics_service import AnalyticsService, PerformanceReport
from app.services.approval_service import ApprovalService
from app.services.audit_service import AuditService
from app.services.content_service import ContentService
from app.services.metrics_service import MetricsService
from app.services.notification_service import NotificationService
from app.services.telegram_approval_poller import TelegramApprovalPoller


def run_performance_report(
    *,
    analytics_service: AnalyticsService,
    notification_service: NotificationService | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    days: int | None = 7,
    top_n: int = 3,
    notify: bool = False,
) -> PerformanceReport:
    """Build a performance report and optionally send it to Telegram."""
    report = analytics_service.build_report(
        start_date=start_date,
        end_date=end_date,
        days=days,
        top_n=top_n,
    )
    if notify and notification_service is not None:
        notification_service.send_performance_report(report)
    return report


def run_poll_and_report(
    *,
    poller: TelegramApprovalPoller,
    analytics_service: AnalyticsService,
    notification_service: NotificationService | None = None,
    days: int = 7,
    top_n: int = 3,
    notify: bool = False,
) -> dict[str, Any]:
    """Poll Telegram inline approvals first, then generate (and optionally send) a report."""
    poll_stats = poller.poll_once()
    report = run_performance_report(
        analytics_service=analytics_service,
        notification_service=notification_service,
        days=days,
        top_n=top_n,
        notify=notify,
    )
    return {
        "poll_stats": poll_stats,
        "report": report,
    }


def _print_report(report: PerformanceReport) -> None:
    print(f"Periode: {report.period_label} | Entri: {report.entries_count}")
    print(
        f"Views={report.total_views:,} | Clicks={report.total_clicks:,} "
        f"(CTR {report.avg_ctr * 100:.2f}%) | Orders={report.total_orders:,} "
        f"(CVR {report.avg_cvr * 100:.2f}%) | Komisi=Rp{report.total_commission_idr:,}"
    )
    for rec in report.recommendations:
        print(f"- {rec}")


def _build_services(
    settings: Settings,
    *,
    require_telegram: bool = False,
) -> dict[str, Any]:
    settings.validate_required_secrets(require_google=True, require_telegram=require_telegram)
    sheets_client = GoogleSheetsClient(settings)
    sheets_client.initialize_worksheets()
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

    metrics_service = MetricsService(repository=repo, audit_service=audit)
    metrics_service.load_from_repository()
    analytics_service = AnalyticsService(metrics_service)

    tg_client: TelegramClient | None = None
    notifier: NotificationService | None = None
    if settings.telegram_bot_token and settings.telegram_chat_id:
        tg_client = TelegramClient(settings)
        notifier = NotificationService(tg_client, log_level=settings.log_level)

    approval_service = ApprovalService(
        content_service=content_service,
        notification_service=notifier,
    )
    return {
        "repo": repo,
        "analytics": analytics_service,
        "tg_client": tg_client,
        "notifier": notifier,
        "approval": approval_service,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="ai-affiliate-agent Phase 2 ops pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("poll-approvals", help="Poll Telegram inline Approve/Reject button clicks")

    rep = sub.add_parser("performance-report", help="Build and optionally send performance report")
    rep.add_argument("--days", type=int, default=7)
    rep.add_argument("--start-date", default=None)
    rep.add_argument("--end-date", default=None)
    rep.add_argument("--top-n", type=int, default=3)
    rep.add_argument("--notify", action="store_true")

    both = sub.add_parser("poll-and-report", help="Poll Telegram approvals then build report")
    both.add_argument("--days", type=int, default=7)
    both.add_argument("--top-n", type=int, default=3)
    both.add_argument("--notify", action="store_true")

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        if args.command == "poll-approvals":
            svcs = _build_services(settings, require_telegram=True)
            assert settings.telegram_chat_id is not None
            poller = TelegramApprovalPoller(
                telegram_client=svcs["tg_client"],
                approval_service=svcs["approval"],
                authorized_chat_id=settings.telegram_chat_id,
                repository=svcs["repo"],
                log_level=settings.log_level,
            )
            stats = poller.poll_once()
            print(f"Approval poll completed: {stats}")
        elif args.command == "performance-report":
            svcs = _build_services(settings, require_telegram=args.notify)
            report = run_performance_report(
                analytics_service=svcs["analytics"],
                notification_service=svcs["notifier"],
                start_date=args.start_date,
                end_date=args.end_date,
                days=None if (args.start_date or args.end_date) else args.days,
                top_n=args.top_n,
                notify=args.notify,
            )
            _print_report(report)
        elif args.command == "poll-and-report":
            svcs = _build_services(settings, require_telegram=True)
            assert settings.telegram_chat_id is not None
            poller = TelegramApprovalPoller(
                telegram_client=svcs["tg_client"],
                approval_service=svcs["approval"],
                authorized_chat_id=settings.telegram_chat_id,
                repository=svcs["repo"],
                log_level=settings.log_level,
            )
            result = run_poll_and_report(
                poller=poller,
                analytics_service=svcs["analytics"],
                notification_service=svcs["notifier"],
                days=args.days,
                top_n=args.top_n,
                notify=args.notify,
            )
            print(f"Approval poll completed: {result['poll_stats']}")
            _print_report(result["report"])
    except AffiliateAgentError as exc:
        logger.error(
            "phase2_pipeline failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
