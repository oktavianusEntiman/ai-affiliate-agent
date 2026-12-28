from typing import Final

from app.core.exceptions import ComplianceError
from app.core.timezone import now_jakarta_iso
from app.models.content import ContentItem
from app.models.enums import ContentStatus

ALLOWED_CONTENT_TRANSITIONS: Final[dict[ContentStatus, frozenset[ContentStatus]]] = {
    ContentStatus.DRAFT: frozenset({ContentStatus.PENDING_APPROVAL, ContentStatus.REJECTED}),
    ContentStatus.PENDING_APPROVAL: frozenset({ContentStatus.APPROVED, ContentStatus.REJECTED}),
    ContentStatus.APPROVED: frozenset({ContentStatus.READY_TO_PUBLISH, ContentStatus.REJECTED}),
    ContentStatus.REJECTED: frozenset({ContentStatus.DRAFT}),
    ContentStatus.READY_TO_PUBLISH: frozenset({ContentStatus.PUBLISHED}),
    ContentStatus.PUBLISHED: frozenset(),
}


def can_transition_content(current: ContentStatus, target: ContentStatus) -> bool:
    """Return True if moving content from current to target status is allowed."""
    if current == target:
        return True
    return target in ALLOWED_CONTENT_TRANSITIONS.get(current, frozenset())


def transition_content_status(
    item: ContentItem,
    target_status: ContentStatus,
    *,
    actor: str = "manual_reviewer",
    notes: str = "",
) -> ContentItem:
    """Return a new ContentItem after validating status transition."""
    current = item.status
    if not can_transition_content(current, target_status):
        allowed = sorted(s.value for s in ALLOWED_CONTENT_TRANSITIONS.get(current, frozenset()))
        raise ComplianceError(
            f"Invalid content status transition: {current.value} -> {target_status.value}",
            details={
                "content_id": item.content_id,
                "current_status": current.value,
                "target_status": target_status.value,
                "allowed_targets": allowed,
            },
        )

    now_iso = now_jakarta_iso()
    updated = item.model_copy(deep=True)
    updated.status = target_status
    updated.updated_at = now_iso

    if target_status == ContentStatus.APPROVED:
        updated.approved_by = actor
        updated.approved_at = now_iso

    if notes:
        updated.notes = notes

    return updated
