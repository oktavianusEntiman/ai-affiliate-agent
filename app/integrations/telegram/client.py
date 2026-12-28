import time
from collections.abc import Callable
from typing import Any

import requests

from app.core.config import Settings
from app.core.exceptions import NotificationError
from app.core.logging import redact_secrets

TELEGRAM_API_BASE = "https://api.telegram.org"


class TelegramClient:
    """Minimal Telegram Bot API REST client with retry and secret redaction."""

    def __init__(
        self,
        settings: Settings,
        *,
        max_retries: int = 2,
        base_delay_seconds: float = 0.5,
        timeout_seconds: float = 15.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        session: requests.Session | None = None,
    ) -> None:
        self.settings = settings
        self.max_retries = max_retries
        self.base_delay_seconds = base_delay_seconds
        self.timeout_seconds = timeout_seconds
        self._sleep = sleep_fn
        self._session = session or requests.Session()

    def _build_url(self, method: str) -> str:
        self.settings.validate_required_secrets(require_telegram=True)
        token_secret = self.settings.telegram_bot_token
        assert token_secret is not None
        token = token_secret.get_secret_value().strip()
        return f"{TELEGRAM_API_BASE}/bot{token}/{method}"

    def _redact(self, text: str) -> str:
        token_secret = self.settings.telegram_bot_token
        cleaned = redact_secrets(text)
        if token_secret is not None:
            raw = token_secret.get_secret_value().strip()
            if raw:
                cleaned = cleaned.replace(raw, "***")
        return cleaned

    def _request(
        self,
        method_name: str,
        *,
        http_method: str = "POST",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = self._build_url(method_name)
        last_error = ""

        for attempt in range(self.max_retries + 1):
            try:
                if http_method == "GET":
                    response = self._session.get(url, params=payload, timeout=self.timeout_seconds)
                else:
                    response = self._session.post(url, json=payload, timeout=self.timeout_seconds)
            except requests.RequestException as exc:
                last_error = self._redact(str(exc))
                if attempt < self.max_retries:
                    self._sleep(self.base_delay_seconds * (2**attempt))
                    continue
                raise NotificationError(
                    f"Telegram network error on {method_name}: {last_error}",
                ) from exc

            if response.status_code in {429, 500, 502, 503, 504}:
                last_error = f"HTTP {response.status_code}"
                if attempt < self.max_retries:
                    self._sleep(self.base_delay_seconds * (2**attempt))
                    continue
                raise NotificationError(
                    f"Telegram API error on {method_name}: {last_error}",
                )

            if response.status_code >= 400:
                safe_body = self._redact(response.text[:300])
                raise NotificationError(
                    f"Telegram API error on {method_name} (HTTP {response.status_code}): {safe_body}",
                )

            data: dict[str, Any] = response.json()
            if not data.get("ok"):
                safe_desc = self._redact(str(data.get("description", "unknown error")))
                raise NotificationError(
                    f"Telegram API rejected {method_name}: {safe_desc}",
                )
            return data

        raise NotificationError(
            f"Telegram network error on {method_name}: {last_error}",
        )

    def get_me(self) -> dict[str, Any]:
        return self._request("getMe", http_method="GET")

    def send_message(
        self,
        text: str,
        *,
        chat_id: str | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.settings.validate_required_secrets(require_telegram=True)
        target_chat = chat_id or self.settings.telegram_chat_id
        payload: dict[str, Any] = {
            "chat_id": target_chat,
            "text": text,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self._request("sendMessage", http_method="POST", payload=payload)

    def get_updates(
        self,
        *,
        offset: int | None = None,
        timeout: int = 0,
        allowed_updates: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        if allowed_updates is not None:
            payload["allowed_updates"] = allowed_updates
        data = self._request("getUpdates", http_method="POST", payload=payload)
        result = data.get("result", [])
        return result if isinstance(result, list) else []

    def answer_callback_query(
        self,
        callback_query_id: str,
        *,
        text: str = "",
        show_alert: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "callback_query_id": callback_query_id,
            "text": text,
            "show_alert": show_alert,
        }
        return self._request("answerCallbackQuery", http_method="POST", payload=payload)

