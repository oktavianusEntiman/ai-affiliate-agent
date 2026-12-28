import argparse

from app.core.config import get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.models.enums import AffiliateRegistrationStatus
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService
from app.services.audit_service import AuditService


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Manage ai-affiliate-agent accounts & affiliate statuses"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed", help="Seed 6 default accounts if Google Sheets tabs are empty")
    sub.add_parser("list", help="List all accounts and affiliate statuses from Google Sheets")

    upd = sub.add_parser("update-status", help="Transition an account's affiliate status")
    upd.add_argument("--account-id", required=True)
    upd.add_argument(
        "--status",
        required=True,
        choices=[s.value for s in AffiliateRegistrationStatus],
    )
    upd.add_argument("--notes", default="")
    upd.add_argument("--registration-date", default=None)

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        settings.validate_required_secrets(require_google=True)
        client = GoogleSheetsClient(settings)
        client.initialize_worksheets()
        repo = SheetsRepository(client)
        audit = AuditService(repository=repo, log_level=settings.log_level)
        service = AccountService(repository=repo, audit_service=audit)

        if args.command == "seed":
            seeded = service.seed_default_accounts_if_empty(actor="manual_cli")
            print("Seeded 6 default accounts." if seeded else "Accounts already exist; skipped seed.")
        elif args.command == "list":
            service.load_from_repository()
            for prg in service.list_programs():
                print(
                    f"{prg.account_id:15} | {prg.platform.value:10} | "
                    f"{prg.registration_status.value:14} | link={prg.affiliate_link_status}"
                )
        elif args.command == "update-status":
            service.load_from_repository()
            updated = service.update_affiliate_status(
                args.account_id,
                AffiliateRegistrationStatus(args.status),
                notes=args.notes,
                registration_date=args.registration_date,
                actor="manual_cli",
            )
            print(
                f"Updated {updated.account_id}: {updated.registration_status.value} "
                f"(link={updated.affiliate_link_status})"
            )
    except AffiliateAgentError as exc:
        logger.error(
            "account_cli failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
