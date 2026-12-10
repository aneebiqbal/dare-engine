"""Dashboard read model: the pure projection rules (no database)."""
import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import dashboard  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def _status(**kw):
    base = dict(status="candidate", production_status="idea", has_script=True,
                open_claims=0, claims_total=2)
    base.update(kw)
    return dashboard.display_status(**base)


def test_display_status_review_and_fact_check():
    assert _status() == "ready_to_review"
    assert _status(open_claims=1) == "needs_fact_check"
    # No claims at all needs a fact check unless the format is claim-free.
    assert _status(claims_total=0) == "needs_fact_check"
    assert _status(claims_total=0, claim_free=True) == "ready_to_review"


def test_display_status_before_a_script_exists():
    assert _status(has_script=False, run_status="running") == "generating_script"
    assert _status(has_script=False, run_status="waiting") == "generating_script"
    assert _status(has_script=False, run_status="done") == "researching"
    assert _status(deepening=True) == "researching"


def test_display_status_production_ladder():
    assert _status(status="approved") == "approved"
    assert _status(status="approved", production_status="assigned") == "assigned"
    assert _status(status="approved", assigned=True) == "assigned"
    assert _status(status="approved", production_status="ready_to_record") == "assigned"
    assert _status(status="approved", production_status="editing") == "recorded"
    assert _status(status="approved", has_recording=True) == "recorded"
    assert _status(status="approved", production_status="published") == "ready_to_publish"
    assert _status(status="approved", production_status="ready_to_publish",
                   has_recording=True) == "ready_to_publish"


def test_rejected_wins_over_everything():
    assert _status(status="rejected", production_status="recorded",
                   has_recording=True) == "rejected"


def test_every_display_status_is_in_the_contract():
    contract = {
        "researching", "generating_script", "ready_to_review", "needs_fact_check",
        "approved", "assigned", "recorded", "ready_to_publish", "rejected",
        "script_failed",
    }
    seen = set()
    for status in ("candidate", "approved", "rejected", "archived"):
        for production in (None, "idea", "approved", "assigned", "preparing",
                           "ready_to_record", "recorded", "editing",
                           "review_required", "changes_requested",
                           "ready_to_publish", "published", "learning", "archived"):
            for has_script in (True, False):
                for run in (None, "running", "failed"):
                    seen.add(dashboard.display_status(
                        status=status, production_status=production,
                        has_script=has_script, run_status=run))
    assert seen <= contract


def test_script_state():
    assert dashboard.script_state(True, "failed") == "ready"
    assert dashboard.script_state(False, "running") == "generating"
    assert dashboard.script_state(False, "failed") == "failed"
    assert dashboard.script_state(False, None) == "none"


def test_is_new_needs_unseen_and_recent():
    recent = NOW - datetime.timedelta(days=dashboard.NEW_DAYS - 1, hours=23)
    old = NOW - datetime.timedelta(days=dashboard.NEW_DAYS, seconds=1)
    assert dashboard.is_new(False, recent, NOW) is True
    assert dashboard.is_new(True, recent, NOW) is False
    assert dashboard.is_new(False, old, NOW) is False
    assert dashboard.is_new(False, None, NOW) is False
    # The database hands timestamps back as ISO strings inside JSON.
    assert dashboard.is_new(False, recent.isoformat(), NOW) is True
    assert dashboard.is_new(False, "not a date", NOW) is False


def test_cursor_round_trip_and_garbage():
    stamp = "2026-12-01T22:04:33.353681+00:00"
    parsed = dashboard.parse_cursor(stamp)
    assert parsed.isoformat() == stamp
    # A `+` that arrived as a space through an unencoded query string.
    assert dashboard.parse_cursor(stamp.replace("+", " ")) == parsed
    assert dashboard.parse_cursor("2026-12-01T22:04:33").tzinfo is UTC
    for bad in (None, "", "yesterday", "1; DROP TABLE"):
        assert dashboard.parse_cursor(bad) is None


def test_before_key_round_trip():
    ident = "13624fe1-876b-41dd-a812-a5913b2c3c48"
    key = dashboard.encode_before("2026-12-01T00:39:10.590057+00:00", ident)
    when, parsed = dashboard.parse_before(key)
    assert parsed == ident and when.year == 2026
    assert dashboard.parse_before("2026-12-01T00:39:10+00:00|nope") is None
    assert dashboard.parse_before("nope") is None
    assert dashboard.parse_before(None) is None


def test_run_status_and_worker_reason():
    assert dashboard.run_status("waiting", None, False) == "waiting_for_worker"
    assert dashboard.run_status("waiting", "queued", True) == "queued"
    assert dashboard.run_status("waiting", "running", False) == "running"
    assert dashboard.run_status("running", "queued", False) == "waiting_for_worker"
    assert dashboard.run_status("running", None, False) == "running"
    assert "offline" in dashboard.worker_reason(True)
    assert "Pair" in dashboard.worker_reason(False)
    assert "owner" in dashboard.worker_reason(False, mine=False)


def test_job_kind_mapping_stays_inside_the_contract():
    kinds = {
        "research", "deep_research", "idea_generation", "script_generation",
        "transcription", "media_analysis", "render", "pdf", "model_download",
        "inference",
    }
    assert dashboard.job_kind("CREATIVE_INFERENCE", "video_script")[0] == "script_generation"
    assert dashboard.job_kind("TEXT_INFERENCE", "topic_candidates")[0] == "idea_generation"
    assert dashboard.job_kind("TEXT_INFERENCE", None)[0] == "inference"
    assert dashboard.job_kind("render_clip", None)[0] == "render"
    assert dashboard.job_kind("research_topic", None)[0] == "research"
    for kind in ("detect_moments", "run_pipeline", "run_project", "build_pdf",
                 "model_pull", "something_new", None):
        assert dashboard.job_kind(kind, None)[0] in kinds


def test_progress_and_connection():
    plan = dashboard.progress_for("plan")
    assert plan == {
        "done": 0, "total": 12, "label": "Stage 1 of 12", "kind": "stage_index",
    }
    save = dashboard.progress_for("save")
    assert save == {
        "done": 11, "total": 12, "label": "Stage 12 of 12", "kind": "stage_index",
    }
    assert dashboard.progress_for("queued") is None
    assert dashboard.connection_label("manual", False, False) == "planned"
    assert dashboard.connection_label("public_reference", False, True) == "public"
    assert dashboard.connection_label("oauth", True, True) == "verified"


def test_constants_mirror_their_sources():
    from app import ideas, intelligence
    assert set(dashboard.GATE_RESOLVING_ACTIONS) == ideas.GATE_RESOLVING_ACTIONS
    assert dashboard.STAGES == intelligence.STAGES


def test_summary_shape_matches_the_contract():
    row = dict(zip(dashboard._IDEA_COLS, [
        "i1", "A title", "c1", "Channel", (NOW - datetime.timedelta(days=1)).isoformat(),
        "candidate", "idea", "r1", False, False, True, 3, 2, 1, False, 67.5,
        "VIABLE", True, "done", False, True, None, True, 0,
        (NOW - datetime.timedelta(days=1)).isoformat(), False, False, True,
    ]))
    out = dashboard._summary(row, NOW)
    assert list(out) == [
        "id", "title", "channel_id", "channel_name", "created_at", "status",
        "display_status", "evidence_count", "has_script", "script_complete",
        "script_state", "package_state", "score", "verdict", "recovery",
        "approved", "is_new", "run_id", "recommended", "updated_at", "retry",
    ]
    assert out["package_state"] == "complete"
    # Narration saved, packaging still filling: a distinct, honest state.
    assert dashboard._summary({**row, "package_pending": 2}, NOW)[
        "package_state"] == "pending"
    assert dashboard._summary(
        {**row, "has_script": False, "script_complete": False}, NOW)[
        "package_state"] == "none"
    # A missing treatment is an incomplete package, not a silent pass.
    assert dashboard._summary({**row, "has_treatment": False}, NOW)[
        "package_state"] == "pending"
    assert out["retry"] is None and out["updated_at"] == out["created_at"]
    assert out["display_status"] == "needs_fact_check"
    assert out["is_new"] is True and out["recommended"] is True
    # Recovered history and creator approval are reported, never inferred from
    # the mechanical narration/package gates.
    assert out["recovery"] is False and out["approved"] is False
    assert dashboard._summary(
        {**row, "recovery": True, "approved": True}, NOW
    )["approved"] is True


def test_actions_only_report_real_blockers():
    offline = {"paired": True, "online": False, "device_name": "Studio Mac"}
    waiting = [{"status": "waiting_for_worker", "reason": "x"}]
    empty = {"claims": {"n": 0}, "approval": {"n": 0}, "recording": {"n": 0}}
    assert dashboard.build_actions([], offline, [], empty) == []
    acts = dashboard.build_actions(waiting, offline, [], empty)
    assert [a["kind"] for a in acts] == ["worker_offline"]
    assert acts[0]["severity"] == "blocker" and "Studio Mac" in acts[0]["title"]
    unpaired = {"paired": False, "online": False, "device_name": None}
    assert dashboard.build_actions(waiting, unpaired, [], empty)[0]["kind"] == "waiting_for_worker"
    acts = dashboard.build_actions(
        [], offline, [{"id": "r1", "topic_name": "AI", "channel_id": None, "error": "boom"}],
        {"claims": {"n": 2, "id": "i1", "title": "t"},
         "approval": {"n": 1, "id": "i2", "title": "One"},
         "recording": {"n": 0}},
    )
    assert [a["kind"] for a in acts] == [
        "research_failed", "claims_need_verification", "script_awaiting_approval",
    ]
    assert acts[1]["href"] == "/research"
    assert acts[2]["href"] == "/research/ideas/i2" and acts[2]["detail"] == "One"


def test_active_strips_private_fields_and_keeps_own_waiting():
    run = {"id": "r1", "status": "waiting", "stage": "queued", "mine": True,
           "device_online": False, "device_paired": True, "counters": {"stored": 3}}
    other = {"id": "j1", "kind": "TEXT_INFERENCE", "state": "queued",
             "capability": "TEXT_INFERENCE", "mine": False}
    items, own = dashboard._active({"runs": [run], "jobs": [other], "deepens": []})
    assert all("_mine" not in i for i in items)
    assert [i["id"] for i in own] == ["r1"]
    assert items[0]["cancel"] == {"method": "POST", "path": "/me/research-runs/r1/cancel"}
    assert items[1]["status"] == "waiting_for_worker" and "owner" in items[1]["reason"]


def test_cache_is_per_user_and_role_and_invalidates():
    dashboard.invalidate()
    a = {"id": "u1", "role": "creator"}
    dashboard._store(a, {"who": "u1"})
    assert dashboard._cached(a) == {"who": "u1"}
    assert dashboard._cached({"id": "u2", "role": "creator"}) is None
    assert dashboard._cached({"id": "u1", "role": "admin"}) is None
    dashboard.invalidate("u2")
    assert dashboard._cached(a) is not None
    dashboard.invalidate("u1")
    assert dashboard._cached(a) is None


def test_statements_never_select_bodies():
    for sql in (dashboard._DASHBOARD_SQL, dashboard._ACTIVITY_SQL):
        lowered = sql.lower()
        for column in ("i.script,", "transcript", "r.result,", "r.result ", "to_jsonb(r),",
                       "row_to_json(r)", "i.claims,",
                       "i.sources,", "access_token", "v.script"):
            assert column not in lowered
        assert "limit" in lowered


def test_script_marker_drives_progressive_status():
    # The pipeline saves the concept first, then the script: the same idea
    # moves generating -> ready (or failed) without changing id.
    assert dashboard.script_state(False, "running", "generating") == "generating"
    # A stored recordable script wins over a stale marker: the creator can read
    # it now, and no page may hide it behind "writing".
    assert dashboard.script_state(True, "running", "GENERATING") == "ready"
    assert dashboard.script_state(True, "done", "ready") == "ready"
    assert dashboard.script_state(False, "done", "failed") == "failed"
    row = dict(zip(dashboard._IDEA_COLS, [
        "i1", "A title", "c1", "Channel", NOW.isoformat(), "candidate", "idea", "r1",
        False, False, False, 3, 0, 0, False, None, None, False, "running", False, True,
        "generating", NOW.isoformat(),
    ]))
    out = dashboard._summary(row, NOW)
    assert out["display_status"] == "generating_script" and out["script_state"] == "generating"
    assert out["has_script"] is False and out["retry"] is None and out["is_new"] is True
    row.update(has_script=True, script_marker="ready", claims_total=2, run_status="done")
    assert dashboard._summary(row, NOW)["display_status"] == "ready_to_review"
    row.update(claims_total=0)
    assert dashboard._summary(row, NOW)["display_status"] == "needs_fact_check"
    row.update(has_script=False, script_marker="failed")
    failed = dashboard._summary(row, NOW)
    assert failed["display_status"] == "script_failed" and failed["script_state"] == "failed"
    assert failed["retry"] == {"method": "POST", "path": "/ideas/i1/regenerate"}
    # An approved idea is never demoted by a stale marker.
    row.update(status="approved", has_script=True, script_marker="ready")
    assert dashboard._summary(row, NOW)["display_status"] == "approved"


def test_activity_splits_created_from_changed():
    cursor = NOW
    old = {"id": "old", "created_at": (NOW - datetime.timedelta(minutes=9)).isoformat()}
    fresh = {"id": "new", "created_at": (NOW + datetime.timedelta(seconds=3)).isoformat()}
    overlap = {"id": "edge", "created_at": (NOW - datetime.timedelta(seconds=2)).isoformat()}
    new, updated = dashboard.split_changed([fresh, overlap, old], cursor)
    assert [i["id"] for i in new] == ["new", "edge"] and [i["id"] for i in updated] == ["old"]
    assert dashboard.split_changed([fresh], None) == ([], [])
    sql = dashboard._ACTIVITY_SQL.lower()
    assert "greatest(i.created_at, coalesce(i.updated_at, i.created_at))" in sql
    assert "no_new_opportunities" in sql


def test_run_sources_reports_only_what_the_run_recorded():
    assert dashboard.run_sources({}) is None and dashboard.run_sources(None) is None
    counters = {
        "source_plan": [{"source": "youtube", "reason": "video demand"},
                        {"source": "gdelt", "reason": "news"}, {"source": "rss"}],
        "sources_skipped": [{"source": "reddit", "reason": "API key not configured"},
                            {"source": "hackernews", "reason": "disabled (owner decision)"}],
        "failures": {"gdelt": {"reason": "rate_limited", "count": 2, "detail": "429"},
                     "rss": {"reason": "deadline_exceeded", "count": 1}},
        "requests": 7, "requests_by_provider": {"youtube": 4, "gdelt": 2, "rss": 1, "x": 0},
        "evidence": 10,
    }
    out = dashboard.run_sources(counters)
    assert out["selected"] == ["youtube", "gdelt", "rss"]
    assert out["queried"] == ["youtube", "gdelt", "rss"]
    assert out["requests"] == 7 and out["successful_requests"] == 4 and out["evidence"] == 10
    assert [f["source"] for f in out["failed"]] == ["gdelt", "rss"]
    assert out["failed"][0]["reason"] == "rate_limited" and out["failed"][0]["count"] == 2
    assert out["missing_credentials"] == ["reddit"]
    assert [s["source"] for s in out["skipped"]] == ["reddit", "hackernews"]
    # The newer coverage object wins when the pipeline writes one.
    counters["coverage"] = {"queried": ["youtube"], "successful_requests": 3,
                            "evidence": 8, "missing_credentials": ["reddit", "x"],
                            "level": "partial"}
    out = dashboard.run_sources(counters)
    assert out["queried"] == ["youtube"] and out["successful_requests"] == 3
    assert out["evidence"] == 8 and out["missing_credentials"] == ["reddit", "x"]
    assert out["coverage"] == {"successful_requests": 3, "evidence": 8, "level": "partial"}
    # Nothing recorded about requests: unknown stays unknown.
    bare = dashboard.run_sources({"source_plan": [{"source": "youtube"}]})
    assert bare["queried"] is None and bare["requests"] is None
    assert bare["successful_requests"] is None and bare["evidence"] is None


def test_live_execution_groups_child_inference_and_scopes_cancel():
    run = {"id": "r1", "status": "running", "stage": "script", "mine": True,
           "device_online": True, "device_paired": True, "channel_id": "c1",
           "channel_name": "Money Desk", "inf_id": "j9", "inf_state": "running",
           "inf_kind": "video_script", "inf_stage": "loading local model",
           "model": "qwen2.5-coder:14b", "worker_name": "Studio Mac",
           "src": {"source_plan": [{"source": "youtube"}], "evidence": 6}}
    own = {"id": "j1", "kind": "TEXT_INFERENCE", "state": "queued", "mine": True,
           "capability": "TEXT_INFERENCE", "ikind": "onboarding_niches",
           "device_online": True}
    claimed = dict(own, id="j2", state="running")
    foreign = dict(own, id="j3", mine=False, channel_id="c2", channel_name="Other")
    render = {"id": "j4", "kind": "render_clip", "state": "queued", "mine": True}
    items, _ = dashboard._active(
        {"runs": [run], "jobs": [own, claimed, foreign, render], "deepens": []})
    by = {i["id"]: i for i in items}
    assert by["r1"]["child"] == {
        "id": "j9", "kind": "video_script", "label": "Writing a script",
        "status": "running", "stage": "loading local model",
        "model": "qwen2.5-coder:14b", "worker_name": "Studio Mac"}
    assert by["r1"]["sources"]["selected"] == ["youtube"] and by["r1"]["channel_name"] == "Money Desk"
    assert by["j1"]["cancel"] == {"method": "POST", "path": "/dashboard/jobs/j1/cancel"}
    assert by["j1"]["label"] == "Personalising niche suggestions"
    assert by["j1"]["href"] == "/channels/new"
    # Claimed by the device: still cancellable; the device stops generating
    # at its next live-output post.
    assert by["j2"]["cancel"] == {"method": "POST", "path": "/dashboard/jobs/j2/cancel"}
    assert by["j3"]["cancel"] is None and by["j3"]["channel_name"] == "Other"
    assert by["j4"]["cancel"] is None
    sql = dashboard._ACTIVITY_SQL
    assert "make_interval(mins => %(job_window)s)" in sql
    assert dashboard._params({"id": "u"})["job_window"] == 30
    assert "'onboarding_'" in sql and "payload->>'run_id'" in sql


def test_cancel_job_is_owner_scoped_and_only_for_live_inference(monkeypatch):
    import contextlib
    import uuid

    from fastapi import HTTPException

    calls, rows = [], []

    class Cur:
        def execute(self, sql, params=()):
            calls.append((sql, params))

        def fetchone(self):
            return rows.pop(0)

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield Cur()

    audited = []
    monkeypatch.setattr(dashboard, "db", DB())
    monkeypatch.setattr(dashboard, "current_user", lambda request: {"id": "u1", "role": "admin"})
    monkeypatch.setattr(dashboard, "audit", lambda *a: audited.append(a))
    job = str(uuid.uuid4())
    rows[:] = [(job,)]
    assert dashboard.cancel_job(job, None) == {"ok": True, "status": "cancelled"}
    sql, params = calls[0]
    assert "user_id = %s" in sql and "state IN ('queued', 'running')" in sql and "kind = ANY(%s)" in sql
    assert params[:2] == (job, "u1") and params[2] == list(dashboard.INFERENCE_JOB_KINDS)
    assert audited and audited[0][1] == "job.cancel"
    # Already finished: reported, not cancelled.
    rows[:] = [None, ("done",)]
    assert dashboard.cancel_job(job, None) == {"ok": False, "status": "done"}
    # Someone else's job (even for an admin) or a non-inference job: not found.
    for bad in (job, "not-a-uuid"):
        rows[:] = [None, None]
        try:
            dashboard.cancel_job(bad, None)
        except HTTPException as exc:
            assert exc.status_code == 404
        else:
            raise AssertionError("expected 404")


def test_recent_work_covers_scripts_and_dossiers():
    sql = dashboard._DASHBOARD_SQL
    for kind in ("'research_run'", "'idea'", "'script'", "'approval'", "'assignment'",
                 "'dossier'"):
        assert kind in sql
    assert "al.action = ANY(%(dossier_actions)s)" in sql and "al.actor_id = %(uid)s::uuid" in sql
    assert "idea.pdf" in dashboard._params({"id": "u"})["dossier_actions"]
    rows = dashboard._recent([
        {"id": "i1", "kind": "dossier", "title": "T", "channel_id": "c1",
         "channel_name": "Ch", "status": "v2", "at": "x", "ref": None},
        {"id": "r1", "kind": "research_run", "title": "Topic", "channel_id": "c1",
         "channel_name": "Ch", "status": "done", "at": "y", "ref": None},
    ])
    assert rows[0]["id"] == "dossier:i1" and rows[0]["href"] == "/research/ideas/i1"
    assert rows[1]["href"] == "/channels/c1"


def test_queued_run_reports_what_is_ahead_and_executing_run_does_not():
    base = {"id": "r1", "status": "running", "mine": True, "device_online": True,
            "device_paired": True, "channel_id": "c1", "queue_ahead": 2}
    queued = dashboard._run_item(dict(base, stage="queued"))
    assert queued["queue_ahead"] == 2
    executing = dashboard._run_item(dict(base, stage="script"))
    assert executing["queue_ahead"] is None
    sql = dashboard._ACTIVITY_SQL
    assert "AS queue_ahead" in sql and "q.created_at < r.job_created" in sql
    # the absolute deadline reaches the page so the countdown is live
    assert "deadline_epoch" in dashboard.COUNTER_KEYS
