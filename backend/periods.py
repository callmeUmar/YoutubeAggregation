"""Date periods used to compare comments.

A period is a range of whole calendar days, both ends inclusive, in UTC:
`{"from": "2026-01-01", "to": "2026-01-31"}` covers 2026-01-01T00:00Z up to
(but not including) 2026-02-01T00:00Z.
"""

from datetime import date, datetime, time, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Period(BaseModel):
    model_config = ConfigDict(populate_by_name=True, frozen=True)

    start: date = Field(alias="from")
    end: date = Field(alias="to")

    @model_validator(mode="after")
    def _check_order(self) -> "Period":
        if self.start > self.end:
            raise ValueError("period 'from' must be on or before 'to'")
        return self

    @property
    def start_utc(self) -> datetime:
        return datetime.combine(self.start, time.min, tzinfo=timezone.utc)

    @property
    def end_utc_exclusive(self) -> datetime:
        return datetime.combine(self.end + timedelta(days=1), time.min, tzinfo=timezone.utc)

    def contains(self, moment: datetime) -> bool:
        return self.start_utc <= moment < self.end_utc_exclusive


def earliest_start(periods: dict[str, Period]) -> datetime:
    """The earliest moment any period needs (where video paging can stop)."""
    return min(p.start_utc for p in periods.values())
