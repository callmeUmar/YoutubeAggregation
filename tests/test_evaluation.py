"""Evaluation helpers: sampling, the label CSV, metrics and the VADER mapping."""

from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.analysis.evaluation import (
    README_END,
    README_START,
    evaluate,
    format_report,
    read_label_csv,
    replace_readme_block,
    sample_comments,
    vader_label,
    write_label_csv,
)
from backend.db.models import Channel, Comment, Video

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)


@pytest.fixture
def comments(db_session: Session) -> list[str]:
    db_session.add(Channel(id="UC1", title="T", uploads_playlist_id="UU1"))
    db_session.add(Video(id="v1", channel_id="UC1", title="V", published_at=NOW))
    ids = [f"c{i:02d}" for i in range(30)]
    for cid in ids:
        db_session.add(Comment(id=cid, video_id="v1", text=f"text {cid} 😀, with \"quotes\"", like_count=0, published_at=NOW))
    db_session.commit()
    return ids


def test_sample_is_random_reproducible_and_capped(db_session: Session, comments: list[str]) -> None:
    first = [c.id for c in sample_comments(db_session, 10, seed=1)]
    assert first == [c.id for c in sample_comments(db_session, 10, seed=1)]
    assert first != [c.id for c in sample_comments(db_session, 10, seed=2)]
    assert len(set(first)) == 10 and set(first) <= set(comments)
    assert len(sample_comments(db_session, 100, seed=1)) == 30


def test_label_csv_round_trip_and_never_overwrites(db_session: Session, comments: list[str], tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    sample = sample_comments(db_session, 3, seed=1)
    write_label_csv(path, sample)

    content = path.read_text(encoding="utf-8-sig")
    assert content.splitlines()[0] == "id,label,text,url"
    assert f"https://www.youtube.com/watch?v=v1&lc={sample[0].id}" in content
    with pytest.raises(FileExistsError):
        write_label_csv(path, sample)

    lines = content.splitlines()
    lines[1] = lines[1].replace(",,", ",Praise,", 1)  # hand-label one row (any case)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rows, unlabeled = read_label_csv(path)
    assert [(r.id, r.label, r.text) for r in rows] == [(sample[0].id, "praise", sample[0].text)]
    assert unlabeled == 2


def test_invalid_hand_label_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    path.write_text("id,label,text,url\nc1,positive,hi,u\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"labels.csv:2: label 'positive'"):
        read_label_csv(path)


def test_metrics() -> None:
    gold = ["praise", "praise", "praise", "neutral", "criticism", "criticism"]
    pred = ["praise", "praise", "neutral", "neutral", "praise", "criticism"]

    report = evaluate("m", gold, pred)  # type: ignore[arg-type]

    assert report.accuracy == pytest.approx(4 / 6)
    assert report.per_class["praise"].precision == pytest.approx(2 / 3)
    assert report.per_class["praise"].recall == pytest.approx(2 / 3)
    assert report.per_class["neutral"].precision == pytest.approx(1 / 2)
    assert report.per_class["criticism"].recall == pytest.approx(1 / 2)
    assert report.confusion["criticism"] == {"praise": 1, "neutral": 0, "criticism": 1}
    table = format_report(report)
    assert "accuracy 67% on 6" in table and "| criticism | 1 | 0 | 1 |" in table


def test_class_never_predicted_has_no_precision() -> None:
    report = evaluate("m", ["praise", "neutral"], ["praise", "praise"])
    assert report.per_class["neutral"].precision is None and report.per_class["criticism"].recall is None
    assert "| criticism | – | – | 0 |" in format_report(report)


@pytest.mark.parametrize(("compound", "label"), [(0.05, "praise"), (0.049, "neutral"), (-0.049, "neutral"), (-0.05, "criticism")])
def test_vader_thresholds(compound: float, label: str) -> None:
    assert vader_label(compound) == label


def test_readme_block_is_replaced() -> None:
    readme = f"intro\n{README_START}\nold\n{README_END}\noutro"
    assert replace_readme_block(readme, "new") == f"intro\n{README_START}\nnew\n{README_END}\noutro"
    with pytest.raises(ValueError):
        replace_readme_block("no markers", "x")
