"""A run stopped by its budget or a wait resumes itself from its checkpoint.

Its completed stages are checkpointed, so a resume continues rather than
repeating work. Recovery is bounded by evidence, not by a plain retry counter:
a cooldown stops the per-minute sweeper hot-looping, and a run that resumes
without adding a checkpoint or an idea becomes `attention_required` instead of
being resumed forever.
"""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


@pytest.fixture(autouse=True)
def _quiet_machine(monkeypatch):
    """The recovery sweeper consults the real machine; a test must not depend on
    the host's current load, memory or power."""
    from app import golden_time

    monkeypatch.setattr(golden_time, "resource_limit_blockers",
                        lambda sample=None: [])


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


def _updates(db):
    return [u for cur in db.cursors for u in cur.updates]


def _row(rid="run-1", counters=None, error="your computer was busy",
         ideas=0, checkpoints=0, user="user-1"):
    return (rid, counters or {}, error, ideas, checkpoints, user)


def _wire(monkeypatch, rows):
    db = _DB(rows)
    monkeypatch.setattr(intelligence, "db", db)
    calls: list[tuple] = []
    monkeypatch.setattr(intelligence, "resume_topic_run",
                        lambda run_id, user: calls.append((run_id, user)))
    import app.research_events as events
    monkeypatch.setattr(events, "emit", lambda *a, **k: None)
    return db, calls


def test_a_stopped_run_is_resumed_with_a_cooldown_and_progress_marker(monkeypatch):
    db, calls = _wire(monkeypatch, [_row(counters={"device_busy_exhausted": True},
                                           ideas=1, checkpoints=6)])

    assert intelligence.auto_resume_device_stops() == 1
    assert calls == [("run-1", {"id": "user-1"})]
    writes = _updates(db)
    counters = __import__("json").loads(writes[-1][0])
    assert counters["auto_resumes"] == 1
    assert counters["progress_at_resume"] == 7        # 1 idea + 6 checkpoints
    assert counters["resume_after_epoch"] > 0.0


def test_the_resume_cap_marks_attention_required(monkeypatch):
    db, calls = _wire(monkeypatch, [_row(counters={"auto_resumes":
                                                  intelligence.AUTO_RESUME_MAX})])

    assert intelligence.auto_resume_device_stops() == 0
    assert calls == []
    assert "attention_required" in _updates(db)[0][0]


def test_a_run_that_keeps_making_no_progress_becomes_attention_required(monkeypatch):
    stalled = {"auto_resumes": 3, "stalled_resumes": 1, "progress_at_resume": 7}
    db, calls = _wire(monkeypatch, [_row(counters=stalled, ideas=1, checkpoints=6)])

    assert intelligence.auto_resume_device_stops() == 0
    assert calls == []
    assert "attention_required" in _updates(db)[0][0]


def test_progress_clears_the_stall_counter(monkeypatch):
    row = _row(counters={"auto_resumes": 3, "stalled_resumes": 1,
                         "progress_at_resume": 7}, ideas=2, checkpoints=7)
    db, calls = _wire(monkeypatch, [row])

    assert intelligence.auto_resume_device_stops() == 1
    import json

    counters = json.loads(_updates(db)[-1][0])
    assert counters["stalled_resumes"] == 0
    assert counters["progress_at_resume"] == 9


def test_a_cooled_down_run_is_left_alone(monkeypatch):
    import time

    future = time.time() + 600
    db, calls = _wire(monkeypatch, [_row(counters={"auto_resumes": 1,
                                                   "resume_after_epoch": future})])

    assert intelligence.auto_resume_device_stops() == 0
    assert calls == []


def test_a_run_with_no_owner_job_is_left_alone(monkeypatch):
    _, calls = _wire(monkeypatch, [_row(user=None)])
    assert intelligence.auto_resume_device_stops() == 0
    assert calls == []


def test_a_run_that_cannot_be_resumed_does_not_count(monkeypatch):
    def refuse(run_id, user):
        raise ValueError("this run cannot be resumed")

    db = _DB([_row()])
    monkeypatch.setattr(intelligence, "db", db)
    monkeypatch.setattr(intelligence, "resume_topic_run", refuse)
    import app.research_events as events
    monkeypatch.setattr(events, "emit", lambda *a, **k: None)

    assert intelligence.auto_resume_device_stops() == 0
    # The attempt is still counted, so a run that refuses every time reaches the
    # bound and is reported rather than retried without limit.
    import json

    assert json.loads(_updates(db)[-1][0])["auto_resumes"] == 1


def test_a_resource_blocked_machine_does_not_resume_or_count(monkeypatch):
    """A run deferred by the machine's resources is not stuck.

    Resuming it while the deferral is in force would burn a progress stall and
    could mark it attention_required, so a battery deferral would become a
    permanent stop (Mission 030.1).
    """
    from app import golden_time

    monkeypatch.setattr(golden_time, "resource_limit_blockers",
                        lambda sample=None: ["The computer is on battery power."])
    db, calls = _wire(monkeypatch, [_row(counters={"auto_resumes": 1})])

    assert intelligence.auto_resume_device_stops() == 0
    assert calls == [] and _updates(db) == []


def test_a_resource_park_is_not_a_progress_stall(monkeypatch):
    stalled = {"auto_resumes": 3, "stalled_resumes": 1, "progress_at_resume": 7,
               "park_reason": "resources"}
    db, calls = _wire(monkeypatch, [_row(counters=stalled, ideas=1, checkpoints=6)])

    assert intelligence.auto_resume_device_stops() == 1
    assert calls == [("run-1", {"id": "user-1"})]
    import json

    counters = json.loads(_updates(db)[-1][0])
    assert counters["stalled_resumes"] == 0
