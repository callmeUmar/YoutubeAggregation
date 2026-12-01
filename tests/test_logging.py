"""Server logging: with the app running, each metered YouTube call prints one line to stderr, at LOG_LEVEL.

test_metered.py checks the log record exists; this checks the server actually prints it (uvicorn alone doesn't).
"""

import logging
from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from backend.config import Settings
from tests.test_analyses_api import Harness, h  # noqa: F401  (h is a fixture)
from tests.test_videos_api import QUERY


@pytest.fixture(autouse=True)
def _restore_backend_logger() -> Iterator[None]:
    logger = logging.getLogger("backend")
    level, handlers = logger.level, list(logger.handlers)
    yield
    logger.setLevel(level)
    logger.handlers[:] = handlers


def call_lines(err: str) -> list[str]:
    return [line for line in err.splitlines() if "youtube call" in line]


def test_each_metered_call_prints_one_line(h: Harness, capsys: pytest.CaptureFixture[str]) -> None:
    client = h.client()
    capsys.readouterr()  # drop the startup output

    assert client.get("/videos", params=QUERY).status_code == 200

    lines = call_lines(capsys.readouterr().err)
    assert len(h.api.calls) > 0 and len(lines) == len(h.api.calls)
    assert lines[0] == "INFO:     backend.youtube.quota: youtube call channels.list units=1 day_total=1"


def test_log_level_warning_hides_the_call_lines(h: Harness, capsys: pytest.CaptureFixture[str]) -> None:
    client = h.client(log_level="warning")
    capsys.readouterr()

    assert client.get("/videos", params=QUERY).status_code == 200

    assert h.api.calls and call_lines(capsys.readouterr().err) == []


def test_log_level_is_case_insensitive_and_checked() -> None:
    assert Settings(_env_file=None, log_level=" debug ").log_level == "DEBUG"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_level="LOUD")
