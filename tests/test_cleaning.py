"""Text cleaning before sentiment labeling."""

import pytest

from backend.analysis.cleaning import clean_text


@pytest.mark.parametrize(
    ("raw", "cleaned"),
    [
        ("Audio drops at 2:15 and again at 1:02:33!", "Audio drops at and again at !"),
        ("see https://example.com/x?a=1 and www.example.org", "see and"),
        ("don&#39;t &amp; won&#x27;t", "don't & won't"),
        ("line<br>break <a href=\"x\">link</a>", "line break link"),
        ("love it 😍🔥 <3", "love it 😍🔥 <3"),  # emojis and the <3 heart survive
        ("@Some.Person you're right", "@user you're right"),
        ("mail a@b.com", "mail a@b.com"),  # an address is not a mention
        ("meet at 10:30am", "meet at 10:30am"),  # a time of day is not a video timestamp
        ("  lots \n\t of   space ", "lots of space"),
    ],
)
def test_clean_text(raw: str, cleaned: str) -> None:
    assert clean_text(raw) == cleaned
