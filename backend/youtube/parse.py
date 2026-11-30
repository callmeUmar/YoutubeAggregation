"""Parse what a user typed into a channel reference (no API calls).

Accepted:
  UCxxxxxxxxxxxxxxxxxxxxxx                     -> id
  @handle  /  handle                           -> handle
  https://www.youtube.com/channel/UC...        -> id
  https://www.youtube.com/@handle[/videos]     -> handle
  https://www.youtube.com/user/LegacyName      -> username
Rejected (ChannelNotFound): /c/ custom URLs (only resolvable via search, 100
units), non-YouTube URLs, empty or malformed input.
"""

import re
from typing import Literal
from urllib.parse import unquote, urlparse

from pydantic import BaseModel

from backend.youtube.errors import ChannelNotFound

CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
BARE_HANDLE_RE = re.compile(r"^[A-Za-z0-9._-]{3,30}$")


class ChannelRef(BaseModel):
    kind: Literal["id", "handle", "username"]
    value: str  # handles are lowercase, without "@"


def parse_channel_input(raw: str) -> ChannelRef:
    text = raw.strip()
    if CHANNEL_ID_RE.match(text):
        return ChannelRef(kind="id", value=text)
    if text.startswith("@"):
        return _handle(text[1:], raw)
    if "youtube.com" in text.lower() or text.lower().startswith(("http://", "https://")):
        return _parse_url(text, raw)
    if BARE_HANDLE_RE.match(text):
        return _handle(text, raw)
    raise ChannelNotFound(f"Not a channel ID, @handle or YouTube channel URL: {raw!r}")


def _handle(value: str, raw: str) -> ChannelRef:
    handle = unquote(value).strip().lower()
    if not handle or "/" in handle or any(c.isspace() for c in handle):
        raise ChannelNotFound(f"Invalid handle: {raw!r}")
    return ChannelRef(kind="handle", value=handle)


def _parse_url(text: str, raw: str) -> ChannelRef:
    url = urlparse(text if "://" in text else f"https://{text}")
    host = (url.hostname or "").lower()
    if not (host == "youtube.com" or host.endswith(".youtube.com")):
        raise ChannelNotFound(f"Not a YouTube URL: {raw!r}")
    parts = [p for p in url.path.split("/") if p]
    if parts and parts[0].startswith("@"):
        return _handle(parts[0][1:], raw)
    if len(parts) >= 2 and parts[0] == "channel" and CHANNEL_ID_RE.match(parts[1]):
        return ChannelRef(kind="id", value=parts[1])
    if len(parts) >= 2 and parts[0] == "user":
        return ChannelRef(kind="username", value=unquote(parts[1]))
    raise ChannelNotFound(f"Unsupported channel URL (use the @handle or /channel/ URL): {raw!r}")
