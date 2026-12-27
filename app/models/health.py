from pydantic import BaseModel, Field

from app.core.timezone import now_jakarta_iso
from app.models.enums import HealthStatus


class SystemHealthCheck(BaseModel):
    check_id: str = Field(..., min_length=3)
    component: str = Field(..., min_length=2)
    status: HealthStatus
    checked_at: str = Field(default_factory=now_jakarta_iso)
    response_time_ms: float = Field(default=0.0, ge=0.0)
    error_message: str = Field(default="")
