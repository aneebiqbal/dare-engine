"""Hermetic tests for feedback-driven strategy re-evaluation drafts."""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import strategy_reeval as sr  # noqa: E402


class _Mem:
  def __init__(self, state=None):
    self.state = dict(state or {})

  def load(self, _channel_id):
    return dict(self.state)

  def save(self, _channel_id, state):
    self.state = dict(state)


@pytest.fixture()
def mem_state(monkeypatch):
    mem = _Mem()
    monkeypatch.setattr(sr, "_load_state", mem.load)
    monkeypatch.setattr(sr, "_save_state", mem.save)
    return mem


def test_meaningful_filters():
    assert sr.meaningful_reason("too_generic")
    assert not sr.meaningful_reason("other")
    assert sr.meaningful_signal("rejected")
    assert not sr.meaningful_signal("script_edited")
    assert sr.meaningful_idea_status("approved")
    assert not sr.meaningful_idea_status("candidate")


def test_records_until_threshold(mem_state, monkeypatch):
    monkeypatch.setattr(sr, "_approved_strategy", lambda c: True)
    monkeypatch.setattr(sr, "_open_draft", lambda c: False)
    monkeypatch.setattr(sr, "_audit_active", lambda c: False)

    user = {"id": "u1"}
    for i in range(sr.FEEDBACK_EVENTS_THRESHOLD - 1):
        out = sr.record_feedback_event(user, "c1")
        assert not out["queued"] and out["reason"] == "below_threshold"
        assert out["pending_events"] == i + 1

    queued = []

    def fake_start(user, channel_id, trigger):
        queued.append((channel_id, trigger))
        return {"state": "queued", "job_id": "j1"}

    monkeypatch.setattr("app.channel_context.start_audit", fake_start)

    out = sr.record_feedback_event(user, "c1")
    assert out["queued"] and out["reason"] == "queued"
    assert queued == [("c1", "strategy")]
    assert mem_state.state["pending_events"] == 0
    assert mem_state.state["last_queued_date"] == sr._today()


def test_skips_without_approved_strategy(mem_state, monkeypatch):
    mem_state.state["pending_events"] = sr.FEEDBACK_EVENTS_THRESHOLD - 1
    monkeypatch.setattr(sr, "_approved_strategy", lambda c: False)
    monkeypatch.setattr(sr, "_open_draft", lambda c: False)
    monkeypatch.setattr(sr, "_audit_active", lambda c: False)

    out = sr.record_feedback_event({"id": "u1"}, "c1")
    assert not out["queued"] and out["reason"] == "no_approved_strategy"


def test_skips_when_draft_pending(mem_state, monkeypatch):
    mem_state.state["pending_events"] = sr.FEEDBACK_EVENTS_THRESHOLD - 1
    monkeypatch.setattr(sr, "_approved_strategy", lambda c: True)
    monkeypatch.setattr(sr, "_open_draft", lambda c: True)
    monkeypatch.setattr(sr, "_audit_active", lambda c: False)
    monkeypatch.setattr("app.channel_context.start_audit", lambda *a: pytest.fail("must not enqueue"))

    out = sr.record_feedback_event({"id": "u1"}, "c1")
    assert not out["queued"] and out["reason"] == "draft_pending"


def test_at_most_one_queue_per_day(mem_state, monkeypatch):
    mem_state.state = {"last_queued_date": sr._today(), "pending_events": 0}
    monkeypatch.setattr("app.channel_context.start_audit", lambda *a: pytest.fail("must not enqueue"))

    out = sr.record_feedback_event({"id": "u1"}, "c1")
    assert not out["queued"] and out["reason"] == "already_queued_today"
    assert mem_state.state["pending_events"] == 1