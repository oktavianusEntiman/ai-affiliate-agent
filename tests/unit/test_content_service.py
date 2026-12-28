from typing import Any

import pytest

from app.core.exceptions import ComplianceError, ValidationError
from app.models.account import AccountProfile
from app.models.affiliate import AffiliateProgram
from app.models.content import ContentItem
from app.models.enums import (
    AffiliateRegistrationStatus,
    ContentFormat,
    ContentStatus,
    Platform,
)
from app.services.account_service import AccountService
from app.services.audit_service import AuditService
from app.services.content_service import ContentService


class _FakeContentRepo:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "CONTENT_QUEUE": [],
            "AUDIT_LOG": [],
        }

    def list_all(self, worksheet_name: str) -> list[dict[str, Any]]:
        return list(self.tables.get(worksheet_name, []))

    def insert_unique(self, worksheet_name: str, row: dict[str, Any]) -> None:
        self.tables.setdefault(worksheet_name, []).append(dict(row))

    def upsert(self, worksheet_name: str, row: dict[str, Any]) -> str:
        table = self.tables.setdefault(worksheet_name, [])
        pk = "content_id" if worksheet_name == "CONTENT_QUEUE" else "audit_id"
        for idx, existing in enumerate(table):
            if existing.get(pk) == row.get(pk):
                table[idx] = dict(row)
                return "UPDATED"
        table.append(dict(row))
        return "INSERTED"


def _make_account_service(*, approved: bool) -> AccountService:
    svc = AccountService()
    svc.register_account(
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
        if approved
        else AffiliateRegistrationStatus.NOT_REGISTERED
    )
    svc.register_program(
        AffiliateProgram(
            program_id="PRG-SH-GADGET",
            account_id="ACC-SH-GADGET",
            platform=Platform.SHOPEE,
            registration_status=status,
            approval_status=status,
        )
    )
    return svc


def _sample_content() -> ContentItem:
    return ContentItem(
        content_id="CNT-SH-001",
        account_id="ACC-SH-GADGET",
        product_id="PRD-GADGET-01",
        platform=Platform.SHOPEE,
        content_format=ContentFormat.PRODUCT_REVIEW,
        title="Review Singkat Mouse Wireless 129rb",
        body_text="Mouse ringan dengan Bluetooth 5.1 dan garansi resmi 1 tahun.",
        media_prompt="Flat-lay minimal workspace with white wireless mouse",
        affiliate_url="https://s.shopee.co.id/mouse01",
    )


def test_content_lifecycle_happy_path() -> None:
    repo = _FakeContentRepo()
    audit = AuditService(repository=repo)  # type: ignore[arg-type]
    accounts = _make_account_service(approved=True)
    service = ContentService(
        account_service=accounts,
        repository=repo,  # type: ignore[arg-type]
        audit_service=audit,
    )

    draft = service.create_draft(_sample_content())
    assert draft.status == ContentStatus.DRAFT

    with pytest.raises(ValidationError, match="Duplicate content_id"):
        service.create_draft(_sample_content())

    with pytest.raises(ComplianceError, match="Invalid content status transition"):
        service.transition_status("CNT-SH-001", ContentStatus.READY_TO_PUBLISH)

    pending = service.transition_status("CNT-SH-001", ContentStatus.PENDING_APPROVAL)
    assert pending.status == ContentStatus.PENDING_APPROVAL

    approved = service.transition_status(
        "CNT-SH-001",
        ContentStatus.APPROVED,
        actor="kaisar",
        notes="OK sesuai klaim produk",
    )
    assert approved.approved_by == "kaisar"
    assert approved.approved_at != ""

    ready = service.transition_status("CNT-SH-001", ContentStatus.READY_TO_PUBLISH)
    assert ready.status == ContentStatus.READY_TO_PUBLISH

    published = service.transition_status("CNT-SH-001", ContentStatus.PUBLISHED, actor="kaisar")
    assert published.status == ContentStatus.PUBLISHED
    assert len(service.list_contents(status=ContentStatus.PUBLISHED)) == 1
    assert len(repo.tables["CONTENT_QUEUE"]) == 1


def test_unapproved_account_blocked_from_ready_to_publish() -> None:
    accounts = _make_account_service(approved=False)
    service = ContentService(account_service=accounts)

    service.create_draft(_sample_content())
    service.transition_status("CNT-SH-001", ContentStatus.PENDING_APPROVAL)
    service.transition_status("CNT-SH-001", ContentStatus.APPROVED, actor="kaisar")

    with pytest.raises(ComplianceError, match="not eligible"):
        service.transition_status("CNT-SH-001", ContentStatus.READY_TO_PUBLISH)
