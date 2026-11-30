"""Resolve user input to a stored `Channel` (DB first, then `channels.list`)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Channel
from backend.youtube.client import YouTubeApi
from backend.youtube.errors import ChannelNotFound
from backend.youtube.parse import ChannelRef, parse_channel_input


def resolve_channel(session: Session, api: YouTubeApi, raw: str) -> Channel:
    """Return the channel for an ID, @handle or URL. Cached channels cost 0 units."""
    ref = parse_channel_input(raw)
    cached = find_cached_channel(session, ref)
    if cached is not None:
        return cached
    response = api.list("channels", part="snippet,contentDetails", maxResults=1, **_lookup_params(ref))
    items: list[dict[str, Any]] = response.get("items") or []
    if not items:
        raise ChannelNotFound(f"No YouTube channel matches {raw!r}")
    channel = upsert_channel(session, items[0])
    session.commit()
    return channel


def find_cached_channel(session: Session, ref: ChannelRef) -> Channel | None:
    if ref.kind == "id":
        return session.get(Channel, ref.value)
    if ref.kind == "handle":
        return session.scalar(select(Channel).where(Channel.handle == ref.value))
    return None  # legacy usernames are not stored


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
    channel.title = snippet.get("title", "")
    channel.handle = handle
    channel.uploads_playlist_id = item["contentDetails"]["relatedPlaylists"]["uploads"]
    session.add(channel)
    session.flush()
    return channel
