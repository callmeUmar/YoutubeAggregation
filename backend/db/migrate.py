"""Run Alembic migrations from code (app startup, CLI tools, tests)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.engine import Connection, Engine

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
BASELINE_REVISION = "0001_baseline"


class UnversionedDatabaseError(RuntimeError):
    """The DB has tables but no Alembic version: it predates migrations."""


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("path_separator", "os")
    return config


def run_migrations(engine: Engine, revision: str = "head") -> None:
    """Upgrade the database to `revision` in one transaction.

    Refuses to touch a database that has tables but no version stamp, rather
    than guessing its schema. See `UnversionedDatabaseError`.
    """
    with engine.begin() as connection:
        _ensure_versioned(connection, engine)
        config = alembic_config()
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def _ensure_versioned(connection: Connection, engine: Engine) -> None:
    tables = set(inspect(connection).get_table_names())
    if tables and "alembic_version" not in tables:
        raise UnversionedDatabaseError(
            f"Database {engine.url.render_as_string(hide_password=True)} has tables but no migration version; "
            f"it was created before migrations existed. Back it up, then run:\n"
            f"  alembic stamp {BASELINE_REVISION} && alembic upgrade head\n"
            "(see README, 'Database migrations')."
        )
