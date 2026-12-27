from enum import StrEnum


class Platform(StrEnum):
    TIKTOK = "TIKTOK"
    SHOPEE = "SHOPEE"
    YOUTUBE = "YOUTUBE"
    INSTAGRAM = "INSTAGRAM"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    SUSPENDED = "SUSPENDED"


class PublishingMode(StrEnum):
    MANUAL_APPROVAL = "MANUAL_APPROVAL"


class AffiliateRegistrationStatus(StrEnum):
    NOT_REGISTERED = "NOT_REGISTERED"
    APPLIED = "APPLIED"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUSPENDED = "SUSPENDED"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    RETRY = "RETRY"
    CANCELLED = "CANCELLED"


class HealthStatus(StrEnum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNHEALTHY = "UNHEALTHY"
