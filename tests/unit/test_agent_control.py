"""Agent-control primitives added for the Creator Intelligence Engine V3
build: pause/cancel checkpoint gating, the curiosity gate, and the
freshness-check skill. Pure functions only here — DB-touching behaviour
(``_check_control``, ``add_run_instruction``, the pause/resume routes) is
exercised through the existing monkeypatched-``db`` convention in
``test_channel_research.py`` / ``test_intelligence.py``, not duplicated here.
"""
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


# --- classify_freshness ----------------------------------------------------

def test_freshness_insufficient_evidence_with_no_versions():
    records = [{"title": "DaVinci Resolve plugins", "summary": "free tools"}]
    out = intelligence.classify_freshness(records)
    assert out["label"] == "INSUFFICIENT_EVIDENCE"
    assert out["current_version"] is None


def test_freshness_flags_older_versioned_records():
    records = [
        {"title": "Django 3 tutorial", "summary": "covers v3.2 basics"},
        {"title": "Django 5 release notes", "summary": "what changed in v5.0"},
        {"title": "Django 5 deployment guide", "summary": "deploying version 5.0"},
    ]
    out = intelligence.classify_freshness(records)
    assert out["current_version"] == "5.0"
    assert out["outdated_records"] == 1
    assert records[0]["freshness"] == "OUTDATED_IN_PART"
    assert records[1]["freshness"] == "STILL_VALID"
    assert out["label"] in ("OUTDATED_IN_PART", "OUTDATED_IN_CRITICAL_SECTIONS")


def test_freshness_label_still_valid_when_all_current():
    records = [
        {"title": "Tool v2.0 guide", "summary": "using version 2.0"},
        {"title": "Tool version 2.0 tips", "summary": "more on v2.0"},
    ]
    out = intelligence.classify_freshness(records)
    assert out["label"] == "STILL_VALID"
    assert out["outdated_records"] == 0


def test_freshness_note_is_silent_when_still_valid_or_insufficient():
    assert intelligence.freshness_note({"label": "STILL_VALID"}) is None
    assert intelligence.freshness_note({"label": "INSUFFICIENT_EVIDENCE"}) is None
    assert intelligence.freshness_note({}) is None


def test_freshness_note_names_the_actual_numbers():
    note = intelligence.freshness_note({
        "label": "OUTDATED_IN_PART", "current_version": "5.0",
        "outdated_records": 1, "versioned_records": 3,
    })
    assert note is not None
    assert "5.0" in note and "1 of" in note


# --- curiosity_gate ---------------------------------------------------------

def test_curiosity_gate_rejects_sensational_opener_with_no_substance():
    candidates = [
        {"title": "You won't believe this editing trick", "angle": "wow"},
    ]
    kept, rejected = intelligence.curiosity_gate(candidates)
    assert kept == []
    assert len(rejected) == 1
    assert rejected[0]["rejection_reason"] == "sensational_without_substance"


def test_curiosity_gate_rejects_an_invented_personal_experience():
    # "I tried…" on an experiment nobody has run states a personal experience
    # that does not exist — the brief forbids inventing one.
    candidates = [
        {"title": "I tried migrating 12 Django 3 apps to Django 5 in a weekend",
         "angle": "what actually broke"},
    ]
    kept, rejected = intelligence.curiosity_gate(candidates)
    assert kept == []
    assert rejected[0]["rejection_reason"] == "invented_personal_experience"


def test_curiosity_gate_keeps_a_creator_supplied_experience():
    candidates = [
        {"title": "I tried migrating 12 Django 3 apps to Django 5 in a weekend",
         "angle": "what actually broke",
         "concept": {"experiment_status": "CREATOR_SUPPLIED_EXPERIENCE"}},
    ]
    kept, rejected = intelligence.curiosity_gate(candidates)
    assert rejected == [] and len(kept) == 1


def test_curiosity_gate_does_not_accept_a_number_as_substance():
    candidates = [{"title": "You won't believe these 7 tricks?", "angle": ""}]
    kept, rejected = intelligence.curiosity_gate(candidates)
    assert kept == []
    assert rejected[0]["rejection_reason"] == "sensational_without_substance"


def test_curiosity_gate_keeps_a_sensational_opener_that_names_a_subject():
    candidates = [{"title": "Nobody tells you the DaVinci Resolve Fusion page exists",
                   "angle": "a walkthrough"}]
    kept, rejected = intelligence.curiosity_gate(candidates)
    assert rejected == [] and len(kept) == 1


def test_curiosity_gate_keeps_ordinary_specific_titles_untouched():
    candidates = [
        {"title": "Why DaVinci Resolve 19 dropped three free plugins", "angle": ""},
        {"title": "AI", "angle": "productivity"},  # generic, but no sensational opener
    ]
    kept, rejected = intelligence.curiosity_gate(candidates)
    # The gate only rejects sensational-phrasing-without-substance; a merely
    # generic title with no sensational opener is someone else's gate
    # (explain_quality's GENERIC_TOPIC) to catch, not this one's job.
    assert rejected == []
    assert len(kept) == 2


# --- build_steer / steer_prompt: freshness + live instructions -------------

def test_steer_prompt_includes_freshness_note_and_live_instructions():
    steer = intelligence.build_steer(
        existing_titles=[], rejected=[], feedback=None,
        freshness_note="Evidence freshness (OUTDATED_IN_PART): 1 of 3 ...",
        live_instructions=["Exclude paid plugins"],
    )
    prompt = intelligence.steer_prompt(steer)
    assert "Exclude paid plugins" in prompt
    assert "OUTDATED_IN_PART" in prompt
    assert "a preference to apply going forward, not an override" in prompt


def test_steer_prompt_omits_sections_with_nothing_to_say():
    steer = intelligence.build_steer([], [], None)
    prompt = intelligence.steer_prompt(steer)
    assert "freshness" not in prompt.lower()
    assert "instructions added" not in prompt.lower()


# --- execution budget -------------------------------------------------------

def test_run_budget_is_per_mode_and_reads_settings(monkeypatch):
    # Quick is 420 s. 90 s could never fit a single idea (9 of 13 batch topics
    # died at the ideate checkpoint), and 240 s was still short: 29 real
    # develop calls averaged 253 s on 2026-12-05.
    assert intelligence.run_budget_for_mode("quick") == 420
    assert intelligence.run_budget_for_mode("daily") == 900
    assert intelligence.run_budget_for_mode("deep") == 1500
    monkeypatch.setattr(intelligence.settings, "quick_run_budget_seconds", 30)
    monkeypatch.setattr(intelligence.settings, "run_budget_seconds", 120)
    monkeypatch.setattr(intelligence.settings, "deep_run_budget_seconds", 600)
    assert intelligence.run_budget_for_mode("quick") == 30
    assert intelligence.run_budget_for_mode("daily") == 120
    assert intelligence.run_budget_for_mode("deep") == 600


def test_check_budget_raises_only_once_the_deadline_has_passed():
    intelligence._check_budget(time.time() + 60)
    with pytest.raises(intelligence.BudgetExhausted):
        intelligence._check_budget(time.time() - 1)


def test_check_control_enforces_the_budget_before_touching_the_database(monkeypatch):
    def boom():
        raise AssertionError("database must not be read once the budget is spent")

    monkeypatch.setattr(intelligence.db, "session", boom)
    with pytest.raises(intelligence.BudgetExhausted):
        intelligence._check_control("run", time.time() - 1)


def test_budget_exhausted_is_a_delivered_outcome_not_a_retry():
    assert intelligence.should_dedupe("budget_exhausted") is True


# --- live instructions at every model stage ---------------------------------

def test_instructions_are_consumed_once_at_the_next_stage(monkeypatch):
    rows = [{"id": "i1", "text": "make it shorter", "created_at": "t1"},
            {"id": "i2", "text": "only free tools", "created_at": "t2"}]
    monkeypatch.setattr(intelligence, "_pending_instructions", lambda run_id: list(rows))
    cache: dict = {}
    assert intelligence._take_instructions("run", cache) == [
        "make it shorter", "only free tools",
    ]
    assert intelligence._take_instructions("run", cache) == [], "applied once"
    rows.append({"id": "i3", "text": "cite official docs", "created_at": "t3"})
    assert intelligence._take_instructions("run", cache) == ["cite official docs"]


def test_script_prompt_carries_creator_instructions():
    from app import scripts

    prompt = scripts.build_prompt(
        {"name": "DaVinci Resolve", "language": "en"},
        {"platform": "youtube_long"}, [],
        None, None, ["make it shorter", "only free tools"],
    )
    assert "make it shorter" in prompt and "only free tools" in prompt
    assert "CREATOR INSTRUCTIONS" in prompt


def test_provider_failure_reason_distinguishes_http_status(monkeypatch):
    from app import connectors

    def reason_for(detail):
        monkeypatch.setattr(connectors, "LAST_STATUS", {
            "p": {"ok": False, "detail": detail},
        })
        return intelligence._empty_provider_failure("p")["reason"]

    assert reason_for("http 401") == "unauthorized"
    assert reason_for("http 403") == "unauthorized"
    assert reason_for("http 429") == "rate_limited"
    assert reason_for("http 500") == "provider_error"
    assert reason_for("no response") == "network"


# --- script budget guard / deadline propagation ------------------------------

def test_a_script_is_not_started_when_the_budget_cannot_finish_it():
    now = time.time()
    with pytest.raises(intelligence.BudgetExhausted) as exc:
        intelligence._check_script_budget(now + 80, 600)
    assert "not enough to write a complete script" in str(exc.value)
    intelligence._check_script_budget(now + 200, 600)


def test_one_inference_call_is_bounded_by_the_run_deadline(monkeypatch):
    from app import ai, execution, remote_inference

    captured = {}

    def fake_complete(*a, **k):
        captured.update(k)
        return {"ok": True}, None

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a, **k):
            pass

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return _Cur()

    monkeypatch.setattr(execution, "is_remote", lambda: True)
    monkeypatch.setattr(remote_inference, "complete_json", fake_complete)
    monkeypatch.setattr(ai.db, "session", lambda: _Conn())
    ai.set_research_deadline(time.time() + 50)
    try:
        ai.run_ai({"id": "u"}, "research", "video_script", "s", "p",
                  {"type": "object"}, durable=True)
    finally:
        ai.set_research_deadline(None)
    assert 0 < captured["wait_seconds"] <= 50, \
        "the inference wait must be clamped to the run's remaining budget"


def test_no_inference_is_dispatched_when_the_budget_is_already_spent(monkeypatch):
    from app import ai, execution, remote_inference

    def boom(*a, **k):
        raise AssertionError("must not enqueue inference with no budget left")

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a, **k):
            pass

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return _Cur()

    monkeypatch.setattr(execution, "is_remote", lambda: True)
    monkeypatch.setattr(remote_inference, "complete_json", boom)
    monkeypatch.setattr(ai.db, "session", lambda: _Conn())
    ai.set_research_deadline(time.time() - 1)
    try:
        # A spent budget is the run's own limit, not a missing worker: it must
        # not be reported as "waiting for an authorized local worker".
        with pytest.raises(remote_inference.RunBudgetSpent, match="budget was spent"):
            ai.run_ai({"id": "u"}, "research", "video_script", "s", "p",
                      {"type": "object"}, durable=True)
    finally:
        ai.set_research_deadline(None)


# --- parking and orphaned runs ------------------------------------------------

def test_a_clamped_wait_that_runs_out_reports_the_true_cause(monkeypatch):
    """When the run's own deadline ends the wait, the reason says whether a
    device was still generating or never picked the call up."""
    from app import ai, execution, remote_inference

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a, **k):
            pass

    class _Conn(_Cur):
        def cursor(self):
            return _Cur()

    monkeypatch.setattr(execution, "is_remote", lambda: True)
    monkeypatch.setattr(ai.db, "session", lambda: _Conn())
    for claimed, phrase in ((True, "still generating"), (False, "no authorized device")):
        deadline = time.time() + 5

        def fake_complete(*a, claimed=claimed, deadline=deadline, **k):
            monkeypatch.setattr(ai.time, "time", lambda: deadline + 1)
            raise remote_inference.RemotePending("j1", claimed=claimed)

        monkeypatch.setattr(remote_inference, "complete_json", fake_complete)
        monkeypatch.setattr(ai.time, "time", time.time)
        ai.set_research_deadline(deadline)
        try:
            with pytest.raises(remote_inference.RunBudgetSpent, match=phrase):
                ai.run_ai({"id": "u"}, "research", "video_script", "s", "p",
                          {"type": "object"}, durable=True)
        finally:
            ai.set_research_deadline(None)


def test_a_wait_that_ends_with_budget_left_still_parks(monkeypatch):
    """With time left on the run, a slow device is a genuine wait: park."""
    from app import ai, execution, remote_inference

    def fake_complete(*a, **k):
        raise remote_inference.RemotePending("j1", claimed=False)

    monkeypatch.setattr(execution, "is_remote", lambda: True)
    monkeypatch.setattr(remote_inference, "complete_json", fake_complete)
    ai.set_research_deadline(time.time() + 900)
    try:
        with pytest.raises(remote_inference.RemotePending):
            ai.run_ai({"id": "u"}, "research", "video_script", "s", "p",
                      {"type": "object"}, durable=True)
    finally:
        ai.set_research_deadline(None)


def test_orphan_sweep_interrupts_only_waiting_runs_with_no_live_job(monkeypatch):
    executed = {}

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=()):
            executed["sql"], executed["params"] = sql, params

        def fetchall(self):
            return [("run-1",)]

    class _Conn(_Cur):
        def cursor(self):
            return _Cur()

    class _DB:
        def session(self):
            return _Conn()

    monkeypatch.setattr(intelligence, "db", _DB())
    failed = []
    monkeypatch.setattr(intelligence.ideas, "fail_pending_scripts",
                        lambda run_id, error: failed.append((run_id, error)) or 1)
    assert intelligence.reconcile_orphaned_waiting() == 1
    # its ideas stop claiming "Generating script"
    assert failed and failed[0][0] == "run-1" and "interrupted" in failed[0][1]
    sql = executed["sql"]
    assert "status = 'waiting'" in sql and "'interrupted'" in sql
    assert "j.state IN ('queued', 'running')" in sql and "NOT EXISTS" in sql
    assert executed["params"] == (intelligence.ORPHAN_GRACE_MINUTES,)


def test_orphan_sweep_never_raises(monkeypatch):
    class _DB:
        def session(self):
            raise RuntimeError("database unavailable")

    monkeypatch.setattr(intelligence, "db", _DB())
    assert intelligence.reconcile_orphaned_waiting() == 0


def _capture_db(executed, rowcount=3):
    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=()):
            executed["sql"], executed["params"] = sql, params
            self.rowcount = rowcount

    class _Conn(_Cur):
        def cursor(self):
            return _Cur()

    class _DB:
        def session(self):
            return _Conn()

    return _DB()


def test_stranded_scripts_fail_only_without_a_live_run_and_after_grace(monkeypatch):
    from app import ideas

    executed = {}
    monkeypatch.setattr(ideas, "db", _capture_db(executed))
    assert ideas.fail_stranded_scripts() == 3
    sql = executed["sql"]
    assert "script_state = 'generating'" in sql and "SET script_state = 'failed'" in sql
    # a live, waiting or paused run keeps its markers
    assert "NOT EXISTS" in sql and "('running', 'waiting', 'paused')" in sql
    # a regeneration re-stamps the marker, so the grace window protects it
    assert "make_interval(mins => %s)" in sql
    assert executed["params"] == (ideas.STRANDED_SCRIPT_ERROR,
                                  ideas.STRANDED_SCRIPT_MINUTES,
                                  ideas._script_job_kind())
    assert "Regenerate" in ideas.STRANDED_SCRIPT_ERROR


def test_stranded_script_sweep_never_raises(monkeypatch):
    from app import ideas

    class _DB:
        def session(self):
            raise RuntimeError("database unavailable")

    monkeypatch.setattr(ideas, "db", _DB())
    assert ideas.fail_stranded_scripts() == 0


def test_reconcile_fails_a_script_whose_device_never_returned(monkeypatch):
    """No infinite 'Generating…'.

    The reconcile re-stamps the marker each time, so the 20-minute grace never
    fires and a script whose computer stopped is re-queued forever. After
    MAX_SCRIPT_REQUEUES attempts it fails clearly instead.
    """
    from app import ideas

    written = []

    class _DB:
        def read(self, sql, params):
            return [("idea-1", "user-1", ideas.MAX_SCRIPT_REQUEUES)]

        def write_one(self, sql, params):
            written.append((sql, params))

    monkeypatch.setattr(ideas, "db", _DB())
    assert ideas.reconcile_stranded_scripts() == 0
    assert written and "script_state = 'failed'" in written[0][0]


def test_reconcile_requeues_a_script_inside_the_attempt_budget(monkeypatch):
    from app import ideas

    queued = []

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=()):
            queued.append((sql, params))
            return None

        def fetchone(self):
            return None

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return _Cur()

    class _DB:
        def read(self, sql, params):
            return [("idea-1", "user-1", 1)]

        def session(self):
            return _Conn()

    monkeypatch.setattr(ideas, "db", _DB())
    monkeypatch.setattr(ideas, "enqueue_script_job",
                        lambda cur, idea_id, user_id, gen: queued.append(idea_id) or "job")
    assert ideas.reconcile_stranded_scripts() == 1
    assert "idea-1" in queued
