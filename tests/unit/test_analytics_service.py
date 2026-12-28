from unittest.mock import MagicMock

import pytest

from app.models.enums import Platform
from app.models.metrics import ContentMetric
from app.services.analytics_service import AnalyticsService
from app.services.metrics_service import MetricsService
from app.services.notification_service import NotificationService


def test_build_report_empty_dataset() -> None:
    metrics = MetricsService()
    analytics = AnalyticsService(metrics)
    report = analytics.build_report(start_date="2026-12-01", end_date="2026-12-07")

    assert report.entries_count == 0
    assert report.avg_ctr == 0.0
    assert report.avg_cvr == 0.0
    assert report.recommendations == ["Belum ada data metrik pada periode ini."]


def test_build_report_aggregation_ranking_and_recommendations() -> None:
    metrics = MetricsService()
    metrics.record_metric(
        ContentMetric(
            metric_id="MTR-AN-01",
            content_id="CNT-WIN-01",
            account_id="ACC-SH-GADGET",
            product_id="PRD-WIN-01",
            platform=Platform.SHOPEE,
            metric_date="2026-12-25",
            views=1000,
            clicks=60,
            orders=5,
            commission_idr=120000,
        )
    )
    metrics.record_metric(
        ContentMetric(
            metric_id="MTR-AN-02",
            content_id="CNT-LOW-CTR",
            account_id="ACC-TT-HOME",
            product_id="PRD-HOME-01",
            platform=Platform.TIKTOK,
            metric_date="2026-12-26",
            views=1000,
            clicks=10,
            orders=0,
            commission_idr=0,
        )
    )
    metrics.record_metric(
        ContentMetric(
            metric_id="MTR-AN-03",
            content_id="CNT-NO-ORD",
            account_id="ACC-SH-GADGET",
            product_id="PRD-NO-ORD",
            platform=Platform.SHOPEE,
            metric_date="2026-12-27",
            views=600,
            clicks=40,
            orders=0,
            commission_idr=0,
        )
    )

    analytics = AnalyticsService(metrics)
    report = analytics.build_report(start_date="2026-12-20", end_date="2026-12-28")

    assert report.entries_count == 3
    assert report.total_views == 2600
    assert report.total_clicks == 110
    assert report.total_orders == 5
    assert report.total_commission_idr == 120000
    assert report.avg_ctr == pytest.approx(110 / 2600)
    assert report.avg_cvr == pytest.approx(5 / 110)

    assert report.top_products[0].entity_id == "PRD-WIN-01"
    assert report.top_accounts[0].entity_id == "ACC-SH-GADGET"
    assert report.by_platform[0].entity_id == "SHOPEE"

    joined_recs = " ".join(report.recommendations)
    assert "PRD-WIN-01" in joined_recs
    assert "CTR rendah" in joined_recs
    assert "tanpa order" in joined_recs


def test_send_performance_report_calls_telegram() -> None:
    metrics = MetricsService()
    metrics.record_metric(
        ContentMetric(
            metric_id="MTR-TG-01",
            content_id="CNT-WIN-01",
            account_id="ACC-SH-GADGET",
            product_id="PRD-WIN-01",
            platform=Platform.SHOPEE,
            metric_date="2026-12-28",
            views=500,
            clicks=25,
            orders=2,
            commission_idr=50000,
        )
    )
    report = AnalyticsService(metrics).build_report()

    mock_tg = MagicMock()
    notifier = NotificationService(mock_tg)
    assert notifier.send_performance_report(report) is True

    mock_tg.send_message.assert_called_once()
    sent_text = mock_tg.send_message.call_args[0][0]
    assert "LAPORAN PERFORMA" in sent_text
    assert "Rp50,000" in sent_text
    assert "PRD-WIN-01" in sent_text
