"""The research mission card must report one honest remaining budget.

`deadline_epoch` is the run's base deadline plus every second of queue credit it
accrued, so the countdown is `deadline_epoch - now`. Adding
`queue_credit_seconds` again counted the waiting twice. A paused run is not
spending anything, so its remaining budget is the generation time actually used;
a legacy record written before the deadline was persisted falls back to that
same ledger.
"""
from __future__ import annotations

import pathlib
import sys
import time
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import execution_center  # noqa: E402


def _row(status="running", counters=None, pause_req=False):
    now = datetime.now(timezone.utc)
    return ("run-1", status, "ideate", None, None, now, None, "daily",
            "chan-1", "Channel", "Topic", pause_req, False,
            counters if counters is not None else {},
            None, None, None, 0, None, None, None, None, None, 0, [], [])


def _remaining(row, now_epoch):
    return execution_center.shape_parent(
        row, datetime.fromtimestamp(now_epoch, timezone.utc), now_epoch
    )["remaining_seconds"]


def test_modern_deadline_counts_queue_credit_once():
    now = time.time()
    row = _row(counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now + 300.0,   # base + 200 s of accrued credit
        "queue_credit_seconds": 200.0,
        "active_seconds": 100.0,
    })
    assert _remaining(row, now) == 300.0


def test_a_paused_run_does_not_drain_while_it_waits():
    now = time.time()
    row = _row(status="paused", pause_req=True, counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now + 5.0,     # would read ~5 s if the clock drained
        "queue_credit_seconds": 0.0,
        "active_seconds": 120.0,
    })
    assert _remaining(row, now) == 480.0


def test_legacy_record_falls_back_to_the_active_ledger():
    now = time.time()
    row = _row(counters={"budget_seconds": 600.0, "active_seconds": 240.0})
    assert _remaining(row, now) == 360.0


def test_a_deliberate_resume_starts_from_a_clean_slate():
    now = time.time()
    # resume_topic_run clears deadline_epoch/deadline_base_epoch/queue credit;
    # execute_topic_run then writes a fresh base deadline.
    row = _row(counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now + 200.0,
        "active_seconds": 0.0,
    })
    assert _remaining(row, now) == 200.0


def test_an_exhausted_mission_reads_zero_not_negative():
    now = time.time()
    row = _row(counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now - 50.0,
        "active_seconds": 590.0,
    })
    assert _remaining(row, now) == 0.0


def test_a_finished_mission_shows_no_countdown():
    now = time.time()
    row = _row(status="done", counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now + 300.0,
        "active_seconds": 600.0,
    })
    assert _remaining(row, now) is None


def test_credit_can_extend_the_clock_but_never_the_budget():
    now = time.time()
    row = _row(counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now + 900.0,   # heavy waiting, credited in full
        "queue_credit_seconds": 600.0,
        "active_seconds": 100.0,
    })
    # Not 900: the generation ceiling is still the 600 s budget.
    assert _remaining(row, now) == 600.0
