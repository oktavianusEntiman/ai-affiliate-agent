import json
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.core.timezone import now_jakarta_iso
from app.models.enums import Platform, ProductSourceType, ProductStatus


class ProductItem(BaseModel):
    product_id: str = Field(..., min_length=3, pattern=r"^PRD-[A-Z0-9-]+$")
    niche_id: str = Field(..., min_length=2)
    platform: Platform
    product_name: str = Field(..., min_length=2)
    category: str = Field(default="")
    price_idr: int = Field(..., ge=0)
    affiliate_url: str = Field(..., min_length=10)
    source_type: ProductSourceType = Field(default=ProductSourceType.MANUAL)
    verified_claims: list[str] = Field(default_factory=list)
    status: ProductStatus = Field(default=ProductStatus.ACTIVE)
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

    @field_validator("verified_claims", mode="before")
    @classmethod
    def parse_verified_claims(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return []
            if text.startswith("["):
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [part.strip() for part in text.split(";") if part.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    def to_sheet_row(self) -> dict[str, Any]:
        """Serialize model to a flat dict suitable for Google Sheets."""
        data = self.model_dump()
        data["platform"] = self.platform.value
        data["source_type"] = self.source_type.value
        data["status"] = self.status.value
        data["verified_claims"] = json.dumps(self.verified_claims, ensure_ascii=False)
        return data
