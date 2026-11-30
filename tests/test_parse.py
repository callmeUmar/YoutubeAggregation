import pytest

from backend.youtube.errors import ChannelNotFound
from backend.youtube.parse import ChannelRef, parse_channel_input

CID = "UCabcdefghijklmnopqrstuv"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (CID, ChannelRef(kind="id", value=CID)),
        (f"  {CID}  ", ChannelRef(kind="id", value=CID)),
        ("@ExampleChannel", ChannelRef(kind="handle", value="examplechannel")),
        ("examplechannel", ChannelRef(kind="handle", value="examplechannel")),
        ("https://www.youtube.com/@ExampleChannel", ChannelRef(kind="handle", value="examplechannel")),
        ("https://youtube.com/@examplechannel/videos?view=0", ChannelRef(kind="handle", value="examplechannel")),
        ("m.youtube.com/@examplechannel", ChannelRef(kind="handle", value="examplechannel")),
        (f"https://www.youtube.com/channel/{CID}", ChannelRef(kind="id", value=CID)),
        (f"youtube.com/channel/{CID}/about", ChannelRef(kind="id", value=CID)),
        ("https://www.youtube.com/user/LegacyName", ChannelRef(kind="username", value="LegacyName")),
    ],
)
def test_parse_accepted_inputs(raw: str, expected: ChannelRef) -> None:
    assert parse_channel_input(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "@",
        "https://www.youtube.com/c/SomeCustomName",  # needs search.list (100 units): unsupported
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://example.com/@examplechannel",
        "not a channel at all",
    ],
)
def test_parse_rejected_inputs(raw: str) -> None:
    with pytest.raises(ChannelNotFound):
        parse_channel_input(raw)
