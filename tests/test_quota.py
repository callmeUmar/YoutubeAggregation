from datetime import date, datetime, timezone

import pytest
from sqlalchemy.orm import Session

from backend.db.quota import quota_day, record_units, units_used_today


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("moment", "expected_day"),
    [
        # Winter (PST, UTC-8): the quota day flips at 08:00 UTC.
        (utc(2026, 11, 10, 7, 59), date(2026, 11, 9)),
        (utc(2026, 11, 10, 8, 0), date(2026, 11, 10)),
        # Summer (PDT, UTC-7): the quota day flips at 07:00 UTC.
        (utc(2026, 7, 1, 6, 59), date(2026, 6, 30)),
        (utc(2026, 7, 1, 7, 0), date(2026, 7, 1)),
    ],
)
def test_quota_day_resets_at_pacific_midnight(moment: datetime, expected_day: date) -> None:
    assert quota_day(moment) == expected_day


def test_quota_day_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError):
        quota_day(datetime(2026, 11, 10, 12))


def test_record_units_accumulates_within_a_day(db_session: Session) -> None:
    now = utc(2026, 11, 10, 12)
    record_units(db_session, 1, now=now)
    record_units(db_session, 1, now=now)
    total = record_units(db_session, 5, now=now)

    assert total == 7
    assert units_used_today(db_session, now=now) == 7


def test_record_units_buckets_by_pacific_day(db_session: Session) -> None:
    record_units(db_session, 10, now=utc(2026, 11, 10, 7, 59))  # Nov 9 Pacific
    record_units(db_session, 2, now=utc(2026, 11, 10, 8, 0))  # Nov 10 Pacific

    assert units_used_today(db_session, now=utc(2026, 11, 10, 7, 0)) == 10
    assert units_used_today(db_session, now=utc(2026, 11, 10, 20, 0)) == 2


def test_record_units_rejects_negative(db_session: Session) -> None:
    with pytest.raises(ValueError):
        record_units(db_session, -1)
