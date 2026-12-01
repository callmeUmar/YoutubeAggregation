"""YouTube API quota bookkeeping.

The YouTube quota day resets at midnight Pacific time (America/Los_Angeles,
DST-aware), so usage is bucketed by the Pacific calendar date, not the UTC date.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from backend.db.models import QuotaUsage
from backend.db.types import utcnow

PACIFIC = ZoneInfo("America/Los_Angeles")


def quota_day(now: datetime | None = None) -> date:
    """The quota day (Pacific calendar date) that `now` falls in."""
    moment = now or utcnow()
    if moment.tzinfo is None:
        raise ValueError("quota_day requires a timezone-aware datetime")
    return moment.astimezone(PACIFIC).date()


def next_quota_reset(now: datetime | None = None) -> datetime:
    """When the current quota day ends: the next midnight Pacific time, in UTC."""
    tomorrow = quota_day(now) + timedelta(days=1)
    return datetime.combine(tomorrow, time.min, tzinfo=PACIFIC).astimezone(timezone.utc)


def units_used_today(session: Session, now: datetime | None = None) -> int:
    """Units spent so far in the current quota day (0 if none recorded)."""
    units = session.scalar(select(QuotaUsage.units).where(QuotaUsage.day == quota_day(now)))
    return units or 0


def record_units(session: Session, units: int = 1, now: datetime | None = None) -> int:
    """Atomically add `units` to today's counter and return the new total.

    Uses INSERT ... ON CONFLICT DO UPDATE so concurrent callers never lose
    increments. Commits are left to the caller.
    """
    if units < 0:
        raise ValueError("units must be non-negative")
    day = quota_day(now)
    dialect = session.get_bind().dialect.name
    insert = postgresql.insert if dialect == "postgresql" else sqlite.insert
    stmt = insert(QuotaUsage).values(day=day, units=units, updated_at=utcnow())
    stmt = stmt.on_conflict_do_update(
        index_elements=[QuotaUsage.day],
        set_={"units": QuotaUsage.units + units, "updated_at": utcnow()},
    )
    session.execute(stmt)
    return units_used_today(session, now)
