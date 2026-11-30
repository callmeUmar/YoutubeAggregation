"""Parse YouTube's RFC 3339 timestamps into aware UTC datetimes."""

from datetime import datetime, timezone


def parse_yt_datetime(value: str) -> datetime:
    """'2026-02-20T10:00:00Z' (optionally with fractional seconds) -> aware UTC datetime."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
