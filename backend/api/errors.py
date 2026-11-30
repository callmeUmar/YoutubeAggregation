"""Error envelope and mapping from internal error codes to wire codes.

Every non-2xx response, and every failed job's `error` field, has the shape
`{"code", "message", "retryAt"}` (see `ApiErrorBody`). Internally there are
two vocabularies:

- `backend.db.models.ErrorCode`: stored on a failed `Analysis` row
  (`error_code`), fine-grained, lowercase.
- `YouTubeError.code`: raised while resolving a channel during `POST /analyses`.

Both map to `ApiErrorCode`, the vocabulary the frontend knows. The tables
below are exhaustive (tests check this), so adding an internal code without
deciding its wire code fails the test suite.
"""

import logging
import math
from datetime import datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.api.schemas import ApiErrorBody, ApiErrorCode, ErrorResponse
from backend.db.models import ErrorCode
from backend.db.quota import next_quota_reset
from backend.db.types import utcnow
from backend.youtube.errors import YouTubeError

logger = logging.getLogger(__name__)

HTTP_STATUS: dict[ApiErrorCode, int] = {
    ApiErrorCode.INVALID_CHANNEL: 404,
    ApiErrorCode.COMMENTS_UNAVAILABLE: 422,  # normally a job error (HTTP 200, status "error")
    ApiErrorCode.QUOTA_EXHAUSTED: 429,
    ApiErrorCode.RATE_LIMITED: 429,
    ApiErrorCode.INVALID_REQUEST: 422,
    ApiErrorCode.NOT_FOUND: 404,
    ApiErrorCode.INTERNAL: 500,
}

DEFAULT_MESSAGES: dict[ApiErrorCode, str] = {
    ApiErrorCode.INVALID_CHANNEL: "No YouTube channel matches that handle, ID or URL.",
    ApiErrorCode.COMMENTS_UNAVAILABLE: "There are no comments to analyze in these periods.",
    ApiErrorCode.QUOTA_EXHAUSTED: "The daily YouTube API quota has been used up.",
    ApiErrorCode.RATE_LIMITED: "Too many requests. Wait a moment and try again.",
    ApiErrorCode.INVALID_REQUEST: "The request is not valid.",
    ApiErrorCode.NOT_FOUND: "Not found.",
    ApiErrorCode.INTERNAL: "Something went wrong on the server.",
}

# Analysis.error_code (a failed job) -> wire code, with the message used when
# the row has no error_message of its own.
JOB_ERRORS: dict[ErrorCode, tuple[ApiErrorCode, str]] = {
    ErrorCode.channel_not_found: (ApiErrorCode.INVALID_CHANNEL, DEFAULT_MESSAGES[ApiErrorCode.INVALID_CHANNEL]),
    ErrorCode.no_videos_in_range: (
        ApiErrorCode.COMMENTS_UNAVAILABLE,
        "No videos were published in these periods.",
    ),
    ErrorCode.comments_disabled_all: (
        ApiErrorCode.COMMENTS_UNAVAILABLE,
        "Comments are turned off on every video in these periods.",
    ),
    ErrorCode.quota_exhausted: (
        ApiErrorCode.QUOTA_EXHAUSTED,
        "The daily YouTube API quota was used up before any comments could be collected.",
    ),
    ErrorCode.rate_limited: (ApiErrorCode.RATE_LIMITED, "YouTube is rate-limiting requests. Try again shortly."),
    ErrorCode.internal: (ApiErrorCode.INTERNAL, DEFAULT_MESSAGES[ApiErrorCode.INTERNAL]),
}

# YouTubeError.code -> wire code. Per-video codes (comments_disabled,
# video_not_found) never reach the API: the collector records them as
# Video.skip_reason. Anything unlisted is INTERNAL.
YOUTUBE_ERRORS: dict[str, ApiErrorCode] = {
    "channel_not_found": ApiErrorCode.INVALID_CHANNEL,
    "quota_exhausted": ApiErrorCode.QUOTA_EXHAUSTED,
    "rate_limited": ApiErrorCode.RATE_LIMITED,
}


def error_body(code: ApiErrorCode, message: str | None = None, now: datetime | None = None) -> ApiErrorBody:
    """Build an error body; QUOTA_EXHAUSTED gets `retryAt` = next Pacific midnight."""
    retry_at = next_quota_reset(now) if code is ApiErrorCode.QUOTA_EXHAUSTED else None
    return ApiErrorBody(code=code, message=message or DEFAULT_MESSAGES[code], retry_at=retry_at)


def job_error_body(code: ErrorCode, message: str | None = None, now: datetime | None = None) -> ApiErrorBody:
    """The `error` field of a job whose Analysis row failed with `code`."""
    wire_code, default_message = JOB_ERRORS[code]
    return error_body(wire_code, message or default_message, now)


class ApiError(Exception):
    """Raise from a route to answer with the error envelope."""

    def __init__(self, code: ApiErrorCode, message: str | None = None, *, now: datetime | None = None) -> None:
        self.body = error_body(code, message, now)
        self.status_code = HTTP_STATUS[code]
        super().__init__(self.body.message)

    @classmethod
    def from_youtube(cls, exc: YouTubeError, now: datetime | None = None) -> "ApiError":
        code = YOUTUBE_ERRORS.get(exc.code, ApiErrorCode.INTERNAL)
        if code is ApiErrorCode.INTERNAL:
            # Upstream details (status, reason) go to the log, not to the client.
            logger.error("YouTube API failure: %s (status=%s, reason=%s)", exc, exc.status, exc.reason)
            return cls(code, exc.public_message, now=now)
        return cls(code, str(exc) if code is ApiErrorCode.INVALID_CHANNEL else None, now=now)


def error_response(body: ApiErrorBody, status_code: int, now: datetime | None = None) -> JSONResponse:
    headers = {}
    if body.retry_at is not None:
        seconds = (body.retry_at - (now or utcnow())).total_seconds()
        headers["Retry-After"] = str(max(0, math.ceil(seconds)))
    content = ErrorResponse(error=body).model_dump(mode="json", by_alias=True)
    return JSONResponse(content, status_code=status_code, headers=headers)


def _validation_message(errors: list[dict[str, Any]]) -> str:
    parts = []
    for error in errors[:3]:
        location = ".".join(str(part) for part in error.get("loc", ()) if part not in ("body", "query", "path"))
        message = str(error.get("msg", "invalid")).removeprefix("Value error, ")
        parts.append(f"{location}: {message}" if location else message)
    return "; ".join(parts) or DEFAULT_MESSAGES[ApiErrorCode.INVALID_REQUEST]


def _http_exception_code(status_code: int) -> ApiErrorCode:
    if status_code == 404:
        return ApiErrorCode.NOT_FOUND
    if status_code == 429:
        return ApiErrorCode.RATE_LIMITED
    return ApiErrorCode.INTERNAL if status_code >= 500 else ApiErrorCode.INVALID_REQUEST


async def _on_api_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return error_response(exc.body, exc.status_code)


async def _on_validation_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    body = error_body(ApiErrorCode.INVALID_REQUEST, _validation_message(list(exc.errors())))
    return error_response(body, HTTP_STATUS[ApiErrorCode.INVALID_REQUEST])


async def _on_http_exception(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = _http_exception_code(exc.status_code)
    message = exc.detail if isinstance(exc.detail, str) and code is not ApiErrorCode.INTERNAL else None
    response = error_response(error_body(code, message), exc.status_code)
    for name, value in (exc.headers or {}).items():
        response.headers[name] = value
    return response


class UnhandledErrorMiddleware:
    """Turns an unexpected exception into a 500 INTERNAL envelope.

    Starlette sends unhandled exceptions to its outermost middleware, *outside*
    CORSMiddleware, so the browser would get a 500 without CORS headers and
    the frontend would report a network failure. This middleware is added
    *inside* CORSMiddleware, so the 500 keeps its CORS headers.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            logger.exception("Unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if started:  # too late to send a different response
                raise
            body = error_body(ApiErrorCode.INTERNAL)
            await error_response(body, HTTP_STATUS[ApiErrorCode.INTERNAL])(scope, receive, send)


def install_error_handlers(app: FastAPI) -> None:
    """Register the envelope handlers. Call BEFORE adding CORSMiddleware, so
    that the catch-all middleware ends up inside it."""
    app.add_exception_handler(ApiError, _on_api_error)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(StarletteHTTPException, _on_http_exception)
    app.add_middleware(UnhandledErrorMiddleware)
