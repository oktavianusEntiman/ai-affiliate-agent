from pydantic import BaseModel, Field

from app.core.timezone import now_jakarta_iso
from app.models.enums import JobStatus


class JobExecution(BaseModel):
    job_id: str = Field(..., min_length=3)
    idempotency_key: str = Field(..., min_length=3)
    job_type: str = Field(..., min_length=2)
    execution_id: str = Field(..., min_length=3)
    status: JobStatus = Field(default=JobStatus.PENDING)
    started_at: str = Field(default_factory=now_jakarta_iso)
    completed_at: str = Field(default="")
    duration_seconds: float = Field(default=0.0, ge=0.0)
    error_code: str = Field(default="")
    error_message: str = Field(default="")
    retry_count: int = Field(default=0, ge=0)
