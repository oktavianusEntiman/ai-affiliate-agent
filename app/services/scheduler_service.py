from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.models.content import ContentItem
from app.models.enums import ContentStatus
from app.repositories.sheets_repository import SheetsRepository
from app.services.audit_service import AuditService
from app.services.content_service import ContentService

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")
DEFAULT_DAILY_SLOTS: tuple[str, ...] = ("09:00", "13:00", "19:00")


@dataclass(frozen=True)
class ScheduleAssignment:
    content_id: str
    account_id: str
    platform: str
    title: str
    scheduled_at: str


def _parse_slot(slot_str: str) -> time:
    hour_str, minute_str = slot_str.strip().split(":", 1)
    return time(hour=int(hour_str), minute=int(minute_str))


class SchedulerService:
    """Assigns non-overlapping WIB posting slots to APPROVED content items."""

    def __init__(
        self,
        *,
        content_service: ContentService,
        repository: SheetsRepository | None = None,
        audit_service: AuditService | None = None,
        daily_slots: tuple[str, ...] = DEFAULT_DAILY_SLOTS,
    ) -> None:
        self._content = content_service
        self._repository = repository
        self._audit = audit_service
        self._daily_slots = daily_slots

    def _get_occupied_slots(self, account_id: str) -> set[str]:
        """Collect already-scheduled ISO timestamps (normalized to YYYY-MM-DDTHH:MM) for an account."""
        occupied: set[str] = set()
        for item in self._content.list_contents(account_id=account_id):
            raw_sched = (item.scheduled_at or "").strip()
            if not raw_sched:
                continue
            try:
                dt = datetime.fromisoformat(raw_sched)
                occupied.add(dt.astimezone(JAKARTA_TZ).strftime("%Y-%m-%dT%H:%M"))
            except ValueError:
                occupied.add(raw_sched[:16])
        return occupied

    def _find_next_slot(
        self,
        *,
        occupied: set[str],
        start_date: date,
        now_dt: datetime,
    ) -> str:
        """Find the earliest available slot on or after start_date that is in the future."""
        current_date = start_date
        for _ in range(365):
            for slot_str in self._daily_slots:
                slot_time = _parse_slot(slot_str)
                candidate = datetime.combine(current_date, slot_time, tzinfo=JAKARTA_TZ)
                if candidate <= now_dt:
                    continue
                key = candidate.strftime("%Y-%m-%dT%H:%M")
                if key not in occupied:
                    occupied.add(key)
                    return candidate.isoformat()
            current_date += timedelta(days=1)
        raise RuntimeError("No available schedule slot found within 365 days.")

    def auto_schedule_approved(
        self,
        *,
        start_date: date | None = None,
        max_items: int | None = None,
        actor: str = "scheduler_service",
        now_override: datetime | None = None,
    ) -> list[ScheduleAssignment]:
        """Assign posting slots to APPROVED items that do not yet have scheduled_at."""
        now_dt = now_override or datetime.now(JAKARTA_TZ)
        base_date = start_date or now_dt.date()

        candidates = [
            item
            for item in self._content.list_contents()
            if item.status == ContentStatus.APPROVED and not (item.scheduled_at or "").strip()
        ]
        if max_items is not None:
            candidates = candidates[:max_items]

        assignments: list[ScheduleAssignment] = []
        occupied_by_account: dict[str, set[str]] = {}

        for item in candidates:
            occupied = occupied_by_account.setdefault(
                item.account_id,
                self._get_occupied_slots(item.account_id),
            )
            scheduled_iso = self._find_next_slot(
                occupied=occupied,
                start_date=base_date,
                now_dt=now_dt,
            )
            updated_item: ContentItem = item.model_copy(
                update={
                    "scheduled_at": scheduled_iso,
                    "updated_at": now_dt.isoformat(),
                }
            )

            if self._repository is not None:
                self._repository.upsert("CONTENT_QUEUE", updated_item.to_sheet_row())
            if self._audit is not None:
                self._audit.record(
                    actor=actor,
                    action="content_scheduled",
                    resource_type="content",
                    resource_id=item.content_id,
                    result="SUCCESS",
                    metadata={"scheduled_at": scheduled_iso},
                )

            assignments.append(
                ScheduleAssignment(
                    content_id=item.content_id,
                    account_id=item.account_id,
                    platform=item.platform.value,
                    title=item.title,
                    scheduled_at=scheduled_iso,
                )
            )

        return assignments

    def list_upcoming_schedule(self) -> list[ScheduleAssignment]:
        """List all content items with a scheduled_at value, sorted chronologically."""
        items = [
            item
            for item in self._content.list_contents()
            if (item.scheduled_at or "").strip()
        ]
        items.sort(key=lambda x: x.scheduled_at or "")
        return [
            ScheduleAssignment(
                content_id=item.content_id,
                account_id=item.account_id,
                platform=item.platform.value,
                title=item.title,
                scheduled_at=item.scheduled_at or "",
            )
            for item in items
        ]

    @staticmethod
    def format_schedule_summary(assignments: list[ScheduleAssignment]) -> str:
        """Render a concise plain-text schedule summary for CLI or Telegram."""
        if not assignments:
            return "Belum ada jadwal konten baru yang ditambahkan."
        lines = [f"Jadwal Konten ({len(assignments)} item):"]
        for row in assignments:
            lines.append(
                f"- {row.scheduled_at[:16].replace('T', ' ')} WIB | "
                f"{row.content_id} ({row.account_id} - {row.platform}) | {row.title}"
            )
        return "\n".join(lines)


    def find_due_items(
        self,
        *,
        window_minutes: int = 60,
        now_override: datetime | None = None,
    ) -> list[ContentItem]:
        """Return APPROVED items scheduled between now and now + window_minutes (WIB)."""
        now_dt = now_override or datetime.now(JAKARTA_TZ)
        cutoff_dt = now_dt + timedelta(minutes=window_minutes)
        due: list[ContentItem] = []

        for item in self._content.list_contents(status=ContentStatus.APPROVED):
            raw_sched = (item.scheduled_at or "").strip()
            if not raw_sched:
                continue
            try:
                sched_dt = datetime.fromisoformat(raw_sched).astimezone(JAKARTA_TZ)
            except ValueError:
                continue
            if now_dt <= sched_dt <= cutoff_dt:
                due.append(item)

        due.sort(key=lambda x: x.scheduled_at or "")
        return due

    @staticmethod
    def format_due_reminder(item: ContentItem, *, tenant_id: str = "default") -> str:
        """Format a ready-to-post Telegram reminder message with affiliate link & media prompt."""
        sched_label = (item.scheduled_at or "")[:16].replace("T", " ")
        lines = [
            f"[ai-affiliate-agent | tenant={tenant_id}] PENGINGAT POSTING",
            f"Jadwal    : {sched_label} WIB",
            f"Content ID: {item.content_id}",
            f"Akun      : {item.account_id} ({item.platform.value})",
            "",
            f"Judul: {item.title}",
            "",
            item.body_text,
            "",
            f"Affiliate URL: {item.affiliate_url}",
        ]
        if item.media_prompt:
            lines.extend(["", f"Media Prompt: {item.media_prompt}"])
        return "\n".join(lines)