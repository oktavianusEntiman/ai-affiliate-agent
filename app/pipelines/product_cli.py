import argparse
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.models.enums import Platform, ProductSourceType
from app.models.product import ProductItem
from app.repositories.sheets_repository import SheetsRepository
from app.services.audit_service import AuditService
from app.services.product_service import ProductService


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage manual/CSV affiliate product catalog")
    sub = parser.add_subparsers(dest="command", required=True)

    add_cmd = sub.add_parser("add", help="Add a single product manually")
    add_cmd.add_argument("--product-id", required=True)
    add_cmd.add_argument("--niche-id", required=True)
    add_cmd.add_argument("--platform", required=True, choices=[p.value for p in Platform])
    add_cmd.add_argument("--name", required=True)
    add_cmd.add_argument("--category", default="")
    add_cmd.add_argument("--price-idr", required=True, type=int)
    add_cmd.add_argument("--affiliate-url", required=True)
    add_cmd.add_argument(
        "--verified-claims",
        default="",
        help="Semicolon-separated verified factual claims",
    )

    csv_cmd = sub.add_parser("import-csv", help="Import products from a local CSV file")
    csv_cmd.add_argument("--file", required=True, type=Path)

    list_cmd = sub.add_parser("list", help="List products from Google Sheets")
    list_cmd.add_argument("--niche-id", default=None)
    list_cmd.add_argument("--platform", default=None, choices=[p.value for p in Platform])

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        settings.validate_required_secrets(require_google=True)
        client = GoogleSheetsClient(settings)
        client.initialize_worksheets()
        repo = SheetsRepository(client)
        audit = AuditService(repository=repo, log_level=settings.log_level)
        service = ProductService(repository=repo, audit_service=audit)
        service.load_from_repository()

        if args.command == "add":
            item = ProductItem(
                product_id=args.product_id,
                niche_id=args.niche_id,
                platform=Platform(args.platform),
                product_name=args.name,
                category=args.category,
                price_idr=args.price_idr,
                affiliate_url=args.affiliate_url,
                source_type=ProductSourceType.MANUAL,
                verified_claims=args.verified_claims,
            )
            service.add_product(item, actor="manual_cli")
            print(f"Added product {item.product_id} ({item.product_name})")
        elif args.command == "import-csv":
            summary = service.import_csv(args.file, actor="manual_cli")
            print(
                f"Imported: {summary['imported']}, "
                f"Skipped duplicates: {summary['skipped_duplicates']}"
            )
        elif args.command == "list":
            platform = Platform(args.platform) if args.platform else None
            for p in service.list_products(niche_id=args.niche_id, platform=platform):
                print(
                    f"{p.product_id:14} | {p.platform.value:9} | {p.niche_id:12} | "
                    f"Rp{p.price_idr:>10,} | {p.product_name}"
                )
    except AffiliateAgentError as exc:
        logger.error(
            "product_cli failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
