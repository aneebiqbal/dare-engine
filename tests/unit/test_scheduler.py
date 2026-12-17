"""Agent A: execution classes, claim priority, cooperative parking, atomic
admission and limits, per-session poll budgets, short device leases."""
import asyncio
import contextlib
import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from fastapi import HTTPException  # noqa: E402

from app import (intelligence, ratelimit, remote_inference, research_worker,  # noqa: E402
                 scheduler, user_limits, worker_protocol)


# --- classes and claim priority -----------------------------------------------

def test_creator_calls_first_then_scripts_then_research():
    # A creator's own page request wins; then the narration/package of a video
    # already in flight; fresh research yields to both.
    for kind in ("studio_hooks", "studio_beat", "claim_verify", "interest_suggestions",
                 "onboarding_persona", "trending_refresh"):
        assert scheduler.inference_class(kind) == scheduler.LIGHT_INFERENCE
        assert scheduler.job_priority(kind) == scheduler.PRIORITY_INTERACTIVE
    for kind in ("video_script", "video_script_part", "production_package",
                 "production_package_fill", "story_treatment", "narration"):
        assert scheduler.inference_class(kind) == scheduler.LIGHT_INFERENCE
        assert scheduler.job_priority(kind) == scheduler.PRIORITY_SCRIPT
    for kind in ("topic_candidates", "topic_candidates_legacy", "evidence_plan",
                 "ideate", "original_angles", "concept", "concept_refine",
                 "premise_tournament", "opportunity_slate"):
        assert scheduler.inference_class(kind) == scheduler.LIGHT_INFERENCE
        assert scheduler.job_priority(kind) == scheduler.PRIORITY_RESEARCH
    for kind in ("warmup", None):
        assert scheduler.inference_class(kind) == scheduler.HEAVY_INFERENCE
        assert scheduler.job_priority(kind) == scheduler.PRIORITY_NORMAL
    assert (scheduler.PRIORITY_INTERACTIVE < scheduler.PRIORITY_SCRIPT
            < scheduler.PRIORITY_RESEARCH)


def test_priority_sql_tiers_creator_script_and_research():
    sql = scheduler.priority_sql("j")
    assert "j.payload->>'priority'" in sql          # an explicit stamp wins
    assert "'studio_hooks'" in sql and "'onboarding_%%'" in sql
    assert "'video_script'" in sql and "'topic_candidates'" in sql
    # Creator tier is listed before the script tier, which is before research.
    assert (sql.index("'studio_hooks'") < sql.index("'video_script'")
            < sql.index("'topic_candidates'"))
    # Passed with parameters: every literal percent is doubled.
    assert "%" not in sql.replace("%%", "")


def test_device_claim_orders_by_priority_before_owner_and_run_age():
    import inspect

    src = inspect.getsource(worker_protocol.claim_jobs)
    order = src[src.index("ORDER BY"):]
    assert order.index("_priority_sql") < order.index("(j.user_id = %s::uuid) DESC")
    assert order.index("(j.user_id = %s::uuid) DESC") < order.index("order_epoch")


def test_remote_inference_stamps_priority_and_request_key(monkeypatch):
    captured = {}

    def fake_enqueue(cur, user_id, capability, key, body):
        captured["body"], captured["key"] = body, key
        return "j1"

    @contextlib.contextmanager
    def trip():
        yield types.SimpleNamespace(execute=lambda *a: None, fetchone=lambda: None)

    monkeypatch.setattr(remote_inference, "_trip", trip)
    monkeypatch.setattr(remote_inference, "_enqueue", fake_enqueue)
    monkeypatch.setattr(remote_inference, "_fetch", lambda cur, job_id, *a: {
        "state": "done", "result": {"output": "{}"}, "usage": None})
    remote_inference.complete_json("u1", "studio_hooks", "s", "p", wait_seconds=30)
    assert captured["body"]["priority"] == scheduler.PRIORITY_INTERACTIVE
    assert captured["body"]["request_key"] == captured["key"]
    remote_inference.complete_json("u1", "video_script_part", "s", "p", wait_seconds=30)
    assert captured["body"]["priority"] == scheduler.PRIORITY_SCRIPT
    remote_inference.complete_json("u1", "topic_candidates", "s", "p", wait_seconds=30)
    assert captured["body"]["priority"] == scheduler.PRIORITY_RESEARCH


# --- research pools -------------------------------------------------------------

def test_research_and_audits_have_separate_bounded_pools(monkeypatch):
    assert research_worker.KIND_AUDIT not in research_worker.RESEARCH_POOL_KINDS
    assert research_worker.AUDIT_POOL_KINDS == (research_worker.KIND_AUDIT,)
    assert research_worker.POOLS["research"][2] != research_worker.POOLS["audit"][2]
    monkeypatch.setenv("RESEARCH_CONCURRENCY", "50")
    assert scheduler.research_concurrency() == 8          # bounded
    monkeypatch.setenv("RESEARCH_CONCURRENCY", "0")
    assert scheduler.research_concurrency() == 1
    monkeypatch.setenv("RESEARCH_CONCURRENCY", "nonsense")
    assert scheduler.research_concurrency() == 4          # the configured default


def test_scripts_run_one_at_a_time(monkeypatch):
    """A script is a sequence of calls on one computer that runs one at a time.

    Sharing the research pool let eight scripts park on the device, hit
    MAX_PARKS and fail (41 failed, 0 completed on 2026-12-06).
    """
    assert research_worker.SCRIPT_POOL_KINDS == (
        research_worker.KIND_SCRIPT, research_worker.KIND_PACKAGE)
    assert research_worker.KIND_SCRIPT not in research_worker.RESEARCH_POOL_KINDS
    # The packaging fill is one heavy call too, so it shares the one-at-a-time
    # script lane rather than running beside a script on the same computer.
    assert research_worker.KIND_PACKAGE not in research_worker.RESEARCH_POOL_KINDS
    assert research_worker.POOLS["script"][1] == 1
    assert research_worker.POOLS["script"][2] != research_worker.POOLS["research"][2]
    monkeypatch.setenv("SCRIPT_CONCURRENCY", "9")
    assert scheduler.script_concurrency() == 2           # bounded
    monkeypatch.setenv("SCRIPT_CONCURRENCY", "0")
    assert scheduler.script_concurrency() == 1


def test_claim_uses_the_pool_kinds_cap_and_lock(monkeypatch):
    calls = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=None):
            calls.append((sql, params))

        def fetchone(self):
            return None

    class Conn:
        closed = False

        def cursor(self):
            return Cur()

        def commit(self):
            pass

    monkeypatch.setattr(research_worker, "_session", lambda: contextlib.nullcontext(Conn()))
    research_worker.claim("w", "audit")
    assert calls[0][1] == (research_worker.AUDIT_CLAIM_LOCK_KEY,)
    params = calls[1][1]
    assert params[1] == [research_worker.KIND_AUDIT]
    assert params[-1] == research_worker.AUDIT_CONCURRENCY
    calls.clear()
    research_worker.claim("w", "research")
    assert calls[0][1] == (research_worker.CLAIM_LOCK_KEY,)
    assert research_worker.KIND_AUDIT not in calls[1][1][1]


def test_a_parked_topic_run_is_requeued_with_the_reason_delay(monkeypatch):
    parked, seen_policy = [], []
    job = ("j1", research_worker.KIND_TOPIC,
           {**research_worker.stamp({"user_id": "u", "run_id": "r", "topic_id": "t"})})
    monkeypatch.setattr(research_worker, "claim", lambda worker_id: job)
    # park() is truthy when the job was re-queued under MAX_PARKS; falsy would
    # take the fail_now branch and write to the real database with a fake id.
    monkeypatch.setattr(research_worker, "park",
                        lambda job_id, delay=None, extra=None, max_parks=None:
                        parked.append(delay) or True)

    def execute(*a, **k):
        seen_policy.append(scheduler.current_park_policy())
        raise remote_inference.RemotePending("inf-1", reason="device_busy")

    monkeypatch.setattr(intelligence, "execute_topic_run", execute)
    assert research_worker.run_once("api-research-0") is True
    assert parked == [scheduler.PARK_DELAY_SECONDS["device_busy"]]
    assert seen_policy[0] is not None and seen_policy[0].job_id == "j1"
    assert scheduler.current_park_policy() is None          # reset after the job


# --- cooperative parking in the model-call wait ---------------------------------

def _waiting_call(monkeypatch, verdicts, parkable=True, wait=3):
    @contextlib.contextmanager
    def trip():
        yield types.SimpleNamespace(execute=lambda *a: None, fetchone=lambda: None)

    monkeypatch.setattr(remote_inference, "_trip", trip)
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (False, None))
    monkeypatch.setattr(remote_inference, "_enqueue", lambda *a: "inf-1")
    monkeypatch.setattr(remote_inference, "_fetch", lambda cur, job_id, *a: {
        "state": "queued", "result": {}, "usage": None, "cancel_requested": False})
    monkeypatch.setattr(remote_inference, "later", lambda fn, *a, **k: None)
    monkeypatch.setattr(remote_inference.settings, "remote_worker_poll_seconds", 0.25)
    policy = scheduler.ParkPolicy(job_id="rj", kinds=("k",), deployment_id="d", contract="2",
                                  after_seconds=0.5, check_every=0.25, no_device_grace=0.0)
    asked = []
    monkeypatch.setattr(policy, "verdict", lambda user_id: asked.append(1) or verdicts.pop(0)
                        if verdicts else None)
    token = scheduler.set_park_policy(policy)
    try:
        return remote_inference.complete_json(
            "u1", "topic_candidates", "s", "p", wait_seconds=wait, run_id="run-1",
            parkable=parkable), asked
    finally:
        scheduler.reset_park_policy(token)


def test_no_device_online_parks_the_run_at_once(monkeypatch):
    with pytest.raises(remote_inference.RemotePending) as caught:
        _waiting_call(monkeypatch, ["no_device"])
    assert caught.value.reason == "no_device" and caught.value.claimed is False


def test_a_busy_device_parks_only_after_the_grace_and_when_contended(monkeypatch):
    import time as _t

    t0 = _t.monotonic()
    with pytest.raises(remote_inference.RemotePending) as caught:
        _waiting_call(monkeypatch, ["device_busy", "device_busy", "device_busy", "device_busy"])
    assert caught.value.reason == "device_busy"
    assert _t.monotonic() - t0 >= 0.5


def test_an_optional_call_never_parks_early(monkeypatch):
    with pytest.raises(remote_inference.RemotePending) as caught:
        _waiting_call(monkeypatch, ["no_device"] * 20, parkable=False, wait=1)
    assert caught.value.reason is None       # the plain wait budget ended it


def test_a_finished_runs_queue_credit_never_extends_a_later_wait(monkeypatch):
    """Root cause of a full-suite hang: a run's credit box outlived the run on
    its thread, so a later call's plain wait was extended by its queued time
    up to the credit cap. Credit now applies only while a deadline is bound."""
    import contextvars
    import time as _t

    from app import ai

    def scenario():
        ai.set_research_deadline(_t.time() + 600)
        ai.reset_queue_credit(0)          # a run on this thread...
        ai.set_research_deadline(None)    # ...that finished
        assert ai.add_queue_credit(30) == 0.0
        t0 = _t.monotonic()
        with pytest.raises(remote_inference.RemotePending) as caught:
            _waiting_call(monkeypatch, [], parkable=False, wait=1)
        assert caught.value.reason is None
        assert _t.monotonic() - t0 < 5

    contextvars.copy_context().run(scenario)


def test_no_queue_credit_without_a_run_deadline():
    import contextvars

    from app import ai

    def scenario():
        ai.reset_queue_credit(0)          # a box, but no run deadline bound
        assert ai.add_queue_credit(10) == 0.0
        ai.set_research_deadline(1000.0)
        assert ai.add_queue_credit(10) == 10.0

    contextvars.copy_context().run(scenario)


def test_verdict_reads_contention_and_online_devices(monkeypatch):
    policy = scheduler.ParkPolicy(job_id="11111111-1111-1111-1111-111111111111",
                                  kinds=("k",), deployment_id="d", contract="2",
                                  after_seconds=15)
    for row, expected in (((False, False), "no_device"), ((True, False), "no_device"),
                          ((True, True), "device_busy"), ((False, True), None)):
        monkeypatch.setattr(scheduler.db, "read", lambda *a, _r=row: [_r])
        assert policy.verdict("u") == expected

    def boom(*a):
        raise RuntimeError("down")

    monkeypatch.setattr(scheduler.db, "read", boom)
    assert policy.verdict("u") is None       # unknown: keep waiting, as before


def test_resumed_run_reuses_its_parked_call_once(monkeypatch):
    rows = iter([("done",)])

    @contextlib.contextmanager
    def trip():
        yield types.SimpleNamespace(execute=lambda *a: None, fetchone=lambda: next(rows, None))

    enqueued = []
    monkeypatch.setattr(remote_inference, "_trip", trip)
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (False, None))
    monkeypatch.setattr(remote_inference, "_enqueue", lambda *a: enqueued.append(1) or "new")
    monkeypatch.setattr(remote_inference, "later", lambda fn, *a, **k: None)
    fetched = []
    monkeypatch.setattr(remote_inference, "_fetch", lambda cur, job_id, *a: fetched.append(job_id)
                        or {"state": "done", "result": {"output": "{}"}, "usage": None})
    remote_inference.set_resume_job("parked-1")
    remote_inference.complete_json("u1", "topic_candidates", "s", "p", wait_seconds=5,
                                   run_id="run-1")
    assert fetched == ["parked-1"] and enqueued == []
    remote_inference.complete_json("u1", "topic_candidates", "s", "p", wait_seconds=5,
                                   run_id="run-1")
    assert enqueued == [1]                   # a later identical ask is a new call


# --- D2: atomic admission -------------------------------------------------------

def test_start_topic_run_checks_and_inserts_in_one_locked_transaction(monkeypatch):
    sessions, statements = [], []

    class Cur:
        def __init__(self):
            self.last = None

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=None):
            statements.append((len(sessions), " ".join(sql.split())))
            self.last = sql

        def fetchone(self):
            if "RETURNING id" in (self.last or ""):
                return ("new-id",)
            return None

    class Conn:
        def cursor(self):
            return Cur()

        def transaction(self):
            return contextlib.nullcontext()

    @contextlib.contextmanager
    def session():
        sessions.append(1)
        yield Conn()

    monkeypatch.setattr(intelligence, "get_topic", lambda tid: {"id": tid})
    monkeypatch.setattr(intelligence, "_channel_owned", lambda cid, uid: True)
    monkeypatch.setattr(intelligence.db, "session", session)
    out = intelligence.start_topic_run("t1", {"id": "u1"}, "c1", "daily",
                                       interest_id="i1", feedback=None)
    assert out["run_id"] == "new-id" and out["job_id"] == "new-id"
    # The lock, the checks and both inserts share the first session (a later
    # one is the timeline event).
    texts = [s for n, s in statements if n == 1]
    assert texts[0].startswith("SELECT pg_advisory_xact_lock(")
    assert any(s.startswith("INSERT INTO research_runs") for s in texts)
    assert any(s.startswith("INSERT INTO jobs") for s in texts)
    lock_at = 0
    insert_at = next(i for i, s in enumerate(texts) if s.startswith("INSERT INTO research_runs"))
    assert lock_at < insert_at


# --- D7: atomic daily limits ----------------------------------------------------

def _limits(monkeypatch, reserve):
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: {
        "limits": {"research_requests_daily": 2}, "email_verified": True})
    monkeypatch.setattr(user_limits, "reserve", reserve)


def test_enforce_reserves_and_refuses_at_the_cap(monkeypatch):
    taken = []
    _limits(monkeypatch, lambda uid, kind, limit: taken.append(kind) or len(taken) <= 2)
    box = []
    token = user_limits._reservations.set(box)
    try:
        user_limits.enforce({"id": "u1"}, "research")
        user_limits.enforce({"id": "u1"}, "research")
        with pytest.raises(HTTPException) as caught:
            user_limits.enforce({"id": "u1"}, "research")
    finally:
        user_limits._reservations.reset(token)
    assert caught.value.status_code == 429
    assert box == [("u1", "research"), ("u1", "research")]


def test_enforce_falls_back_to_the_audit_count_without_the_ledger(monkeypatch):
    def missing(*a):
        raise RuntimeError("relation user_daily_usage does not exist")

    _limits(monkeypatch, missing)
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 1)
    user_limits.enforce({"id": "u1"}, "research")
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 2)
    with pytest.raises(HTTPException):
        user_limits.enforce({"id": "u1"}, "research")


def test_admins_are_exempt_and_reserve_nothing(monkeypatch):
    _limits(monkeypatch, lambda *a: pytest.fail("no reservation for an admin"))
    user_limits.enforce({"id": "u1", "role": "admin"}, "research")


def test_reserve_sql_counts_the_larger_of_ledger_and_audit_rows():
    sql = " ".join(user_limits.RESERVE_SQL.split())
    assert "GREATEST(u.units, (SELECT n FROM used)) + 1" in sql
    assert "WHERE GREATEST(u.units, (SELECT n FROM used)) < %s" in sql
    assert "ON CONFLICT (user_id, day, kind)" in sql


def test_refund_middleware_gives_back_units_of_failed_requests(monkeypatch):
    refunds = []
    monkeypatch.setattr(user_limits, "refund", lambda uid, kind: refunds.append((uid, kind)))
    mw = user_limits.LimitRefundMiddleware(None)

    def endpoint(status):
        async def call_next(request):
            user_limits._reservations.get().append(("u1", "studio"))
            return types.SimpleNamespace(status_code=status)
        return call_next

    asyncio.run(mw.dispatch(None, endpoint(200)))
    assert refunds == []
    asyncio.run(mw.dispatch(None, endpoint(422)))
    assert refunds == [("u1", "studio")]


def test_migration_0076_is_additive():
    sql = (ROOT / "api/app/migrations/0076_user_daily_usage.sql").read_text().upper()
    assert "CREATE TABLE IF NOT EXISTS USER_DAILY_USAGE" in sql
    for verb in ("DROP ", "RENAME", "ALTER TABLE"):
        assert verb not in sql


# --- D13: poll budgets per session --------------------------------------------

def _req(path, ip="9.9.9.9", cookie=None):
    return types.SimpleNamespace(
        url=types.SimpleNamespace(path=path), client=types.SimpleNamespace(host=ip),
        headers={}, method="GET",
        cookies={"clipdesk_session": cookie} if cookie else {})


async def _ok(request):
    return types.SimpleNamespace(status_code=200)


def test_creators_behind_one_ip_each_get_their_own_poll_budget():
    mw = ratelimit.RateLimitMiddleware(None, limit=60, window_seconds=60, auth_limit=10,
                                       poll_limit=300, poll_ip_limit=1500, clock=lambda: 0.0)
    # 10 creators on one NAT address, ~85 polls a minute each (QA load test).
    refused = 0
    for user in range(10):
        for _ in range(85):
            res = asyncio.run(mw.dispatch(_req("/dashboard/activity", cookie=f"s{user}"), _ok))
            refused += res.status_code == 429
    assert refused == 0
    # One session is still bounded by its own budget.
    for _ in range(300 - 85):
        asyncio.run(mw.dispatch(_req("/dashboard/activity", cookie="s0"), _ok))
    assert asyncio.run(mw.dispatch(_req("/dashboard/activity", cookie="s0"), _ok)).status_code == 429


def test_unauthenticated_polls_keep_the_per_ip_budget_and_cookies_hit_a_ceiling():
    mw = ratelimit.RateLimitMiddleware(None, limit=60, window_seconds=60, auth_limit=10,
                                       poll_limit=5, poll_ip_limit=8, clock=lambda: 0.0)
    codes = [asyncio.run(mw.dispatch(_req("/dashboard/activity", ip="1.1.1.1"), _ok)).status_code
             for _ in range(6)]
    assert codes == [200] * 5 + [429]
    # Minting a new cookie per request buys nothing past the address ceiling.
    codes = [asyncio.run(mw.dispatch(_req("/dashboard/activity", ip="2.2.2.2", cookie=f"x{i}"),
                                     _ok)).status_code for i in range(10)]
    assert codes.count(200) == 8


# --- D14: short leases, stale attempts released, bounded retries -----------------

def test_device_lease_is_short_and_reaping_is_bounded():
    assert worker_protocol.LEASE_SECONDS <= 120
    assert worker_protocol.STALE_ATTEMPT_SECONDS < worker_protocol.LEASE_SECONDS
    sql = " ".join(worker_protocol.REAP_SQL.split())
    assert "CASE WHEN attempts >= %s THEN 'failed' ELSE 'queued' END" in sql
    assert "lease_expires_at < now()" in sql
    assert "worker_device_id = %s::uuid" in sql


def test_device_auth_is_one_statement_that_touches_only_valid_tokens():
    sql = " ".join(worker_protocol.DEVICE_AUTH_SQL.split())
    assert "revoked_at IS NULL AND expires_at >= now() AND status = 'paired'" in sql
    assert sql.count("UPDATE ") == 2 and "WHERE id IN (SELECT id FROM ok)" in sql


def test_claim_wakes_a_parked_run_off_the_request_path(monkeypatch):
    woken = []
    monkeypatch.setattr(remote_inference, "later", lambda fn, *a: woken.append(a))
    worker_protocol._wake_runs_of([{"run_id": "r1"}, {"kind": "studio_hooks"}, None])
    assert woken == [("r1",)]
