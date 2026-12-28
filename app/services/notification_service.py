from typing import Any

from app.core.logging import configure_logging, redact_secrets
from app.core.timezone import now_jakarta_iso
from app.integrations.telegram.client import TelegramClient
from app.models.content import ContentItem
from app.models.enums import HealthStatus
from app.models.health import SystemHealthCheck
from app.services.analytics_service import PerformanceReport


class NotificationService:
    """High-level notification formatter and dispatcher backed by TelegramClient."""

    def __init__(self, telegram_client: TelegramClient, *, log_level: str = "INFO") -> None:
        self._client = telegram_client
        self._logger = configure_logging(log_level)

    def send_text(self, message: str) -> bool:
        """Send plain text notification safely."""
        self._client.send_message(redact_secrets(message))
        return True

    def send_health_report(self, checks: list[SystemHealthCheck]) -> bool:
        """Format and send a consolidated system health report."""
        overall = HealthStatus.HEALTHY
        if any(c.status == HealthStatus.UNHEALTHY for c in checks):
            overall = HealthStatus.UNHEALTHY
        elif any(c.status == HealthStatus.DEGRADED for c in checks):
            overall = HealthStatus.DEGRADED

        lines = [
            f"[ai-affiliate-agent] Health Report: {overall.value}",
            f"Time (WIB): {now_jakarta_iso()}",
            "",
        ]
        for check in checks:
            line = f"- {check.component}: {check.status.value} ({check.response_time_ms:.1f} ms)"
            if check.error_message:
                line += f" | {redact_secrets(check.error_message)}"
            lines.append(line)

        self._client.send_message("\n".join(lines))
        return True

    def send_error_alert(
        self,
        *,
        component: str,
        error_code: str,
        message: str,
    ) -> bool:
        """Send a redacted operational error alert."""
        safe_message = redact_secrets(message)
        text = (
            f"[ai-affiliate-agent] ERROR ALERT\n"
            f"Component: {component}\n"
            f"Code: {error_code}\n"
            f"Time (WIB): {now_jakarta_iso()}\n"
            f"Detail: {safe_message}"
        )
        self._client.send_message(text)
        return True

    def send_content_review_request(self, item: ContentItem) -> bool:
        """Send a draft content summary to Telegram with Approve/Reject inline buttons."""
        lines = [
            "[ai-affiliate-agent] REVIEW KONTEN BARU",
            f"Content ID : {item.content_id}",
            f"Account ID : {item.account_id}",
            f"Platform   : {item.platform.value} ({item.content_format.value})",
            f"Status     : {item.status.value}",
            "",
            f"Judul: {item.title}",
            "",
            item.body_text,
            "",
            f"Media Prompt: {item.media_prompt or '-'}",
            f"Affiliate URL: {item.affiliate_url}",
            "",
            "Gunakan tombol di bawah untuk Approve / Reject, lalu jalankan poll-approvals.",
        ]
        reply_markup: dict[str, Any] = {
            "inline_keyboard": [
                [
                    {"text": "✅ Approve", "callback_data": f"approve:{item.content_id}"},
                    {"text": "❌ Reject", "callback_data": f"reject:{item.content_id}"},
                ]
            ]
        }
        self._client.send_message(redact_secrets("\n".join(lines)), reply_markup=reply_markup)
        return True

    def send_performance_report(self, report: PerformanceReport) -> bool:
        """Format and send an affiliate performance summary and recommendations to Telegram."""
        lines = [
            "[ai-affiliate-agent] LAPORAN PERFORMA",
            f"Periode: {report.period_label}",
            f"Entri  : {report.entries_count}",
            "",
            f"Views  : {report.total_views:,}",
            f"Clicks : {report.total_clicks:,} (CTR {report.avg_ctr * 100:.2f}%)",
            f"Orders : {report.total_orders:,} (CVR {report.avg_cvr * 100:.2f}%)",
            f"Komisi : Rp{report.total_commission_idr:,}",
        ]

        if report.top_products:
            lines.extend(["", "Top Produk:"])
            for prod in report.top_products:
                lines.append(
                    f"- {prod.entity_id}: Rp{prod.commission_idr:,} "
                    f"({prod.orders} order, {prod.clicks} klik)"
                )

        if report.top_accounts:
            lines.extend(["", "Top Akun:"])
            for acc in report.top_accounts:
                lines.append(
                    f"- {acc.entity_id}: Rp{acc.commission_idr:,} "
                    f"(CTR {acc.ctr * 100:.2f}%)"
                )

        if report.recommendations:
            lines.extend(["", "Rekomendasi:"])
            for rec in report.recommendations:
                lines.append(f"- {rec}")

        self._client.send_message(redact_secrets("\n".join(lines)))
        return True
