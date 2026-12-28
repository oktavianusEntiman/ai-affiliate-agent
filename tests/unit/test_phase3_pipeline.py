from datetime import date
from unittest.mock import MagicMock

from app.pipelines.phase3_pipeline import run_auto_schedule
from app.services.scheduler_service import ScheduleAssignment


def test_run_auto_schedule_notifies_telegram_when_items_scheduled() -> None:
    scheduler = MagicMock()
    assignment = ScheduleAssignment(
        content_id="CNT-14250013",
        account_id="ACC-SH-GADGET",
        platform="SHOPEE",
        title="Mouse wireless ringan",
        scheduled_at="2026-12-29T09:00:00+07:00",
    )
    scheduler.auto_schedule_approved.return_value = [assignment]
    scheduler.format_schedule_summary.return_value = "Jadwal Konten (1 item):\n- 2026-12-29 09:00 WIB | CNT-14250013"
    tg_client = MagicMock()

    result = run_auto_schedule(
        scheduler=scheduler,
        telegram_client=tg_client,
        tenant_id="client_alpha",
        start_date=date(2026, 12, 29),
        notify=True,
    )

    assert result["tenant_id"] == "client_alpha"
    assert result["scheduled_count"] == 1
    assert result["notified"] is True
    tg_client.send_message.assert_called_once()
    sent_text = tg_client.send_message.call_args.args[0]
    assert "tenant=client_alpha" in sent_text
    assert "CNT-14250013" in sent_text


def test_run_auto_schedule_skips_telegram_when_empty() -> None:
    scheduler = MagicMock()
    scheduler.auto_schedule_approved.return_value = []
    scheduler.format_schedule_summary.return_value = "Belum ada jadwal konten baru yang ditambahkan."
    tg_client = MagicMock()

    result = run_auto_schedule(
        scheduler=scheduler,
        telegram_client=tg_client,
        notify=True,
    )

    assert result["scheduled_count"] == 0
    assert result["notified"] is False
    tg_client.send_message.assert_not_called()
