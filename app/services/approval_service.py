from app.models.content import ContentItem
from app.models.enums import ContentStatus
from app.services.content_service import ContentService
from app.services.notification_service import NotificationService


class ApprovalService:
    """Coordinates manual human review transitions and optional Telegram notifications."""

    def __init__(
        self,
        *,
        content_service: ContentService,
        notification_service: NotificationService | None = None,
    ) -> None:
        self._content = content_service
        self._notifier = notification_service

    def submit_for_review(
        self,
        content_id: str,
        *,
        actor: str = "system",
        notes: str = "",
    ) -> ContentItem:
        """Move DRAFT content to PENDING_APPROVAL and notify Telegram if configured."""
        updated = self._content.transition_status(
            content_id,
            ContentStatus.PENDING_APPROVAL,
            actor=actor,
            notes=notes,
        )
        if self._notifier is not None:
            self._notifier.send_content_review_request(updated)
        return updated

    def approve_content(
        self,
        content_id: str,
        *,
        actor: str,
        notes: str = "",
    ) -> ContentItem:
        """Manually approve content that is currently PENDING_APPROVAL."""
        return self._content.transition_status(
            content_id,
            ContentStatus.APPROVED,
            actor=actor,
            notes=notes,
        )

    def reject_content(
        self,
        content_id: str,
        *,
        actor: str,
        notes: str = "",
    ) -> ContentItem:
        """Reject content with optional reviewer notes."""
        return self._content.transition_status(
            content_id,
            ContentStatus.REJECTED,
            actor=actor,
            notes=notes,
        )

    def mark_ready_to_publish(
        self,
        content_id: str,
        *,
        actor: str,
        notes: str = "",
    ) -> ContentItem:
        """Mark approved content READY_TO_PUBLISH after affiliate compliance check."""
        return self._content.transition_status(
            content_id,
            ContentStatus.READY_TO_PUBLISH,
            actor=actor,
            notes=notes,
        )
