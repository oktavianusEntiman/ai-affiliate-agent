from datetime import datetime
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Jakarta"


def get_timezone(tz_name: str = DEFAULT_TIMEZONE) -> ZoneInfo:
    """Return a ZoneInfo object for the configured timezone."""
    return ZoneInfo(tz_name)


def now_in_timezone(tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    """Return current timezone-aware datetime."""
    return datetime.now(tz=get_timezone(tz_name))


def now_jakarta_iso() -> str:
    """Return current Asia/Jakarta timestamp as ISO-8601 string."""
    return now_in_timezone(DEFAULT_TIMEZONE).isoformat()
