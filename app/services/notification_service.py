from app.core.logging import configure_logging, redact_secrets
from app.core.timezone import now_jakarta_iso
from app.integrations.telegram.client import TelegramClient
from app.models.enums import HealthStatus
from app.models.health import SystemHealthCheck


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
