"""Evaluation helpers: a hand-label sample, metrics, and a VADER baseline.

Used by `eval/label_sample.py` and `eval/evaluate.py`. Everything here except
`vader_labels` is plain Python, so it is unit-tested.
"""

from __future__ import annotations

import csv
import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.analysis.cleaning import clean_text
from backend.analysis.types import SENTIMENTS, Sentiment
from backend.db.models import Comment

CSV_FIELDS = ["id", "label", "text", "url"]
VADER_THRESHOLD = 0.05  # the VADER authors' standard cut-off on the compound score
README_START = "<!-- eval:start -->"
README_END = "<!-- eval:end -->"


@dataclass(frozen=True)
class GoldRow:
    id: str
    text: str
    label: Sentiment


# --------------------------------------------------------------------------- #
# Sample for hand-labeling
# --------------------------------------------------------------------------- #


def sample_comments(session: Session, n: int, seed: int) -> list[Comment]:
    """`n` comments chosen uniformly at random (reproducible for a given seed and DB)."""
    ids = sorted(session.scalars(select(Comment.id)))
    chosen = random.Random(seed).sample(ids, min(n, len(ids)))
    by_id = {c.id: c for c in session.scalars(select(Comment).where(Comment.id.in_(chosen)))}
    return [by_id[i] for i in chosen]


def write_label_csv(path: Path, comments: Sequence[Comment], *, force: bool = False) -> None:
    """Write the sample with an empty `label` column. Refuses to overwrite hand labels."""
    if path.exists() and not force:
        raise FileExistsError(f"{path} exists (it may hold your hand labels); pass --force to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel then reads emojis correctly
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for c in comments:
            url = f"https://www.youtube.com/watch?v={c.video_id}&lc={c.id}"
            writer.writerow({"id": c.id, "label": "", "text": c.text, "url": url})


def read_label_csv(path: Path) -> tuple[list[GoldRow], int]:
    """Hand-labeled rows, and how many rows are still unlabeled (skipped)."""
    rows: list[GoldRow] = []
    unlabeled = 0
    with path.open(newline="", encoding="utf-8-sig") as f:
        for line, row in enumerate(csv.DictReader(f), start=2):
            label = (row.get("label") or "").strip().lower()
            if not label:
                unlabeled += 1
                continue
            if label not in SENTIMENTS:
                raise ValueError(f"{path}:{line}: label {label!r} is not one of {', '.join(SENTIMENTS)}")
            rows.append(GoldRow(id=row["id"], text=row["text"], label=label))  # type: ignore[arg-type]
    return rows, unlabeled


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ClassScore:
    precision: float | None  # None when the class was never predicted
    recall: float | None  # None when the class never occurs in the gold labels
    support: int  # gold examples of this class


@dataclass(frozen=True)
class Report:
    name: str
    n: int
    accuracy: float
    per_class: dict[Sentiment, ClassScore]
    confusion: dict[Sentiment, dict[Sentiment, int]]  # confusion[gold][predicted]


def evaluate(name: str, gold: Sequence[Sentiment], predicted: Sequence[Sentiment]) -> Report:
    if len(gold) != len(predicted) or not gold:
        raise ValueError("need the same, non-zero number of gold and predicted labels")
    confusion = {g: {p: 0 for p in SENTIMENTS} for g in SENTIMENTS}
    for g, p in zip(gold, predicted, strict=True):
        confusion[g][p] += 1
    per_class: dict[Sentiment, ClassScore] = {}
    for c in SENTIMENTS:
        true_positive = confusion[c][c]
        predicted_c = sum(confusion[g][c] for g in SENTIMENTS)
        support = sum(confusion[c].values())
        per_class[c] = ClassScore(
            precision=true_positive / predicted_c if predicted_c else None,
            recall=true_positive / support if support else None,
            support=support,
        )
    correct = sum(confusion[c][c] for c in SENTIMENTS)
    return Report(name=name, n=len(gold), accuracy=correct / len(gold), per_class=per_class, confusion=confusion)


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


def format_report(report: Report) -> str:
    """Markdown: accuracy, per-class precision/recall, confusion matrix."""
    lines = [
        f"**{report.name}**: accuracy {_pct(report.accuracy)} on {report.n} hand-labeled comments",
        "",
        "| Class | Precision | Recall | Support |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {c} | {_pct(s.precision)} | {_pct(s.recall)} | {s.support} |" for c, s in report.per_class.items()
    ]
    lines += ["", "| Gold \\ predicted | " + " | ".join(SENTIMENTS) + " |", "|---|" + "---|" * len(SENTIMENTS)]
    lines += [f"| {g} | " + " | ".join(str(report.confusion[g][p]) for p in SENTIMENTS) + " |" for g in SENTIMENTS]
    return "\n".join(lines)


def replace_readme_block(readme: str, content: str) -> str:
    """Replace the text between the eval markers in the README."""
    pattern = re.compile(re.escape(README_START) + r".*?" + re.escape(README_END), re.DOTALL)
    if not pattern.search(readme):
        raise ValueError(f"README has no {README_START} ... {README_END} block")
    return pattern.sub(lambda _: f"{README_START}\n{content.strip()}\n{README_END}", readme, count=1)


# --------------------------------------------------------------------------- #
# VADER baseline
# --------------------------------------------------------------------------- #


def vader_label(compound: float) -> Sentiment:
    if compound >= VADER_THRESHOLD:
        return "praise"
    if compound <= -VADER_THRESHOLD:
        return "criticism"
    return "neutral"


def vader_labels(texts: Sequence[str]) -> list[Sentiment]:
    """VADER on the same cleaned text the model sees (requires requirements-eval.txt)."""
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    analyzer = SentimentIntensityAnalyzer()
    return [vader_label(analyzer.polarity_scores(clean_text(t))["compound"]) for t in texts]
