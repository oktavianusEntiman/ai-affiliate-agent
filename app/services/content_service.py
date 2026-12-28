from app.core.exceptions import ValidationError
from app.models.content import ContentItem
from app.models.enums import ContentStatus
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService
from app.services.audit_service import AuditService
from app.services.content_state import transition_content_status


class ContentService:
    """Manages affiliate content queue lifecycle and human-approval guardrails."""

    def __init__(
        self,
        *,
        account_service: AccountService,
        repository: SheetsRepository | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._accounts = account_service
        self._repository = repository
        self._audit = audit_service or AuditService()
        self._items: dict[str, ContentItem] = {}

    def load_from_repository(self) -> int:
        """Load content queue rows from Google Sheets."""
        if self._repository is None:
            raise ValidationError("SheetsRepository is required to load content queue")
        self._items.clear()
        for row in self._repository.list_all("CONTENT_QUEUE"):
            item = ContentItem.model_validate(row)
            self._items[item.content_id] = item
        return len(self._items)

    def create_draft(self, item: ContentItem, *, actor: str = "system") -> ContentItem:
        """Create a new content draft in DRAFT status."""
        if item.content_id in self._items:
            raise ValidationError(
                f"Duplicate content_id '{item.content_id}'",
                details={"content_id": item.content_id},
            )

        draft = item.model_copy(deep=True)
        draft.status = ContentStatus.DRAFT

        if self._repository is not None:
            self._repository.insert_unique("CONTENT_QUEUE", draft.to_sheet_row())

        self._items[draft.content_id] = draft
        self._audit.record(
            actor=actor,
            action="content_draft_created",
            resource_type="content",
            resource_id=draft.content_id,
            result="SUCCESS",
            metadata={
                "account_id": draft.account_id,
                "product_id": draft.product_id,
                "platform": draft.platform.value,
            },
        )
        return draft.model_copy(deep=True)

    def get_content(self, content_id: str) -> ContentItem:
        if content_id not in self._items:
            raise ValidationError(
                f"Content ID '{content_id}' not found",
                details={"content_id": content_id},
            )
        return self._items[content_id].model_copy(deep=True)

    def list_contents(
        self,
        *,
        status: ContentStatus | None = None,
        account_id: str | None = None,
    ) -> list[ContentItem]:
        items = list(self._items.values())
        if status is not None:
            items = [i for i in items if i.status == status]
        if account_id is not None:
            items = [i for i in items if i.account_id == account_id]
        return [i.model_copy(deep=True) for i in items]

    def transition_status(
        self,
        content_id: str,
        target_status: ContentStatus,
        *,
        actor: str = "manual_reviewer",
        notes: str = "",
    ) -> ContentItem:
        """Transition content status while enforcing affiliate compliance for publish states."""
        current = self.get_content(content_id)

        if target_status in {ContentStatus.READY_TO_PUBLISH, ContentStatus.PUBLISHED}:
            self._accounts.validate_publishing_eligibility(current.account_id)

        updated = transition_content_status(
            current,
            target_status,
            actor=actor,
            notes=notes,
        )

        if self._repository is not None:
            self._repository.upsert("CONTENT_QUEUE", updated.to_sheet_row())

        self._items[updated.content_id] = updated
        self._audit.record(
            actor=actor,
            action="content_status_updated",
            resource_type="content",
            resource_id=updated.content_id,
            result="SUCCESS",
            metadata={
                "from_status": current.status.value,
                "to_status": target_status.value,
                "account_id": updated.account_id,
            },
        )
        return updated.model_copy(deep=True)
