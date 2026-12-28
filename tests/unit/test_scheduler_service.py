from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.models.account import AccountProfile
from app.models.content import ContentItem
from app.models.enums import ContentFormat, ContentStatus, Platform
from app.services.account_service import AccountService
from app.services.content_service import ContentService
from app.services.scheduler_service import SchedulerService

WIB = ZoneInfo("Asia/Jakarta")


def _make_content_service() -> ContentService:
    acc_svc = AccountService()
    acc_svc.register_account(
        AccountProfile(
            account_id="ACC-SH-GADGET",
            account_name="Shopee Gadget ID",
            platform=Platform.SHOPEE,
            niche_id="gadget",
            niche_name="Gadget",
        )
    )
    return ContentService(account_service=acc_svc)


def _make_item(
    content_id: str,
    *,
    scheduled_at: str = "",
) -> ContentItem:
    return ContentItem(
        content_id=content_id,
        account_id="ACC-SH-GADGET",
        product_id="PRD-TEST-01",
        platform=Platform.SHOPEE,
        content_format=ContentFormat.PRODUCT_REVIEW,
        title=f"Judul {content_id}",
        body_text="Isi konten afiliasi ramah dan informatif untuk pengujian.",
        affiliate_url="https://s.shopee.co.id/test01",
        status=ContentStatus.DRAFT,
        scheduled_at=scheduled_at,
    )


def _approve(content_svc: ContentService, content_id: str) -> None:
    content_svc.transition_status(content_id, ContentStatus.PENDING_APPROVAL)
    content_svc.transition_status(content_id, ContentStatus.APPROVED)


def test_auto_schedule_assigns_non_overlapping_slots_and_rolls_day() -> None:
    content_svc = _make_content_service()
    # DRAFT & already scheduled items must be skipped
    content_svc.create_draft(_make_item("CNT-DRAFT-1"))
    content_svc.create_draft(
        _make_item("CNT-DONE-1", scheduled_at="2026-12-29T09:00:00+07:00")
    )
    _approve(content_svc, "CNT-DONE-1")

    # Two unscheduled APPROVED items
    content_svc.create_draft(_make_item("CNT-APP-1"))
    _approve(content_svc, "CNT-APP-1")
    content_svc.create_draft(_make_item("CNT-APP-2"))
    _approve(content_svc, "CNT-APP-2")

    scheduler = SchedulerService(
        content_service=content_svc,
        daily_slots=("09:00", "19:00"),
    )
    assignments = scheduler.auto_schedule_approved(
        start_date=date(2026, 12, 29),
        now_override=datetime(2026, 12, 28, 12, 0, tzinfo=WIB),
    )

    assert [a.content_id for a in assignments] == ["CNT-APP-1", "CNT-APP-2"]
    assert assignments[0].scheduled_at == "2026-12-29T19:00:00+07:00"
    assert assignments[1].scheduled_at == "2026-12-30T09:00:00+07:00"


def test_format_schedule_summary_empty_and_populated() -> None:
    content_svc = _make_content_service()
    scheduler = SchedulerService(content_service=content_svc)
    assert "Belum ada jadwal" in scheduler.format_schedule_summary([])

    content_svc.create_draft(_make_item("CNT-APP-3"))
    _approve(content_svc, "CNT-APP-3")
    assignments = scheduler.auto_schedule_approved(
        start_date=date(2026, 12, 29),
        now_override=datetime(2026, 12, 28, 12, 0, tzinfo=WIB),
    )
    text = scheduler.format_schedule_summary(assignments)
    assert "CNT-APP-3" in text
    assert "2026-12-29 09:00 WIB" in text
