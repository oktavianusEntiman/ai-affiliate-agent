import pytest
from pydantic import ValidationError

from app.models.account import AccountProfile
from app.models.affiliate import AffiliateProgram
from app.models.audit import AuditLogEntry
from app.models.enums import (
    AffiliateRegistrationStatus,
    HealthStatus,
    JobStatus,
    Platform,
)
from app.models.health import SystemHealthCheck
from app.models.job import JobExecution


def test_valid_account_profile() -> None:
    account = AccountProfile(
        account_id="ACC-TT-GADGET",
        account_name="Gadget Daily ID",
        platform=Platform.TIKTOK,
        niche_id="gadget",
        niche_name="Gadget",
    )
    assert account.language == "id"
    assert account.timezone == "Asia/Jakarta"


def test_invalid_account_id_rejected() -> None:
    with pytest.raises(ValidationError):
        AccountProfile(
            account_id="invalid_id",
            account_name="Bad Account",
            platform=Platform.TIKTOK,
            niche_id="gadget",
            niche_name="Gadget",
        )


def test_affiliate_not_registered_is_not_eligible() -> None:
    program = AffiliateProgram(
        program_id="PRG-001",
        account_id="ACC-SH-GADGET",
        platform=Platform.SHOPEE,
    )
    assert program.registration_status == AffiliateRegistrationStatus.NOT_REGISTERED
    assert program.is_eligible_for_publishing() is False


def test_affiliate_approved_is_eligible() -> None:
    program = AffiliateProgram(
        program_id="PRG-002",
        account_id="ACC-SH-HOME",
        platform=Platform.SHOPEE,
        registration_status=AffiliateRegistrationStatus.APPROVED,
        approval_status=AffiliateRegistrationStatus.APPROVED,
    )
    assert program.is_eligible_for_publishing() is True


def test_job_audit_and_health_models() -> None:
    job = JobExecution(
        job_id="JOB-001",
        idempotency_key="idem-001",
        job_type="health_check",
        execution_id="exec-001",
    )
    assert job.status == JobStatus.PENDING

    audit = AuditLogEntry(
        audit_id="AUD-001",
        actor="system",
        action="init",
        resource_type="app",
        resource_id="ai-affiliate-agent",
        result="SUCCESS",
    )
    assert audit.result == "SUCCESS"

    health = SystemHealthCheck(
        check_id="CHK-001",
        component="config",
        status=HealthStatus.HEALTHY,
        response_time_ms=1.2,
    )
    assert health.status == HealthStatus.HEALTHY
