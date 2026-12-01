"""A deterministic stand-in for the sentiment model: labels by word lists."""

from collections.abc import Sequence

from backend.analysis.labels import Labeler
from backend.analysis.types import CommentText, LabeledComment, ProgressCallback, Sentiment

FAKE_VERSION = "fake-model@1"
PRAISE_WORDS = ("love", "great", "best", "amazing", "thank")
CRITICISM_WORDS = ("bad", "awful", "worse", "cutting out", "hate", "terrible")


def fake_label(text: str) -> Sentiment:
    lowered = text.lower()
    if any(word in lowered for word in CRITICISM_WORDS):
        return "criticism"
    if any(word in lowered for word in PRAISE_WORDS):
        return "praise"
    return "neutral"


class FakeLabel:
    """Callable with the signature of `label_comments`; records what it was asked to label."""

    def __init__(self, batch_size: int = 2) -> None:
        self.batch_size = batch_size
        self.calls: list[list[str]] = []

    def __call__(
        self, comments: Sequence[CommentText], *, on_progress: ProgressCallback | None = None
    ) -> list[LabeledComment]:
        self.calls.append([c.id for c in comments])
        for start in range(0, len(comments), self.batch_size):
            if on_progress:
                on_progress(min(start + self.batch_size, len(comments)), len(comments))
        return [LabeledComment(id=c.id, label=fake_label(c.text), confidence=0.9) for c in comments]

    @property
    def labeled(self) -> list[str]:
        return [i for call in self.calls for i in call]


def fake_labeler(version: str = FAKE_VERSION) -> Labeler:
    return Labeler(version=version, label=FakeLabel())
