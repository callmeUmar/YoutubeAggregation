"""Migrations must produce exactly the schema the models describe, and must
upgrade pre-migration (Stage 1 / Stage 2) databases in place without data loss."""

from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

from backend.db.base import Base
from backend.db.migrate import UnversionedDatabaseError, alembic_config, run_migrations
from backend.db.session import make_engine
from tests.schema_snapshot import schema_snapshot

NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc).isoformat(sep=" ")
HEAD = ScriptDirectory.from_config(alembic_config()).get_current_head()


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    engine = make_engine(f"sqlite:///{tmp_path / 'm.db'}")
    yield engine
    engine.dispose()


def _alembic(engine: Engine, action: str, revision: str) -> None:
    with engine.begin() as connection:
        config = alembic_config()
        config.attributes["connection"] = connection
        getattr(command, action)(config, revision)


def _revision(engine: Engine) -> str:
    with engine.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def _seed(engine: Engine) -> None:
    """One channel -> video -> comment + reply, using only Stage 1 columns."""
    with engine.begin() as c:
        c.execute(text("INSERT INTO channels VALUES ('UC1', 'h', 'T', 'UU1', NULL, :n, :n)"), {"n": NOW})
        c.execute(text("INSERT INTO videos VALUES ('v1', 'UC1', 'V', :n, 3, NULL, NULL, :n, :n)"), {"n": NOW})
        c.execute(text("INSERT INTO comments VALUES ('c1', 'v1', NULL, 'hi', 1, :n, :n)"), {"n": NOW})
        c.execute(text("INSERT INTO comments VALUES ('c1.r', 'v1', 'c1', 'yo', 0, :n, :n)"), {"n": NOW})


def _count(engine: Engine, table: str) -> int:
    with engine.connect() as c:
        return c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_migrations_produce_exactly_the_model_schema(engine: Engine, tmp_path: Path) -> None:
    run_migrations(engine)
    from_models = make_engine(f"sqlite:///{tmp_path / 'models.db'}")
    Base.metadata.create_all(from_models)

    assert schema_snapshot(engine) == schema_snapshot(from_models)
    assert _revision(engine) == HEAD
    from_models.dispose()


def test_stage1_database_is_stamped_then_upgraded_in_place(engine: Engine) -> None:
    _alembic(engine, "upgrade", "0001_baseline")
    with engine.begin() as c:  # make it look exactly like a pre-migration Stage 1 DB
        c.execute(text("DROP TABLE alembic_version"))
    _seed(engine)

    with pytest.raises(UnversionedDatabaseError, match="alembic stamp 0001_baseline"):
        run_migrations(engine)  # the app refuses to guess

    _alembic(engine, "stamp", "0001_baseline")
    run_migrations(engine)

    assert _revision(engine) == HEAD
    assert (_count(engine, "channels"), _count(engine, "videos"), _count(engine, "comments")) == (1, 1, 2)
    with engine.connect() as c:
        assert c.execute(text("SELECT synced_from FROM channels")).scalar_one() is None
        assert c.execute(text("SELECT author_name FROM comments WHERE id='c1'")).scalar_one() is None


def test_stage2_database_with_synced_from_already_present_upgrades(engine: Engine) -> None:
    _alembic(engine, "upgrade", "0002_channels_synced_from")
    with engine.begin() as c:  # Stage 2 create_all DB: has synced_from, no version table
        c.execute(text("DROP TABLE alembic_version"))

    _alembic(engine, "stamp", "0001_baseline")
    run_migrations(engine)  # 0002 must skip the existing column instead of failing

    assert _revision(engine) == HEAD


def test_downgrade_to_baseline_keeps_rows(engine: Engine) -> None:
    run_migrations(engine)
    _seed_with_new_columns(engine)

    _alembic(engine, "downgrade", "0001_baseline")

    assert (_count(engine, "channels"), _count(engine, "videos"), _count(engine, "comments")) == (1, 1, 2)
    with engine.connect() as c:
        columns = {row[1] for row in c.execute(text("PRAGMA table_info(comments)"))}
    assert "author_name" not in columns


def _seed_with_new_columns(engine: Engine) -> None:
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO channels (id, handle, title, uploads_playlist_id, created_at, updated_at, synced_from)"
                " VALUES ('UC1', 'h', 'T', 'UU1', :n, :n, :n)"
            ),
            {"n": NOW},
        )
        c.execute(
            text(
                "INSERT INTO videos (id, channel_id, title, published_at, comment_count, created_at, updated_at)"
                " VALUES ('v1', 'UC1', 'V', :n, 3, :n, :n)"
            ),
            {"n": NOW},
        )
        for cid, parent in (("c1", None), ("c1.r", "c1")):
            c.execute(
                text(
                    "INSERT INTO comments (id, video_id, parent_id, text, like_count, published_at, fetched_at,"
                    " author_name) VALUES (:id, 'v1', :p, 'x', 0, :n, :n, '@a')"
                ),
                {"id": cid, "p": parent, "n": NOW},
            )


def test_head_is_the_latest_known_revision() -> None:
    """Guards HEAD: update this when adding a migration, after checking it on a copy of a real DB."""
    assert HEAD == "0007_analysis_phase_exclusions"


def test_0004_backfills_aliases_and_defaults_comments_capped(engine: Engine) -> None:
    _alembic(engine, "upgrade", "0003_comments_author_name")
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO channels (id, handle, title, uploads_playlist_id, created_at, updated_at)"
                 " VALUES ('UC1', 'h', 'T', 'UU1', :n, :n)"),
            {"n": NOW},
        )
        c.execute(text("INSERT INTO videos VALUES ('v1', 'UC1', 'V', :n, 3, NULL, NULL, :n, :n)"), {"n": NOW})

    _alembic(engine, "upgrade", "0004_channel_aliases_comments_capped")

    with engine.connect() as c:
        assert c.execute(text("SELECT kind, value, channel_id FROM channel_aliases")).all() == [("handle", "h", "UC1")]
        assert c.execute(text("SELECT comments_capped FROM videos")).scalar_one() == 0


def test_0007_adds_job_phase_columns_and_downgrades_cleanly(engine: Engine) -> None:
    run_migrations(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO channels (id, title, uploads_playlist_id, created_at, updated_at) VALUES ('UC1', 'T', 'UU1', :n, :n)"), {"n": NOW})
        c.execute(
            text(
                "INSERT INTO analyses (key, channel_id, period_a_from, period_a_to, period_b_from, period_b_to, status,"
                " progress, phase, comments_found, excluded_video_ids, created_at, updated_at)"
                " VALUES ('k', 'UC1', '2026-01-01', '2026-01-02', '2026-01-03', '2026-01-04', 'running', 40,"
                " 'comments', 12, '[\"v1\"]', :n, :n)"
            ),
            {"n": NOW},
        )
    with pytest.raises(Exception, match="CHECK constraint failed"):
        with engine.begin() as c:
            c.execute(text("UPDATE analyses SET phase = 'bogus'"))

    _alembic(engine, "downgrade", "0006_analysis_comments")

    with engine.connect() as c:
        columns = {row[1] for row in c.execute(text("PRAGMA table_info(analyses)"))}
        assert not columns & {"phase", "comments_found", "excluded_video_ids"}
        assert c.execute(text("SELECT count(*) FROM analyses")).scalar_one() == 1
