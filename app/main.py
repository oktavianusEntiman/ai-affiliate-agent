from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.timezone import now_jakarta_iso


def bootstrap() -> dict[str, str]:
    """Initialize configuration and logging for Phase 0 Step 0.1."""
    settings = get_settings()
    logger = configure_logging(settings.log_level)
    logger.info(
        "Application foundation initialized",
        extra={
            "extra_fields": {
                "app_name": settings.app_name,
                "app_env": settings.app_env,
                "timezone": settings.timezone,
            }
        },
    )
    return {
        "app_name": settings.app_name,
        "app_env": settings.app_env,
        "timezone": settings.timezone,
        "timestamp": now_jakarta_iso(),
        "status": "OK",
    }


if __name__ == "__main__":
    bootstrap()
