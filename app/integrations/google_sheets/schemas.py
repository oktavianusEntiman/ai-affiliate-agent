from typing import Final

from app.core.exceptions import ValidationError

WORKSHEET_SCHEMAS: Final[dict[str, tuple[str, ...]]] = {
    "SYSTEM_CONFIG": (
        "config_key",
        "config_value",
        "description",
        "updated_at",
    ),
    "ACCOUNT_PROFILES": (
        "account_id",
        "account_name",
        "platform",
        "niche_id",
        "niche_name",
        "language",
        "timezone",
        "account_status",
        "publishing_mode",
        "created_at",
        "updated_at",
    ),
    "AFFILIATE_PROGRAMS": (
        "program_id",
        "account_id",
        "platform",
        "registration_status",
        "registration_date",
        "approval_status",
        "affiliate_link_status",
        "notes",
        "updated_at",
    ),
    "JOB_EXECUTIONS": (
        "job_id",
        "idempotency_key",
        "job_type",
        "execution_id",
        "status",
        "started_at",
        "completed_at",
        "duration_seconds",
        "error_code",
        "error_message",
        "retry_count",
    ),
    "AUDIT_LOG": (
        "audit_id",
        "timestamp",
        "actor",
        "action",
        "resource_type",
        "resource_id",
        "result",
        "metadata",
    ),
    "SYSTEM_HEALTH": (
        "check_id",
        "component",
        "status",
        "checked_at",
        "response_time_ms",
        "error_message",
    ),
    "PRODUCT_CATALOG": (
        "product_id",
        "niche_id",
        "platform",
        "product_name",
        "category",
        "price_idr",
        "affiliate_url",
        "source_type",
        "verified_claims",
        "status",
        "created_at",
        "updated_at",
    ),
    "CONTENT_QUEUE": (
        "content_id",
        "account_id",
        "product_id",
        "platform",
        "content_format",
        "language",
        "title",
        "body_text",
        "media_prompt",
        "affiliate_url",
        "status",
        "approved_by",
        "approved_at",
        "scheduled_at",
        "notes",
        "created_at",
        "updated_at",
    ),
    "CONTENT_METRICS": (
        "metric_id",
        "content_id",
        "account_id",
        "product_id",
        "platform",
        "metric_date",
        "views",
        "clicks",
        "orders",
        "commission_idr",
        "source_type",
        "notes",
        "created_at",
        "updated_at",
    ),
}

PRIMARY_KEYS: Final[dict[str, str]] = {
    "SYSTEM_CONFIG": "config_key",
    "ACCOUNT_PROFILES": "account_id",
    "AFFILIATE_PROGRAMS": "program_id",
    "JOB_EXECUTIONS": "job_id",
    "AUDIT_LOG": "audit_id",
    "SYSTEM_HEALTH": "check_id",
    "PRODUCT_CATALOG": "product_id",
    "CONTENT_QUEUE": "content_id",
    "CONTENT_METRICS": "metric_id",
}


def get_expected_headers(worksheet_name: str) -> tuple[str, ...]:
    """Return expected header tuple for a known worksheet."""
    if worksheet_name not in WORKSHEET_SCHEMAS:
        raise ValidationError(
            f"Unknown worksheet schema: {worksheet_name}",
            details={"worksheet": worksheet_name},
        )
    return WORKSHEET_SCHEMAS[worksheet_name]


def validate_headers(worksheet_name: str, actual_headers: list[str]) -> None:
    """Validate that worksheet headers match the locked schema."""
    expected = list(get_expected_headers(worksheet_name))
    normalized = [h.strip() for h in actual_headers]
    if normalized != expected:
        raise ValidationError(
            f"Header mismatch for worksheet '{worksheet_name}'",
            details={
                "worksheet": worksheet_name,
                "expected": expected,
                "actual": normalized,
            },
        )
