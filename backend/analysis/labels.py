"""Stored sentiment labels: reuse what exists, label only what's missing.

A comment is sent to the model only if it has no label for the labeler's
version. New labels are committed chunk by chunk, so an interrupted run keeps
its work.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.analysis.sentiment import MODEL_VERSION, label_comments, load_model
from backend.analysis.types import CommentText, LabeledComment, ProgressCallback
from backend.db.models import CommentLabel
from backend.db.types import utcnow

LOOKUP_CHUNK = 500  # IDs per IN (...) query
SAVE_CHUNK = 256  # comments labeled and committed at a time


@dataclass(frozen=True)
class Labeler:
    """A labeling function and the version its labels are stored under."""

    version: str
    label: Callable[..., list[LabeledComment]]  # (comments, *, on_progress=None) -> labels in input order
    warm_up: Callable[[], object] | None = None  # load the model up front (so progress can say so)


def default_labeler(batch_size: int) -> Labeler:
    return Labeler(MODEL_VERSION, partial(label_comments, batch_size=batch_size), warm_up=load_model)


def stored_labels(session: Session, comment_ids: Sequence[str], version: str) -> dict[str, LabeledComment]:
    found: dict[str, LabeledComment] = {}
    for start in range(0, len(comment_ids), LOOKUP_CHUNK):
        chunk = comment_ids[start : start + LOOKUP_CHUNK]
        rows = session.scalars(
            select(CommentLabel).where(CommentLabel.comment_id.in_(chunk), CommentLabel.model_version == version)
        )
        for row in rows:
            found[row.comment_id] = LabeledComment(id=row.comment_id, label=row.label, confidence=row.confidence)  # type: ignore[arg-type]
    return found


def ensure_labels(
    session: Session,
    comments: Sequence[CommentText],
    labeler: Labeler,
    on_progress: ProgressCallback | None = None,
) -> dict[str, LabeledComment]:
    """Labels for every comment, labeling (and storing) only the missing ones.

    `on_progress(done, total)` counts only the comments that need the model.
    """
    labels = stored_labels(session, [c.id for c in comments], labeler.version)
    labels.update(label_missing(session, [c for c in comments if c.id not in labels], labeler, on_progress))
    return labels


def label_missing(
    session: Session,
    missing: Sequence[CommentText],
    labeler: Labeler,
    on_progress: ProgressCallback | None = None,
) -> dict[str, LabeledComment]:
    """Label `missing` with the model and store the labels, chunk by chunk."""
    labels: dict[str, LabeledComment] = {}
    if on_progress:
        on_progress(0, len(missing))
    for start in range(0, len(missing), SAVE_CHUNK):
        chunk = missing[start : start + SAVE_CHUNK]
        offset = start
        labeled = labeler.label(
            chunk, on_progress=(lambda done, _total: on_progress(offset + done, len(missing))) if on_progress else None
        )
        if [item.id for item in labeled] != [c.id for c in chunk]:
            raise RuntimeError("labeler must return exactly one label per comment, in input order")
        now = utcnow()
        for item in labeled:
            session.merge(
                CommentLabel(
                    comment_id=item.id,
                    model_version=labeler.version,
                    label=item.label,
                    confidence=item.confidence,
                    labeled_at=now,
                )
            )
            labels[item.id] = item
        session.commit()
    return labels
