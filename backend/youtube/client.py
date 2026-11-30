"""Thin YouTube Data API v3 client.

Everything goes through one method, `list(resource, **params)`, so calls are
easy to meter (1 unit each) and easy to fake in tests.
"""

from typing import Any, Protocol

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from backend.youtube.errors import YouTubeApiError, error_from_response

RESOURCES = frozenset({"channels", "playlistItems", "videos", "commentThreads", "comments"})


class YouTubeApi(Protocol):
    def list(self, resource: str, **params: Any) -> dict[str, Any]: ...


class GoogleYouTubeApi:
    """Real client. Uses the bundled (static) discovery doc: building it makes no network call."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise ValueError("YOUTUBE_API_KEY is not set")
        self._service = build("youtube", "v3", developerKey=api_key, cache_discovery=False, static_discovery=True)

    def list(self, resource: str, **params: Any) -> dict[str, Any]:
        if resource not in RESOURCES:
            raise ValueError(f"unsupported resource: {resource}")
        clean = {k: v for k, v in params.items() if v is not None}
        try:
            response: dict[str, Any] = getattr(self._service, resource)().list(**clean).execute()
        except HttpError as exc:
            raise error_from_response(exc.resp.status, exc.content) from exc
        except OSError as exc:
            raise YouTubeApiError(f"network error: {exc}") from exc
        return response
