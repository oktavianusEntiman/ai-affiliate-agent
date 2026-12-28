import argparse
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.models.enums import Platform
from app.models.metrics import ContentMetric
from app.repositories.sheets_repository import SheetsRepository
from app.services.audit_service import AuditService
from app.services.metrics_service import MetricsService


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage manual/CSV affiliate content metrics")
    sub = parser.add_subparsers(dest="command", required=True)

    add_cmd = sub.add_parser("add", help="Record a single metric entry manually")
    add_cmd.add_argument("--metric-id", required=True)
    add_cmd.add_argument("--content-id", required=True)
    add_cmd.add_argument("--account-id", required=True)
    add_cmd.add_argument("--product-id", required=True)
    add_cmd.add_argument("--platform", required=True, choices=[p.value for p in Platform])
    add_cmd.add_argument("--date", required=True, help="YYYY-MM-DD")
    add_cmd.add_argument("--views", type=int, default=0)
    add_cmd.add_argument("--clicks", type=int, default=0)
    add_cmd.add_argument("--orders", type=int, default=0)
    add_cmd.add_argument("--commission-idr", type=int, default=0)
    add_cmd.add_argument("--notes", default="")

    csv_cmd = sub.add_parser("import-csv", help="Import metrics from a local CSV file")
    csv_cmd.add_argument("--file", required=True, type=Path)

    list_cmd = sub.add_parser("list", help="List recorded metrics from Google Sheets")
    list_cmd.add_argument("--account-id", default=None)
    list_cmd.add_argument("--platform", default=None, choices=[p.value for p in Platform])
    list_cmd.add_argument("--start-date", default=None)
    list_cmd.add_argument("--end-date", default=None)

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        settings.validate_required_secrets(require_google=True)
        client = GoogleSheetsClient(settings)
        client.initialize_worksheets()
        repo = SheetsRepository(client)
        audit = AuditService(repository=repo, log_level=settings.log_level)
        service = MetricsService(repository=repo, audit_service=audit)
        service.load_from_repository()

        if args.command == "add":
            item = ContentMetric(
                metric_id=args.metric_id,
                content_id=args.content_id,
                account_id=args.account_id,
                product_id=args.product_id,
                platform=Platform(args.platform),
                metric_date=args.date,
                views=args.views,
                clicks=args.clicks,
                orders=args.orders,
                commission_idr=args.commission_idr,
                source_type="MANUAL",
                notes=args.notes,
            )
            service.record_metric(item, actor="manual_cli")
            print(f"Recorded metric {item.metric_id} ({item.metric_date})")
        elif args.command == "import-csv":
            summary = service.import_csv(args.file, actor="manual_cli")
            print(
                f"Imported: {summary['imported']}, "
                f"Skipped duplicates: {summary['skipped_duplicates']}"
            )
        elif args.command == "list":
            platform = Platform(args.platform) if args.platform else None
            rows = service.list_metrics(
                account_id=args.account_id,
                platform=platform,
                start_date=args.start_date,
                end_date=args.end_date,
            )
            for m in rows:
                print(
                    f"{m.metric_id:12} | {m.metric_date} | {m.account_id:14} | "
                    f"v={m.views:>6} c={m.clicks:>5} o={m.orders:>4} | "
                    f"Rp{m.commission_idr:>9,} | CTR={m.ctr * 100:5.2f}% CVR={m.cvr * 100:5.2f}%"
                )
    except AffiliateAgentError as exc:
        logger.error(
            "metrics_cli failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
