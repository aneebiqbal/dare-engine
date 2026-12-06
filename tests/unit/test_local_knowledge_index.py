"""The accumulated knowledge index is searched before any external source.

Hermetic: a recorder stands in for PostgreSQL, so this pins the retrieval shape
(full-text with a substring fallback) without needing a live database.
"""
from __future__ import annotations

import datetime
import pathlib
import sys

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
    assert "ts_rank" in sql and "ORDER BY rank DESC" in sql
    assert "ILIKE" not in sql, "the primary pass is full-text, not substring"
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


def test_no_query_words_means_no_database_call(monkeypatch):
    called = []
    monkeypatch.setattr(database, "session", lambda: called.append(1))
    assert gw._local_evidence("!!!", {"id": "u"}, 5) == []
    assert called == []
