import json
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import ComplianceError, ValidationError
from app.integrations.gemini.client import GeminiClient
from app.models.account import AccountProfile
from app.models.affiliate import AffiliateProgram
from app.models.content import ContentItem
from app.models.enums import (
    AffiliateRegistrationStatus,
    ContentFormat,
    ContentStatus,
    Platform,
)
from app.models.product import ProductItem
from app.pipelines.phase1_pipeline import generate_draft_for_product
from app.services.account_service import AccountService
from app.services.approval_service import ApprovalService
from app.services.content_service import ContentService
from app.services.notification_service import NotificationService
from app.services.product_service import ProductService


def _setup_services(*, affiliate_approved: bool) -> tuple[
    AccountService,
    ProductService,
    ContentService,
    ApprovalService,
    MagicMock,
]:
    accounts = AccountService()
    accounts.register_account(
        AccountProfile(
            account_id="ACC-SH-GADGET",
            account_name="Shopee Gadget ID",
            platform=Platform.SHOPEE,
            niche_id="gadget",
            niche_name="Gadget",
        )
    )
    status = (
        AffiliateRegistrationStatus.APPROVED
        if affiliate_approved
        else AffiliateRegistrationStatus.NOT_REGISTERED
    )
    accounts.register_program(
        AffiliateProgram(
            program_id="PRG-SH-GADGET",
            account_id="ACC-SH-GADGET",
            platform=Platform.SHOPEE,
            registration_status=status,
            approval_status=status,
        )
    )

    products = ProductService()
    products.add_product(
        ProductItem(
            product_id="PRD-GADGET-01",
            niche_id="gadget",
            platform=Platform.SHOPEE,
            product_name="Mouse Wireless Ringan",
            category="Aksesoris",
            price_idr=129000,
            affiliate_url="https://s.shopee.co.id/mouse01",
            verified_claims=["Bluetooth 5.1", "Garansi resmi 1 tahun"],
        )
    )

    contents = ContentService(account_service=accounts)
    mock_tg = MagicMock()
    notifier = NotificationService(mock_tg)
    approval = ApprovalService(content_service=contents, notification_service=notifier)
    return accounts, products, contents, approval, mock_tg


def _draft_item() -> ContentItem:
    return ContentItem(
        content_id="CNT-APP-001",
        account_id="ACC-SH-GADGET",
        product_id="PRD-GADGET-01",
        platform=Platform.SHOPEE,
        content_format=ContentFormat.PRODUCT_REVIEW,
        title="Review Mouse Wireless",
        body_text="Mouse ringan Bluetooth 5.1 dengan garansi resmi 1 tahun.",
        media_prompt="Flat-lay minimal workspace",
        affiliate_url="https://s.shopee.co.id/mouse01",
    )


def test_submit_approve_and_ready_flow() -> None:
    _, _, contents, approval, mock_tg = _setup_services(affiliate_approved=True)
    contents.create_draft(_draft_item())

    pending = approval.submit_for_review("CNT-APP-001", actor="pipeline")
    assert pending.status == ContentStatus.PENDING_APPROVAL
    mock_tg.send_message.assert_called_once()

    approved = approval.approve_content("CNT-APP-001", actor="kaisar", notes="Sesuai klaim")
    assert approved.status == ContentStatus.APPROVED
    assert approved.approved_by == "kaisar"

    ready = approval.mark_ready_to_publish("CNT-APP-001", actor="kaisar")
    assert ready.status == ContentStatus.READY_TO_PUBLISH


def test_mark_ready_blocked_when_account_not_approved() -> None:
    _, _, contents, approval, _ = _setup_services(affiliate_approved=False)
    contents.create_draft(_draft_item())
    approval.submit_for_review("CNT-APP-001")
    approval.approve_content("CNT-APP-001", actor="kaisar")

    with pytest.raises(ComplianceError, match="not eligible"):
        approval.mark_ready_to_publish("CNT-APP-001", actor="kaisar")


def test_reject_content_flow() -> None:
    _, _, contents, approval, _ = _setup_services(affiliate_approved=True)
    contents.create_draft(_draft_item())
    approval.submit_for_review("CNT-APP-001")
    rejected = approval.reject_content("CNT-APP-001", actor="kaisar", notes="Perlu revisi judul")
    assert rejected.status == ContentStatus.REJECTED


def test_phase1_generate_draft_and_submit_end_to_end() -> None:
    accounts, products, contents, _, mock_tg = _setup_services(affiliate_approved=True)
    notifier = NotificationService(mock_tg)
    fake_gemini = MagicMock(spec=GeminiClient)
    fake_gemini.generate_json.return_value = json.dumps(
        {
            "title": "Mouse Wireless Rp129rb Ringan",
            "body_text": "Hadir dengan Bluetooth 5.1 dan garansi resmi 1 tahun.",
            "media_prompt": "Clean white desk with wireless mouse",
        }
    )

    result = generate_draft_for_product(
        account_id="ACC-SH-GADGET",
        product_id="PRD-GADGET-01",
        content_format=ContentFormat.PRODUCT_REVIEW,
        submit_for_review=True,
        account_service=accounts,
        product_service=products,
        content_service=contents,
        gemini_client=fake_gemini,
        notification_service=notifier,
    )
    assert result.status == ContentStatus.PENDING_APPROVAL
    mock_tg.send_message.assert_called_once()

    with pytest.raises(ValidationError, match="not found"):
        generate_draft_for_product(
            account_id="ACC-SH-GADGET",
            product_id="PRD-MISSING",
            content_format=ContentFormat.PRODUCT_REVIEW,
            submit_for_review=False,
            account_service=accounts,
            product_service=products,
            content_service=contents,
            gemini_client=fake_gemini,
        )
