"""Live AI output, immediate cancel, trend detection and resumable runs.

Each test pins a fault observed in the owner's production data on 2026-12-03:
empty idea lists from schema-constrained decoding, cancels that never
stopped, interrupted runs with no way to continue, and silence while the model
was working.
"""
import datetime
import io
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / "local"))

from app import dashboard, intelligence, ratelimit, remote_inference, trending, worker_protocol  # noqa: E402
import worker_client  # noqa: E402


# --- ideation never accepts an empty answer ---------------------------------

def test_candidate_schemas_require_at_least_one_candidate():
    gen = intelligence.CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]
    legacy = intelligence.LEGACY_CANDIDATE_SCHEMA["properties"]["candidates"]
    assert gen["minItems"] == 1 and gen["maxItems"] >= gen["minItems"]
    assert legacy["minItems"] == 1


def test_cache_key_changes_with_the_schema():
    a = remote_inference._key("u", "k", "m", "s", "p", {"minItems": 0})
    b = remote_inference._key("u", "k", "m", "s", "p", {"minItems": 2})
    assert a != b
    assert a == remote_inference._key("u", "k", "m", "s", "p", {"minItems": 0})


# --- cancel ------------------------------------------------------------------

def test_a_cancelled_run_never_enqueues_another_call(monkeypatch):
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (True, 1.0))
    enqueued = []
    monkeypatch.setattr(remote_inference, "_enqueue", lambda *a: enqueued.append(a))
    with pytest.raises(remote_inference.RunCancelled):
        remote_inference.complete_json("u", "ideate", "s", "p", run_id="r1")
    assert enqueued == []


def test_run_ai_lets_a_cancel_through_instead_of_falling_back(monkeypatch):
    from app import ai

    monkeypatch.setattr("app.execution.is_remote", lambda: True)

    def boom(*a, **k):
        raise remote_inference.RunCancelled("cancelled")

    monkeypatch.setattr(remote_inference, "complete_json", boom)
    with pytest.raises(remote_inference.RunCancelled):
        ai.run_ai({"id": "u"}, "topics", "topic_candidates", "s", "p", {}, durable=True)


def test_claim_takes_the_oldest_run_first():
    import inspect

    src = inspect.getsource(worker_protocol.claim_jobs)
    assert "order_epoch" in src


def test_device_protocol_has_its_own_rate_budget():
    assert "/worker/jobs/" in ratelimit.DEVICE_PREFIXES
    assert not any(p.startswith("/worker/pair") for p in ratelimit.DEVICE_PREFIXES)


def test_running_inference_jobs_offer_cancel():
    item = dashboard._job_item({
        "id": "j", "kind": "TEXT_INFERENCE", "ikind": "video_script", "state": "running",
        "capability": "TEXT_INFERENCE", "mine": True, "device_online": True,
    })
    assert item["cancel"]["path"] == "/dashboard/jobs/j/cancel"


# --- stopped runs can always be continued --------------------------------------

@pytest.mark.parametrize("status,label", [
    ("interrupted", "Resume"), ("failed", "Retry"),
    ("budget_exhausted", "Continue"), ("cancelled", "Resume"),
])
def test_recent_stopped_runs_carry_a_resume_action(status, label):
    out = dashboard._recent([{"kind": "research_run", "id": "r1", "status": status,
                              "title": "T", "channel_id": "c1"}])
    assert out[0]["resume"] == {"method": "POST", "path": "/me/research-runs/r1/resume",
                                "label": label}


def test_finished_runs_do_not_offer_resume():
    out = dashboard._recent([{"kind": "research_run", "id": "r1", "status": "done",
                              "title": "T", "channel_id": "c1"}])
    assert out[0]["resume"] is None


def test_recent_includes_interrupted_runs():
    assert "'interrupted'" in dashboard._RECENT


# --- trending ----------------------------------------------------------------

NOW = datetime.datetime(2026, 12, 3, tzinfo=datetime.timezone.utc)


def _video(title, channel, views, days_ago):
    return {"title": title, "url": f"https://y.test/{abs(hash(title))}", "channel": channel,
            "views": views, "published_at": (NOW - datetime.timedelta(days=days_ago)).isoformat()}


def test_trend_needs_two_channels_and_ranks_by_view_velocity():
    videos = [
        _video("Bamboo toothbrush test after 30 days", "A", 400_000, 2),
        _video("I switched to a bamboo toothbrush", "B", 120_000, 4),
        _video("Compost bin mistakes beginners make", "C", 900_000, 3),  # one channel only
        _video("Zero waste haul: bamboo toothbrush and more", "D", 50_000, 1),
    ]
    out = trending.rank(videos, ["sustainable living"], set(), now=NOW)
    labels = [t["label"].lower() for t in out]
    assert labels[0] == "bamboo toothbrush"
    assert all("compost bin" not in label for label in labels)
    top = out[0]
    assert top["videos"] == 3 and top["channels"] == 3
    assert "3 videos from 3 channels" in top["why_now"]
    assert top["evidence"][0]["views"] == 400_000


def test_trend_drops_what_the_channel_already_has_and_seed_restatements():
    videos = [
        _video("Sustainable living on a budget", "A", 10_000, 2),
        _video("Sustainable living hacks", "B", 10_000, 2),
        _video("Bamboo toothbrush review", "A", 10_000, 2),
        _video("Bamboo toothbrush worth it", "B", 10_000, 2),
    ]
    out = trending.rank(videos, ["sustainable living"], {"bamboo toothbrush"}, now=NOW)
    assert out == []


def test_trending_without_youtube_falls_back_to_news_and_says_why(monkeypatch):
    from app import connectors

    monkeypatch.setattr(connectors, "resolve", lambda name: None)
    now = datetime.datetime.now(datetime.timezone.utc)
    arts = [{"fingerprint": f"f{i}", "title": t, "source_url": f"https://n{i}.test/a",
             "external_id": f"site{i}.test",
             "published_at": (now - datetime.timedelta(days=i + 1)).isoformat()}
            for i, t in enumerate(["Air fryer recall widens", "Air fryer recall: what to do",
                                   "Why the air fryer recall matters", "Slow cooker sales"])]
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: arts)
    out = trending.trending_for(["cooking"], set())
    assert out["source"] == "news" and out["status"] == "ok"
    assert "no YouTube Data API key is configured" in out["notes"]
    top = out["items"][0]
    assert top["label"].lower() in ("air fryer recall", "air fryer")
    assert top["source"] == "trending_news" and "articles from 3 sites" in top["why_now"]


def test_trending_reports_a_used_up_youtube_quota(monkeypatch):
    from app import connectors

    monkeypatch.setattr(connectors, "resolve", lambda name: "k" if name == "youtube" else None)

    def quota(seed, since):
        raise trending.QuotaExceeded()

    monkeypatch.setattr(trending, "_youtube_window", quota)
    monkeypatch.setattr(trending, "_news_window", lambda seed: [])
    out = trending.trending_for(["cooking"], set())
    assert out["status"] == "no_results"
    assert "daily search quota is used up" in out["detail"]


def test_seeds_come_from_the_channel_not_invented():
    brief = {"persona": {"niche": "Home cooking", "content_pillars": ["Air fryer"]},
             "strategy": {}, "niches": [], "category": "Food"}
    assert trending.seeds_for(brief, ["Meal prep"]) == ["Home cooking", "Air fryer", "Meal prep"]


# --- worker streaming ----------------------------------------------------------

class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _ollama_lines(pieces):
    lines = [json.dumps({"message": {"content": p}, "done": False}) for p in pieces]
    lines.append(json.dumps({"message": {"content": ""}, "done": True, "eval_count": len(pieces),
                             "prompt_eval_count": 7, "eval_duration": 2_000_000_000,
                             "total_duration": 3_000_000_000}))
    return ("\n".join(lines) + "\n").encode()


def test_streaming_joins_the_text_and_reports_first_token_and_wall_time(monkeypatch):
    monkeypatch.setattr(worker_client.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResponse(_ollama_lines(['{"a"', ': 1}'])))
    live = worker_client.LiveOutput(post=None, model="m")
    text, usage = worker_client.local_inference("m", "s", "p", None, timeout=30, live=live)
    assert text == '{"a": 1}'
    assert usage["completion_tokens"] == 2 and usage["prompt_tokens"] == 7
    assert "wall_ms" in usage and usage["first_token_ms"] is not None
    snap = live.snapshot()
    assert snap["text"] == '{"a": 1}' and snap["phase"] == "writing"


def test_live_serves_a_durable_script_writer(monkeypatch):
    """A script_write job streams text but owns no `user_id` column and is not a
    device inference capability; the live view must still serve it, or the
    Studio and teleprompter show a status with no narration."""
    from app import db

    user = {"id": "u-live-1", "role": "creator"}
    monkeypatch.setattr(worker_protocol, "current_user", lambda request: user)
    job_id = None
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO jobs (kind, capability, payload, state, result) VALUES "
                    "('script_write.v2','API_RESEARCH',%s,'running',%s) RETURNING id",
                    (json.dumps({"idea_id": "i-live-1", "user_id": user["id"]}),
                     json.dumps({"live": {"text": "partial narration",
                                          "phase": "writing"}})),
                )
                job_id = str(cur.fetchone()[0])
        live = worker_protocol.job_live(job_id, None)
        assert live["inference"] is True
        assert live["live"]["text"] == "partial narration"
        assert live["task"] == "script_write"
        assert live["state"] == "running"
    finally:
        if job_id:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM jobs WHERE id = %s", (job_id,))


def test_live_refuses_another_creators_job(monkeypatch):
    """A job's live text is its owner's: another creator gets 404, not the text.

    Both ownership forms must be checked — the `user_id` column for device jobs
    and `payload->>'user_id'` for a durable research writer.
    """
    from fastapi import HTTPException

    from app import db

    owner = {"id": "11111111-1111-4111-8111-111111111111", "role": "creator"}
    stranger = {"id": "22222222-2222-4222-8222-222222222222", "role": "creator"}
    job_id = None
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO jobs (kind, capability, payload, user_id, state, result) "
                    "VALUES ('CREATIVE_INFERENCE','CREATIVE_INFERENCE',%s,%s,'running',%s) "
                    "RETURNING id",
                    (json.dumps({"kind": "video_script"}), owner["id"],
                     json.dumps({"live": {"text": "private narration",
                                          "phase": "writing"}})),
                )
                job_id = str(cur.fetchone()[0])
        monkeypatch.setattr(worker_protocol, "current_user", lambda request: owner)
        assert worker_protocol.job_live(job_id, None)["live"]["text"] == "private narration"
        monkeypatch.setattr(worker_protocol, "current_user", lambda request: stranger)
        with pytest.raises(HTTPException) as exc:
            worker_protocol.job_live(job_id, None)
        assert exc.value.status_code == 404
        # A durable writer owned through its payload is equally isolated.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO jobs (kind, capability, payload, state, result) "
                    "VALUES ('script_write.v2','API_RESEARCH',%s,'running',%s) RETURNING id",
                    (json.dumps({"idea_id": "i-priv", "user_id": owner["id"]}),
                     json.dumps({"live": {"text": "private draft", "phase": "writing"}})),
                )
                job_id = str(cur.fetchone()[0])
        monkeypatch.setattr(worker_protocol, "current_user", lambda request: stranger)
        with pytest.raises(HTTPException) as exc:
            worker_protocol.job_live(job_id, None)
        assert exc.value.status_code == 404
    finally:
        if job_id:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM jobs WHERE id = %s", (job_id,))


def test_a_409_from_the_cloud_stops_generation():
    posts = []

    def post(snapshot):
        posts.append(snapshot)
        raise worker_client.WorkerHTTPError(409, "this attempt no longer owns the job")

    live = worker_client.LiveOutput(post=post, model="m")
    closed = []

    class Resp:
        def close(self):
            closed.append(True)

    live.attach(Resp())
    live.post_now()
    assert live.cancelled and closed == [True]
    live.post_now()  # no second post once cancelled
    assert len(posts) == 1


def test_an_older_cloud_without_live_output_is_not_fatal():
    def post(snapshot):
        raise worker_client.WorkerHTTPError(404, "not found")

    live = worker_client.LiveOutput(post=post, model="m")
    live.post_now()
    assert not live.cancelled and live._post is None


def test_a_cancelled_stream_raises_cancelled(monkeypatch):
    live = worker_client.LiveOutput(post=None, model="m")
    live.cancelled = True
    monkeypatch.setattr(worker_client.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResponse(_ollama_lines(["x"])))
    with pytest.raises(worker_client.Cancelled):
        worker_client.local_inference("m", "s", "p", None, timeout=30, live=live)


# --- a run with no evidence stops and says why -----------------------------

def test_no_evidence_reason_names_every_source(monkeypatch):
    from app import connectors

    # The process-wide status (other concurrent runs) is never read (QA D9):
    # only this run's own counters say what happened.
    monkeypatch.setattr(connectors, "LAST_STATUS", {"rss": {"ok": False, "detail": "no response"}})
    plan = {"sources": [{"source": "youtube"}, {"source": "gdelt"}, {"source": "rss"}]}
    counters = {"failures": {"gdelt": {"reason": "network", "detail": "timed out"},
                             "youtube": {"reason": "rate_limited", "kind": "quota_exhausted",
                                         "detail": "http 403"}},
                "sources_skipped": [{"source": "socialcrawl", "reason": "no credentials"}]}
    text = intelligence.no_evidence_reason(plan, counters)
    assert "youtube: its daily search quota is used up" in text
    assert "gdelt: could not be reached" in text
    assert "rss: found nothing matching" in text
    assert "Not configured: socialcrawl." in text


def test_a_connect_timeout_is_the_network_not_a_policy_block():
    from app import connectors

    exc = connectors.UnsafeDestination("could not connect to api.gdeltproject.org: timed out")
    assert intelligence._failure_detail(exc)["reason"] == "network"


# --- "Write script" returns at once; the script is written in the background -

def test_regenerate_returns_immediately_and_writes_in_the_background(monkeypatch):
    import contextlib

    from app import ideas

    idea = {"id": "11111111-1111-1111-1111-111111111111", "topic_id": "t1",
            "title": "T", "angle": "a", "audience": "b", "why_now": "c", "hook": "d",
            "promise": "e", "platform": "youtube_long", "sources": [], "script": None}
    states = []

    class Cur:
        def execute(self, sql, params=None):
            self.sql = sql

        def fetchone(self):
            if "count(*)" in (self.sql or ""):
                return (0,)
            return ("t1", "slug", "Topic", None, "en")

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield Cur()

    enqueued = []
    monkeypatch.setattr(ideas, "db", DB())
    monkeypatch.setattr(ideas, "current_user", lambda r: {"id": "u1", "role": "creator"})
    monkeypatch.setattr(ideas, "get_idea", lambda i: dict(idea))
    monkeypatch.setattr(ideas, "_can_view", lambda u, i: True)
    monkeypatch.setattr(ideas, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ideas, "_set_script_state",
                        lambda cur, i, state, error=None: states.append(state) or True)
    monkeypatch.setattr(ideas, "enqueue_script_job",
                        lambda cur, iid, uid, gen, mode="rewrite", **kw: enqueued.append(
                            (iid, uid, gen, mode, kw.get("creator_priority"))) or "job-1")

    out = ideas.regenerate_idea(idea["id"], None)
    assert out["script_state"] == "generating" and out["queued"] is True
    assert states == ["generating"]
    # Durable: a job is enqueued, not a thread started inside the API process.
    assert enqueued == [(idea["id"], "u1", 0, "new", True)]


def test_a_partial_script_is_rewritten_not_retried(monkeypatch):
    """A stored version with no narrative is a partial script. Retrying would
    409 in attach_script (version 1 is taken) and leave it generating forever."""
    import contextlib

    from app import ideas

    idea = {"id": "22222222-2222-2222-2222-222222222222", "topic_id": "t1",
            "title": "T", "angle": "a", "audience": "b", "why_now": "c", "hook": "d",
            "promise": "e", "platform": "youtube_long", "sources": [],
            "script": {"package_pending": ["thumbnail_concept"]}, "current_version": 1}

    class Cur:
        def execute(self, sql, params=None):
            self.sql = sql

        def fetchone(self):
            if "count(*)" in (self.sql or ""):
                return (0,)
            return ("t1", "slug", "Topic", None, "en")

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield Cur()

    enqueued = []
    monkeypatch.setattr(ideas, "db", DB())
    monkeypatch.setattr(ideas, "current_user", lambda r: {"id": "u1", "role": "creator"})
    monkeypatch.setattr(ideas, "get_idea", lambda i: dict(idea))
    monkeypatch.setattr(ideas, "_can_view", lambda u, i: True)
    monkeypatch.setattr(ideas, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ideas, "_set_script_state",
                        lambda cur, i, state, error=None: True)
    monkeypatch.setattr(ideas, "enqueue_script_job",
                        lambda cur, iid, uid, gen, mode="rewrite", **kw: enqueued.append(
                            (iid, uid, gen, mode, kw.get("creator_priority"))) or "job-1")

    ideas.regenerate_idea(idea["id"], None)
    # A stored version with no narrative is a rewrite, not a first write.
    assert enqueued == [(idea["id"], "u1", 0, "rewrite", True)]


def test_background_writer_never_leaves_an_idea_generating(monkeypatch):
    from app import ideas

    failed = []
    monkeypatch.setattr(ideas, "_retry_research_script",
                        lambda *a: (_ for _ in ()).throw(RuntimeError("device gone")))
    monkeypatch.setattr(ideas, "fail_script", lambda cur, i, err: failed.append(err))

    class DB:
        import contextlib

        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield None

    monkeypatch.setattr(ideas, "db", DB())
    ideas._write_in_background({"id": "u"}, {"id": "i1"}, {"id": "t"}, {}, False)
    assert failed and "device gone" in failed[0]


# --- provider HTTP errors are errors, not empty answers ----------------------

def test_pinned_fetch_raises_on_an_error_status_and_youtube_records_it(monkeypatch):
    import urllib.error

    from app import connectors

    class Resp:
        status, reason = 429, "Too Many Requests"
        headers = {}

        def read(self, n=None):
            return b'{"error": {"errors": [{"reason": "rateLimitExceeded"}]}}'

        def getheader(self, name):
            return None

    class Conn:
        def __init__(self, *a, **k):
            pass

        def request(self, *a, **k):
            pass

        def getresponse(self):
            return Resp()

        def close(self):
            pass

    monkeypatch.setattr(connectors, "validate_destination", lambda url: url)
    monkeypatch.setattr(connectors, "_pin_connect", lambda parsed, timeout: None)
    monkeypatch.setattr(connectors.http.client, "HTTPConnection", Conn)
    with pytest.raises(urllib.error.HTTPError) as err:
        connectors._fetch("https://www.googleapis.com/youtube/v3/search?key=SECRET")
    assert err.value.code == 429 and "SECRET" not in err.value.filename
    monkeypatch.setattr(connectors, "resolve", lambda name: "k")
    monkeypatch.setattr(connectors, "LAST_STATUS", {})
    assert connectors.youtube_search("anything") == []
    assert connectors.LAST_STATUS["youtube"]["detail"] == "http 429"


# --- the run budget counts this run's work, not waiting behind other work -----

def test_queue_credit_extends_the_deadline_and_is_capped():
    import contextvars

    from app import ai

    def scenario():
        ai.set_research_deadline(1000.0)
        ai.reset_queue_credit()
        assert ai.current_research_deadline() == 1000.0
        assert ai.add_queue_credit(70) == 70
        assert ai.current_research_deadline() == 1070.0
        ai.add_queue_credit(10_000)
        assert ai.queue_credit() == ai.QUEUE_CREDIT_CAP_SECONDS  # never unbounded
        assert intelligence._effective(1000.0) == 1000.0 + ai.QUEUE_CREDIT_CAP_SECONDS

    contextvars.copy_context().run(scenario)


def test_no_credit_outside_a_run():
    import contextvars

    from app import ai

    def scenario():
        assert ai.add_queue_credit(50) == 0.0
        assert ai.queue_credit() == 0.0

    contextvars.Context().run(scenario)  # a fresh context: no run active


# --- an expired job is finished, never re-queued or claimed ------------------

def test_expired_jobs_are_terminal_and_unclaimable():
    import inspect

    fail_src = inspect.getsource(worker_protocol.job_fail)
    claim_src = inspect.getsource(worker_protocol.claim_jobs)
    assert "deadline_epoch" in fail_src and "'failed'" in fail_src
    assert "deadline_epoch" in claim_src
    assert worker_protocol.MAX_DEVICE_ATTEMPTS == 3


def test_worker_keeps_the_mac_awake_only_when_allowed(monkeypatch):
    calls = []
    monkeypatch.setattr(worker_client, "_which", lambda name: True)
    monkeypatch.setattr(worker_client.subprocess, "Popen",
                        lambda args, **k: calls.append(args) or object())
    monkeypatch.setattr(worker_client.sys, "platform", "darwin")
    monkeypatch.setattr(worker_client, "KEEP_AWAKE", True)
    assert worker_client.keep_awake() is not None
    assert calls[0][:3] == ["caffeinate", "-i", "-s"] and "-w" in calls[0]
    monkeypatch.setattr(worker_client, "KEEP_AWAKE", False)
    assert worker_client.keep_awake() is None


def test_device_schema_requires_every_field_but_validation_uses_the_original():
    from app import scripts

    dec = remote_inference.decode_schema(scripts.OUTLINE_SCHEMA)
    assert set(dec["required"]) == set(scripts.OUTLINE_SCHEMA["properties"])
    assert "hook" in dec["required"] and "visual" in dec["properties"]["beats"]["items"]["required"]
    assert scripts.OUTLINE_SCHEMA["required"] == ["beats"]  # original untouched
    gen = remote_inference.decode_schema(intelligence.CANDIDATE_GENERATE_SCHEMA)
    item = gen["properties"]["candidates"]["items"]
    assert set(item["required"]) == set(item["properties"])


@pytest.mark.parametrize("title,flagged", [
    ("DaVinci Resolve 21.2.1 iPad: the new feature that cuts editing time in half", True),
    ("This plugin makes renders twice as fast", True),
    ("Proxy workflow speeds up exports by 40%", True),
    ("DaVinci Resolve 21.2.1 iPad: timing the new trim tool against the old one", False),
])
def test_third_person_results_count_as_unproduced_outcomes(title, flagged):
    from app import creative

    candidate = {"title": title, "concept": {"experiment_status": "PROPOSED_EXPERIMENT"}}
    assert creative.outcome_pending(candidate) is flagged


# --- security fixes -------------------------------------------------------------

def test_only_admins_can_share_a_device_or_enqueue_local_jobs():
    import inspect

    # Sharing is scoped to one organization and needs an owner/admin role in
    # it (migration 0072); behaviour is pinned in test_worker_protocol/test_orgs.
    share = inspect.getsource(worker_protocol.share_my_device)
    assert "orgs.MANAGER_ROLES" in share and "403" in share
    assert "require_admin(request)" in inspect.getsource(worker_protocol.enqueue_local_job)


def test_marked_optional_fields_are_not_forced_on_the_device():
    from app import claims

    dec = remote_inference.decode_schema(claims.PLAN_SCHEMA)
    item = dec["properties"]["facts"]["items"]
    assert "verification_note" not in item["required"]
    assert "x-optional" not in item["properties"]["verification_note"]
    assert set(item["required"]) == {"text", "source_ids", "certainty"}
    assert dec["properties"]["facts"]["maxItems"] == 10


# --- per-user daily limits ------------------------------------------------------

def test_per_user_daily_limits_refuse_creators_but_not_admins(monkeypatch):
    from fastapi import HTTPException

    from app import user_limits

    monkeypatch.setattr(user_limits.settings, "user_daily_studio_actions", 3)
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 3)
    with pytest.raises(HTTPException) as err:
        user_limits.enforce({"id": "u", "role": "creator"}, "studio")
    assert err.value.status_code == 429 and "resets at midnight" in err.value.detail
    user_limits.enforce({"id": "a", "role": "admin"}, "studio")  # exempt
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 2)
    user_limits.enforce({"id": "u", "role": "creator"}, "studio")  # under the cap


def test_every_expensive_route_checks_its_limit():
    import inspect

    from app import channel_research, creators, ideas, script_studio

    assert 'enforce(user, "research")' in inspect.getsource(channel_research.start_research)
    assert 'enforce(user, "research")' in inspect.getsource(channel_research.research_batch)
    assert 'enforce(user, "script")' in inspect.getsource(ideas.regenerate_idea)
    assert 'enforce(user, "audit")' in inspect.getsource(creators.channel_context_refresh)
    assert '"studio")' in inspect.getsource(script_studio._start)


def test_topic_terms_need_whole_words_and_keep_short_subject_names():
    phrases, tokens = intelligence._topic_terms({"name": "Edit Gta", "keywords": []})
    assert "gta" in tokens
    deals = {"title": "The 300 very best Cyber Monday deals – Editor's update", "summary": ""}
    assert not intelligence._feed_relevant(deals, [], tokens)
    gta = {"title": "GTA 6 trailer edit breakdown", "summary": "how the edits were cut"}
    assert intelligence._feed_relevant(gta, [], tokens)
