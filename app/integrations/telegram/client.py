import time
from collections.abc import Callable
from typing import Any

import requests

from app.core.config import Settings
from app.core.exceptions import NotificationError
from app.core.logging import configure_logging, redact_secrets

RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


class TelegramClient:
    """Minimal Telegram Bot API client with secret redaction and retries."""

    def __init__(
        self,
        settings: Settings,
        *,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        base_delay_seconds: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        session: requests.Session | None = None,
    ) -> None:
        self.settings = settings
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.base_delay_seconds = base_delay_seconds
        self._sleep = sleep_fn
        self._session = session or requests.Session()
        self._logger = configure_logging(settings.log_level)

    def _build_url(self, method: str) -> str:
        self.settings.validate_required_secrets(require_telegram=True)
        token_secret = self.settings.telegram_bot_token
        assert token_secret is not None
        token = token_secret.get_secret_value().strip()
        return f"https://api.telegram.org/bot{token}/{method}"

    def _request(
        self,
        method_name: str,
        *,
        http_method: str = "POST",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = self._build_url(method_name)
        last_error: str = ""

        for attempt in range(self.max_retries + 1):
            try:
                if http_method == "GET":
                    response = self._session.get(url, timeout=self.timeout_seconds)
                else:
                    response = self._session.post(
                        url, json=payload, timeout=self.timeout_seconds
                    )
            except requests.RequestException as exc:
                last_error = redact_secrets(str(exc))
                if attempt >= self.max_retries:
                    raise NotificationError(
                        f"Telegram network error during '{method_name}': {last_error}",
                        details={"method": method_name},
                    ) from None
                self._sleep(self.base_delay_seconds * (2**attempt))
                continue

            if response.status_code == 200:
                try:
                    data: dict[str, Any] = response.json()
                except ValueError as exc:
                    raise NotificationError(
                        f"Invalid JSON response from Telegram '{method_name}'",
                        details={"method": method_name, "status_code": response.status_code},
                    ) from exc

                if not data.get("ok"):
                    desc = redact_secrets(str(data.get("description", "Unknown Telegram error")))
                    raise NotificationError(
                        f"Telegram API returned ok=False for '{method_name}': {desc}",
                        details={"method": method_name, "status_code": response.status_code},
                    )
                return data

            if response.status_code in RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                delay = self.base_delay_seconds * (2**attempt)
                self._logger.warning(
                    "Retrying Telegram API call after transient status",
                    extra={
                        "extra_fields": {
                            "method": method_name,
                            "status_code": response.status_code,
                            "attempt": attempt + 1,
                            "delay_seconds": delay,
                        }
                    },
                )
                self._sleep(delay)
                continue

            body_snippet = redact_secrets(response.text[:200])
            raise NotificationError(
                f"Telegram API error during '{method_name}' "
                f"(status={response.status_code}): {body_snippet}",
                details={"method": method_name, "status_code": response.status_code},
            )

        raise NotificationError(
            f"Telegram API '{method_name}' failed after retries: {last_error}",
            details={"method": method_name},
        )

    def get_me(self) -> dict[str, Any]:
        """Verify bot token validity without exposing the token."""
        return self._request("getMe", http_method="GET")

    def send_message(self, text: str, *, parse_mode: str | None = None) -> dict[str, Any]:
        """Send a text message to the configured TELEGRAM_CHAT_ID."""
        self.settings.validate_required_secrets(require_telegram=True)
        chat_id = self.settings.telegram_chat_id
        assert chat_id is not None

        sanitized_text = redact_secrets(text)
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": sanitized_text,
            "disable_web_page_preview": True,
        }
        if parse_mode:
            payload["parse_mode"] = parse_mode

        return self._request("sendMessage", http_method="POST", payload=payload)
