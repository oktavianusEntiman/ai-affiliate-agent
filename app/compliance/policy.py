from app.core.exceptions import ComplianceError
from app.models.account import AccountProfile
from app.models.affiliate import AffiliateProgram
from app.models.enums import AccountStatus, AffiliateRegistrationStatus, PublishingMode


def ensure_publishing_compliant(
    account: AccountProfile,
    program: AffiliateProgram,
) -> None:
    """Enforce Phase 0 compliance rules before any affiliate publishing action."""
    if account.account_id != program.account_id:
        raise ComplianceError(
            "Affiliate program account_id does not match account profile",
            details={
                "account_id": account.account_id,
                "program_account_id": program.account_id,
            },
        )

    if account.platform != program.platform:
        raise ComplianceError(
            "Affiliate program platform does not match account platform",
            details={
                "account_platform": account.platform.value,
                "program_platform": program.platform.value,
            },
        )

    if account.account_status != AccountStatus.ACTIVE:
        raise ComplianceError(
            f"Account '{account.account_id}' is not ACTIVE ({account.account_status.value})",
            details={"account_id": account.account_id, "status": account.account_status.value},
        )

    if account.publishing_mode != PublishingMode.MANUAL_APPROVAL:
        raise ComplianceError(
            "Only MANUAL_APPROVAL publishing mode is permitted in Phase 0",
            details={"account_id": account.account_id},
        )

    if not program.is_eligible_for_publishing():
        raise ComplianceError(
            f"Affiliate program '{program.program_id}' is not eligible for publishing "
            f"(registration={program.registration_status.value}, "
            f"approval={program.approval_status.value})",
            details={
                "program_id": program.program_id,
                "registration_status": program.registration_status.value,
                "approval_status": program.approval_status.value,
                "required_status": AffiliateRegistrationStatus.APPROVED.value,
            },
        )
