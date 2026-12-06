"""Recovery must not replenish a run's clocks.

Two clocks were split (2026-12-07): the generation budget counts work done, and
a bounded mission lifetime caps how long a run may wait for an unavailable
computer. A deliberate resume starts a fresh wall-clock deadline, so the resume
path is the place those clocks could be quietly reset. These tests pin that it
is not, and that the UI reports a waiting run's true generation budget.
"""
from __future__ import annotations

import pathlib
import sys
import time
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import execution_center, intelligence  # noqa: E402


def test_a_resume_clears_the_wall_clock_but_never_the_run_history():
    sql = intelligence._resume_counters_sql()
    for key in intelligence.RESUME_CLEARS:
        assert f"'{key}'" in sql, f"resume must clear {key}"
    for key in intelligence.RESUME_PRESERVES:
        assert f"'{key}'" not in sql, f"resume must preserve {key}"


def test_repeated_recovery_accumulates_work_and_keeps_one_lifetime():
    """Three segments of real work on one run, each resumed.

    The mission lifetime is measured from the run's creation and is never
    rewritten; the generation time already spent is carried forward, so a run
    cannot recover its way back to a full budget.
    """
    started = time.time() - 300.0          # alive 300 s, well inside the lifetime
    counters = {"started_epoch": started, "active_seconds": 0.0}
    for segment in (120.0, 90.0, 60.0):
        # execute_topic_run back-dates `started` by the prior active time and
        # writes the total on exit; that is the invariant being simulated.
        counters["active_seconds"] += segment
        assert not intelligence._mission_expired(counters)
        assert intelligence._remaining_active(counters, 600) == 600 - counters["active_seconds"]
    assert counters["active_seconds"] == 270.0
    assert counters["started_epoch"] == started
    # The remaining generation budget shrank; it did not reset to 600.
    assert intelligence._remaining_active(counters, 600) == 330.0


def test_a_run_alive_past_its_lifetime_is_stopped_even_with_budget_left():
    counters = {"started_epoch": time.time() - intelligence.MISSION_LIFETIME_SECONDS - 1,
                "active_seconds": 10.0}
    assert intelligence._mission_expired(counters)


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


def test_a_parked_run_reports_its_generation_budget_not_a_draining_clock():
    """A run waiting for an unavailable computer is not spending its budget, so
    its countdown must be the generation time left, not the wall clock."""
    now = time.time()
    row = _row(counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now + 5.0,        # would read ~5 s if the clock drained
        "active_seconds": 180.0,
        "park_reason": "device_busy",
    })
    assert _remaining(row, now) == 420.0


def test_a_working_run_still_reports_its_wall_clock_countdown():
    now = time.time()
    row = _row(counters={
        "budget_seconds": 600.0,
        "deadline_epoch": now + 240.0,
        "active_seconds": 120.0,
    })
    assert _remaining(row, now) == 240.0
