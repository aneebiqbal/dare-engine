"""Research All must queue every selected topic, not truncate or misreport.

Mandate §8/§15: selecting Research All on a 13-topic channel must give every
topic a durable, independently completed run. Two behaviours broke that:

- ``start_topic_run`` refused a second topic while any run for the channel was
  live, so a batch returned the first run as a "duplicate" for every other
  topic.
- ``_queue_interest`` returned ``not_started`` once ``MAX_ACTIVE_RUNS`` was
  reached, and ``MAX_RUNS_PER_REQUEST`` was 5.

The queue flag keeps the single-run path's guard while letting the batch path
enqueue; the research pool still bounds how many execute at once.
"""
import contextlib
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import channel_research, intelligence, research_events  # noqa: E402


class FakeCur:
    """Records SQL and answers the research-admission queries."""

    def __init__(self, busy=True):
        self.last = None
        self.busy = busy
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        text = " ".join(sql.split())
        self.last = text
        self.statements.append(text)

    def fetchone(self):
        text = self.last or ""
        if text.startswith("SELECT id, status, stage FROM research_runs WHERE topic_id"):
            return None                       # this topic is not already running
        if "created_at::date = current_date" in text:
            return None                       # not researched today
        if text.startswith("SELECT id, stage FROM research_runs WHERE channel_id"):
            return ("run-other", "retrieve") if self.busy else None
        if "INSERT INTO research_runs" in text:
            return ("new-run",)
        if "INSERT INTO jobs" in text:
            return ("new-job",)
        if text.startswith("SELECT id FROM jobs WHERE idempotency_key"):
            return ("new-job",)
        return None


class FakeConn:
    def __init__(self, cur):
        self.cur = cur

    def cursor(self):
        return self.cur

    def transaction(self):
        return contextlib.nullcontext()


def _admit(monkeypatch, queue, busy=True):
    cur = FakeCur(busy=busy)

    @contextlib.contextmanager
    def session():
        yield FakeConn(cur)

    monkeypatch.setattr(intelligence, "get_topic", lambda tid: {"id": tid})
    monkeypatch.setattr(intelligence, "_channel_owned", lambda cid, uid: True)
    monkeypatch.setattr(intelligence.db, "session", session)
    monkeypatch.setattr(research_events, "emit", lambda *a, **k: None)
    return cur, intelligence.start_topic_run(
        "t1", {"id": "u1"}, "c1", "daily", interest_id="i1", queue=queue,
    )


def test_the_single_run_path_still_refuses_a_second_live_run(monkeypatch):
    _, out = _admit(monkeypatch, queue=False)
    assert out["duplicate"] is True
    assert "another research is already running" in out["reason"]


def test_the_batch_path_queues_a_second_topic_for_the_same_channel(monkeypatch):
    cur, out = _admit(monkeypatch, queue=True)
    assert out.get("duplicate") is None
    assert out["run_id"] == "new-run" and out["job_id"] == "new-job"
    # The per-channel guard is not even asked: the topic gets its own run.
    assert not any(s.startswith("SELECT id, stage FROM research_runs WHERE channel_id")
                   for s in cur.statements)


def test_a_batch_enqueues_past_the_active_cap(monkeypatch):
    called = {}
    monkeypatch.setattr(channel_research, "ensure_topic", lambda i, c, u: "t1")
    monkeypatch.setattr(channel_research, "_topic_run_now", lambda c, t: None)
    monkeypatch.setattr(channel_research.intelligence, "start_topic_run",
                        lambda *a, **k: called.update(k) or {"run_id": "r", "job_id": "j",
                                                             "status": "running"})

    @contextlib.contextmanager
    def session():
        yield FakeConn(FakeCur())

    monkeypatch.setattr(channel_research.db, "session", session)
    interest = {"id": "i1", "label": "AI", "status": "active", "topic_id": "t1"}
    out = channel_research._queue_interest(
        {"id": "u1"}, "c1", interest, "daily", False,
        channel_research.MAX_ACTIVE_RUNS, queue=True,
    )
    assert out["run_id"] == "r", "a selected topic must be queued, not refused"
    assert called.get("queue") is True


def test_research_all_is_not_truncated_to_five_topics():
    assert channel_research.MAX_RUNS_PER_REQUEST >= 13
