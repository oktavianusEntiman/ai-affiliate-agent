from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.core.timezone import now_jakarta_iso
from app.models.enums import ContentFormat, ContentStatus, Platform


class ContentItem(BaseModel):
    content_id: str = Field(..., min_length=4, pattern=r"^CNT-[A-Z0-9-]+$")
    account_id: str = Field(..., min_length=4, pattern=r"^ACC-[A-Z0-9-]+$")
    product_id: str = Field(..., min_length=4, pattern=r"^PRD-[A-Z0-9-]+$")
    platform: Platform
    content_format: ContentFormat
    language: str = Field(default="id")
    title: str = Field(..., min_length=3)
    body_text: str = Field(..., min_length=5)
    media_prompt: str = Field(default="")
    affiliate_url: str = Field(..., min_length=10)
    status: ContentStatus = Field(default=ContentStatus.DRAFT)
    approved_by: str = Field(default="")
    approved_at: str = Field(default="")
    scheduled_at: str = Field(default="")
    notes: str = Field(default="")
    created_at: str = Field(default_factory=now_jakarta_iso)
    updated_at: str = Field(default_factory=now_jakarta_iso)

    @field_validator("affiliate_url")
    @classmethod
    def validate_https_url(cls, value: str) -> str:
        cleaned = value.strip()
        parsed = urlparse(cleaned)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("affiliate_url must be a valid https:// URL")
        return cleaned

    def to_sheet_row(self) -> dict[str, Any]:
        """Serialize model to a flat dict suitable for Google Sheets."""
        data = self.model_dump()
        data["platform"] = self.platform.value
        data["content_format"] = self.content_format.value
        data["status"] = self.status.value
        return data
