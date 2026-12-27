from app.core.exceptions import (
    AffiliateAgentError,
    ComplianceError,
    ConfigurationError,
    JobExecutionError,
    NotificationError,
    StorageError,
    ValidationError,
)


def test_exception_to_dict() -> None:
    err = ConfigurationError("Missing key", details={"missing_keys": ["GOOGLE_SPREADSHEET_ID"]})
    data = err.to_dict()
    assert data["error_code"] == "CONFIG_ERROR"
    assert data["message"] == "Missing key"
    assert data["details"]["missing_keys"] == ["GOOGLE_SPREADSHEET_ID"]


def test_exception_hierarchy() -> None:
    for cls in (
        ConfigurationError,
        ValidationError,
        StorageError,
        NotificationError,
        JobExecutionError,
        ComplianceError,
    ):
        assert issubclass(cls, AffiliateAgentError)
