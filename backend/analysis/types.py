"""Plain data passed in and out of the analysis functions."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

Sentiment = Literal["praise", "neutral", "criticism"]
SENTIMENTS: tuple[Sentiment, ...] = ("praise", "neutral", "criticism")

# (done, total), called as work progresses.
ProgressCallback = Callable[[int, int], None]


@dataclass(frozen=True)
class CommentText:
    id: str
    text: str


@dataclass(frozen=True)
class LabeledComment:
    id: str
    label: Sentiment
    confidence: float  # the model's probability for `label`, 0..1


@dataclass(frozen=True)
class KeywordHit:
    term: str
    comment_ids: tuple[str, ...]  # every comment for which mentions(text, term) is true

    @property
    def count(self) -> int:
        return len(self.comment_ids)
