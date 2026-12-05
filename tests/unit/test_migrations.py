"""Migrations must succeed on a fresh database and on a legacy one.

A database migrated before 0043 carries the old single-persona table
(`active`, `data`, `version`). Migration 0097 silently no-ops its
`CREATE TABLE IF NOT EXISTS` on that shape and then fails on `is_active`, which
rolls back every later migration in the same transaction. This pins both paths
and proves the legacy rows survive.
"""
from __future__ import annotations

import os
import pathlib
import shutil
import sys
import uuid
from urllib.parse import urlsplit, urlunsplit

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import db as app_db  # noqa: E402

MIGRATIONS = app_db.MIGRATIONS


def _scratch(name: str) -> tuple[str, str, str]:
    """(admin dsn, database name, target dsn) for a throwaway database."""
    base = os.environ.get("DATABASE_URL_DIRECT") or os.environ["DATABASE_URL"]
    parts = urlsplit(base)
    admin = urlunsplit((parts.scheme, parts.netloc, "/postgres", "", ""))
    dbname = f"clipdesk_mig_{name}_{uuid.uuid4().hex[:8]}"
    target = urlunsplit((parts.scheme, parts.netloc, f"/{dbname}", "", ""))
    return admin, dbname, target


def _create(admin: str, dbname: str) -> None:
    import psycopg

    with psycopg.connect(admin, autocommit=True, connect_timeout=20) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')


def _drop(admin: str, dbname: str) -> None:
    import psycopg

    with psycopg.connect(admin, autocommit=True, connect_timeout=20) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')


@pytest.fixture
def scratch_db(monkeypatch):
    admin, dbname, target = _scratch("case")
    _create(admin, dbname)
    monkeypatch.setattr(app_db.settings, "database_url", target)
    monkeypatch.setattr(app_db.settings, "database_url_direct", target)
    yield target
    _drop(admin, dbname)


def test_a_fresh_database_migrates_to_the_current_schema(scratch_db):
    app_db.migrate()
    import psycopg

    with psycopg.connect(scratch_db, connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute("select count(*) from schema_migrations")
            applied = int(cur.fetchone()[0])
            cur.execute("select column_name from information_schema.columns "
                        "where table_name='channel_personas' and column_name='is_active'")
            assert cur.fetchone() is not None
            cur.execute("select column_name from information_schema.columns "
                        "where table_name='creator_channels' "
                        "and column_name='active_persona_id'")
            assert cur.fetchone() is not None
    assert applied >= 90


def test_a_legacy_database_migrates_without_losing_its_rows(scratch_db):
    import psycopg

    # Bring the database forward only as far as 0042, then add the old table.
    real = app_db.MIGRATIONS
    app_db.MIGRATIONS = _prefix_dir("0042_channel_schedule.sql")
    try:
        app_db.migrate()
    finally:
        app_db.MIGRATIONS = real
    with psycopg.connect(scratch_db, autocommit=True, connect_timeout=20) as conn:
        conn.execute(
            "create table channel_personas ("
            " id uuid primary key default gen_random_uuid(),"
            " channel_id uuid,"
            " created_by uuid,"
            " data jsonb not null default '{}',"
            " version integer not null default 0,"
            " active boolean not null default true)"
        )
        conn.execute(
            "insert into channel_personas (channel_id, created_by, data) "
            "values (gen_random_uuid(), gen_random_uuid(), '{\"tone\": \"old\"}')"
        )

    # The current migrations must now complete rather than roll back.
    app_db.migrate()

    with psycopg.connect(scratch_db, connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute("select data from channel_personas_legacy")
            assert cur.fetchone()[0] == {"tone": "old"}
            cur.execute("select count(*) from channel_personas")
            assert int(cur.fetchone()[0]) >= 0
            cur.execute("select count(*) from schema_migrations")
            assert int(cur.fetchone()[0]) >= 90


def _prefix_dir(upto: str) -> str:
    tmp = pathlib.Path("/tmp") / f"mig-prefix-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    for path in sorted(pathlib.Path(MIGRATIONS).glob("*.sql")):
        if path.name > upto:
            break
        shutil.copy(path, tmp / path.name)
    return str(tmp)
