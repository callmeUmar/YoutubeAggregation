"""A fixture-backed stand-in for the YouTube API. Never touches the network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.youtube.errors import YouTubeError, error_from_response

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
CHANNEL_ID = "UCabcdefghijklmnopqrstuv"

Route = str | YouTubeError  # fixture path, or an error to raise


def load_fixture(relative: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / relative).read_text())
    return data


def fixture_error(relative: str, status: int) -> YouTubeError:
    """Build the typed error the real client would raise for this saved error body."""
    return error_from_response(status, (FIXTURES / relative).read_bytes())


class FakeYouTubeApi:
    """Routes `list(resource, **params)` to saved responses and records every call.

    Tests can change `threads`, `replies` or `playlist` to simulate new data or errors.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.playlist: dict[str | None, Route] = {
            None: "playlist_items/page1.json",
            "PAGE2": "playlist_items/page2.json",
            "PAGE3": "playlist_items/page3.json",
        }
        self.threads: dict[tuple[str, str | None], Route] = {
            ("vidFeb2026a", None): "comment_threads/vidFeb2026a_page1.json",
            ("vidFeb2026a", "THREADS2"): "comment_threads/vidFeb2026a_page2.json",
            ("vidMar2026a", None): "comment_threads/vidMar2026a_page1.json",
            ("vidJan2026a", None): fixture_error("errors/comments_disabled.json", 403),
        }
        self.replies: dict[tuple[str, str | None], Route] = {
            ("UgxFeb1", None): "comments/replies_UgxFeb1_page1.json",
            ("UgxFeb1", "REPLIES2"): "comments/replies_UgxFeb1_page2.json",
        }

    def list(self, resource: str, **params: Any) -> dict[str, Any]:
        self.calls.append((resource, params))
        return getattr(self, f"_{resource}")(params)

    def calls_to(self, resource: str) -> list[dict[str, Any]]:
        return [params for name, params in self.calls if name == resource]

    # --- routes ---------------------------------------------------------------

    def _channels(self, params: dict[str, Any]) -> dict[str, Any]:
        known = params.get("forHandle") == "@examplechannel" or params.get("id") == CHANNEL_ID
        return load_fixture("channels/by_handle.json" if known else "channels/not_found.json")

    def _playlistItems(self, params: dict[str, Any]) -> dict[str, Any]:
        return _resolve(self.playlist.get(params.get("pageToken")))

    def _videos(self, params: dict[str, Any]) -> dict[str, Any]:
        wanted = set(params["id"].split(","))
        data = load_fixture("videos/all.json")
        data["items"] = [item for item in data["items"] if item["id"] in wanted]
        return data

    def _commentThreads(self, params: dict[str, Any]) -> dict[str, Any]:
        return _resolve(self.threads.get((params["videoId"], params.get("pageToken"))))

    def _comments(self, params: dict[str, Any]) -> dict[str, Any]:
        return _resolve(self.replies.get((params["parentId"], params.get("pageToken"))))


def _resolve(route: Route | None) -> dict[str, Any]:
    if route is None:
        raise AssertionError("FakeYouTubeApi: no fixture for this request")
    if isinstance(route, YouTubeError):
        raise route
    return load_fixture(route)
