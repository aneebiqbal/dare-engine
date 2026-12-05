"""A run stopped only by a busy computer or a slow queue resumes itself.

The stop reason already tells the owner to "resume when the computer is free";
without an automatic resume the pipeline needs the owner to notice, which is
the opposite of autonomous. The bound matters as much as the resume: a topic
that genuinely cannot run must still be reported, not retried forever.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


def _updates(db):
    return [u for cur in db.cursors for u in cur.updates]


class _Cur:
    def __init__(self, rows):
        self.rows = rows
        self.updates: list[tuple] = []

    def execute(self, sql, params=()):
        if sql.strip().startswith("UPDATE"):
            self.updates.append(params)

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
    def __init__(self, rows):
        self.rows = rows
        self.cursors: list[_Cur] = []

    def session(self):
        cur = _Cur(self.rows)
        self.cursors.append(cur)
        return _Conn(cur)


def _wire(monkeypatch, rows):
    db = _DB(rows)
    monkeypatch.setattr(intelligence, "db", db)
    calls: list[tuple] = []
    monkeypatch.setattr(intelligence, "resume_topic_run",
                        lambda run_id, user: calls.append((run_id, user)))
    return db, calls


def test_a_busy_computer_stop_is_resumed_and_counted(monkeypatch):
    rows = [("run-1", {"device_busy_exhausted": True}, "your computer was busy",
             "user-1")]
    db, calls = _wire(monkeypatch, rows)

    assert intelligence.auto_resume_device_stops() == 1
    assert calls == [("run-1", {"id": "user-1"})]
    # The count is persisted before the resume, so a resume that clears the
    # deadline keys cannot lose it.
    assert _updates(db) == [('{"auto_resumes": 1}', "run-1")]


def test_the_bound_stops_a_run_being_retried_forever(monkeypatch):
    rows = [("run-1", {"device_busy_exhausted": True,
                       "auto_resumes": intelligence.AUTO_RESUME_MAX},
             "your computer was busy", "user-1")]
    db, calls = _wire(monkeypatch, rows)

    assert intelligence.auto_resume_device_stops() == 0
    assert calls == []
    assert _updates(db) == []


def test_a_run_with_no_owner_job_is_left_alone(monkeypatch):
    rows = [("run-1", {"device_busy_exhausted": True}, "busy", None)]
    _, calls = _wire(monkeypatch, rows)

    assert intelligence.auto_resume_device_stops() == 0
    assert calls == []


def test_a_run_that_cannot_be_resumed_does_not_count(monkeypatch):
    rows = [("run-1", {"device_busy_exhausted": True}, "busy", "user-1")]

    class _Boom(RuntimeError):
        pass

    def refuse(run_id, user):
        raise ValueError("this run cannot be resumed")

    db = _DB(rows)
    monkeypatch.setattr(intelligence, "db", db)
    monkeypatch.setattr(intelligence, "resume_topic_run", refuse)

    assert intelligence.auto_resume_device_stops() == 0
    # The attempt is still counted: a run that refuses every time must reach
    # the bound and be reported, not retried without limit.
    assert _updates(db) == [('{"auto_resumes": 1}', "run-1")]
