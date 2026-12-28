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


class ProductSourceType(StrEnum):
    MANUAL = "MANUAL"
    CSV_IMPORT = "CSV_IMPORT"
    OFFICIAL_API = "OFFICIAL_API"


class ProductStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class ContentFormat(StrEnum):
    IMAGE_POST = "IMAGE_POST"
    SHORT_VIDEO = "SHORT_VIDEO"
    PRODUCT_REVIEW = "PRODUCT_REVIEW"
    PRODUCT_COMPARISON = "PRODUCT_COMPARISON"


class ContentStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    READY_TO_PUBLISH = "READY_TO_PUBLISH"
    PUBLISHED = "PUBLISHED"
