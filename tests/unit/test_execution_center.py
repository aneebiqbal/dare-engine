"""Execution Center, hardware telemetry and run controls (Agent B).

Pins: telemetry stores only whitelisted, bounded numbers and never invents a
missing metric; worker-side probes parse real macOS output; live text never
carries model reasoning; finished children stay in a workflow; run controls
fix D4 (pause on a parked run), D5 (cancel a paused run) and D10 (guidance
for an ended run is not a 422); misleading "model_loading" rows are relabelled.
"""
import datetime
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "local"))

from app import channel_research, execution_center, research_events, telemetry  # noqa: E402
import worker_client  # noqa: E402


# --- telemetry sanitizer ------------------------------------------------------

def _raw(now, **system):
    return {"at": now - 1, "system": system,
            "clipdesk": {"model_mem_bytes": 15_000_000_000, "active_slots": 1, "slots_total": 1,
                         "models_loaded": [{"name": "qwen2.5-coder:14b", "size_bytes": 1, "vram_bytes": 1}],
                         "job": {"id": "j1", "task": "video_script", "model": "m", "prompt": "secret"}}}


def test_sample_keeps_whitelisted_numbers_and_unknown_stays_none():
    now = 1_000_000.0
    s = telemetry.sanitize_sample(_raw(now, cpu_pct=42.5, gpu_pct="high", mem_pressure="warning",
                                       swap_used_bytes=-5, evil={"x": 1}), now=now)
    assert s["system"]["cpu_pct"] == 42.5
    assert s["system"]["gpu_pct"] is None            # not a number: Unavailable, never 0
    assert s["system"]["swap_used_bytes"] is None    # out of range
    assert s["system"]["temp_c"] is None             # not sent at all
    assert s["system"]["mem_pressure"] == "warning"
    assert "evil" not in s["system"]
    assert s["clipdesk"]["model_mem_bytes"] == 15_000_000_000
    assert s["clipdesk"]["job"] == {"id": "j1", "task": "video_script", "model": "m"}  # no extra keys


def test_sample_rejects_bad_pressure_and_future_or_ancient_times():
    now = 1_000_000.0
    s = telemetry.sanitize_sample(_raw(now, mem_pressure="melting"), now=now)
    assert s["system"]["mem_pressure"] is None
    assert telemetry.sanitize_sample({"at": now + 60, "system": {}}, now=now) is None
    assert telemetry.sanitize_sample({"at": now - 3600, "system": {}}, now=now) is None
    assert telemetry.sanitize_sample({"at": True}, now=now) is None
    assert telemetry.sanitize_sample("x", now=now) is None


def test_sample_time_is_corrected_for_device_clock_skew():
    now = 1_000_000.0
    # Device clock 120 s behind: its "now - 1" lands at server "now - 1".
    s = telemetry.sanitize_sample({"at": now - 121, "system": {}}, offset=120, now=now)
    assert s["at"] == pytest.approx(now - 1)


def test_summary_flags_stale_samples():
    now = 1_000.0
    assert telemetry.summarize([], now)["stale"] is True
    fresh = telemetry.summarize([{"at": now - 5}], now)
    assert fresh["stale"] is False and fresh["age_seconds"] == 5
    assert telemetry.summarize([{"at": now - 60}], now)["stale"] is True


def test_in_process_ring_is_bounded_to_the_history(monkeypatch):
    monkeypatch.setattr(telemetry, "_RING", {})
    old = {"at": 0.0, "system": {}, "clipdesk": {}}
    telemetry._remember("d1", [old])
    telemetry._remember("d1", [{"at": __import__("time").time(), "system": {}, "clipdesk": {}}])
    assert len(telemetry._RING["d1"]) == 1  # the 1970 sample was pruned


# --- worker-side probes (real macOS output shapes) ---------------------------

def test_parse_swapusage():
    used, total = worker_client.parse_swapusage(
        "total = 16384.00M  used = 15613.88M  free = 770.12M  (encrypted)")
    assert total == 16384 * 1024**2 and used == int(15613.88 * 1024**2)
    assert worker_client.parse_swapusage(None) == (None, None)


def test_parse_ioreg_gpu():
    text = ('"PerformanceStatistics" = {"In use system memory (driver)"=0,'
            '"Renderer Utilization %"=3,"Device Utilization %"=17,"In use system memory"=16141271040}')
    assert worker_client.parse_ioreg_gpu(text) == (17.0, 16141271040)
    assert worker_client.parse_ioreg_gpu("nothing here") == (None, None)


def test_parse_netstat_counts_physical_link_rows_only():
    text = (
        "Name  Mtu   Network       Address            Ipkts Ierrs     Ibytes    Opkts Oerrs     Obytes  Coll\n"
        "lo0   16384 <Link#1>                        10     0  999999   10     0  999999     0\n"
        "en0   1500  <Link#11>   aa:bb:cc:dd:ee:ff   100    0  5000     90     0  7000     0\n"
        "en0   1500  192.168.1     macbook           100    -  5000     90     -  7000     -\n"
    )
    assert worker_client.parse_netstat(text) == (5000, 7000)
    assert worker_client.parse_netstat("Name\n") is None


def test_parse_ps_separates_worker_and_ollama():
    text = (" 42  1.5  1000 /usr/bin/python3\n"
            " 5465 4.6 27312 /Applications/Ollama.app/Contents/Resources/ollama\n"
            "12175 80.0 14994976 /Applications/Ollama.app/Contents/Resources/llama-server\n"
            "  777  3.0  500 /usr/bin/other\n")
    out = worker_client.parse_ps(text, own_pid=42)
    assert out["worker_cpu_pct"] == 1.5 and out["worker_rss_bytes"] == 1000 * 1024
    assert out["ollama_cpu_pct"] == pytest.approx(84.6)
    assert out["ollama_rss_bytes"] == (27312 + 14994976) * 1024
    assert worker_client.parse_ps(None, 1)["ollama_cpu_pct"] is None


def test_live_output_never_posts_reasoning():
    live = worker_client.LiveOutput()
    live.add("<think>plan the answer")
    assert live.snapshot()["text"] == ""          # unterminated block: nothing yet
    live.add("</think>{\"ideas\": [")
    assert live.snapshot()["text"] == '{"ideas": ['


# --- narration and children ----------------------------------------------------

def test_clean_text_strips_reasoning_and_masks_credentials():
    text = "<think>secret plan</think>Hook: try sk-abcdefghijklmnopqrstuvwx now <think>more"
    out = execution_center.clean_text(text)
    assert "secret plan" not in out and "more" not in out
    assert "sk-abc" not in out and "[redacted]" in out
    assert out.startswith("Hook:")


def _child(**kw):
    base = {k: None for k in execution_center._CHILD_KEYS}
    base.update({"id": "c1", "state": "done", "task": "video_script_part",
                 "created_at": "2026-12-03T16:21:11+00:00",
                 "updated_at": "2026-12-03T16:21:47+00:00", "chars": 120, "load_ms": "8029"})
    base.update(kw)
    return base


def test_shape_child_reports_agent_skill_and_real_load_time():
    now = datetime.datetime(2026, 12, 3, 16, 30, tzinfo=datetime.timezone.utc)
    c = execution_center.shape_child(_child(), now, now.timestamp(), "r1")
    assert c["agent"] == "Script writer" and c["skill"] == "Spoken script"
    assert c["elapsed_seconds"] == 36.0 and c["finished_at"]
    assert c["load_ms"] == 8029.0
    assert c["controls"]["cancel"] is False


def _parent_row(status, children, pause=False):
    created = datetime.datetime(2026, 12, 3, 16, 17, tzinfo=datetime.timezone.utc)
    return ("r1", status, "script", "detail", None, created, None, "daily", "ch1", "Chan", "Meal prep",
            pause, False, {"budget_seconds": 600, "deadline_epoch": created.timestamp() + 600,
                           "requests": 10, "successful_requests": 7, "scripts": 1},
            "rj1", "running", "research_topic.v2", 1, "production-fe48d4ca", created, created, created,
            None, None, 2, children)


def test_finished_children_stay_and_parent_counts_them():
    now = datetime.datetime(2026, 12, 3, 16, 30, tzinfo=datetime.timezone.utc)
    kids = [_child(id="a"), _child(id="b", state="failed", error="SIMULATED failure"),
            _child(id="c", state="running", updated_at=None)]
    p = execution_center.shape_parent(_parent_row("running", kids), now, now.timestamp())
    ids = [c["id"] for c in p["children"]]
    assert ids == ["rj1", "a", "b", "c"]                # server job first, nothing dropped
    assert p["children"][0]["device"] == "ClipDesk server (production-fe48d4ca)"
    assert p["artifacts"]["model_calls_done"] == 1 and p["artifacts"]["model_calls_failed"] == 1
    assert p["current_child_id"] == "c" and p["display_status"] == "running"
    assert p["provider_calls"] == 10 and p["artifacts"]["ideas"] == 2
    assert p["children"][2]["error"] == "SIMULATED failure"


def test_parent_waiting_on_a_queued_call_says_so():
    now = datetime.datetime(2026, 12, 3, 16, 30, tzinfo=datetime.timezone.utc)
    p = execution_center.shape_parent(_parent_row("running", [_child(id="q", state="queued")]),
                                      now, now.timestamp())
    assert p["display_status"] == "waiting_for_device"


def test_controls_cover_d4_d5_d10():
    c = execution_center.controls_for
    assert c("paused")["cancel"] is True                   # D5
    assert c("running", pause_requested=True)["pause"] is False
    assert c("running", pause_requested=True)["cancel"] is True   # D4
    assert c("failed")["guide"] is False and c("failed")["retry"] is True   # D10
    assert c("waiting")["guide"] is True and c("done")["retry"] is False


def test_narration_targets_keep_running_and_recent_text():
    snap = {"workflows": [{"status": "running", "children": [
        {"id": "done1", "type": "model_call", "state": "done", "chars": 10},
        {"id": "srv", "type": "research_job", "state": "running", "chars": 0},
        {"id": "run1", "type": "model_call", "state": "running", "chars": 0}]}],
        "unlinked": [{"id": "u1", "state": "running"}]}
    assert execution_center.narration_targets(snap) == ["run1", "u1", "done1"]


# --- timeline labels ------------------------------------------------------------

def test_queued_call_is_not_reported_as_model_loading():
    assert research_events.relabel("model_loading", "Queued TEXT_INFERENCE for local worker") == \
        ("model_queued", "Queued for your computer")
    assert research_events.relabel("model_loading", "Loading qwen")[0] == "model_loading"


def test_cursor_round_trip():
    cur = research_events.encode_cursor("2026-12-03T16:27:30.123456+00:00",
                                        "2a9b0f4e-1a52-4e55-9b1a-0d7c3f1d6c11")
    assert research_events.decode_cursor(cur) == (
        "2026-12-03T16:27:30.123456+00:00", "2a9b0f4e-1a52-4e55-9b1a-0d7c3f1d6c11")
    assert research_events.decode_cursor("garbage") is None
    assert research_events.decode_cursor("not-a-time|2a9b0f4e-1a52-4e55-9b1a-0d7c3f1d6c11") is None


# --- run-control routes -----------------------------------------------------------

class _Req:
    headers: dict = {}
    query_params: dict = {}


@pytest.fixture
def routes(monkeypatch):
    calls = []
    state = {"status": "paused"}
    monkeypatch.setattr(channel_research, "current_user", lambda r: {"id": "u1"})
    monkeypatch.setattr(channel_research, "_owned_run",
                        lambda run_id, user: {"id": run_id, "status": state["status"]})
    monkeypatch.setattr(channel_research, "_controls_changed", lambda user: None)
    monkeypatch.setattr(execution_center, "cancel_paused", lambda run_id, user: calls.append(("cancel_paused", run_id)) or True)
    monkeypatch.setattr(execution_center, "pause_parked", lambda ids: calls.append(("pause_parked", ids)) or list(ids))
    monkeypatch.setattr(channel_research.intelligence, "pause_topic_run", lambda run_id, user: calls.append(("flag", run_id)))
    monkeypatch.setattr(channel_research.intelligence, "add_run_instruction",
                        lambda run_id, uid, text: {"id": "i1", "text": text, "created_at": "now"})
    return calls, state


def test_cancel_a_paused_run_d5(routes):
    calls, state = routes
    out = channel_research.cancel_run("r1", _Req())
    assert out == {"ok": True, "status": "cancelled"} and ("cancel_paused", "r1") in calls


def test_pause_a_parked_run_lands_at_once_d4(routes):
    calls, state = routes
    state["status"] = "waiting"
    out = channel_research.pause_run("r1", _Req())
    assert out == {"ok": True, "status": "paused"}
    assert calls == [("flag", "r1"), ("pause_parked", ["r1"])]


def test_pause_a_running_run_is_a_request(routes):
    calls, state = routes
    state["status"] = "running"
    assert channel_research.pause_run("r1", _Req())["status"] == "pause_requested"
    assert ("pause_parked", ["r1"]) not in calls


def test_guide_an_ended_run_is_not_a_422_d10(routes):
    calls, state = routes
    state["status"] = "failed"
    assert channel_research.add_instruction("r1", _Req(), {"text": "focus"}) == {"ok": False, "status": "failed"}
    state["status"] = "running"
    assert channel_research.add_instruction("r1", _Req(), {"text": "focus"})["ok"] is True
    with pytest.raises(Exception):
        channel_research.add_instruction("r1", _Req(), {"text": "  "})
