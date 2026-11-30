from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from backend.db.models import Analysis, AnalysisStatus, Channel, Comment, ErrorCode, Video

VIDEO_PUBLISHED = datetime(2026, 3, 1, 15, 0, tzinfo=timezone.utc)
COMMENT_PUBLISHED = datetime(2026, 4, 2, 9, 30, tzinfo=timezone.utc)


def seed_channel_with_thread(session: Session) -> None:
    session.add(Channel(id="UC123", handle="example", title="Example", uploads_playlist_id="UU123"))
    session.add(Video(id="vid1", channel_id="UC123", title="Video 1", published_at=VIDEO_PUBLISHED))
    session.add(
        Comment(id="c1", video_id="vid1", text="Great video", like_count=10, published_at=COMMENT_PUBLISHED)
    )
    session.flush()
    session.add(
        Comment(
            id="c1.r1",
            video_id="vid1",
            parent_id="c1",
            text="Agreed",
            like_count=2,
            published_at=COMMENT_PUBLISHED + timedelta(hours=1),
        )
    )
    session.commit()
    session.expire_all()


def test_comment_keeps_both_comment_date_and_video_date(db_session: Session) -> None:
    seed_channel_with_thread(db_session)

    row = db_session.execute(
        select(Comment.published_at, Video.published_at).join(Video).where(Comment.id == "c1")
    ).one()

    assert row == (COMMENT_PUBLISHED, VIDEO_PUBLISHED)


def test_datetimes_round_trip_as_aware_utc(db_session: Session) -> None:
    seed_channel_with_thread(db_session)
    comment = db_session.get(Comment, "c1")

    assert comment is not None
    assert comment.published_at.tzinfo is not None
    assert comment.published_at.utcoffset() == timedelta(0)


def test_non_utc_input_is_normalised_to_utc(db_session: Session) -> None:
    seed_channel_with_thread(db_session)
    plus_two = timezone(timedelta(hours=2))
    db_session.add(
        Video(id="vid2", channel_id="UC123", title="V2", published_at=datetime(2026, 5, 1, 12, tzinfo=plus_two))
    )
    db_session.commit()
    db_session.expire_all()

    video = db_session.get(Video, "vid2")
    assert video is not None
    assert video.published_at == datetime(2026, 5, 1, 10, tzinfo=timezone.utc)


def test_naive_datetime_is_rejected(db_session: Session) -> None:
    db_session.add(Channel(id="UC1", title="T", uploads_playlist_id="UU1", last_refreshed_at=datetime(2026, 1, 1)))
    with pytest.raises(StatementError):
        db_session.commit()


def test_replies_link_to_parent(db_session: Session) -> None:
    seed_channel_with_thread(db_session)
    top = db_session.get(Comment, "c1")

    assert top is not None and not top.is_reply
    assert [r.id for r in top.replies] == ["c1.r1"]
    assert top.replies[0].is_reply


def test_foreign_keys_are_enforced(db_session: Session) -> None:
    db_session.add(Comment(id="orphan", video_id="missing", text="x", published_at=COMMENT_PUBLISHED))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_analysis_defaults_and_json_result(db_session: Session) -> None:
    seed_channel_with_thread(db_session)
    db_session.add(
        Analysis(
            key="k" * 64,
            channel_id="UC123",
            period_a_from=date(2026, 1, 1),
            period_a_to=date(2026, 1, 31),
            period_b_from=date(2026, 2, 1),
            period_b_to=date(2026, 2, 28),
            result_json={"periodA": {"total": 1}},
        )
    )
    db_session.commit()
    db_session.expire_all()

    analysis = db_session.get(Analysis, "k" * 64)
    assert analysis is not None
    assert analysis.status is AnalysisStatus.queued
    assert analysis.progress == 0
    assert analysis.result_json == {"periodA": {"total": 1}}

    analysis.status = AnalysisStatus.error
    analysis.error_code = ErrorCode.quota_exhausted
    db_session.commit()
    db_session.expire_all()
    assert db_session.get(Analysis, "k" * 64).error_code is ErrorCode.quota_exhausted  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "overrides",
    [
        {"progress": 101},
        {"period_a_from": date(2026, 2, 1), "period_a_to": date(2026, 1, 1)},
    ],
)
def test_analysis_check_constraints(db_session: Session, overrides: dict[str, object]) -> None:
    seed_channel_with_thread(db_session)
    fields: dict[str, object] = {
        "key": "x",
        "channel_id": "UC123",
        "period_a_from": date(2026, 1, 1),
        "period_a_to": date(2026, 1, 31),
        "period_b_from": date(2026, 2, 1),
        "period_b_to": date(2026, 2, 28),
    } | overrides
    db_session.add(Analysis(**fields))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_analysis_rejects_unknown_status_string(db_session: Session) -> None:
    seed_channel_with_thread(db_session)
    db_session.add(
        Analysis(
            key="y",
            channel_id="UC123",
            period_a_from=date(2026, 1, 1),
            period_a_to=date(2026, 1, 31),
            period_b_from=date(2026, 2, 1),
            period_b_to=date(2026, 2, 28),
            status="finished",  # type: ignore[arg-type]
        )
    )
    with pytest.raises(StatementError):
        db_session.commit()
