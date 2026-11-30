"""Stored labels: only comments without a label for the current model version are labeled."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.analysis.labels import ensure_labels
from backend.analysis.types import CommentText
from backend.db.models import Channel, Comment, CommentLabel, Video
from tests.fake_labeler import FakeLabel, fake_labeler

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)


def _seed(session: Session, texts: dict[str, str]) -> list[CommentText]:
    session.add(Channel(id="UC1", title="T", uploads_playlist_id="UU1"))
    session.add(Video(id="v1", channel_id="UC1", title="V", published_at=NOW))
    for cid, text in texts.items():
        session.add(Comment(id=cid, video_id="v1", text=text, like_count=0, published_at=NOW))
    session.commit()
    return [CommentText(cid, text) for cid, text in texts.items()]


def test_labels_are_stored_with_confidence_and_model_version(db_session: Session) -> None:
    comments = _seed(db_session, {"a": "love it", "b": "audio is bad", "c": "uploaded tuesday"})
    labeler = fake_labeler()

    labels = ensure_labels(db_session, comments, labeler)

    assert {k: v.label for k, v in labels.items()} == {"a": "praise", "b": "criticism", "c": "neutral"}
    rows = db_session.scalars(select(CommentLabel).order_by(CommentLabel.comment_id)).all()
    assert [(r.comment_id, r.model_version, r.label, r.confidence) for r in rows] == [
        ("a", "fake-model@1", "praise", 0.9),
        ("b", "fake-model@1", "criticism", 0.9),
        ("c", "fake-model@1", "neutral", 0.9),
    ]


def test_only_unlabeled_comments_go_to_the_model(db_session: Session) -> None:
    comments = _seed(db_session, {"a": "love it", "b": "bad", "c": "meh"})
    labeler = fake_labeler()
    ensure_labels(db_session, comments[:2], labeler)

    progress: list[tuple[int, int]] = []
    labels = ensure_labels(db_session, comments, labeler, on_progress=lambda d, t: progress.append((d, t)))

    assert isinstance(labeler.label, FakeLabel)
    assert labeler.label.calls == [["a", "b"], ["c"]]
    assert set(labels) == {"a", "b", "c"}
    assert progress[0] == (0, 1) and progress[-1] == (1, 1)


def test_a_new_model_version_relabels_and_keeps_old_labels(db_session: Session) -> None:
    comments = _seed(db_session, {"a": "love it"})
    ensure_labels(db_session, comments, fake_labeler("v1"))
    second = fake_labeler("v2")

    ensure_labels(db_session, comments, second)

    assert isinstance(second.label, FakeLabel) and second.label.labeled == ["a"]
    versions = db_session.scalars(select(CommentLabel.model_version).order_by(CommentLabel.model_version)).all()
    assert versions == ["v1", "v2"]


def test_nothing_to_label_never_calls_the_model(db_session: Session) -> None:
    labeler = fake_labeler()
    assert ensure_labels(db_session, [], labeler) == {}
    assert isinstance(labeler.label, FakeLabel) and labeler.label.calls == []
