"""Round 4 / agent G: task-based model routing, residency-aware claiming,
the ten-minute stage budget and the worker's heavy-lock release."""
import contextlib
import inspect
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / "local"))

from app import remote_inference, scheduler, worker_protocol  # noqa: E402

import worker_client as wc  # noqa: E402


# --- routing table ------------------------------------------------------------------

def test_creative_kinds_always_route_to_the_large_model(monkeypatch):
    monkeypatch.setattr(remote_inference.settings, "worker_small_model", "qwen3:4b")
    for kind in ("topic_candidates", "video_script", "video_script_part",
                 "production_package_fill", "premise_tournament", "studio_hooks"):
        r = remote_inference.route_for(kind)
        assert r["tier"] == remote_inference.TIER_HEAVY
        assert r["preferred"] is None


def test_unknown_kinds_fall_back_to_the_large_model(monkeypatch):
    monkeypatch.setattr(remote_inference.settings, "worker_small_model", "qwen3:4b")
    assert remote_inference.route_for("something_new")["tier"] == remote_inference.TIER_HEAVY


def test_small_tier_needs_a_configured_local_small_model(monkeypatch):
    small_kind = next(k for k, (tier, _w) in remote_inference.ROUTES.items()
                      if tier == remote_inference.TIER_SMALL)
    monkeypatch.setattr(remote_inference.settings, "worker_small_model", "")
    assert remote_inference.route_for(small_kind)["tier"] == remote_inference.TIER_HEAVY
    monkeypatch.setattr(remote_inference.settings, "worker_small_model", "kimi-k2.6:cloud")
    assert remote_inference.route_for(small_kind)["tier"] == remote_inference.TIER_HEAVY
    monkeypatch.setattr(remote_inference.settings, "worker_small_model", "qwen3:4b")
    monkeypatch.setattr(remote_inference.settings, "worker_small_num_ctx", 999999)
    r = remote_inference.route_for(small_kind)
    assert r["tier"] == remote_inference.TIER_SMALL and r["preferred"] == "qwen3:4b"
    assert r["num_ctx"] == 32768                       # bounded
    # An explicit per-stage model always wins over the table.
    assert remote_inference.route_for(small_kind, "qwen2.5-coder:14b")["tier"] == "heavy"


def test_a_routed_job_keeps_the_text_model_for_older_devices(monkeypatch):
    captured = {}

    def fake_enqueue(cur, user_id, capability, key, body):
        captured["body"] = body
        return "j1"

    @contextlib.contextmanager
    def trip():
        yield types.SimpleNamespace(execute=lambda *a: None, fetchone=lambda: None)

    small_kind = next(k for k, (tier, _w) in remote_inference.ROUTES.items()
                      if tier == remote_inference.TIER_SMALL)
    monkeypatch.setattr(remote_inference.settings, "worker_small_model", "qwen3:4b")
    monkeypatch.setattr(remote_inference.settings, "worker_text_model", "qwen2.5-coder:14b")
    monkeypatch.setattr(remote_inference, "_trip", trip)
    monkeypatch.setattr(remote_inference, "_enqueue", fake_enqueue)
    monkeypatch.setattr(remote_inference, "_fetch", lambda cur, job_id, *a: {
        "state": "done", "result": {"output": "{}"}, "usage": None})
    remote_inference.complete_json("u1", small_kind, "s", "p", wait_seconds=30)
    body = captured["body"]
    assert body["model"] == "qwen2.5-coder:14b"
    assert body["route"] == {"tier": "small", "preferred": "qwen3:4b", "num_ctx": 8192,
                             "fallback": "qwen2.5-coder:14b"}
    remote_inference.complete_json("u1", "topic_candidates", "s", "p", wait_seconds=30)
    assert "route" not in captured["body"]


def test_routing_table_lists_every_kind_with_a_reason():
    table = remote_inference.routing_table()
    assert {row["kind"] for row in table} == set(remote_inference.ROUTES)
    assert all(row["why"] for row in table)


# --- device side: choose_route ----------------------------------------------------------

GB = 1_000_000_000


def test_device_uses_the_small_model_only_when_installed_and_fitting():
    route = {"tier": "small", "preferred": "qwen3:4b", "num_ctx": 8192}
    installed = {"qwen3:4b": int(2.5 * GB), "qwen2.5-coder:14b": 9 * GB}
    loaded_14b = [{"name": "qwen2.5-coder:14b", "size_bytes": 15 * GB}]
    assert wc.choose_route(route, installed, loaded_14b)[:2] == ("qwen3:4b", 8192)
    # Already loaded: always used, no size check.
    both = loaded_14b + [{"name": "qwen3:4b", "size_bytes": 4 * GB}]
    assert wc.choose_route(route, installed, both)[2] == "already loaded"
    # Would push residency past the bound: fall back to the job's model.
    heavy = [{"name": "qwen3.8:27b-mlx", "size_bytes": 18 * GB},
             {"name": "qwen2.5-coder:14b", "size_bytes": 15 * GB}]
    model, ctx, why = wc.choose_route(route, installed, heavy)
    assert model is None and "GB" in why
    # Fits the resident bound but the OS has too little free memory: Ollama
    # would evict the resident 14B to load it (measured 2026-12-04).
    model, _ctx, why = wc.choose_route(route, installed, loaded_14b, available=3 * GB)
    assert model is None and "evict" in why
    assert wc.choose_route(route, installed, loaded_14b, available=12 * GB)[0] == "qwen3:4b"
    # Not installed here, cloud alias, or no route at all: the ordinary model.
    assert wc.choose_route(route, {"qwen2.5-coder:14b": 9 * GB}, loaded_14b)[0] is None
    assert wc.choose_route({"preferred": "kimi-k2.6:cloud"}, installed, [])[0] is None
    assert wc.choose_route(None, installed, [])[0] is None


def test_routed_num_ctx_reaches_the_ollama_body():
    body = wc._chat_body("qwen3:4b", "s", "p", None, num_ctx=8192)
    assert body["options"]["num_ctx"] == 8192
    assert "num_ctx" not in wc._chat_body("qwen2.5-coder:14b", "s", "p", None)["options"] \
        or wc.OLLAMA_NUM_CTX > 0


def test_claim_reports_the_loaded_models(monkeypatch):
    sent = {}
    monkeypatch.setattr(wc, "_ollama_runtime_loaded",
                        lambda: [{"name": "qwen2.5-coder:14b", "size_bytes": 1}])
    monkeypatch.setattr(wc, "_request", lambda m, url, body=None, **k: sent.update(body) or {})
    wc.claim("http://api", "tok")
    assert sent == {"limit": 1, "resident": ["qwen2.5-coder:14b"]}


def test_an_idle_worker_releases_the_heavy_lock_before_sleeping():
    src = inspect.getsource(wc.run)
    idle = src[src.index("if not jobs:"):src.index("for job in jobs:")]
    assert idle.index("_release_heavy_lock(lock)") < idle.index("time.sleep(")


# --- server side: residency-aware claim ---------------------------------------------

def test_resident_names_are_sanitised():
    assert scheduler.resident_models(None) == []
    assert scheduler.resident_models({"resident": "qwen"}) == []
    names = scheduler.resident_models({"resident": ["a", "", 3, "x" * 200] + ["m"] * 20})
    assert names[0] == "a" and "" not in names and len(names) <= scheduler.MAX_RESIDENT_NAMES


def test_residency_orders_after_priority_and_ages_out():
    sql = scheduler.residency_sql("j")
    assert sql.count("%s") == 3 and len(scheduler.residency_params(["m"])) == 3
    assert "cardinality(" in sql                     # an old client: unchanged order
    assert f"secs => {scheduler.RESIDENCY_AGING_SECONDS}" in sql
    assert "route'->>'preferred'" in sql
    src = inspect.getsource(worker_protocol.claim_jobs)
    order = src[src.index("ORDER BY"):]
    assert order.index("_priority_sql") < order.index("_residency_sql") \
        < order.index("(j.user_id = %s::uuid) DESC")


# --- ten-minute stage budget --------------------------------------------------------------

def test_stage_ceilings_default_and_scaled():
    c = scheduler.stage_ceilings(600)
    assert c == {"context": 90, "audience": 210, "invention": 330, "selection": 420,
                 "script": 600}
    q = scheduler.stage_ceilings(90)
    assert q["context"] == 13.5 and q["script"] == 90
    # A malformed or non-increasing spec falls back to the defaults.
    assert scheduler.stage_ceilings(600, "context=100,audience=50") == c
    assert scheduler.stage_ceilings(600, "nonsense") == c
    custom = scheduler.stage_ceilings(
        600, "context=60,audience=180,invention=300,selection=400,script=600")
    assert custom["context"] == 60


def test_stage_budget_tracks_phases_and_never_waits():
    b = scheduler.StageBudget(600)
    b.enter("plan", 0)
    b.enter("retrieve", 3)          # same phase: no change
    assert b.current == "context"
    b.enter("demand", 40)           # context finished early: the next starts at once
    ctx = b.phases[0]
    assert ctx["state"] == "done" and ctx["left_s"] == 40
    assert b.phases[1]["entered_s"] == 40
    b.enter("ideate", 250)          # audience ran past its 210 s ceiling
    assert b.phases[1]["state"] == "over"
    assert b.remaining("invention", 250) == 80 and not b.over("invention", 250)
    b.enter("script", 400)          # selection never entered: skipped
    assert b.phases[3]["state"] == "skipped"
    b.finish(520)
    snap = b.snapshot(520)
    assert snap["phases"][4]["state"] == "done" and snap["current"] is None
    # A resumed segment continues from the persisted snapshot.
    again = scheduler.StageBudget(600, snap)
    assert again.phases[1]["state"] == "over"


def test_unknown_stages_do_not_move_the_phase():
    b = scheduler.StageBudget(600)
    b.enter("queued", 0)
    assert b.current is None
    assert scheduler.phase_of("gate") == "selection"


def test_execution_center_exposes_the_budget_and_milestones():
    from app import execution_center as ec

    assert "'stage_budget', r.counters->'stage_budget'" in ec._SNAPSHOT_SQL
    src = inspect.getsource(ec.shape_parent)
    assert '"stage_budget"' in src and '"milestones"' in src
