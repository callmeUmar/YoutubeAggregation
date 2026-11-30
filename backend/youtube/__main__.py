"""Manual collection run against the LIVE YouTube API (spends real quota).

    python -m backend.youtube @handle 2026-01-01:2026-01-31 2026-02-01:2026-02-28

Prints the CollectionReport as JSON. Uses DATABASE_URL and YOUTUBE_API_KEY from `.env`.
"""

import argparse
import logging
import sys
from datetime import date

from backend.config import get_settings
from backend.db.migrate import run_migrations
from backend.db.session import make_engine, make_session_factory
from backend.periods import Period
from backend.youtube.channels import resolve_channel
from backend.youtube.client import GoogleYouTubeApi
from backend.youtube.collector import collect
from backend.youtube.errors import YouTubeError
from backend.youtube.metered import MeteredYouTubeApi


def _period(text: str) -> Period:
    start, _, end = text.partition(":")
    return Period(start=date.fromisoformat(start), end=date.fromisoformat(end or start))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.youtube", description=__doc__.splitlines()[0])
    parser.add_argument("channel", help="channel ID, @handle or URL")
    parser.add_argument("period_a", type=_period, help="FROM:TO, e.g. 2026-01-01:2026-01-31")
    parser.add_argument("period_b", type=_period, help="FROM:TO")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    settings = get_settings()
    engine = make_engine(settings.database_url)
    run_migrations(engine)
    factory = make_session_factory(engine)
    api = MeteredYouTubeApi(GoogleYouTubeApi(settings.youtube_api_key), factory, settings.quota_soft_limit)
    with factory() as session:
        try:
            channel = resolve_channel(session, api, args.channel)
            report = collect(
                session,
                api,
                channel,
                {"A": args.period_a, "B": args.period_b},
                settings,
                on_progress=lambda step, done, total: print(f"  {step} {done}/{total}", file=sys.stderr),
            )
        except YouTubeError as exc:
            print(f"error: {exc.code}: {exc}", file=sys.stderr)
            return 1
    print(report.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
