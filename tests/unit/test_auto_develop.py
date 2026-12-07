"""Research finishes the video: one flagship developed and scripted per pass."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import autonomous_recovery, candidate_recovery  # noqa: E402


def _rows(*topic_ids):
    return [{"topic_id": t, "channel_id": "c-" + t, "owner_id": "u",
             "title": "t"} for t in topic_ids]


def test_one_flagship_per_pass_and_then_it_stops(monkeypatch):
    calls: list[str] = []

    def fake_develop(*, channel_id=None, topic_id=None, limit=1, dry_run=False):
        calls.append(topic_id)
        return {"examined": 2, "selected": 1, "queued": 1}

    monkeypatch.setattr(candidate_recovery, "_load_candidate_ideas",
                        lambda *a, **k: _rows("t1", "t2"))
    monkeypatch.setattr(candidate_recovery.db, "read", lambda *a, **k: [])
    monkeypatch.setattr(candidate_recovery, "develop_ideas", fake_develop)

    out = candidate_recovery.auto_develop(limit=1)

    assert calls == ["t1"], "the pass must stop at the first video it queued"
    assert out["queued"] == 1 and out["examined"] == 2


def test_a_topic_with_a_script_in_flight_is_skipped(monkeypatch):
    monkeypatch.setattr(candidate_recovery, "_load_candidate_ideas",
                        lambda *a, **k: _rows("busy", "free"))
    monkeypatch.setattr(candidate_recovery.db, "read",
                        lambda *a, **k: [("busy",)])
    seen: list[str] = []
    monkeypatch.setattr(candidate_recovery, "develop_ideas",
                        lambda *, topic_id, limit=1, **k: seen.append(topic_id) or
                        {"examined": 1, "selected": 0, "queued": 0})

    out = candidate_recovery.auto_develop()

    assert seen == ["free"]
    assert out["busy_topics"] == 1


def test_the_maintenance_thread_only_develops_when_golden_time_admits_it(
        monkeypatch):
    from app import candidate_recovery as cr
    from app import golden_time
    from app import response_recovery as rr

    monkeypatch.setattr(rr, "sweep", lambda: 0)
    monkeypatch.setattr(cr, "recover", lambda **k: {})
    developed: list = []
    monkeypatch.setattr(cr, "auto_develop",
                        lambda limit=1: developed.append(limit) or {"queued": 0})
    monkeypatch.setattr(golden_time, "admit", lambda kind, payload: (True, None))

    out = autonomous_recovery.run_once()

    assert developed == [1], "one flagship, not a batch"
    assert out["developed"] == {"queued": 0}

    monkeypatch.setattr(golden_time, "admit", lambda kind, payload: (False, "busy"))
    out = autonomous_recovery.run_once()
    assert out.get("developed_skipped") is True
    assert "developed" not in out
