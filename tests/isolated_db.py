"""One scratch database per test execution.

Two concurrent suites sharing ``clipdesk_test`` invalidate each other: a
TRUNCATE in one run empties the rows another run just wrote, and an earlier
run's leftover state makes a later one fail for reasons that have nothing to
do with the code under test. That is how the intermittent
``test_provider_conformance`` failure was misdiagnosed for a day.

Set ``CLIPDESK_TEST_ISOLATE=1`` (with ``DATABASE_URL`` or
``CLIPDESK_TEST_BASE_DSN`` naming the server) and every pytest session gets its
own database, migrated and dropped afterwards:

    CLIPDESK_TEST_ISOLATE=1 make test-isolated

The database is created from the same credentials as the base DSN, so it needs
a role that may create databases (the local test role can; a managed pooler
usually cannot — in that case the isolation stays off rather than failing).
"""
from __future__ import annotations

import atexit
import os
import pathlib
import sys
import uuid
from urllib.parse import urlsplit, urlunsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]

_created: list[tuple[str, str]] = []


def _drop(admin_dsn: str, name: str) -> None:
    try:
        import psycopg

        with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=10) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    except Exception:  # noqa: BLE001 - teardown must never mask a test result
        pass


def provision() -> str | None:
    """Create a fresh database and point the environment at it.

    Runs at conftest import time, before any ``app`` module reads settings, so
    the whole session uses the private database. Returns the DSN, or None when
    isolation is not requested or not possible.
    """
    if os.environ.get("CLIPDESK_TEST_ISOLATE") != "1":
        return None
    base = os.environ.get("CLIPDESK_TEST_BASE_DSN") or os.environ.get("DATABASE_URL")
    if not base:
        print("[isolated-test-db] no DATABASE_URL; isolation skipped")
        return None

    import psycopg

    parts = urlsplit(base)
    admin_dsn = urlunsplit((parts.scheme, parts.netloc, "/postgres", "", ""))
    name = f"clipdesk_test_{uuid.uuid4().hex[:10]}"
    target = urlunsplit((parts.scheme, parts.netloc, f"/{name}", "", ""))

    try:
        with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=30) as conn:
            conn.execute(f'CREATE DATABASE "{name}"')
    except Exception as exc:  # noqa: BLE001 - no CREATEDB privilege, server down
        print(f"[isolated-test-db] could not create {name}: {exc}")
        return None

    os.environ["DATABASE_URL"] = target
    os.environ["DATABASE_URL_DIRECT"] = target
    api = str(ROOT / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    from app import db as app_db  # noqa: PLC0415 - env is set just above

    app_db.migrate()
    _created.append((admin_dsn, name))
    atexit.register(_drop, admin_dsn, name)
    print(f"[isolated-test-db] {target}")
    return target


def drop_all() -> None:
    """Drop every database this process created (used by scripts, not pytest)."""
    while _created:
        admin_dsn, name = _created.pop()
        _drop(admin_dsn, name)
