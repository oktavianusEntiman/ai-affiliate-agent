from pydantic import BaseModel, Field

from app.core.timezone import DEFAULT_TIMEZONE, now_jakarta_iso
from app.models.enums import AccountStatus, Platform, PublishingMode


class AccountProfile(BaseModel):
    account_id: str = Field(..., min_length=3, pattern=r"^ACC-[A-Z]+-[A-Z0-9-]+$")
    account_name: str = Field(..., min_length=2)
    platform: Platform
    niche_id: str = Field(..., min_length=2)
    niche_name: str = Field(..., min_length=2)
    language: str = Field(default="id")
    timezone: str = Field(default=DEFAULT_TIMEZONE)
    account_status: AccountStatus = Field(default=AccountStatus.ACTIVE)
    publishing_mode: PublishingMode = Field(default=PublishingMode.MANUAL_APPROVAL)
    created_at: str = Field(default_factory=now_jakarta_iso)
    updated_at: str = Field(default_factory=now_jakarta_iso)
