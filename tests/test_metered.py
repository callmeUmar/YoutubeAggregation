import logging

import pytest
from sqlalchemy.orm import Session, sessionmaker

from backend.db.quota import record_units, units_used_today
from backend.youtube.errors import QuotaExhausted, YouTubeApiError
from backend.youtube.metered import MeteredYouTubeApi
from tests.fakes import FakeYouTubeApi


def test_each_call_records_one_unit_and_logs(
    session_factory: sessionmaker[Session], fake_api: FakeYouTubeApi, caplog: pytest.LogCaptureFixture
) -> None:
    api = MeteredYouTubeApi(fake_api, session_factory, soft_limit=8000)

    with caplog.at_level(logging.INFO, logger="backend.youtube.quota"):
        api.list("channels", forHandle="@examplechannel")
        api.list("channels", forHandle="@examplechannel")

    assert api.units_used == 2
    with session_factory() as session:
        assert units_used_today(session) == 2
    assert "channels.list units=1 day_total=2" in caplog.text


def test_soft_limit_blocks_calls_without_hitting_the_api(
    session_factory: sessionmaker[Session], fake_api: FakeYouTubeApi
) -> None:
    with session_factory() as session:
        record_units(session, 8000)
        session.commit()
    api = MeteredYouTubeApi(fake_api, session_factory, soft_limit=8000)

    with pytest.raises(QuotaExhausted):
        api.list("channels", forHandle="@examplechannel")

    assert fake_api.calls == []
    with session_factory() as session:
        assert units_used_today(session) == 8000


def test_failed_calls_still_cost_a_unit(session_factory: sessionmaker[Session], fake_api: FakeYouTubeApi) -> None:
    fake_api.playlist[None] = YouTubeApiError("boom", status=500)
    api = MeteredYouTubeApi(fake_api, session_factory, soft_limit=8000)

    with pytest.raises(YouTubeApiError):
        api.list("playlistItems", playlistId="UU1")

    with session_factory() as session:
        assert units_used_today(session) == 1
