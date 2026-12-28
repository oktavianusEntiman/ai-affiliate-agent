from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.models.enums import Platform
from app.models.metrics import ContentMetric
from app.services.audit_service import AuditService
from app.services.metrics_service import MetricsService


class _FakeMetricsRepo:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "CONTENT_METRICS": [],
            "AUDIT_LOG": [],
        }

    def list_all(self, worksheet_name: str) -> list[dict[str, Any]]:
        return list(self.tables.get(worksheet_name, []))

    def insert_unique(self, worksheet_name: str, row: dict[str, Any]) -> None:
        self.tables.setdefault(worksheet_name, []).append(dict(row))


def test_metric_validation_and_rates() -> None:
    m = ContentMetric(
        metric_id="MTR-001",
        content_id="CNT-001",
        account_id="ACC-SH-GADGET",
        product_id="PRD-001",
        platform=Platform.SHOPEE,
        metric_date="2026-12-28",
        views=1000,
        clicks=50,
        orders=5,
        commission_idr=45000,
    )
    assert m.ctr == pytest.approx(0.05)
    assert m.cvr == pytest.approx(0.10)

    zero = ContentMetric(
        metric_id="MTR-002",
        content_id="CNT-001",
        account_id="ACC-SH-GADGET",
        product_id="PRD-001",
        platform=Platform.SHOPEE,
        metric_date="2026-12-28",
        views=0,
        clicks=0,
        orders=0,
        commission_idr=0,
    )
    assert zero.ctr == 0.0
    assert zero.cvr == 0.0

    with pytest.raises(PydanticValidationError):
        ContentMetric(
            metric_id="MTR-BAD",
            content_id="CNT-001",
            account_id="ACC-SH-GADGET",
            product_id="PRD-001",
            platform=Platform.SHOPEE,
            metric_date="2026-12-28",
            views=-1,
        )


def test_record_duplicate_rejected_and_filters_work() -> None:
    repo = _FakeMetricsRepo()
    audit = AuditService(repository=repo)  # type: ignore[arg-type]
    service = MetricsService(repository=repo, audit_service=audit)  # type: ignore[arg-type]

    m1 = ContentMetric(
        metric_id="MTR-DEC-01",
        content_id="CNT-001",
        account_id="ACC-SH-GADGET",
        product_id="PRD-001",
        platform=Platform.SHOPEE,
        metric_date="2026-12-20",
        views=500,
        clicks=25,
        orders=2,
        commission_idr=20000,
    )
    service.record_metric(m1)

    with pytest.raises(ValidationError, match="Duplicate metric_id"):
        service.record_metric(m1)

    m2 = ContentMetric(
        metric_id="MTR-DEC-02",
        content_id="CNT-002",
        account_id="ACC-TT-HOME",
        product_id="PRD-002",
        platform=Platform.TIKTOK,
        metric_date="2026-12-27",
        views=1200,
        clicks=80,
        orders=4,
        commission_idr=60000,
    )
    service.record_metric(m2)

    assert len(service.list_metrics(platform=Platform.SHOPEE)) == 1
    assert len(service.list_metrics(start_date="2026-12-25")) == 1
    assert len(repo.tables["CONTENT_METRICS"]) == 2
    assert len(repo.tables["AUDIT_LOG"]) == 2


def test_csv_import_and_duplicate_skip(tmp_path: Path) -> None:
    csv_file = tmp_path / "metrics.csv"
    csv_file.write_text(
        "metric_id,content_id,account_id,product_id,platform,metric_date,views,clicks,orders,commission_idr,notes\n"
        "MTR-CSV-01,CNT-001,ACC-SH-GADGET,PRD-001,SHOPEE,2026-12-26,800,40,3,30000,ok\n"
        "MTR-CSV-01,CNT-001,ACC-SH-GADGET,PRD-001,SHOPEE,2026-12-26,800,40,3,30000,dup\n",
        encoding="utf-8",
    )

    service = MetricsService()
    summary = service.import_csv(csv_file)
    assert summary == {"imported": 1, "skipped_duplicates": 1}
    loaded = service.list_metrics()
    assert loaded[0].source_type == "CSV_IMPORT"
    assert loaded[0].commission_idr == 30000
