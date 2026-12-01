"""What the analysis routes and jobs need, built once per app (overridable in tests)."""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from backend.analysis.keywords import MIN_MENTIONS, TOP_N
from backend.analysis.labels import Labeler, default_labeler
from backend.config import Settings
from backend.jobs.pipeline import PROGRESS_INTERVAL
from backend.jobs.runner import JobRunner
from backend.youtube.client import YouTubeApi
from backend.youtube.errors import MissingApiKey
from backend.youtube.metered import MeteredYouTubeApi

YouTubeApiFactory = Callable[[], YouTubeApi]


@dataclass
class Services:
    settings: Settings
    session_factory: sessionmaker[Session]
    youtube_api: YouTubeApiFactory  # a fresh metered client per request / job
    labeler: Labeler
    runner: JobRunner
    keyword_min_mentions: int = MIN_MENTIONS
    keywords_per_period: int = TOP_N
    progress_interval: float = PROGRESS_INTERVAL  # seconds between a job's progress writes within a phase
    start_lock: threading.Lock = field(default_factory=threading.Lock)  # POST /analyses check-then-start


@dataclass(frozen=True)
class ServiceOverrides:
    """Test hooks: a raw (unmetered) API is wrapped in the quota meter like the real one."""

    raw_youtube_api: Callable[[], Any] | None = None
    labeler: Labeler | None = None
    inline_jobs: bool = False
    keyword_min_mentions: int | None = None
    progress_interval: float | None = None  # 0 = write every progress update


class _NoKeyApi:
    def list(self, resource: str, **params: Any) -> dict[str, Any]:
        raise MissingApiKey("YOUTUBE_API_KEY is not set")


def build_services(
    settings: Settings, session_factory: sessionmaker[Session], overrides: ServiceOverrides | None = None
) -> Services:
    o = overrides or ServiceOverrides()

    def youtube_api() -> YouTubeApi:
        if o.raw_youtube_api is not None:
            raw = o.raw_youtube_api()
        elif not settings.youtube_api_key:
            return _NoKeyApi()  # not metered: no call is made, so no quota is spent
        else:
            from backend.youtube.client import GoogleYouTubeApi

            raw = GoogleYouTubeApi(settings.youtube_api_key)
        return MeteredYouTubeApi(raw, session_factory, settings.quota_soft_limit)

    return Services(
        settings=settings,
        session_factory=session_factory,
        youtube_api=youtube_api,
        labeler=o.labeler or default_labeler(settings.sentiment_batch_size),
        runner=JobRunner(inline=o.inline_jobs),
        keyword_min_mentions=o.keyword_min_mentions or MIN_MENTIONS,
        progress_interval=PROGRESS_INTERVAL if o.progress_interval is None else o.progress_interval,
    )
