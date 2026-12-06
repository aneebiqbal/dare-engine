"""Standing priority: nearly-finished artifacts outrank starting new research."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


class _Cur:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.updates: list[tuple] = []

    def execute(self, sql, params=()):
        if sql.strip().startswith("UPDATE"):
            self.updates.append((sql, params))

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Conn:
    def __init__(self, cur):
        self._cur = cur

    def cursor(self):
        return self._cur

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _DB:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.cursors: list[_Cur] = []

    def read(self, *args, **kwargs):
        return None

    def session(self):
        cur = _Cur(self.rows)
        self.cursors.append(cur)
        return _Conn(cur)


def _wire(monkeypatch, rows=None, reads=None):
    db = _DB(rows)
    monkeypatch.setattr(intelligence, "db", db)
    reads = reads or []
    monkeypatch.setattr(db, "read",
                        lambda sql, params=(), fetch=None: reads.pop(0)
                        if reads else None)
    calls: list[tuple] = []
    monkeypatch.setattr(intelligence, "resume_topic_run",
                        lambda run_id, user: calls.append((run_id, user)))
    import app.research_events as events
    monkeypatch.setattr(events, "emit", lambda *a, **k: None)
    return db, calls


def test_deferring_marks_the_run_and_requests_a_pause(monkeypatch):
    db, _ = _wire(monkeypatch)
    assert intelligence.defer_active_research() == 0   # no rows in the fake
    assert db.cursors, "the defer sweep writes"


def test_an_explicit_request_defers_only_scheduled_research(monkeypatch):
    """The creator's own brief gets the computer; daily runs wait.

    Deferring *everything* would also checkpoint another person's request, so
    the explicit-request path scopes to scheduled (`mode = 'daily'`) runs.
    """
    db, _ = _wire(monkeypatch)
    intelligence.defer_active_research(autonomous_only=True)
    sql, _params = db.cursors[-1].updates[-1][0], db.cursors[-1].updates[-1][1]
    assert "mode = 'daily'" in sql
    db2, _ = _wire(monkeypatch)
    intelligence.defer_active_research()
    sql2 = db2.cursors[-1].updates[-1][0]
    assert "mode = 'daily'" not in sql2


def test_high_priority_work_defers_and_does_not_resume(monkeypatch):
    db, calls = _wire(monkeypatch, reads=[(3,)])
    out = intelligence.prioritize_high_value_work()
    assert out["high_priority_jobs"] == 3
    assert out["resumed"] == 0
    assert calls == []


def test_drained_queue_resumes_deferred_research(monkeypatch):
    reads = [(0,), (0,), [("run-1", "user-1")]]
    db, calls = _wire(monkeypatch, reads=reads)
    out = intelligence.prioritize_high_value_work()
    assert out["high_priority_jobs"] == 0
    assert out["resumed"] == 1
    assert calls == [("run-1", {"id": "user-1"})]


def test_a_run_that_cannot_be_resumed_is_skipped(monkeypatch):
    def refuse(run_id, user):
        raise ValueError("cannot resume")

    db = _DB()
    monkeypatch.setattr(intelligence, "db", db)
    monkeypatch.setattr(db, "read",
                        lambda sql, params=(), fetch=None: (0,)
                        if "count(*)" in sql else [("run-1", "user-1")])
    monkeypatch.setattr(intelligence, "resume_topic_run", refuse)
    assert intelligence.prioritize_high_value_work()["resumed"] == 0
