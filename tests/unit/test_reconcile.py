"""P0 execution-recovery fixes: parks are not attempts, budgets never look
bigger than they are, and a terminal parent cannot leave queued children."""
from __future__ import annotations

import contextlib
import datetime
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import execution_center, reconcile, research_worker  # noqa: E402


# --- park() must give the claim's attempt back ---------------------------------

class _ParkCur:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.store.append(" ".join(sql.split()))

    def fetchone(self):
        return ("job-1",)


class _ParkConn:
    def __init__(self, store):
        self._cur = _ParkCur(store)

    def cursor(self):
        return self._cur

    def commit(self):
        pass


def test_park_does_not_inflate_attempts(monkeypatch):
    seen: list[str] = []

    @contextlib.contextmanager
    def trip():
        yield _ParkConn(seen)

    monkeypatch.setattr(research_worker, "_session", trip)
    assert research_worker.park("job-1", 3) is True
    sql = seen[0]
    assert "attempts = GREATEST(attempts - 1, 0)" in sql, \
        "a park is a wait, not a failed attempt"
    assert "'parks'" in sql


# --- the displayed remaining budget must never exceed the budget --------------

def _parent_row(counters, status="running"):
    now = datetime.datetime.now(datetime.timezone.utc)
    return (
        "run-1", status, "ideate", "detail", None, now, None, "daily",
        "chan-1", "Channel", "topic", False, False, counters,
        "job-1", "running", "research_topic.v2", 3, "owner-neon",
        now, now, now, None, None, 0, [],
    )


def test_remaining_is_clamped_to_the_budget():
    now = datetime.datetime.now(datetime.timezone.utc)
    counters = {
        "budget_seconds": 600,
        "deadline_epoch": now.timestamp() + 600,
        # a run that queued for 15 minutes would otherwise show 21 minutes left
        "queue_credit_seconds": 900,
    }
    shaped = execution_center.shape_parent(
        _parent_row(counters), now, now.timestamp())
    assert shaped["budget_seconds"] == 600
    assert shaped["remaining_seconds"] == 600, \
        "queue credit must not make a 10-minute budget look like 21 minutes"


# --- reconciliation ------------------------------------------------------------

class _FakeCur:
    """Returns one canned count per SELECT and records every write."""

    def __init__(self, counts):
        self.counts = list(counts)
        self.writes: list[str] = []

    def execute(self, sql, params=()):
        text = " ".join(sql.split())
        self.writes.append(text)
        if "RETURNING" in text:
            self._row = None
        elif text.startswith("UPDATE"):
            self._row = None
        else:
            self._row = (self.counts.pop(0),) if self.counts else (0,)

    def fetchone(self):
        return getattr(self, "_row", (0,))

    def fetchall(self):
        return []


def test_inventory_is_read_only_and_counts():
    cur = _FakeCur([7, 2, 1, 9, 35, 4, 3, 5, 6, 8])
    inv = reconcile.inventory(cur)
    assert inv == {"orphaned_children": 7, "stale_running": 2,
                   "duplicate_pending_inference": 1, "amplified_attempts": 9,
                   "queued_inference": 35, "expired_queued": 4,
                   "abandoned_inference": 3, "stale_warmups": 5,
                   "expired_workflows": 6, "unconsumed_results": 8,
                   "stale_running_seconds": reconcile.STALE_RUNNING_SECONDS,
                   "queue_admission_ceiling_seconds":
                       reconcile.QUEUE_ADMISSION_CEILING_SECONDS}
    assert not [w for w in cur.writes if w.startswith("UPDATE")], \
        "inventory must not write"


def test_expired_queued_excludes_renewable_inference_calls():
    cur = _FakeCur([0] * 10)
    reconcile.inventory(cur)
    assert any("capability NOT LIKE" in w and "deadline_epoch" in w
               for w in cur.writes), "non-inference expiry must exclude inference"
    inference_expiry = [w for w in cur.writes
                        if "capability LIKE" in w and "deadline_epoch" in w]
    assert inference_expiry, "the abandoned-inference count must exist"
    assert all("enqueued_epoch" in w for w in inference_expiry), \
        "an inference call is only abandoned past the admission ceiling"


def test_reconcile_cancels_queued_children_of_terminal_parents():
    cur = _FakeCur([7, 2, 1, 9, 35, 4, 0, 0, 0, 0])
    out = reconcile.reconcile(cur, dry_run=True)
    updates = [w for w in cur.writes if w.startswith("UPDATE")]
    assert any("state='cancelled'" in w for w in updates)
    assert any("terminal state" in w for w in updates)
    assert out["dry_run"] is True
    assert out["before"]["orphaned_children"] == 7


def test_reconcile_requeues_stale_running_jobs():
    cur = _FakeCur([0] * 10)
    reconcile.reconcile(cur, dry_run=False)
    updates = [w for w in cur.writes if w.startswith("UPDATE")]
    assert any("state='queued'" in w and "attempts=attempts + 1" in w
               for w in updates), "a stale lease returns to the queue, honestly"


def test_reconcile_expires_queued_jobs_past_their_deadline():
    cur = _FakeCur([0] * 10)
    reconcile.reconcile(cur, dry_run=False)
    updates = [w for w in cur.writes if w.startswith("UPDATE")]
    assert any("state='failed'" in w and "deadline passed" in w
               for w in updates), "an expired queue entry fails honestly"


def test_reconcile_expires_workflows_past_their_deadline_first():
    cur = _FakeCur([0] * 10)
    reconcile.reconcile(cur, dry_run=False)
    updates = [w for w in cur.writes if w.startswith("UPDATE")]
    expired = [w for w in updates if "expired: the run deadline passed" in w]
    orphaned = [w for w in updates if "terminal state" in w]
    assert expired, "a live run past its deadline becomes a truthful terminal"
    assert orphaned
    # The workflow must be terminal before its queued children are cancelled.
    assert updates.index(expired[0]) < updates.index(orphaned[0])


def test_reconcile_abandons_inference_only_past_the_admission_ceiling():
    cur = _FakeCur([0] * 10)
    reconcile.reconcile(cur, dry_run=False)
    updates = [w for w in cur.writes if w.startswith("UPDATE")]
    abandoned = [w for w in updates if "no device started this call" in w]
    assert abandoned, "an inference call past the ceiling is abandoned"
    assert "capability LIKE" in abandoned[0]
    assert "enqueued_epoch" in abandoned[0]


def test_reconcile_cancels_duplicate_inference_and_keeps_one():
    cur = _FakeCur([0] * 10)
    reconcile.reconcile(cur, dry_run=False)
    updates = [w for w in cur.writes if w.startswith("UPDATE")]
    dupes = [w for w in updates if "duplicate inference request" in w]
    assert dupes
    assert "DISTINCT ON (idempotency_key)" in dupes[0]
    assert "(state='running') DESC" in dupes[0], \
        "a running call wins over a queued duplicate"


def test_reconcile_cancels_stale_warmups():
    cur = _FakeCur([0] * 10)
    reconcile.reconcile(cur, dry_run=False)
    updates = [w for w in cur.writes if w.startswith("UPDATE")]
    warm = [w for w in updates if "stale model warm-up" in w]
    assert warm
    assert "payload->>'warm' = 'true'" in warm[0]
