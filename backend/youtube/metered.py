"""Quota metering around any `YouTubeApi`.

Every call costs 1 unit. Before a call, today's total (Pacific quota day) is
checked against the soft limit; at or above it the call is refused with
`QuotaExhausted` so the caller falls back to cached data. The unit is recorded
and committed in its own transaction *before* the request, because YouTube
charges for failed calls too.
"""

import logging
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from backend.db.quota import record_units, units_used_today
from backend.youtube.client import YouTubeApi
from backend.youtube.errors import QuotaExhausted

log = logging.getLogger("backend.youtube.quota")

UNITS_PER_CALL = 1


class MeteredYouTubeApi:
    def __init__(self, inner: YouTubeApi, session_factory: sessionmaker[Session], soft_limit: int) -> None:
        self._inner = inner
        self._session_factory = session_factory
        self._soft_limit = soft_limit
        self.units_used = 0  # units spent through this instance (one collection run)

    def list(self, resource: str, **params: Any) -> dict[str, Any]:
        day_total = self._reserve_unit()
        self.units_used += UNITS_PER_CALL
        log.info("youtube call %s.list units=%d day_total=%d", resource, UNITS_PER_CALL, day_total)
        return self._inner.list(resource, **params)

    def _reserve_unit(self) -> int:
        with self._session_factory() as session:
            used = units_used_today(session)
            if used >= self._soft_limit:
                log.warning("quota soft limit reached: %d/%d units today", used, self._soft_limit)
                raise QuotaExhausted(f"daily quota soft limit of {self._soft_limit} units reached")
            total = record_units(session, UNITS_PER_CALL)
            session.commit()
            return total
