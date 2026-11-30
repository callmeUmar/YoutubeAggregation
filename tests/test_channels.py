from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.db.models import Channel, ChannelAlias
from backend.youtube.channels import resolve_channel
from backend.youtube.errors import QuotaExhausted
from backend.youtube.metered import MeteredYouTubeApi
from backend.youtube.errors import ChannelNotFound
from tests.fakes import CHANNEL_ID, FakeYouTubeApi, load_fixture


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


class RenamedChannelApi(FakeYouTubeApi):
    """The channel answers to @oldname and /user/OldUser, but its current handle is @examplechannel."""

    def _channels(self, params: dict[str, Any]) -> dict[str, Any]:
        if params.get("forHandle") == "@oldname" or params.get("forUsername") == "OldUser":
            return load_fixture("channels/by_handle.json")
        return super()._channels(params)


def aliases(session: Session) -> set[tuple[str, str, str]]:
    return {(a.kind, a.value, a.channel_id) for a in session.scalars(select(ChannelAlias))}


def test_requested_handle_and_current_handle_are_both_remembered(db_session: Session) -> None:
    api = RenamedChannelApi()
    channel = resolve_channel(db_session, api, "@OldName")

    assert channel.handle == "examplechannel"
    assert aliases(db_session) == {("handle", "oldname", CHANNEL_ID), ("handle", "examplechannel", CHANNEL_ID)}
    api.calls.clear()
    for again in ("@oldname", "youtube.com/@OldName", "@examplechannel"):
        assert resolve_channel(db_session, api, again).id == CHANNEL_ID
    assert api.calls == []


def test_legacy_username_is_remembered(db_session: Session) -> None:
    api = RenamedChannelApi()
    resolve_channel(db_session, api, "https://www.youtube.com/user/OldUser")
    api.calls.clear()

    assert resolve_channel(db_session, api, "youtube.com/user/olduser").id == CHANNEL_ID
    assert api.calls == []


def test_known_alias_resolves_even_over_the_quota_limit(
    db_session: Session, session_factory: sessionmaker[Session]
) -> None:
    api = RenamedChannelApi()
    resolve_channel(db_session, api, "@oldname")
    exhausted = MeteredYouTubeApi(api, session_factory, soft_limit=0)  # every call would be refused

    assert resolve_channel(db_session, exhausted, "@oldname").id == CHANNEL_ID
    with pytest.raises(QuotaExhausted):  # an unknown handle still needs the API
        resolve_channel(db_session, exhausted, "@someoneelse")


def test_channels_stored_before_aliases_still_resolve_by_handle(db_session: Session, fake_api: FakeYouTubeApi) -> None:
    resolve_channel(db_session, fake_api, "@examplechannel")
    db_session.query(ChannelAlias).delete()
    db_session.commit()
    fake_api.calls.clear()

    assert resolve_channel(db_session, fake_api, "@examplechannel").id == CHANNEL_ID
    assert fake_api.calls == []


def test_handle_taken_over_by_another_channel_moves(db_session: Session, fake_api: FakeYouTubeApi) -> None:
    db_session.add(Channel(id="UCold", handle="examplechannel", title="Old", uploads_playlist_id="UUold"))
    db_session.commit()

    resolve_channel(db_session, fake_api, CHANNEL_ID)  # the API says this channel now owns @examplechannel

    assert db_session.get(Channel, "UCold").handle is None
    assert db_session.get(Channel, CHANNEL_ID).handle == "examplechannel"
