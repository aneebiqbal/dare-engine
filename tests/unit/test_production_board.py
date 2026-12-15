"""The production board's lane and next action come from real state only, and
the research queue is concurrent and bounded."""
import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence, production, research_worker  # noqa: E402


def idea(**kw):
    base = {"id": "i1", "script_state": "ready", "open_claims": 0,
            "production_status": "approved", "due_date": None}
    base.update(kw)
    return base


def test_no_script_lands_in_script_lane_with_a_write_action():
    out = production.place(idea(script_state="none"), None)
    assert out["lane"] == "script"
    assert out["action"]["label"] == "Write script"
    assert out["action"]["path"] == "/ideas/i1/regenerate"


def test_generating_script_is_busy_not_actionable():
    out = production.place(idea(script_state="generating"), None)
    assert out["lane"] == "script" and out["action"]["kind"] == "busy"


def test_failed_script_is_a_blocker_with_retry():
    out = production.place(idea(script_state="failed"), None)
    assert out["action"]["label"] == "Retry script"
    assert "Script failed" in out["blockers"]


def test_open_claims_block_recording():
    out = production.place(idea(open_claims=2), None)
    assert out["lane"] == "fact_check"
    assert out["action"]["label"] == "Resolve 2 claims"
    assert "2 open claims" in out["blockers"]


def test_clear_script_without_project_offers_start_production():
    out = production.place(idea(), None)
    assert out["lane"] == "ready" and out["action"]["kind"] == "start"


def test_project_with_footage_is_editing_and_counts_ready_clips():
    project = {"id": "p1", "stage": "clips_ready", "clips": {"ready": 3, "total": 4}}
    out = production.place(idea(script_state="none"), project)
    # Highest reached lane wins: recorded footage is never sent back to script.
    assert out["lane"] == "editing"
    assert out["action"]["label"] == "Review 3 clips"
    assert out["action"]["href"] == "/production/p1"


def test_exported_or_published_is_done():
    assert production.place(idea(), {"id": "p", "stage": "exported", "clips": {}})["lane"] == "done"
    assert production.place(idea(production_status="published"), None)["lane"] == "done"


def test_overdue_is_flagged():
    past = (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(days=1)).isoformat()
    assert "Overdue" in production.place(idea(due_date=past), None)["blockers"]


def test_every_lane_id_is_reachable_and_ordered():
    assert production.LANE_IDS == ("script", "fact_check", "ready", "editing", "done")


def test_research_queue_cap_is_a_configurable_count_under_a_lock():
    # Agent A (scheduler): research has a bounded pool of slots (default 4,
    # 1..8) and channel audits their own; a run waiting for a device parks
    # and frees its slot, so the device's one-at-a-time model calls no longer
    # need a single global slot (D1).
    assert 1 <= research_worker.CONCURRENCY <= 8
    assert 1 <= research_worker.AUDIT_CONCURRENCY <= 4
    sql = research_worker.CLAIM_SQL
    assert "count(*)" in sql and "< %s" in sql
    # 9 for the capped claim + 1 for the poison-job guard (attempts < POISON_ATTEMPTS)
    # + 1 for the completion-first autonomous-kind set (Mission 023).
    assert sql.count("%s") == 11


def test_waiting_is_bounded_in_minutes_not_hours(monkeypatch):
    assert intelligence.waiting_limit_seconds() == 900
    monkeypatch.setattr(intelligence.settings, "research_wait_limit_seconds", 5)
    assert intelligence.waiting_limit_seconds() == 60  # floor, never zero
