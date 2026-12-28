import time
from typing import Any

import requests

from app.core.config import Settings
from app.core.exceptions import AffiliateAgentError, ConfigurationError
from app.core.logging import redact_secrets

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiAPIError(AffiliateAgentError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "GEMINI_API_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, error_code=error_code, details=details)


class GeminiClient:
    """Minimal REST client for Gemini generateContent returning JSON text."""

    def __init__(
        self,
        settings: Settings,
        *,
        session: requests.Session | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        backoff_seconds: float = 1.0,
    ) -> None:
        if not settings.gemini_api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is required to initialize GeminiClient",
                details={"missing": ["GEMINI_API_KEY"]},
            )
        self._api_key = settings.gemini_api_key.get_secret_value()
        self._model = settings.gemini_model
        self._session = session or requests.Session()
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._backoff = backoff_seconds

    def generate_json(self, prompt: str, *, temperature: float = 0.4) -> str:
        """Send prompt to Gemini and return the raw JSON text from the first candidate."""
        url = f"{GEMINI_API_BASE}/{self._model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }
        payload: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        }

        last_error = ""
        for attempt in range(self._max_retries + 1):
            try:
                response = self._session.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self._timeout,
                )
            except requests.RequestException as exc:
                last_error = redact_secrets(str(exc)).replace(self._api_key, "***")
                if attempt < self._max_retries:
                    time.sleep(self._backoff * (attempt + 1))
                    continue
                raise GeminiAPIError(
                    f"Gemini request failed: {last_error}",
                    error_code="GEMINI_NETWORK_ERROR",
                ) from exc

            if response.status_code in {429, 500, 502, 503, 504}:
                last_error = f"HTTP {response.status_code}"
                if attempt < self._max_retries:
                    time.sleep(self._backoff * (attempt + 1))
                    continue
                raise GeminiAPIError(
                    f"Gemini API temporarily unavailable ({last_error})",
                    error_code=f"GEMINI_HTTP_{response.status_code}",
                )

            if response.status_code >= 400:
                safe_body = redact_secrets(response.text[:300]).replace(self._api_key, "***")
                raise GeminiAPIError(
                    f"Gemini API returned HTTP {response.status_code}: {safe_body}",
                    error_code=f"GEMINI_HTTP_{response.status_code}",
                )

            data = response.json()
            try:
                text = str(data["candidates"][0]["content"]["parts"][0]["text"]).strip()
            except (KeyError, IndexError, TypeError) as exc:
                raise GeminiAPIError(
                    "Unexpected Gemini response structure",
                    error_code="GEMINI_INVALID_RESPONSE",
                ) from exc

            if not text:
                raise GeminiAPIError(
                    "Gemini returned an empty response",
                    error_code="GEMINI_EMPTY_RESPONSE",
                )
            return text

        raise GeminiAPIError(f"Gemini request failed: {last_error}")
