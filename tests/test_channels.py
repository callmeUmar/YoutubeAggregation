import pytest
from sqlalchemy.orm import Session

from backend.youtube.channels import resolve_channel
from backend.youtube.errors import ChannelNotFound
from tests.fakes import CHANNEL_ID, FakeYouTubeApi


def test_resolve_by_handle_uses_for_handle_and_stores_channel(db_session: Session, fake_api: FakeYouTubeApi) -> None:
    channel = resolve_channel(db_session, fake_api, "https://www.youtube.com/@ExampleChannel")

    assert channel.id == CHANNEL_ID
    assert channel.handle == "examplechannel"
    assert channel.uploads_playlist_id == "UUabcdefghijklmnopqrstuv"
    assert fake_api.calls_to("channels") == [
        {"part": "snippet,contentDetails", "maxResults": 1, "forHandle": "@examplechannel"}
    ]


@pytest.mark.parametrize("second_input", ["@examplechannel", CHANNEL_ID, f"youtube.com/channel/{CHANNEL_ID}"])
def test_cached_channel_costs_no_api_call(db_session: Session, fake_api: FakeYouTubeApi, second_input: str) -> None:
    resolve_channel(db_session, fake_api, "@examplechannel")
    fake_api.calls.clear()

    assert resolve_channel(db_session, fake_api, second_input).id == CHANNEL_ID
    assert fake_api.calls == []


def test_resolve_by_id_uses_id_param(db_session: Session, fake_api: FakeYouTubeApi) -> None:
    resolve_channel(db_session, fake_api, CHANNEL_ID)

    assert fake_api.calls_to("channels")[0]["id"] == CHANNEL_ID


def test_unknown_channel_raises_channel_not_found(db_session: Session, fake_api: FakeYouTubeApi) -> None:
    with pytest.raises(ChannelNotFound):
        resolve_channel(db_session, fake_api, "@nobody-here")
    assert len(fake_api.calls) == 1


def test_unsupported_url_fails_before_any_api_call(db_session: Session, fake_api: FakeYouTubeApi) -> None:
    with pytest.raises(ChannelNotFound):
        resolve_channel(db_session, fake_api, "https://www.youtube.com/c/Custom")
    assert fake_api.calls == []
