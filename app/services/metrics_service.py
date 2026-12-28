import csv
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.models.enums import Platform
from app.models.metrics import ContentMetric
from app.repositories.sheets_repository import SheetsRepository
from app.services.audit_service import AuditService


class MetricsService:
    """Manages manual/CSV-imported affiliate performance metrics without scraping."""

    def __init__(
        self,
        *,
        repository: SheetsRepository | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repository = repository
        self._audit = audit_service or AuditService()
        self._metrics: dict[str, ContentMetric] = {}

    def load_from_repository(self) -> int:
        """Load content metrics rows from Google Sheets."""
        if self._repository is None:
            raise ValidationError("SheetsRepository is required to load metrics")
        self._metrics.clear()
        for row in self._repository.list_all("CONTENT_METRICS"):
            item = ContentMetric.model_validate(row)
            self._metrics[item.metric_id] = item
        return len(self._metrics)

    def record_metric(self, metric: ContentMetric, *, actor: str = "manual_cli") -> ContentMetric:
        """Record a single validated metric entry, rejecting duplicate metric_id."""
        if metric.metric_id in self._metrics:
            raise ValidationError(
                f"Duplicate metric_id '{metric.metric_id}'",
                details={"metric_id": metric.metric_id},
            )

        if self._repository is not None:
            self._repository.insert_unique("CONTENT_METRICS", metric.to_sheet_row())

        stored = metric.model_copy(deep=True)
        self._metrics[stored.metric_id] = stored

        self._audit.record(
            actor=actor,
            action="metric_recorded",
            resource_type="content_metric",
            resource_id=stored.metric_id,
            result="SUCCESS",
            metadata={
                "content_id": stored.content_id,
                "account_id": stored.account_id,
                "platform": stored.platform.value,
                "metric_date": stored.metric_date,
                "commission_idr": stored.commission_idr,
            },
        )
        return stored.model_copy(deep=True)

    def import_csv(self, csv_path: Path, *, actor: str = "csv_import") -> dict[str, int]:
        """Import performance metrics from a local CSV file with duplicate skipping."""
        if not csv_path.exists():
            raise ValidationError(
                f"CSV file not found: {csv_path}",
                details={"csv_path": str(csv_path)},
            )

        imported = 0
        skipped_duplicates = 0

        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row_index, row in enumerate(reader, start=2):
                metric_id = str(row.get("metric_id", "")).strip()
                if metric_id in self._metrics:
                    skipped_duplicates += 1
                    continue

                try:
                    item = ContentMetric(
                        metric_id=metric_id,
                        content_id=str(row.get("content_id", "")).strip(),
                        account_id=str(row.get("account_id", "")).strip(),
                        product_id=str(row.get("product_id", "")).strip(),
                        platform=Platform(str(row.get("platform", "")).strip().upper()),
                        metric_date=str(row.get("metric_date", "")).strip(),
                        views=int(str(row.get("views", "0")).strip()),
                        clicks=int(str(row.get("clicks", "0")).strip()),
                        orders=int(str(row.get("orders", "0")).strip()),
                        commission_idr=int(str(row.get("commission_idr", "0")).strip()),
                        source_type="CSV_IMPORT",
                        notes=str(row.get("notes", "")).strip(),
                    )
                except (ValueError, PydanticValidationError) as exc:
                    raise ValidationError(
                        f"Invalid metric data at CSV row {row_index}: {exc}",
                        details={"row": row_index, "metric_id": metric_id},
                    ) from exc

                self.record_metric(item, actor=actor)
                imported += 1

        return {"imported": imported, "skipped_duplicates": skipped_duplicates}

    def list_metrics(
        self,
        *,
        account_id: str | None = None,
        platform: Platform | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[ContentMetric]:
        """List metrics filtered by account, platform, and inclusive date range."""
        items = list(self._metrics.values())
        if account_id is not None:
            items = [i for i in items if i.account_id == account_id]
        if platform is not None:
            items = [i for i in items if i.platform == platform]
        if start_date is not None:
            items = [i for i in items if i.metric_date >= start_date]
        if end_date is not None:
            items = [i for i in items if i.metric_date <= end_date]
        return [i.model_copy(deep=True) for i in items]
