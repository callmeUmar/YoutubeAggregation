"""Resolve user input to a stored `Channel` (DB first, then `channels.list`).

Every successful lookup stores the handle or username that was asked for in
`channel_aliases`, along with the channel's own current handle. A repeated
request therefore costs 0 units and works even over the quota limit, including
when the requested handle differs from the channel's current one.

Limitation: an alias is never re-checked, so a handle that later moves to
another channel keeps resolving to the first one.
"""

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.db.models import Channel, ChannelAlias
from backend.db.types import utcnow
from backend.youtube.client import YouTubeApi
from backend.youtube.errors import ChannelNotFound
from backend.youtube.parse import ChannelRef, parse_channel_input


def resolve_channel(session: Session, api: YouTubeApi, raw: str) -> Channel:
    """Return the channel for an ID, @handle or URL. Known channels and aliases cost 0 units."""
    ref = parse_channel_input(raw)
    cached = find_cached_channel(session, ref)
    if cached is not None:
        return cached
    response = api.list("channels", part="snippet,contentDetails", maxResults=1, **_lookup_params(ref))
    items: list[dict[str, Any]] = response.get("items") or []
    if not items:
        raise ChannelNotFound(f"No YouTube channel matches {raw!r}")
    channel = upsert_channel(session, items[0])
    if ref.kind != "id":
        remember_alias(session, ref.kind, ref.value, channel.id)
    session.commit()
    return channel


def find_cached_channel(session: Session, ref: ChannelRef) -> Channel | None:
    if ref.kind == "id":
        return session.get(Channel, ref.value)
    alias = session.get(ChannelAlias, (ref.kind, ref.value.lower()))
    if alias is not None:
        return session.get(Channel, alias.channel_id)
    if ref.kind == "handle":  # channels stored before aliases existed
        return session.scalar(select(Channel).where(Channel.handle == ref.value.lower()))
    return None


def remember_alias(session: Session, kind: str, value: str, channel_id: str) -> None:
    alias = session.get(ChannelAlias, (kind, value.lower()))
    if alias is None:
        session.add(ChannelAlias(kind=kind, value=value.lower(), channel_id=channel_id, updated_at=utcnow()))
    else:
        alias.channel_id = channel_id
        alias.updated_at = utcnow()
    session.flush()


def _lookup_params(ref: ChannelRef) -> dict[str, str]:
    if ref.kind == "id":
        return {"id": ref.value}
    if ref.kind == "handle":
        return {"forHandle": f"@{ref.value}"}
    return {"forUsername": ref.value}


def upsert_channel(session: Session, item: dict[str, Any]) -> Channel:
    snippet = item.get("snippet", {})
    custom_url: str = snippet.get("customUrl") or ""
    handle = custom_url[1:].lower() if custom_url.startswith("@") else None
    channel = session.get(Channel, item["id"]) or Channel(id=item["id"])
    if handle:
        # Handles are unique; if another stored channel still claims this one, it gave it up.
        session.execute(update(Channel).where(Channel.handle == handle, Channel.id != item["id"]).values(handle=None))
    channel.title = snippet.get("title", "")
    channel.handle = handle
    channel.uploads_playlist_id = item["contentDetails"]["relatedPlaylists"]["uploads"]
    session.add(channel)
    session.flush()
    if handle:
        remember_alias(session, "handle", handle, channel.id)
    return channel
