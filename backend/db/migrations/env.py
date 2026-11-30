"""Alembic environment.

Two entry points:
- CLI (`alembic upgrade head`): builds an engine from DATABASE_URL / .env.
- App startup (`backend.db.migrate.run_migrations`): passes an open connection
  in `config.attributes["connection"]`, inside the caller's transaction.

Migrations are hand-written. `target_metadata` is only used by the test that
checks migrations and models describe the same schema.

SQLite caution: never use `batch_alter_table` for a table that other tables
reference with ON DELETE CASCADE while foreign keys are on. SQLite's table
rebuild drops the old table, which cascades and deletes the child rows. Plain
ADD COLUMN / DROP COLUMN (SQLite >= 3.35) are safe.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

from backend.config import get_settings
from backend.db import models  # noqa: F401  (registers tables on Base.metadata)
from backend.db.base import Base
from backend.db.session import make_engine

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    return config.get_main_option("sqlalchemy.url") or get_settings().database_url


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    if config.config_file_name:
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    engine = make_engine(_url())
    try:
        with engine.begin() as conn:
            _run(conn)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
