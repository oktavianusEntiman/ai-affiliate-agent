from typing import Any
from unittest.mock import MagicMock

from app.models.account import AccountProfile
from app.models.content import ContentItem
from app.models.enums import ContentFormat, ContentStatus, Platform
from app.services.account_service import AccountService
from app.services.approval_service import ApprovalService
from app.services.content_service import ContentService
from app.services.telegram_approval_poller import (
    OFFSET_CONFIG_KEY,
    TelegramApprovalPoller,
    parse_callback_action,
)


class _FakeConfigRepo:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def list_all(self, worksheet_name: str) -> list[dict[str, Any]]:
        if worksheet_name == "SYSTEM_CONFIG":
            return list(self.rows.values())
        return []

    def upsert(self, worksheet_name: str, row: dict[str, Any]) -> str:
        if worksheet_name == "SYSTEM_CONFIG":
            self.rows[str(row["config_key"])] = dict(row)
        return "UPSERTED"


def _make_content_and_approval(content_id: str) -> tuple[ContentService, ApprovalService]:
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
    contents = ContentService(account_service=accounts)
    contents.create_draft(
        ContentItem(
            content_id=content_id,
            account_id="ACC-SH-GADGET",
            product_id="PRD-GADGET-01",
            platform=Platform.SHOPEE,
            content_format=ContentFormat.PRODUCT_REVIEW,
            title="Review Mouse Wireless",
            body_text="Mouse ringan Bluetooth 5.1 dengan garansi resmi.",
            affiliate_url="https://s.shopee.co.id/mouse01",
        )
    )
    approval = ApprovalService(content_service=contents)
    approval.submit_for_review(content_id)
    return contents, approval


def test_parse_callback_action() -> None:
    assert parse_callback_action("approve:CNT-001") == ("approve", "CNT-001")
    assert parse_callback_action("reject:CNT-002") == ("reject", "CNT-002")
    assert parse_callback_action("delete:CNT-001") is None
    assert parse_callback_action("approve:INVALID") is None


def test_poll_approves_authorized_and_saves_offset() -> None:
    contents, approval = _make_content_and_approval("CNT-TG-001")
    repo = _FakeConfigRepo()
    mock_tg = MagicMock()
    mock_tg.get_updates.return_value = [
        {
            "update_id": 100,
            "callback_query": {
                "id": "cb-1",
                "data": "approve:CNT-TG-001",
                "from": {"username": "kaisar"},
                "message": {"chat": {"id": 999999}},
            },
        }
    ]

    poller = TelegramApprovalPoller(
        telegram_client=mock_tg,
        approval_service=approval,
        authorized_chat_id="999999",
        repository=repo,  # type: ignore[arg-type]
    )
    stats = poller.poll_once()

    assert stats["approved"] == 1
    assert stats["processed"] == 1
    assert contents.get_content("CNT-TG-001").status == ContentStatus.APPROVED
    assert contents.get_content("CNT-TG-001").approved_by == "telegram:kaisar"
    assert repo.rows[OFFSET_CONFIG_KEY]["config_value"] == "100"
    mock_tg.answer_callback_query.assert_called_once()


def test_poll_ignores_unauthorized_chat_id() -> None:
    contents, approval = _make_content_and_approval("CNT-TG-002")
    mock_tg = MagicMock()
    mock_tg.get_updates.return_value = [
        {
            "update_id": 101,
            "callback_query": {
                "id": "cb-2",
                "data": "approve:CNT-TG-002",
                "from": {"username": "intruder"},
                "message": {"chat": {"id": 111111}},
            },
        }
    ]

    poller = TelegramApprovalPoller(
        telegram_client=mock_tg,
        approval_service=approval,
        authorized_chat_id="999999",
    )
    stats = poller.poll_once()

    assert stats["unauthorized"] == 1
    assert stats["processed"] == 0
    assert contents.get_content("CNT-TG-002").status == ContentStatus.PENDING_APPROVAL
    mock_tg.answer_callback_query.assert_called_once_with(
        "cb-2",
        text="Tidak diizinkan.",
        show_alert=True,
    )
