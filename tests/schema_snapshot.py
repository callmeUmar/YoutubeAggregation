"""Comparable snapshot of a database schema (used to check migrations against models)."""

import re
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

IGNORED_TABLES = {"alembic_version"}


def _norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def schema_snapshot(engine: Engine) -> dict[str, Any]:
    """Tables -> columns (type, nullable), PK, FKs, uniques, checks, indexes. Column order ignored."""
    inspector = inspect(engine)
    snapshot: dict[str, Any] = {}
    for table in sorted(set(inspector.get_table_names()) - IGNORED_TABLES):
        snapshot[table] = {
            "columns": {c["name"]: (str(c["type"]), c["nullable"]) for c in inspector.get_columns(table)},
            "pk": (inspector.get_pk_constraint(table)["name"], tuple(inspector.get_pk_constraint(table)["constrained_columns"])),
            "fks": sorted(
                (fk["name"], tuple(fk["constrained_columns"]), fk["referred_table"], (fk.get("options") or {}).get("ondelete"))
                for fk in inspector.get_foreign_keys(table)
            ),
            "uniques": sorted((u["name"], tuple(u["column_names"])) for u in inspector.get_unique_constraints(table)),
            "checks": sorted((c["name"], _norm(c["sqltext"])) for c in inspector.get_check_constraints(table)),
            "indexes": sorted(
                (i["name"], tuple(i["column_names"]), bool(i["unique"])) for i in inspector.get_indexes(table)
            ),
        }
    return snapshot
