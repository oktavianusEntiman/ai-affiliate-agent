from pydantic import BaseModel, Field

from app.core.timezone import now_jakarta_iso
from app.models.enums import AffiliateRegistrationStatus, Platform


class AffiliateProgram(BaseModel):
    program_id: str = Field(..., min_length=3)
    account_id: str = Field(..., min_length=3)
    platform: Platform
    registration_status: AffiliateRegistrationStatus = Field(
        default=AffiliateRegistrationStatus.NOT_REGISTERED
    )
    registration_date: str = Field(default="")
    approval_status: AffiliateRegistrationStatus = Field(
        default=AffiliateRegistrationStatus.NOT_REGISTERED
    )
    affiliate_link_status: str = Field(default="DISABLED")
    notes: str = Field(default="")
    updated_at: str = Field(default_factory=now_jakarta_iso)

    def is_eligible_for_publishing(self) -> bool:
        """Only explicitly APPROVED affiliate programs may publish affiliate content."""
        return (
            self.registration_status == AffiliateRegistrationStatus.APPROVED
            and self.approval_status == AffiliateRegistrationStatus.APPROVED
        )
