"""Keywords: whole-word unigrams + bigrams, stop words removed, min mentions, top N,
and the single `mentions` rule shared with the evidence filter."""

import random

import pytest

from backend.analysis.keywords import (
    SKLEARN_ENGLISH_STOP_WORDS,
    STOP_WORDS,
    candidate_terms,
    extract_keywords,
    mentions,
    tokens,
)
from backend.analysis.types import CommentText


def _comments(*texts: str) -> list[CommentText]:
    return [CommentText(id=f"c{i}", text=t) for i, t in enumerate(texts)]


def test_vendored_stop_words_match_sklearn() -> None:
    text = pytest.importorskip("sklearn.feature_extraction.text")
    assert SKLEARN_ENGLISH_STOP_WORDS == text.ENGLISH_STOP_WORDS


def test_youtube_filler_is_removed() -> None:
    assert {"video", "videos", "first", "lol", "like", "just"} <= STOP_WORDS
    assert candidate_terms("First! lol I just like this video") == set()


def test_tokens_are_lowercase_whole_words_without_urls_mentions_or_timestamps() -> None:
    text = "The AUDIO at 2:15 https://youtu.be/x @Some.One can’t #mixing &amp; 4k"
    assert tokens(text) == ("the", "audio", "at", "can't", "mixing", "4k")


def test_candidates_are_non_stop_unigrams_and_adjacent_bigrams() -> None:
    assert candidate_terms("The audio quality is great") == {"audio", "quality", "great", "audio quality"}
    assert "audio great" not in candidate_terms("audio is great")  # never across a stop word
    assert candidate_terms("mic mic") == {"mic"}  # no bigram of a repeated word
    assert candidate_terms("Música increíble") == {"música", "increíble", "música increíble"}


@pytest.mark.parametrize(
    ("text", "term", "expected"),
    [
        ("The AUDIO is bad", "audio", True),
        ("audiobook review", "audio", False),  # whole words only
        ("great audio quality", "Audio  Quality", True),  # case and spacing of the term don't matter
        ("audio, quality", "audio quality", True),  # punctuation between words is fine
        ("quality audio", "audio quality", False),  # order matters
        ("audio is quality", "audio quality", False),  # must be adjacent
        ("I can’t hear", "can't", True),
        ("anything", "", False),
    ],
)
def test_mentions(text: str, term: str, expected: bool) -> None:
    assert mentions(text, term) is expected


def test_counts_are_comments_not_occurrences() -> None:
    hits = extract_keywords(_comments(*["audio audio audio"] * 5, "audio"), min_mentions=5)
    assert [(h.term, h.count) for h in hits] == [("audio", 6)]


def test_min_mentions_and_top_n() -> None:
    texts = ["audio bad"] * 6 + ["lighting"] * 5 + ["mic"] * 4
    hits = extract_keywords(_comments(*texts), min_mentions=5, top_n=3)
    assert [(h.term, h.count) for h in hits] == [("audio", 6), ("audio bad", 6), ("bad", 6)]
    assert [h.term for h in extract_keywords(_comments(*texts), min_mentions=5)] == [
        "audio",
        "audio bad",
        "bad",
        "lighting",
    ]


def test_every_count_equals_the_mentions_filter_on_realistic_text() -> None:
    """The dashboard count must equal the evidence total for the same keyword."""
    rng = random.Random(3)
    words = "audio Audio mic MIC lighting editing edit the a is great bad 2:15 can’t can't Música".split()
    comments = _comments(*(" ".join(rng.choice(words) for _ in range(rng.randint(1, 12))) for _ in range(400)))

    hits = extract_keywords(comments, min_mentions=5, top_n=50)

    assert hits, "the random corpus should produce keywords"
    for hit in hits:
        assert hit.count == sum(mentions(c.text, hit.term) for c in comments), hit.term
        assert set(hit.comment_ids) == {c.id for c in comments if mentions(c.text, hit.term)}
