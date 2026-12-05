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


def test_overnight_admits_every_class_and_interactive_only_the_click():
    assert golden_time.MODE_CLASSES["overnight"] == tuple(range(8))
    assert golden_time.MODE_CLASSES["interactive"] == (golden_time.P0_INTERACTIVE,)


def test_background_kinds_map_to_their_priority_class():
    assert golden_time.job_class("research_deepen.v2", {"priority": 2}) == \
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
