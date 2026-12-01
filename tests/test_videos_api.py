"""GET /videos: the same newest-N-per-period selection the analysis uses, same quota rules and errors."""

from typing import Any

from tests.test_analyses_api import BODY, Harness, h, run  # noqa: F401  (h is a fixture)

QUERY = {"channel": "@examplechannel", "aStart": "2026-01-01", "aEnd": "2026-01-31", "bStart": "2026-02-01", "bEnd": "2026-03-31"}


def videos(client: Any, **overrides: str) -> Any:
    return client.get("/videos", params={**QUERY, **overrides})


def test_lists_both_periods_oldest_first_with_thumbnails(h: Harness) -> None:
    response = videos(h.client())

    assert response.status_code == 200
    assert [(v["id"], v["period"]) for v in response.json()] == [
        ("vidJan2026a", "A"),
        ("vidFeb2026a", "B"),
        ("vidMar2026a", "B"),
    ]
    first = response.json()[0]
    assert first["thumbnailUrl"] == "https://i.ytimg.com/vi/vidJan2026a/mqdefault.jpg"
    assert first["publishedAt"] == "2026-01-20T15:00:00Z" and first["title"]


def test_uses_the_analysis_selection_newest_n_per_period(h: Harness) -> None:
    client = h.client(max_videos_per_period=1)
    listed = [v["id"] for v in videos(client).json()]
    job = run(client)

    assert listed == ["vidJan2026a", "vidMar2026a"]  # only the newest video in B
    assert job["result"]["periods"]["B"]["videoCount"] == 1 and job["result"]["periods"]["B"]["videoCapHit"] is True


def test_repeat_requests_are_served_from_cache(h: Harness) -> None:
    client = h.client()
    videos(client)
    calls = len(h.api.calls)
    assert videos(client, channel="youtube.com/@ExampleChannel").status_code == 200
    assert len(h.api.calls) == calls


def test_cached_videos_are_returned_when_the_quota_is_exhausted(h: Harness) -> None:
    client = h.client()
    fresh = videos(client).json()
    h.make_cache_stale()
    h.exhaust_quota()
    assert videos(client).json() == fresh


def test_unknown_channel_over_quota_is_429_with_retry_at(h: Harness) -> None:
    client = h.client()
    h.exhaust_quota()
    response = videos(client)
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "QUOTA_EXHAUSTED" and response.json()["error"]["retryAt"]


def test_known_channel_without_cached_videos_over_quota_is_429(h: Harness) -> None:
    client = h.client()
    videos(client, aStart="2020-01-01", aEnd="2020-01-02", bStart="2020-01-03", bEnd="2020-01-04")  # caches the channel only
    from sqlalchemy import update

    from backend.db.models import Channel, Video

    with h.sessions() as s:
        s.execute(update(Channel).values(synced_from=None, last_refreshed_at=None))
        s.query(Video).delete()
        s.commit()
    h.exhaust_quota()
    response = videos(client)
    assert response.status_code == 429 and response.json()["error"]["code"] == "QUOTA_EXHAUSTED"


def test_errors_use_the_envelope(h: Harness) -> None:
    client = h.client()
    not_found = videos(client, channel="@nobody-here")
    assert (not_found.status_code, not_found.json()["error"]["code"]) == (404, "INVALID_CHANNEL")
    custom_url = videos(client, channel="https://www.youtube.com/c/Custom")
    assert custom_url.json()["error"]["code"] == "INVALID_CHANNEL"
    overlap = videos(client, aEnd="2026-02-15")
    assert (overlap.status_code, overlap.json()["error"]["code"]) == (422, "INVALID_REQUEST")
    assert "overlap" in overlap.json()["error"]["message"]
    missing = client.get("/videos", params={"channel": "@examplechannel"})
    assert missing.json()["error"]["code"] == "INVALID_REQUEST" and "aStart" in missing.json()["error"]["message"]
