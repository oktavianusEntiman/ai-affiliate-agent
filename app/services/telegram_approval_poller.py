from typing import Any

from app.core.exceptions import AffiliateAgentError, NotificationError
from app.core.logging import configure_logging
from app.core.timezone import now_jakarta_iso
from app.integrations.telegram.client import TelegramClient
from app.repositories.sheets_repository import SheetsRepository
from app.services.approval_service import ApprovalService

OFFSET_CONFIG_KEY = "telegram_last_update_id"


def parse_callback_action(data: str) -> tuple[str, str] | None:
    """Parse 'approve:<content_id>' or 'reject:<content_id>' callback payload."""
    if ":" not in data:
        return None
    action, content_id = data.split(":", 1)
    action = action.strip().lower()
    content_id = content_id.strip()
    if action not in {"approve", "reject"} or not content_id.startswith("CNT-"):
        return None
    return action, content_id


class TelegramApprovalPoller:
    """Polls Telegram callback queries to apply authorized manual Approve/Reject actions."""

    def __init__(
        self,
        *,
        telegram_client: TelegramClient,
        approval_service: ApprovalService,
        authorized_chat_id: str,
        repository: SheetsRepository | None = None,
        log_level: str = "INFO",
    ) -> None:
        self._tg = telegram_client
        self._approval = approval_service
        self._authorized_chat_id = str(authorized_chat_id).strip()
        self._repository = repository
        self._logger = configure_logging(log_level)

    def _safe_answer_callback(
        self,
        callback_id: str,
        *,
        text: str,
        show_alert: bool = False,
    ) -> None:
        """Best-effort callback acknowledgement; expired queries on ephemeral runners are ignored."""
        if not callback_id:
            return
        try:
            self._tg.answer_callback_query(
                callback_id,
                text=text,
                show_alert=show_alert,
            )
        except NotificationError as exc:
            self._logger.warning(
                "Could not answer Telegram callback_query (may be expired)",
                extra={"extra_fields": {"callback_id": callback_id, "message": exc.message}},
            )

    def _load_last_offset(self) -> int | None:
        if self._repository is None:
            return None
        for row in self._repository.list_all("SYSTEM_CONFIG"):
            if str(row.get("config_key", "")) == OFFSET_CONFIG_KEY:
                raw_val = str(row.get("config_value", "")).strip()
                if raw_val.isdigit():
                    return int(raw_val) + 1
        return None

    def _save_last_update_id(self, update_id: int) -> None:
        if self._repository is None:
            return
        self._repository.upsert(
            "SYSTEM_CONFIG",
            {
                "config_key": OFFSET_CONFIG_KEY,
                "config_value": str(update_id),
                "description": "Last processed Telegram update_id for approval polling",
                "updated_at": now_jakarta_iso(),
            },
        )

    def poll_once(self) -> dict[str, int]:
        """Fetch pending Telegram callback_query updates once and process authorized clicks."""
        offset = self._load_last_offset()
        updates = self._tg.get_updates(
            offset=offset,
            timeout=0,
            allowed_updates=["callback_query"],
        )

        stats: dict[str, int] = {
            "processed": 0,
            "approved": 0,
            "rejected": 0,
            "ignored": 0,
            "unauthorized": 0,
            "errors": 0,
        }
        highest_update_id: int | None = None

        for update in updates:
            raw_update_id = update.get("update_id")
            if isinstance(raw_update_id, int):
                highest_update_id = (
                    raw_update_id
                    if highest_update_id is None
                    else max(highest_update_id, raw_update_id)
                )

            callback: dict[str, Any] | None = update.get("callback_query")
            if not callback:
                stats["ignored"] += 1
                continue

            callback_id = str(callback.get("id", ""))
            message = callback.get("message") or {}
            chat_id = str((message.get("chat") or {}).get("id", "")).strip()

            if chat_id != self._authorized_chat_id:
                stats["unauthorized"] += 1
                self._logger.warning(
                    "Ignored unauthorized Telegram callback_query",
                    extra={"extra_fields": {"chat_id": chat_id}},
                )
                self._safe_answer_callback(
                    callback_id,
                    text="Tidak diizinkan.",
                    show_alert=True,
                )
                continue

            parsed = parse_callback_action(str(callback.get("data", "")))
            if parsed is None:
                stats["ignored"] += 1
                continue

            action, content_id = parsed
            user_info = callback.get("from") or {}
            actor = f"telegram:{user_info.get('username') or user_info.get('id') or 'reviewer'}"

            try:
                if action == "approve":
                    self._approval.approve_content(
                        content_id,
                        actor=actor,
                        notes="Approved via Telegram inline button",
                    )
                    stats["approved"] += 1
                    stats["processed"] += 1
                    answer_text = f"{content_id} APPROVED"
                else:
                    self._approval.reject_content(
                        content_id,
                        actor=actor,
                        notes="Rejected via Telegram inline button",
                    )
                    stats["rejected"] += 1
                    stats["processed"] += 1
                    answer_text = f"{content_id} REJECTED"
            except AffiliateAgentError as exc:
                stats["errors"] += 1
                self._logger.error(
                    "Failed to apply Telegram approval action",
                    extra={
                        "extra_fields": {
                            "content_id": content_id,
                            "action": action,
                            "error_code": exc.error_code,
                        }
                    },
                )
                self._safe_answer_callback(
                    callback_id,
                    text=f"Gagal: {exc.error_code}",
                    show_alert=True,
                )
            else:
                self._safe_answer_callback(callback_id, text=answer_text)

        if highest_update_id is not None:
            self._save_last_update_id(highest_update_id)

        return stats
