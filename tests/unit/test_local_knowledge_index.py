"""The accumulated knowledge index is searched before any external source.

Hermetic: a recorder stands in for PostgreSQL, so this pins the retrieval shape
(full-text with a substring fallback) without needing a live database.
"""
from __future__ import annotations

import datetime
import os
import pathlib
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import db as database  # noqa: E402
from app import research_gateway as gw  # noqa: E402


class _Cursor:
    def __init__(self, rows):
        self.rows = rows
        self.sql: list[tuple[str, tuple]] = []

    def execute(self, sql, params=None):
        self.sql.append((sql, params or ()))
        return None

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Conn:
    def __init__(self, cur):
        self.cur = cur

    def cursor(self):
        return self.cur

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


_ROW = ("youtube", "search.list", "https://youtu.be/x", "Forgotten protocols",
        "Gopher still runs", None,
        datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc), "vid1",
        "fp1", "video", True, "Gopher remains readable text.")


def _run(monkeypatch, rows):
    cur = _Cursor(rows)
    monkeypatch.setattr(database, "session", lambda: _Conn(cur))
    out = gw._local_evidence("forgotten internet protocols", {"id": "u"}, 5)
    return cur, out


def test_local_search_is_full_text_ranked_and_scoped_to_the_owner(monkeypatch):
    cur, out = _run(monkeypatch, [_ROW])

    sql, params = cur.sql[0]
    assert "plainto_tsquery('english', %s)" in sql
    assert "ORDER BY ts_rank(" in sql
    assert "ILIKE" not in sql, "the primary pass is full-text, not substring"
    # placeholder order must match the arguments actually passed
    assert sql.index("WHERE (") < sql.index("plainto_tsquery"), \
        "scope placeholders come before the match placeholder"
    assert params[0] == "u" and params[1] == "u", "scoped to the user's channels"
    assert len(out) == 1 and out[0]["local"] is True and out[0]["reused"] is True
    assert out[0]["kind"] == "video" and out[0]["has_content"] is True
    assert out[0]["age_days"] >= 0


def test_a_full_text_miss_falls_back_to_substring_over_the_extracted_body(monkeypatch):
    cur, out = _run(monkeypatch, [])

    assert len(cur.sql) == 2, "no FTS hits, so a second pass must run"
    sql, params = cur.sql[1]
    assert "ILIKE" in sql and "e.content ILIKE %s" in sql
    assert out == []


def test_the_full_text_query_runs_against_a_migrated_database():
    """The SQL above is pinned against recorder output; this pins it against
    PostgreSQL itself, including the generated tsvector of migration 0102."""
    import os

    import pytest

    if os.environ.get("CLIPDESK_TEST_ISOLATE") != "1":
        pytest.skip("needs the isolated database")
    from app import db

    db.migrate()                   # idempotent; the harness may not have run it
    user = str(uuid.uuid4())
    profile = str(uuid.uuid4())
    channel = str(uuid.uuid4())
    topic = str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (%s)", (user,))
            cur.execute("INSERT INTO creator_profiles (id,user_id) VALUES (%s,%s)",
                        (profile, user))
            cur.execute("INSERT INTO creator_channels (id,profile_id,channel_ref) "
                        "VALUES (%s,%s,'pulse')", (channel, profile))
            cur.execute("INSERT INTO topics (id,slug,name,channel_id) "
                        "VALUES (%s,%s,'Forgotten tech',%s)",
                        (topic, "t-" + topic[:8], channel))
            cur.execute(
                "INSERT INTO evidence_items (topic_id,clipdesk_channel_id,provider,method,"
                "source_url,title,summary,content,fingerprint) "
                "VALUES (%s,%s,'searxng','search','https://example.test/gopher',"
                "'Gopher still serves pages','old protocol',"
                "'gopher protocol forgotten internet relays documents',%s)",
                (topic, channel, uuid.uuid4().hex))
    try:
        out = gw._local_evidence("forgotten gopher protocol", {"id": user}, 5)
        assert out and "gopher" in out[0]["title"].lower()
        assert out[0]["has_content"] is True
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM evidence_items WHERE topic_id=%s", (topic,))
                cur.execute("DELETE FROM topics WHERE id=%s", (topic,))
                cur.execute("DELETE FROM creator_channels WHERE id=%s", (channel,))
                cur.execute("DELETE FROM creator_profiles WHERE id=%s", (profile,))
                cur.execute("DELETE FROM users WHERE id=%s", (user,))


def test_no_query_words_means_no_database_call(monkeypatch):
    called = []
    monkeypatch.setattr(database, "session", lambda: called.append(1))
    assert gw._local_evidence("!!!", {"id": "u"}, 5) == []
    assert called == []
