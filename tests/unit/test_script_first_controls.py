"""Clipdesk 3.0 script-first controls: priority, pause, one-script missions."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ideas, intelligence, autonomous_recovery, candidate_recovery  # noqa: E402


def test_mode_script_limit_is_one_flagship():
    assert intelligence.mode_script_limit("standard", 5) == 1
    assert intelligence.mode_script_limit("autonomous", 5) == 1
    assert intelligence.MAX_SCRIPTS_PER_RUN == 1
    assert intelligence.TARGET_CANDIDATES == 1
    assert intelligence.PREMISE_TOURNAMENT_MAX == 10


def test_auto_recovery_does_not_flood_exploratory_ideas():
    assert autonomous_recovery.PER_TOPIC == 0


def test_end_of_run_delivery_skips_script_first_modes(monkeypatch):
    assert candidate_recovery.auto_deliver_enabled("quick") is True
    for mode in ("standard", "complete", "deep", "autonomous", "daily"):
        assert candidate_recovery.auto_deliver_enabled(mode) is False
    calls = []
    monkeypatch.setattr(candidate_recovery, "_run_mode", lambda rid: "standard")
    monkeypatch.setattr(candidate_recovery, "pending_for_run", lambda rid: 4)
    monkeypatch.setattr(candidate_recovery, "recover",
                        lambda **k: calls.append(k) or {"created": 9})
    out = candidate_recovery.deliver_for_run("run-1")
    assert out == {"created": 0, "skipped": "script_first", "pending": 4}
    assert calls == []


def test_script_system_prompt_rejects_ai_filler():
    from app import scripts

    text = scripts.SYSTEM.lower()
    assert "spoken narration" in text or "says on camera" in text or "read aloud" in text
    assert "game-changer" in text
    assert "let's dive" in text or "lets dive" in text or "dive into" in text
    assert "camera directions" in text or "camera" in text


def test_enqueue_script_job_accepts_creator_priority(monkeypatch):
    captured = {}

    class Cur:
        def execute(self, sql, params=None):
            captured["sql"] = sql
            captured["params"] = params
            self._sql = sql

        def fetchone(self):
            if "SELECT id FROM jobs" in getattr(self, "_sql", ""):
                return None
            return None

    def fake_enqueue(cur, kind, payload, key):
        captured["payload"] = payload
        captured["key"] = key
        return "job-1"

    monkeypatch.setattr("app.research_worker.enqueue", fake_enqueue)
    monkeypatch.setattr("app.research_worker.KIND_SCRIPT", "script_write.v2")

    out = ideas.enqueue_script_job(Cur(), "idea-1", "user-1", 0, "new",
                                   creator_priority=True)
    assert out == "job-1"
    assert captured["payload"]["creator_priority"] is True
    assert captured["payload"]["priority"] == 0
