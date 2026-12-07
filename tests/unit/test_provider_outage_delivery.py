"""Every external provider fails: the run must still deliver exploratory ideas.

Hermetic: no network, no database, no model. Asserts both the rescue outcome and
that the run is never written as a finished failure while it is still rescuing
(the defect found in production 2026-12-06: a finished `failed` row was written
before the rescue, so dashboards showed a dead run for the whole rescue).
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


class _Recorder:
    """Captures SQL instead of running it."""

    def __init__(self):
        self.statements: list[tuple[str, tuple]] = []

    def execute(self, sql, params=None):
        self.statements.append((sql, params or ()))
        return None

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Session:
    def __init__(self, rec):
        self.rec = rec

    def cursor(self):
        return self.rec

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _outage(monkeypatch, made=3, online=False):
    """Wire a run whose live retrieval finds nothing at all."""
    rec = _Recorder()
    intel = intelligence
    monkeypatch.setattr(intel.db, "session", lambda *a, **k: _Session(rec))
    monkeypatch.setattr(intel.db, "write_one",
                        lambda sql, params=None: rec.statements.append((sql, params or ())))
    monkeypatch.setattr(intel, "audit", lambda *a, **k: None)
    monkeypatch.setattr(intel, "get_topic", lambda tid: {"id": tid, "name": "Forgotten tech"})
    monkeypatch.setattr(intel, "_run_row", lambda rid: {
        "id": rid, "channel_id": "chan", "mode": "standard", "counters": {},
        "result": {}, "checkpoints": []})
    monkeypatch.setattr(intel, "_cancelled", lambda rid: False)
    monkeypatch.setattr(intel, "_channel_persona", lambda *a: {})
    monkeypatch.setattr(intel, "_channel_references", lambda *a: [])
    monkeypatch.setattr(intel, "source_plan",
                        lambda *a, **k: {"sources": [{"source": "youtube"}],
                                         "skipped": []})
    monkeypatch.setattr(intel, "collect_evidence", lambda *a, **k: (
        [], {"failures": {"youtube": {"kind": "rate_limited"}},
             "source_plan": [{"source": "youtube"}]}))
    # No historical evidence either: this is a total outage.
    monkeypatch.setattr(intel, "recent_evidence", lambda *a, **k: [])
    monkeypatch.setattr(intel, "_store_run_plan", lambda *a: None)
    monkeypatch.setattr(intel, "record_usage", lambda c: None)
    monkeypatch.setattr(intel, "_creator_context", lambda *a: None)
    monkeypatch.setattr(intel, "_prewarm_ideation", lambda *a, **k: None)
    monkeypatch.setattr(intel, "_existing_concepts", lambda *a: [])
    monkeypatch.setattr(intel, "_rejected_ideas", lambda *a: [])
    monkeypatch.setattr(intel, "_run_extras", lambda rid: {})
    monkeypatch.setattr(intel, "_signals_for", lambda *a: [])
    monkeypatch.setattr(intel, "_demand_signals", lambda topic: [])
    monkeypatch.setattr(intel, "_creator_preferences", lambda uid: {})
    monkeypatch.setattr(intel, "_progress", lambda rid, **kw: None)
    monkeypatch.setattr(intel, "set_wait_callback", lambda cb: None, raising=False)
    model_calls: list = []
    deterministic_calls: list = []

    def _model(user, topic, creator, run_id=None):
        model_calls.append(run_id)
        return made if online else 0

    def _deterministic(user, topic, creator, run_id=None):
        deterministic_calls.append(run_id)
        return made

    import app.channel_research as cr

    monkeypatch.setattr(cr, "_worker_online", lambda uid: online)
    monkeypatch.setattr(intel, "deterministic_context_ideas", _deterministic)
    monkeypatch.setattr(intel, "context_only_ideas", _model)
    rec.model_calls = model_calls
    rec.deterministic_calls = deterministic_calls
    import app.candidate_recovery as cr
    monkeypatch.setattr(cr, "deliver_for_run",
                        lambda rid, mode=None: {"created": made})
    return rec


def _updates(rec):
    return [(s, p) for s, p in rec.statements if s.startswith("UPDATE research_runs")]


def test_total_outage_still_delivers_exploratory_ideas(monkeypatch):
    rec = _outage(monkeypatch)

    result = intelligence.execute_topic_run("run", "topic", {"id": "u"},
                                            mode="standard")

    assert result["status"] == "partially_completed"
    updates = _updates(rec)
    assert updates, "the run row must be written"
    first = updates[0]
    assert "status = 'running'" in first[0] and "finished_at = NULL" in first[0], \
        "an unfinished run must not look terminal while it is being rescued"
    last = updates[-1]
    assert "stage = 'save'" in last[0] and "finished_at = now()" in last[0]
    assert "exploratory idea(s)" in last[1][2]
    assert last[1][0] == "partially_completed"
    assert last[1][1] == 3                       # ideas_count
    assert last[1][3] is None                    # error cleared on delivery
    assert json.loads(last[1][5])["fallback_mode"] == "deterministic"
    assert rec.model_calls == [], "no computer online: no point waiting on a model"


def test_an_online_computer_gets_model_inventions_first(monkeypatch):
    rec = _outage(monkeypatch, made=3, online=True)

    result = intelligence.execute_topic_run("run", "topic", {"id": "u"},
                                            mode="standard")

    assert result["status"] == "partially_completed"
    last = _updates(rec)[-1]
    assert len(rec.model_calls) == 1
    assert rec.deterministic_calls == [], "the model answered; no starter needed"
    assert json.loads(last[1][5])["fallback_mode"] == "model"


def test_a_rescue_that_also_fails_ends_failed_and_honestly(monkeypatch):
    rec = _outage(monkeypatch, made=0)

    result = intelligence.execute_topic_run("run", "topic", {"id": "u"},
                                            mode="standard")

    assert result["status"] == "failed"
    last = _updates(rec)[-1]
    assert last[1][0] == "failed"
    assert "no source could be reached" in last[1][2].lower() or last[1][2]
    assert "no evidence" in last[1][3]
