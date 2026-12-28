import argparse
from typing import Any

from app.core.config import Settings, get_settings
from app.core.exceptions import AffiliateAgentError, ValidationError
from app.core.logging import configure_logging
from app.integrations.gemini.client import GeminiClient
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.integrations.telegram.client import TelegramClient
from app.models.content import ContentItem
from app.models.enums import ContentFormat, ContentStatus
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService
from app.services.approval_service import ApprovalService
from app.services.audit_service import AuditService
from app.services.content_service import ContentService
from app.services.draft_generator import DraftGeneratorService
from app.services.notification_service import NotificationService
from app.services.product_service import ProductService
from app.services.telegram_approval_poller import TelegramApprovalPoller


def generate_draft_for_product(
    *,
    account_id: str,
    product_id: str,
    content_format: ContentFormat,
    submit_for_review: bool,
    account_service: AccountService,
    product_service: ProductService,
    content_service: ContentService,
    gemini_client: GeminiClient,
    notification_service: NotificationService | None = None,
    actor: str = "phase1_pipeline",
) -> ContentItem:
    """Validate account/product, generate a Gemini draft, and optionally send for review."""
    account = account_service.get_account(account_id)
    products = [
        p for p in product_service.list_products(active_only=True) if p.product_id == product_id
    ]
    if not products:
        raise ValidationError(
            f"Active product '{product_id}' not found in PRODUCT_CATALOG",
            details={"product_id": product_id},
        )
    product = products[0]
    if product.platform != account.platform:
        raise ValidationError(
            f"Product platform '{product.platform.value}' does not match account platform "
            f"'{account.platform.value}'",
            details={
                "account_id": account_id,
                "product_id": product_id,
            },
        )

    generator = DraftGeneratorService(
        gemini_client=gemini_client,
        content_service=content_service,
    )
    draft = generator.generate_and_save_draft(
        account_id=account_id,
        product=product,
        content_format=content_format,
        actor=actor,
    )

    if submit_for_review:
        approval = ApprovalService(
            content_service=content_service,
            notification_service=notification_service,
        )
        return approval.submit_for_review(draft.content_id, actor=actor)
    return draft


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

    product_service = ProductService(repository=repo, audit_service=audit)
    product_service.load_from_repository()

    content_service = ContentService(
        account_service=account_service,
        repository=repo,
        audit_service=audit,
    )
    content_service.load_from_repository()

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
        "accounts": account_service,
        "products": product_service,
        "contents": content_service,
        "tg_client": tg_client,
        "notifier": notifier,
        "approval": approval_service,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="ai-affiliate-agent Phase 1 content pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate-draft", help="Generate Indonesian affiliate draft via Gemini")
    gen.add_argument("--account-id", required=True)
    gen.add_argument("--product-id", required=True)
    gen.add_argument(
        "--format",
        default=ContentFormat.PRODUCT_REVIEW.value,
        choices=[f.value for f in ContentFormat],
    )
    gen.add_argument("--submit-for-review", action="store_true")

    app_cmd = sub.add_parser("approve", help="Approve a PENDING_APPROVAL content item")
    app_cmd.add_argument("--content-id", required=True)
    app_cmd.add_argument("--actor", default="manual_reviewer")
    app_cmd.add_argument("--notes", default="")

    rej_cmd = sub.add_parser("reject", help="Reject a content item")
    rej_cmd.add_argument("--content-id", required=True)
    rej_cmd.add_argument("--actor", default="manual_reviewer")
    rej_cmd.add_argument("--notes", default="")

    rdy_cmd = sub.add_parser("mark-ready", help="Mark APPROVED content READY_TO_PUBLISH")
    rdy_cmd.add_argument("--content-id", required=True)
    rdy_cmd.add_argument("--actor", default="manual_reviewer")
    rdy_cmd.add_argument("--notes", default="")

    sub.add_parser("poll-approvals", help="Poll Telegram inline Approve/Reject button clicks")

    lst = sub.add_parser("list", help="List content queue items")
    lst.add_argument("--status", default=None, choices=[s.value for s in ContentStatus])
    lst.add_argument("--account-id", default=None)

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        if args.command == "generate-draft":
            settings.validate_required_secrets(require_gemini=True)
            svcs = _build_services(settings, require_telegram=args.submit_for_review)
            gemini = GeminiClient(settings)
            item = generate_draft_for_product(
                account_id=args.account_id,
                product_id=args.product_id,
                content_format=ContentFormat(args.format),
                submit_for_review=args.submit_for_review,
                account_service=svcs["accounts"],
                product_service=svcs["products"],
                content_service=svcs["contents"],
                gemini_client=gemini,
                notification_service=svcs["notifier"],
            )
            print(f"Created {item.content_id} | status={item.status.value} | title={item.title}")
        elif args.command == "approve":
            svcs = _build_services(settings)
            updated = svcs["approval"].approve_content(
                args.content_id, actor=args.actor, notes=args.notes
            )
            print(f"Approved {updated.content_id} (by={updated.approved_by})")
        elif args.command == "reject":
            svcs = _build_services(settings)
            updated = svcs["approval"].reject_content(
                args.content_id, actor=args.actor, notes=args.notes
            )
            print(f"Rejected {updated.content_id}")
        elif args.command == "mark-ready":
            svcs = _build_services(settings)
            updated = svcs["approval"].mark_ready_to_publish(
                args.content_id, actor=args.actor, notes=args.notes
            )
            print(f"Ready to publish: {updated.content_id}")
        elif args.command == "poll-approvals":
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
        elif args.command == "list":
            svcs = _build_services(settings)
            status_filter = ContentStatus(args.status) if args.status else None
            for item in svcs["contents"].list_contents(
                status=status_filter,
                account_id=args.account_id,
            ):
                print(
                    f"{item.content_id:12} | {item.account_id:14} | "
                    f"{item.status.value:16} | {item.title}"
                )
    except AffiliateAgentError as exc:
        logger.error(
            "phase1_pipeline failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
