"""GET /analyses/{key}/comments: the comments behind a number on the dashboard.

The candidate set is the analysis's frozen `analysis_comments`, so `total`
equals the count the dashboard shows. The keyword filter calls
`backend.analysis.keywords.mentions`, the same function that counted the
keyword.

Order: most liked, then newest, then ID. Paging uses an opaque keyset cursor:
the last item's (likeCount, publishedAt, id).
"""

import base64
import json
from datetime import UTC, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from backend.analysis.keywords import mentions, normalize_term
from backend.api.errors import ApiError
from backend.api.schemas import (
    ApiErrorCode,
    CommentEvidence,
    CommentPage,
    CommentQuery,
    VideoRef,
    comment_url,
    video_url,
)
from backend.db.models import AnalysisComment, Comment, Video

ORDER = (Comment.like_count.desc(), Comment.published_at.desc(), Comment.id.asc())
Cursor = tuple[int, datetime, str]


def encode_cursor(like_count: int, published_at: datetime, comment_id: str) -> str:
    raw = json.dumps([like_count, published_at.isoformat(), comment_id]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> Cursor:
    try:
        like_count, published, comment_id = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        published_at = datetime.fromisoformat(published)
        if not isinstance(like_count, int) or not isinstance(comment_id, str) or published_at.tzinfo is None:
            raise ValueError
        return like_count, published_at, comment_id
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise ApiError(ApiErrorCode.INVALID_REQUEST, "cursor: not a cursor from a previous page") from exc


def _after_cursor(cursor: Cursor) -> Any:
    likes, published_at, comment_id = cursor
    return or_(
        Comment.like_count < likes,
        and_(Comment.like_count == likes, Comment.published_at < published_at),
        and_(Comment.like_count == likes, Comment.published_at == published_at, Comment.id > comment_id),
    )


def _is_after(row: Any, cursor: Cursor) -> bool:
    likes, published_at, comment_id = cursor
    return (-row.like_count, -row.published_at.timestamp(), row.id) > (-likes, -published_at.timestamp(), comment_id)


def _day_start(day: Any) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _filtered(statement: Select[Any], key: str, query: CommentQuery) -> Select[Any]:
    statement = statement.join(Comment, Comment.id == AnalysisComment.comment_id).join(
        Video, Video.id == Comment.video_id
    )
    statement = statement.where(AnalysisComment.analysis_key == key)
    if query.period:
        statement = statement.where(AnalysisComment.period == query.period)
    if query.sentiment:
        statement = statement.where(AnalysisComment.sentiment == query.sentiment)
    if query.video_published_from:
        statement = statement.where(Video.published_at >= _day_start(query.video_published_from))
    if query.video_published_to:
        statement = statement.where(Video.published_at < _day_start(query.video_published_to) + timedelta(days=1))
    return statement


def _keyword_prefilter(session: Session, keyword: str) -> Any | None:
    """A SQL superset of the comments `mentions` can match (SQLite only), to avoid scanning everything.

    For ASCII text without `&`, every token `mentions` sees is a lowercase
    substring of the text. Anything else (non-ASCII, HTML entities) is kept
    for the exact check in Python.
    """
    if session.get_bind().dialect.name != "sqlite":
        return None
    unsure = or_(Comment.text.op("GLOB")("*[^ -~]*"), Comment.text.contains("&", autoescape=True))
    conditions = []
    for word in normalize_term(keyword):
        escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(or_(Comment.text.ilike(f"%{escaped}%", escape="\\"), unsure))
    return and_(*conditions) if conditions else None


def comment_page(session: Session, key: str, query: CommentQuery) -> CommentPage:
    cursor = decode_cursor(query.cursor) if query.cursor else None

    if query.keyword:
        candidates = _filtered(
            select(Comment.id, Comment.text, Comment.like_count, Comment.published_at).select_from(AnalysisComment),
            key,
            query,
        )
        prefilter = _keyword_prefilter(session, query.keyword)
        if prefilter is not None:
            candidates = candidates.where(prefilter)
        matching = [row for row in session.execute(candidates.order_by(*ORDER)) if mentions(row.text, query.keyword)]
        total = len(matching)
        remaining = [row for row in matching if cursor is None or _is_after(row, cursor)]
        page_ids = [row.id for row in remaining[: query.limit + 1]]
        rows_statement = _filtered(
            select(AnalysisComment, Comment, Video).select_from(AnalysisComment), key, query
        ).where(Comment.id.in_(page_ids))
    else:
        total = session.scalar(
            _filtered(select(func.count()).select_from(AnalysisComment), key, query)
        ) or 0
        rows_statement = _filtered(select(AnalysisComment, Comment, Video).select_from(AnalysisComment), key, query)
        if cursor is not None:
            rows_statement = rows_statement.where(_after_cursor(cursor))
        rows_statement = rows_statement.limit(query.limit + 1)

    rows = session.execute(rows_statement.order_by(*ORDER)).all()
    has_more = len(rows) > query.limit
    rows = rows[: query.limit]
    items = [_evidence(entry, comment, video) for entry, comment, video in rows]
    last = rows[-1][1] if rows else None
    next_cursor = encode_cursor(last.like_count, last.published_at, last.id) if has_more and last else None
    return CommentPage(items=items, total=total, next_cursor=next_cursor)


def _evidence(entry: AnalysisComment, comment: Comment, video: Video) -> CommentEvidence:
    return CommentEvidence(
        id=comment.id,
        text=comment.text,
        author_name=comment.author_name,
        like_count=comment.like_count,
        published_at=comment.published_at,
        sentiment=entry.sentiment,  # type: ignore[arg-type]
        period=entry.period,  # type: ignore[arg-type]
        is_reply=comment.parent_id is not None,
        video=VideoRef(id=video.id, title=video.title, published_at=video.published_at, url=video_url(video.id)),
        url=comment_url(video.id, comment.id),
    )
