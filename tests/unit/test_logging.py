import logging

from app.core.logging import JsonLogFormatter, redact_secrets


def test_redact_telegram_token() -> None:
    raw = "Calling bot with 123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456 failed"
    sanitized = redact_secrets(raw)
    assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456" not in sanitized
    assert "[REDACTED_TELEGRAM_TOKEN]" in sanitized


def test_redact_key_value_secret() -> None:
    raw = "error telegram_bot_token=supersecretvalue123"
    sanitized = redact_secrets(raw)
    assert "supersecretvalue123" not in sanitized
    assert "[REDACTED]" in sanitized


def test_json_formatter_redacts_message() -> None:
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="token=verysecret",
        args=(),
        exc_info=None,
    )
    output = formatter.format(record)
    assert "verysecret" not in output
    assert "[REDACTED]" in output
