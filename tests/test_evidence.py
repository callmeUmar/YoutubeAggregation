"""The keyword filter: SQL prefilter + mentions() must equal mentions() over everything."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from backend.analysis.keywords import mentions
from backend.api.evidence import comment_page, decode_cursor, encode_cursor
from backend.api.errors import ApiError
from backend.api.schemas import CommentQuery
from backend.db.models import Analysis, AnalysisComment, AnalysisStatus, Channel, Comment, Video

NOW = datetime(2026, 3, 1, tzinfo=timezone.utc)
TEXTS = [
    "The AUDIO is great",
    "audio’s fine",
    "Ｆｕｌｌｗｉｄｔｈ ＡＵＤＩＯ",  # casefolds to non-ASCII: never matches "audio"
    "Die STRAẞE und die Straße",  # casefold("ß") == "ss"
    "&#97;udio via entity",  # unescapes to "audio"
    "see https://example.com/audio",  # URL removed: not a mention
    "audiobook",  # not a whole word
    "MÚSICA y audio",
    "audio quality is good",
    "great audio, quality too",
]


@pytest.fixture
def key(db_session: Session) -> str:
    db_session.add(Channel(id="UC1", title="T", uploads_playlist_id="UU1"))
    db_session.add(Video(id="v1", channel_id="UC1", title="V", published_at=NOW))
    db_session.flush()  # Analysis has no relationship() to Channel, so insert order isn't inferred
    db_session.add(
        Analysis(
            key="k", channel_id="UC1", period_a_from=NOW.date(), period_a_to=NOW.date(),
            period_b_from=NOW.date() + timedelta(days=1), period_b_to=NOW.date() + timedelta(days=2),
            status=AnalysisStatus.done, progress=100,
        )
    )
    for i, text in enumerate(TEXTS):
        db_session.add(Comment(id=f"c{i}", video_id="v1", text=text, like_count=i % 3, published_at=NOW))
    db_session.flush()
    for i in range(len(TEXTS)):
        db_session.add(AnalysisComment(analysis_key="k", comment_id=f"c{i}", period="A", sentiment="neutral"))
    db_session.commit()
    return "k"


@pytest.mark.parametrize("keyword", ["audio", "AUDIO", "strasse", "straße", "música", "audio quality", "audio's", "great", "100%_x"])
def test_keyword_filter_equals_mentions_over_all_comments(db_session: Session, key: str, keyword: str) -> None:
    page = comment_page(db_session, key, CommentQuery(keyword=keyword, limit=100))

    expected = {f"c{i}" for i, text in enumerate(TEXTS) if mentions(text, keyword)}
    assert {item.id for item in page.items} == expected
    assert page.total == len(expected)


def test_known_tricky_cases(db_session: Session, key: str) -> None:
    ids = {item.id for item in comment_page(db_session, key, CommentQuery(keyword="audio", limit=100)).items}
    assert ids == {"c0", "c4", "c7", "c8", "c9"}  # incl. uppercase, the HTML entity and non-ASCII neighbours
    # Not mentions: "audio’s" is the whole word "audio's"; fullwidth letters; inside a URL; "audiobook".
    assert not ids & {"c1", "c2", "c5", "c6"}
    assert {i.id for i in comment_page(db_session, key, CommentQuery(keyword="audio’s")).items} == {"c1"}
    assert {i.id for i in comment_page(db_session, key, CommentQuery(keyword="strasse")).items} == {"c3"}


def test_cursor_round_trip_and_rejects_junk() -> None:
    assert decode_cursor(encode_cursor(3, NOW, "Ugx.1")) == (3, NOW, "Ugx.1")
    for junk in ("", "!!", encode_cursor(3, NOW, "x")[:-3]):
        with pytest.raises(ApiError):
            decode_cursor(junk)
