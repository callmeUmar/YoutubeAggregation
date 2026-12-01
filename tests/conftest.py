"""Shared fixtures. Tests run on fresh SQLite DBs (in-memory or temp file), and outbound
network access is blocked so no test can ever reach the live YouTube API.

torch and transformers are blocked too: tests use `tests.fake_analysis.FakeAdapter`,
so the suite runs without the ML stack installed (and fast when it is)."""

import importlib.abc
import socket
import sys
from pathlib import Path
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from backend.api.main import create_app
from backend.config import Settings
from backend.db.migrate import run_migrations
from backend.db.session import make_engine, make_session_factory
from tests.fakes import FakeYouTubeApi

BLOCKED_IMPORTS = ("torch", "transformers")


class _BlockHeavyImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path: Any, target: Any = None) -> None:
        if fullname.partition(".")[0] in BLOCKED_IMPORTS:
            raise ImportError(f"{fullname} must not be imported by tests; use tests.fake_analysis.FakeAdapter")


assert not any(name in sys.modules for name in BLOCKED_IMPORTS), "imported before the test guard was installed"
sys.meta_path.insert(0, _BlockHeavyImports())


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def guard(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("Network access is disabled in tests; use fixtures/ instead.")

    monkeypatch.setattr(socket.socket, "connect", guard)
    monkeypatch.setattr(socket, "create_connection", guard)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, database_url="sqlite://", youtube_api_key="test-key")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def app_session(client: TestClient) -> Iterator[Session]:
    """A session on the same DB the `client` app uses."""
    session: Session = client.app.state.session_factory()  # type: ignore[attr-defined]
    yield session
    session.close()


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    """Session factory on a fresh SQLite *file* DB (no app).

    A file (not :memory:) gives each session its own connection, so tests see
    real transaction isolation and locking, as in production.
    """
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    run_migrations(engine)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def db_session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def fake_api() -> FakeYouTubeApi:
    return FakeYouTubeApi()
