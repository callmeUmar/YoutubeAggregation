"""Typed YouTube errors, mapped from the API's HTTP error responses.

`code` values that appear in API responses match the fixed error codes in
`backend.db.models.ErrorCode`; per-video codes (comments_disabled,
video_not_found) are recorded as `Video.skip_reason` instead.
"""

import json
from typing import Any


class YouTubeError(Exception):
    code = "internal"
    # Safe to show to API clients when code is "internal" (otherwise a generic message is used).
    public_message: str | None = None

    def __init__(self, message: str = "", *, status: int | None = None, reason: str | None = None) -> None:
        super().__init__(message or self.__class__.__name__)
        self.status = status
        self.reason = reason


class ChannelNotFound(YouTubeError):
    code = "channel_not_found"


class QuotaExhausted(YouTubeError):
    code = "quota_exhausted"


class RateLimited(YouTubeError):
    code = "rate_limited"


class CommentsDisabled(YouTubeError):
    code = "comments_disabled"


class VideoNotFound(YouTubeError):
    code = "video_not_found"


class YouTubeApiError(YouTubeError):
    """Any other API failure (5xx, unexpected 4xx, network error)."""


class MissingApiKey(YouTubeError):
    """YOUTUBE_API_KEY is empty, so nothing can be fetched."""

    public_message = "YOUTUBE_API_KEY is not set on the server, so YouTube data can't be fetched."


_QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded"}
_RATE_REASONS = {"rateLimitExceeded", "userRateLimitExceeded"}


def reason_from_content(content: bytes | str | None) -> tuple[str | None, str]:
    """Extract (reason, message) from a Google API error body; tolerant of junk."""
    try:
        body: Any = json.loads(content or b"{}")
        error = body.get("error", {})
        errors = error.get("errors") or [{}]
        return errors[0].get("reason"), str(error.get("message", ""))
    except (ValueError, AttributeError, TypeError):
        return None, ""


def error_from_response(status: int, content: bytes | str | None) -> YouTubeError:
    """Map an HTTP status + error body to the matching typed error."""
    reason, message = reason_from_content(content)
    kwargs: dict[str, Any] = {"status": status, "reason": reason}
    if reason in _QUOTA_REASONS:
        return QuotaExhausted(message, **kwargs)
    if status == 429 or reason in _RATE_REASONS:
        return RateLimited(message, **kwargs)
    if reason == "commentsDisabled":
        return CommentsDisabled(message, **kwargs)
    if reason == "channelNotFound":
        return ChannelNotFound(message, **kwargs)
    if reason == "videoNotFound":
        return VideoNotFound(message, **kwargs)
    return YouTubeApiError(message or f"YouTube API error {status}", **kwargs)
