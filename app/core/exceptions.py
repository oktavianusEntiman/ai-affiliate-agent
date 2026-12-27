from typing import Any


class AffiliateAgentError(Exception):
    """Base exception for all application errors."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "AGENT_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": self.details,
        }


class ConfigurationError(AffiliateAgentError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="CONFIG_ERROR", details=details)


class ValidationError(AffiliateAgentError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="VALIDATION_ERROR", details=details)


class StorageError(AffiliateAgentError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="STORAGE_ERROR", details=details)


class NotificationError(AffiliateAgentError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="NOTIFICATION_ERROR", details=details)


class JobExecutionError(AffiliateAgentError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "JOB_EXECUTION_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, error_code=error_code, details=details)


class ComplianceError(AffiliateAgentError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="COMPLIANCE_ERROR", details=details)
