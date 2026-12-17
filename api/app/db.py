import os
from contextlib import closing, contextmanager

import psycopg
from psycopg_pool import ConnectionPool

from .config import settings

MIGRATIONS = os.path.join(os.path.dirname(__file__), "migrations")

# Each request used to open a fresh TLS connection to Neon (~2 s), which
# dominated every page's LCP. The pool also detects connections the server has
# closed, which a naive reuse would turn into a 500.
KEEPALIVE = {"keepalives": 1, "keepalives_idle": 20, "keepalives_interval": 10,
             "keepalives_count": 3}

if not settings.database_url:
    # No reusable development credential ships in a distributed build; fail with
    # the action rather than an opaque psycopg error.
    raise RuntimeError(
        "DATABASE_URL is not configured. The desktop app and docker-compose set "
        "it; a bare process must set it explicitly."
    )

_pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=8,
    timeout=30,
    max_idle=60,
    max_lifetime=300,
    # TCP keepalives: an idle pooled connection that a NAT or the managed
    # database closed silently failed on first use with "SSL SYSCALL error:
    # EOF detected" (observed 2026-12-03). Probing every 20 s keeps it alive
    # or lets the pool discard it before a request does.
    kwargs={"autocommit": False, **KEEPALIVE},
)


def connect(direct: bool = False):
    """Pooled by default; `direct=True` uses DATABASE_URL_DIRECT.

    Neon's pooled endpoint is PgBouncer in transaction mode, which breaks
    migrations and the worker's row locks. Those two use the direct URL.
    """
    return psycopg.connect(settings.direct_url if direct else settings.database_url)


@contextmanager
def session(direct: bool = False):
    if direct:
        conn = psycopg.connect(settings.direct_url)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
        return
    with _pool.connection() as conn:
        yield conn


def close() -> None:
    """Close the pool. Standalone scripts call this so shutdown is quiet."""
    _pool.close()


def read(sql: str, params=None) -> list[tuple]:
    """Run ONE read-only statement in autocommit and return every row.

    Pooled connections are non-autocommit, so a plain read costs three round
    trips (BEGIN, the statement, COMMIT). A single SELECT needs no transaction:
    in autocommit it is one round trip, and one statement is its own consistent
    snapshot. Never use this for writes or for multi-statement reads that must
    agree with each other; fold those into one statement or use `session()`.
    """
    for attempt in (1, 2):
        try:
            with _pool.connection() as conn:
                conn.autocommit = True
                try:
                    with conn.cursor() as cur:
                        cur.execute(sql, params)
                        return cur.fetchall()
                finally:
                    if not conn.closed:
                        conn.autocommit = False
        except psycopg.OperationalError:
            # A dropped connection (the pool discards it). One read is safe to
            # repeat; a write never is, so only reads retry, once.
            if attempt == 2:
                raise
    return []


def write_one(sql: str, params=None) -> None:
    """Run ONE self-contained write (e.g. an audit INSERT) in autocommit.

    A single statement is atomic on its own, so this is one round trip instead
    of three. Anything that must commit together belongs in `session()`.
    """
    with _pool.connection() as conn:
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
        finally:
            conn.autocommit = False


def migrate() -> None:
    """Apply numbered migration files once each, in order, on an empty or
    existing database. `direct=True` because DDL over PgBouncer is unsupported.
    """
    with closing(connect(direct=True)) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
            )
            cur.execute("SELECT name FROM schema_migrations")
            # A database created with SQL_ASCII returns text as bytes; normalise
            # so an older local database still migrates instead of re-running
            # every file and violating the primary key.
            applied = {
                r[0].decode() if isinstance(r[0], bytes) else r[0]
                for r in cur.fetchall()
            }
            for name in sorted(os.listdir(MIGRATIONS)):
                if not name.endswith(".sql") or name in applied:
                    continue
                with open(os.path.join(MIGRATIONS, name)) as fh:
                    cur.execute(fh.read())
                cur.execute(
                    "INSERT INTO schema_migrations (name) VALUES (%s)", (name,)
                )
        conn.commit()


def check() -> None:
    with closing(connect()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
