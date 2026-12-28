from unittest.mock import MagicMock

from app.models.enums import Platform
from app.models.metrics import ContentMetric
from app.pipelines.phase2_pipeline import run_performance_report, run_poll_and_report
from app.services.analytics_service import AnalyticsService
from app.services.metrics_service import MetricsService


def _make_analytics() -> AnalyticsService:
    metrics = MetricsService()
    metrics.record_metric(
        ContentMetric(
            metric_id="MTR-P2-01",
            content_id="CNT-P2-01",
            account_id="ACC-SH-GADGET",
            product_id="PRD-P2-01",
            platform=Platform.SHOPEE,
            metric_date="2026-12-28",
            views=800,
            clicks=40,
            orders=3,
            commission_idr=75000,
        )
    )
    return AnalyticsService(metrics)


def test_run_performance_report_with_and_without_notify() -> None:
    analytics = _make_analytics()
    notifier = MagicMock()

    report_quiet = run_performance_report(
        analytics_service=analytics,
        notification_service=notifier,
        days=None,
        notify=False,
    )
    assert report_quiet.total_commission_idr == 75000
    notifier.send_performance_report.assert_not_called()

    report_sent = run_performance_report(
        analytics_service=analytics,
        notification_service=notifier,
        days=None,
        notify=True,
    )
    assert report_sent.total_orders == 3
    notifier.send_performance_report.assert_called_once_with(report_sent)


def test_run_poll_and_report_executes_poller_first() -> None:
    analytics = _make_analytics()
    notifier = MagicMock()
    poller = MagicMock()
    call_order: list[str] = []

    def _poll() -> dict[str, int]:
        call_order.append("poll")
        return {"processed": 1, "approved": 1, "rejected": 0, "ignored": 0, "unauthorized": 0, "errors": 0}

    def _send(_report: object) -> bool:
        call_order.append("notify")
        return True

    poller.poll_once.side_effect = _poll
    notifier.send_performance_report.side_effect = _send

    result = run_poll_and_report(
        poller=poller,
        analytics_service=analytics,
        notification_service=notifier,
        days=30,
        notify=True,
    )

    assert call_order == ["poll", "notify"]
    assert result["poll_stats"]["approved"] == 1
    assert result["report"].entries_count == 1
