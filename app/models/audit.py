from pydantic import BaseModel, Field

from app.core.timezone import now_jakarta_iso


class AuditLogEntry(BaseModel):
    audit_id: str = Field(..., min_length=3)
    timestamp: str = Field(default_factory=now_jakarta_iso)
    actor: str = Field(..., min_length=2)
    action: str = Field(..., min_length=2)
    resource_type: str = Field(..., min_length=2)
    resource_id: str = Field(..., min_length=1)
    result: str = Field(..., min_length=2)
    metadata: str = Field(default="{}")
