from typing import Final

from app.core.exceptions import ComplianceError
from app.core.timezone import now_jakarta_iso
from app.models.affiliate import AffiliateProgram
from app.models.enums import AffiliateRegistrationStatus

ALLOWED_AFFILIATE_TRANSITIONS: Final[
    dict[AffiliateRegistrationStatus, frozenset[AffiliateRegistrationStatus]]
] = {
    AffiliateRegistrationStatus.NOT_REGISTERED: frozenset(
        {AffiliateRegistrationStatus.APPLIED}
    ),
    AffiliateRegistrationStatus.APPLIED: frozenset(
        {
            AffiliateRegistrationStatus.PENDING,
            AffiliateRegistrationStatus.APPROVED,
            AffiliateRegistrationStatus.REJECTED,
        }
    ),
    AffiliateRegistrationStatus.PENDING: frozenset(
        {
            AffiliateRegistrationStatus.APPROVED,
            AffiliateRegistrationStatus.REJECTED,
        }
    ),
    AffiliateRegistrationStatus.APPROVED: frozenset(
        {AffiliateRegistrationStatus.SUSPENDED}
    ),
    AffiliateRegistrationStatus.REJECTED: frozenset(
        {AffiliateRegistrationStatus.APPLIED}
    ),
    AffiliateRegistrationStatus.SUSPENDED: frozenset(
        {
            AffiliateRegistrationStatus.APPLIED,
            AffiliateRegistrationStatus.APPROVED,
        }
    ),
}


def can_transition(
    current_status: AffiliateRegistrationStatus,
    target_status: AffiliateRegistrationStatus,
) -> bool:
    """Return True if moving from current_status to target_status is allowed."""
    if current_status == target_status:
        return True
    allowed = ALLOWED_AFFILIATE_TRANSITIONS.get(current_status, frozenset())
    return target_status in allowed


def transition_affiliate_status(
    program: AffiliateProgram,
    target_status: AffiliateRegistrationStatus,
    *,
    notes: str = "",
    registration_date: str | None = None,
) -> AffiliateProgram:
    """Return a new AffiliateProgram with validated status transition."""
    current = program.registration_status
    if not can_transition(current, target_status):
        allowed = sorted(s.value for s in ALLOWED_AFFILIATE_TRANSITIONS.get(current, frozenset()))
        raise ComplianceError(
            f"Invalid affiliate status transition: {current.value} -> {target_status.value}",
            details={
                "program_id": program.program_id,
                "current_status": current.value,
                "target_status": target_status.value,
                "allowed_targets": allowed,
            },
        )

    now_iso = now_jakarta_iso()
    updated = program.model_copy(deep=True)
    updated.registration_status = target_status
    updated.approval_status = target_status
    updated.affiliate_link_status = (
        "ENABLED" if target_status == AffiliateRegistrationStatus.APPROVED else "DISABLED"
    )
    if registration_date is not None:
        updated.registration_date = registration_date
    elif target_status == AffiliateRegistrationStatus.APPLIED and not updated.registration_date:
        updated.registration_date = now_iso[:10]

    if notes:
        updated.notes = notes
    updated.updated_at = now_iso
    return updated
