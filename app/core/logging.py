import json
import logging
import re
import sys
from typing import Any

from app.core.timezone import now_jakarta_iso

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Telegram bot token format: 123456789:ABCdef...
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b"),
    # PEM private key blocks
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL),
    # Generic key=value / JSON secret fields
    re.compile(
        r'("(?:private_key|token|secret|password|api_key|authorization)"\s*:\s*")([^"]+)(")',
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(token|secret|password|api_key|telegram_bot_token)=([^\s&]+)",
        re.IGNORECASE,
    ),
)


def redact_secrets(text: str) -> str:
    """Redact known credential/token patterns from log strings."""
    sanitized = text
    sanitized = _SECRET_PATTERNS[0].sub("[REDACTED_TELEGRAM_TOKEN]", sanitized)
    sanitized = _SECRET_PATTERNS[1].sub("[REDACTED_PRIVATE_KEY]", sanitized)
    sanitized = _SECRET_PATTERNS[2].sub(r'\1[REDACTED]\3', sanitized)
    sanitized = _SECRET_PATTERNS[3].sub(r"\1=[REDACTED]", sanitized)
    return sanitized


class SecretRedactionFilter(logging.Filter):
    """Ensure formatted log messages never leak secret patterns."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            record.args = tuple(
                redact_secrets(a) if isinstance(a, str) else a for a in record.args
            )
        return True


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter with Asia/Jakarta timestamp."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": now_jakarta_iso(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        if hasattr(record, "extra_fields") and isinstance(record.extra_fields, dict):
            payload["context"] = {
                k: redact_secrets(str(v)) for k, v in record.extra_fields.items()
            }
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure root structured logger once."""
    root = logging.getLogger("ai_affiliate_agent")
    root.setLevel(level.upper())

    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonLogFormatter())
        handler.addFilter(SecretRedactionFilter())
        root.addHandler(handler)
        root.propagate = False

    return root
