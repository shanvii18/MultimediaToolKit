"""Migrations are serialised across processes on PostgreSQL (several replicas starting at once)."""

from __future__ import annotations

from types import SimpleNamespace

from app.core import migrations
from app.core.database import engine


class RecordingConnection:
    def __init__(self, dialect: str) -> None:
        self.dialect = SimpleNamespace(name=dialect)
        self.calls: list[tuple[str, dict]] = []

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params or {}))


def test_postgres_takes_a_transaction_scoped_advisory_lock():
    conn = RecordingConnection("postgresql")
    assert migrations.serialise_across_processes(conn) is True
    sql, params = conn.calls[0]
    assert "pg_advisory_xact_lock" in sql and params == {"key": migrations.MIGRATION_LOCK_KEY}


def test_sqlite_needs_no_lock():
    conn = RecordingConnection("sqlite")
    assert migrations.serialise_across_processes(conn) is False and conn.calls == []


def test_lock_works_on_the_test_database():
    """Runs the real statement on whatever database the suite uses (PostgreSQL in CI's second job)."""
    with engine.begin() as connection:
        taken = migrations.serialise_across_processes(connection)
    assert taken == (engine.dialect.name == "postgresql")
