"""Golden Time: resource-aware admission for background work."""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import golden_time  # noqa: E402


def test_modes_are_normalised_and_default_to_balanced():
    assert golden_time.normalise_mode(None) == "balanced"
    assert golden_time.normalise_mode("PAUSED") == "paused"
    assert golden_time.normalise_mode("nonsense") == "balanced"


def test_every_mode_admits_at_least_the_users_own_request_or_nothing():
    for mode, classes in golden_time.MODE_CLASSES.items():
        if mode == "paused":
            assert classes == ()
        else:
            assert golden_time.P0_INTERACTIVE in classes


def test_overnight_admits_every_class_and_interactive_finishes_videos():
    assert golden_time.MODE_CLASSES["overnight"] == tuple(range(8))
    assert golden_time.MODE_CLASSES["interactive"] == (
        golden_time.P0_INTERACTIVE,
        golden_time.P1_RECOVERY,
        golden_time.P2_DEVELOP,
    )


def test_the_default_mode_admits_scheduled_channel_research():
    """Daily recommendations must run by default.

    P4_SCHEDULED was missing from ``balanced``, so a channel with the daily
    pipeline enabled never produced a scheduled report unless the owner raised
    the mode by hand.
    """
    assert golden_time.P4_SCHEDULED in golden_time.MODE_CLASSES["balanced"]
    assert golden_time.admitted_classes() and \
        golden_time.P4_SCHEDULED in golden_time.admitted_classes()


def test_background_kinds_map_to_their_priority_class():
    assert golden_time.job_class("research_deepen.v2", {"priority": 2}) == \
        golden_time.P2_DEVELOP
    assert golden_time.job_class("script_write.v2", {"priority": 2}) == \
        golden_time.P2_DEVELOP
    assert golden_time.job_class("script_package.v2", {"priority": 2}) == \
        golden_time.P2_DEVELOP
    assert golden_time.job_class("channel_daily.v2", {"priority": 2}) == \
        golden_time.P4_SCHEDULED
    assert golden_time.job_class("channel_audit.v2", {"priority": 2}) == \
        golden_time.P5_INTELLIGENCE
    # A click is always P0, whatever the queue says.
    assert golden_time.job_class("research_topic.v2", {"priority": 0}) == \
        golden_time.P0_INTERACTIVE


def test_your_own_work_is_admitted_even_with_no_resources(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "overnight")
    monkeypatch.setattr(golden_time, "resource_blockers",
                        lambda sample=None: ["no memory"])
    assert golden_time.admit("research_topic.v2", {"priority": 0}) == (True, None)
    # Resuming interrupted work is the user's own work too, not spare capacity.
    assert golden_time.admit("research_topic.v2", {"priority": 1}) == (True, None)


def test_background_work_is_resource_gated(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "overnight")
    monkeypatch.setattr(golden_time, "resource_blockers",
                        lambda sample=None: ["Only 1 GB of memory is free."])
    ok, reason = golden_time.admit("research_deepen.v2", {"priority": 2})
    assert not ok and "1 GB" in reason


def test_balanced_mode_defers_a_trend_sweep(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    ok, reason = golden_time.admit("channel_audit.v2", {"priority": 2})
    assert not ok
    assert "does not admit" in (reason or "")


def test_paused_mode_reports_the_reason(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "paused")
    ok, reason = golden_time.admit("research_topic.v2", {"priority": 2})
    assert not ok and "paused" in reason


def test_resource_blockers_name_the_real_limit(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    sample = {"available_gb": 2.0, "swap_used_gb": 30.0, "load": 20.0,
              "power": "battery"}
    reasons = golden_time.resource_blockers(sample)
    assert any("battery" in r for r in reasons)
    assert any("2.0 GB" in r for r in reasons)
    assert any("Swap" in r for r in reasons)
    assert any("Load average" in r for r in reasons)


def test_an_unreadable_probe_is_reported_not_invented(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    reasons = golden_time.resource_blockers(
        {"available_gb": None, "swap_used_gb": None, "load": None,
         "power": None})
    assert any("could not be measured" in r for r in reasons)
    # An unreadable swap/load/power is not a blocker on its own.
    assert not any("Swap" in r for r in reasons)


def test_probe_reads_real_machine_values():
    sample = golden_time.probe()
    assert set(sample) >= {"available_gb", "swap_used_gb", "load", "power",
                           "idle_seconds", "resident_models", "taken_at"}
    # On this host the memory probe is a real vm_stat read, never a constant.
    assert sample["available_gb"] is None or sample["available_gb"] > 0
    assert isinstance(sample["resident_models"], list)


def test_probe_exposes_each_models_context_and_memory(monkeypatch):
    from app import model_router

    monkeypatch.setattr(model_router, "resident_models", lambda: ("qwen3:4b",))
    monkeypatch.setattr(model_router, "resident_model_details",
                        lambda: ({"name": "qwen3:4b", "context": 65536,
                                  "size_gb": 12.6},))
    sample = golden_time.probe()
    assert sample["model_memory"] == [
        {"name": "qwen3:4b", "context": 65536, "size_gb": 12.6}]


def test_defer_returns_the_job_unattempted():
    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO jobs (kind, payload, state, attempts, available_at) "
                "VALUES ('research_topic.v2', '{\"priority\": 2}', 'running', 3, "
                "now()) RETURNING id")
            job_id = str(cur.fetchone()[0])
    golden_time.defer(job_id, 5.0)
    row = db.read("SELECT state, attempts, available_at > now() FROM jobs "
                  "WHERE id = %s", (job_id,))[0]
    assert row[0] == "queued"
    assert int(row[1]) == 2          # the claim's attempt was handed back
    assert row[2] is True
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE id = %s", (job_id,))


def test_status_reports_mode_resources_and_queue():
    body = golden_time.status()
    assert body["mode"] in golden_time.OPERATING_MODES
    assert "resources" in body and "queued" in body and "active" in body
    assert {row["class"] for row in body["queued"]} == set(golden_time.CLASS_LABELS)


def _quiet(monkeypatch, blockers=("no memory",), active=0):
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    monkeypatch.setattr(golden_time, "resource_blockers",
                        lambda sample=None: list(blockers))
    monkeypatch.setattr(golden_time, "probe",
                        lambda: {"available_gb": 1.0, "swap_used_gb": 30.0,
                                 "load": 20.0, "power": "ac",
                                 "resident_models": ["qwen3:4b"], "taken_at": 0})
    monkeypatch.setattr(golden_time, "_active_counts",
                        lambda: [{"class": 0, "label": "x", "active": active}])


def test_recover_releases_owned_models_when_blocked_and_idle(monkeypatch):
    _quiet(monkeypatch, active=0)
    calls = []
    monkeypatch.setattr(golden_time, "_free_models", lambda: calls.append(1) or "unloaded")
    out = golden_time.recover()
    assert calls == [1]
    assert out["released"] == "unloaded"
    assert out["blockers_before"] == ["no memory"]


def test_recover_does_not_release_while_work_is_running(monkeypatch):
    """Unloading a model under a running job would break it, not recover it."""
    _quiet(monkeypatch, active=2)
    monkeypatch.setattr(golden_time, "_free_models",
                        lambda: (_ for _ in ()).throw(AssertionError("released")))
    assert golden_time.recover()["released"] is None


def test_recover_does_nothing_when_the_mode_says_stop(monkeypatch):
    _quiet(monkeypatch, active=0)
    monkeypatch.setattr(golden_time, "mode", lambda: "paused")
    monkeypatch.setattr(golden_time, "_free_models",
                        lambda: (_ for _ in ()).throw(AssertionError("released")))
    assert golden_time.recover()["released"] is None


def test_recover_reports_whether_the_blockers_cleared(monkeypatch):
    """The first probe is the blocked machine; after the release, a good one."""
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    samples = iter(({"available_gb": 1.0, "swap_used_gb": 30.0, "load": 20.0,
                     "power": "ac", "resident_models": ["qwen3:4b"], "taken_at": 0},
                    {"available_gb": 9.0, "swap_used_gb": 4.0, "load": 2.0,
                     "power": "ac", "resident_models": [], "taken_at": 0}))
    monkeypatch.setattr(golden_time, "probe", lambda: next(samples))
    monkeypatch.setattr(golden_time, "_active_counts",
                        lambda: [{"class": 0, "label": "x", "active": 0}])
    monkeypatch.setattr(golden_time, "resource_blockers",
                        lambda sample=None: ([] if (sample or {}).get("available_gb", 0) > 5
                                             else ["no memory"]))
    monkeypatch.setattr(golden_time, "_free_models", lambda: "unloaded")
    out = golden_time.recover()
    assert out["recovered"] is True and out["blockers_after"] == []
    assert out["available_gb_before"] == 1.0 and out["available_gb_after"] == 9.0


def test_status_exposes_the_last_recovery():
    body = golden_time.status()
    assert "last_recovery" in body


def test_finished_script_slate_defers_new_research(monkeypatch):
    """Finish-first: once three unreviewed ready scripts wait, research yields."""
    monkeypatch.setattr(golden_time, "mode", lambda: "overnight")
    monkeypatch.setattr(golden_time, "resource_blockers", lambda sample=None: [])
    monkeypatch.setattr(golden_time, "unreviewed_ready_scripts", lambda: 3)
    ok, reason = golden_time.admit("research_topic.v2", {"priority": 2})
    assert not ok
    assert "finished videos are waiting" in (reason or "")
    # Packaging / script write still proceeds — finishing beats discovery.
    assert golden_time.admit("script_write.v2", {"priority": 2}) == (True, None)
    assert golden_time.admit("script_package.v2", {"priority": 2}) == (True, None)
    # Interactive research is never blocked by the slate.
    assert golden_time.admit("research_topic.v2", {"priority": 0}) == (True, None)


def test_slate_under_cap_allows_research(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "overnight")
    monkeypatch.setattr(golden_time, "resource_blockers", lambda sample=None: [])
    monkeypatch.setattr(golden_time, "unreviewed_ready_scripts", lambda: 2)
    assert golden_time.admit("research_topic.v2", {"priority": 2}) == (True, None)


def test_scheduled_daily_discovery_is_not_starved_by_the_slate(monkeypatch):
    """The daily feed is independent of the review slate (Mission 030).

    Six unreviewed ready scripts must not stop the scheduled edition; only the
    resource policy may defer it.
    """
    monkeypatch.setattr(golden_time, "mode", lambda: "overnight")
    monkeypatch.setattr(golden_time, "resource_blockers", lambda sample=None: [])
    monkeypatch.setattr(golden_time, "unreviewed_ready_scripts", lambda: 6)
    assert golden_time.admit("channel_daily.v2", {"priority": 2}) == (True, None)
    # Topic research still yields.
    ok, reason = golden_time.admit("research_topic.v2", {"priority": 2})
    assert not ok and "finished videos are waiting" in (reason or "")


def test_balanced_mode_admits_lightweight_knowledge_upkeep(monkeypatch):
    """Retrieval-only refresh of extracted pages may run in balanced mode when
    the machine can take it; it is still below any creator request."""
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    monkeypatch.setattr(golden_time, "resource_blockers", lambda sample=None: [])
    ok, reason = golden_time.admit("knowledge.refresh", {"priority": 2})
    assert ok, reason


def test_a_busy_machine_still_defers_it(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    monkeypatch.setattr(golden_time, "resource_blockers",
                        lambda sample=None: ["Only 1.0 GB free"])
    ok, reason = golden_time.admit("knowledge.refresh", {"priority": 2})
    assert not ok and "1.0 GB" in (reason or "")


def test_lightweight_admission_runs_a_scheduled_edition_on_battery(monkeypatch):
    """Retrieval-first daily discovery must not starve because of heavy-inference
    resources: battery or low memory defers the model calls, not the feed."""
    def _blockers(sample=None):
        return ["The computer is on battery power."]

    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    monkeypatch.setattr(golden_time, "resource_blockers", _blockers)
    heavy_ok, _ = golden_time.admit("channel_daily.v2", {"priority": 2})
    assert heavy_ok is False
    light_ok, reason = golden_time.admit(
        "channel_daily.v2", {"priority": 2}, lightweight=True)
    assert light_ok is True, reason


def test_lightweight_admission_still_respects_pause(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "paused")
    ok, _ = golden_time.admit("channel_daily.v2", {"priority": 2}, lightweight=True)
    assert ok is False


def test_resource_limit_blockers_ignore_the_operator_mode(monkeypatch):
    """A creator's own admitted work must not be parked by the mode.

    ``resource_blockers`` is the background gate and reports paused/interactive
    first; ``resource_limit_blockers`` is the machine reading a running stage
    uses to decide whether its next model call may start.
    """
    sample = {"power": "ac", "available_gb": 16.0, "swap_used_gb": 1.0, "load": 1.0}
    monkeypatch.setattr(golden_time, "mode", lambda: "interactive")
    assert golden_time.resource_blockers(sample) == [
        "Interactive mode: background work waits for your request."]
    assert golden_time.resource_limit_blockers(sample) == []


def test_resource_limit_blockers_report_the_machine(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    sample = {"power": "battery", "available_gb": 1.0, "swap_used_gb": 30.0, "load": 20.0}
    reasons = golden_time.resource_limit_blockers(sample)
    assert any("battery" in r for r in reasons)
    assert any("Load average is 20.0" in r for r in reasons)
