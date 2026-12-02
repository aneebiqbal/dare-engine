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
    recent = NOW - datetime.timedelta(days=13, hours=23)
    old = NOW - datetime.timedelta(days=14, seconds=1)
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
    assert dashboard.progress_for("plan") == {"done": 0, "total": 12}
    assert dashboard.progress_for("save") == {"done": 11, "total": 12}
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
        "VIABLE", True, "done", False, True,
    ]))
    out = dashboard._summary(row, NOW)
    assert list(out) == [
        "id", "title", "channel_id", "channel_name", "created_at", "status",
        "display_status", "evidence_count", "has_script", "script_state", "score",
        "verdict", "is_new", "run_id", "recommended",
    ]
    assert out["display_status"] == "needs_fact_check"
    assert out["is_new"] is True and out["recommended"] is True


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
        for column in ("i.script,", "transcript", "r.result", "i.claims,",
                       "i.sources,", "access_token", "v.script"):
            assert column not in lowered
        assert "limit" in lowered
