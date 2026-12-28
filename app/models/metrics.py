from datetime import date
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.core.timezone import now_jakarta_iso
from app.models.enums import Platform


class ContentMetric(BaseModel):
    metric_id: str = Field(..., min_length=4, pattern=r"^MTR-[A-Z0-9-]+$")
    content_id: str = Field(..., min_length=4, pattern=r"^CNT-[A-Z0-9-]+$")
    account_id: str = Field(..., min_length=4, pattern=r"^ACC-[A-Z0-9-]+$")
    product_id: str = Field(..., min_length=4, pattern=r"^PRD-[A-Z0-9-]+$")
    platform: Platform
    metric_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    views: int = Field(default=0, ge=0)
    clicks: int = Field(default=0, ge=0)
    orders: int = Field(default=0, ge=0)
    commission_idr: int = Field(default=0, ge=0)
    source_type: str = Field(default="MANUAL")
    notes: str = Field(default="")
    created_at: str = Field(default_factory=now_jakarta_iso)
    updated_at: str = Field(default_factory=now_jakarta_iso)

    @field_validator("metric_date")
    @classmethod
    def validate_iso_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value

    @field_validator("source_type")
    @classmethod
    def validate_source_type(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"MANUAL", "CSV_IMPORT", "OFFICIAL_API"}:
            raise ValueError("source_type must be MANUAL, CSV_IMPORT, or OFFICIAL_API")
        return normalized

    @property
    def ctr(self) -> float:
        """Click-through rate (clicks / views)."""
        if self.views == 0:
            return 0.0
        return self.clicks / self.views

    @property
    def cvr(self) -> float:
        """Conversion rate (orders / clicks)."""
        if self.clicks == 0:
            return 0.0
        return self.orders / self.clicks

    def to_sheet_row(self) -> dict[str, Any]:
        """Serialize model to a flat dict suitable for Google Sheets."""
        data = self.model_dump()
        data["platform"] = self.platform.value
        return data
