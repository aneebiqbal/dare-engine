"""Script Studio: bounded, evidence-grounded script actions.

No database and no model: the studio status store, the version writer and
`run_ai` are replaced with in-memory fakes. The background thread is run
inline so each test sees how an action ended.
"""
import contextlib
import json
import pathlib
import sys
import time

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ai, db, ideas, script_studio as studio  # noqa: E402

IDEA_ID = "11111111-1111-4111-8111-111111111111"
OWNER = {"id": "22222222-2222-4222-8222-222222222222", "role": "creator"}
STRANGER = {"id": "44444444-4444-4444-8444-444444444444", "role": "creator"}
TOPIC_ID = "33333333-3333-4333-8333-333333333333"

EVIDENCE_TEXT = "Postgres 17 adds incremental backup support for large clusters"


def _script():
    return {
        "title": "Incremental backups in Postgres",
        "why_now": "a new release", "audience": "DBAs", "angle": "practical",
        "hook": "Your nightly backup copies everything, every night.",
        "alternative_hooks": ["Your nightly backup copies everything, every night."],
        "narrative": [
            {"beat": f"beat {name}", "narration": f"The {name} step explains one idea clearly.",
             "visual": "a diagram", "duration_seconds": 30}
            for name in ("first", "second", "third", "fourth")
        ],
        "payoff": "You can set it up today.",
        "shot_list": ["a", "b"], "thumbnail_concept": "a backup chart",
        "alternative_titles": ["One", "Two"], "estimated_minutes": 6,
        "production_effort": "medium", "used_fact_ids": [],
    }


def _idea(**over):
    idea = {
        "id": IDEA_ID, "owner_id": OWNER["id"], "assignee_id": None,
        "topic_id": TOPIC_ID, "title": "Incremental backups in Postgres",
        "angle": "practical", "audience": "DBAs", "promise": "set it up",
        "current_version": 3, "script": _script(), "status": "candidate",
        "claims": [{"text": EVIDENCE_TEXT, "source_ids": ["e1"], "status": "SUPPORTED"}],
        "claim_resolutions": [], "concept": {}, "edited_fields": [],
        "language": "en",
    }
    idea.update(over)
    return idea


class Req:
    cookies: dict = {}


class FakeCursor:
    def __init__(self, log):
        self.log = log
        self.next = None

    def execute(self, sql, params=None):
        self.log.append((sql, params))
        self.next = (IDEA_ID,) if "RETURNING id" in sql else None

    def fetchone(self):
        return self.next


@pytest.fixture
def env(monkeypatch):
    """Owner signed in, idea stored, studio status kept in memory."""
    state = {
        "user": OWNER, "idea": _idea(), "studio": None, "script_state": "ready",
        "stored": [], "sql": [], "ai_calls": [], "updates": [],
    }

    @contextlib.contextmanager
    def session():
        class Conn:
            def cursor(self):
                return contextlib.nullcontext(FakeCursor(state["sql"]))
        yield Conn()

    def claim(idea_id, entry):
        current = state["studio"]
        busy = (current or {}).get("state") == "running" and not studio.is_stranded(current)
        if busy or state["script_state"] == "generating":
            return False, current, state["script_state"]
        state["studio"] = dict(entry)
        return True, entry, None

    def update(idea_id, token, fields):
        state["updates"].append(dict(fields))
        if (state["studio"] or {}).get("token") != token:
            return False
        state["studio"] = {**state["studio"], **fields}
        return True

    def store_version(cur, idea, script, user_id, note):
        state["stored"].append({"script": script, "note": note, "user": user_id})
        return int(idea.get("current_version") or 0) + 1

    def ctx(idea):
        return {
            "topic": {"id": TOPIC_ID, "name": "Postgres", "language": "en"},
            "records": [{"title": EVIDENCE_TEXT, "summary": "", "fingerprint": "f1"}],
            "labelled": [{"id": "e1", "title": EVIDENCE_TEXT, "summary": "",
                          "authority": "official"}],
            "facts": [{"id": "f1", "text": EVIDENCE_TEXT, "source_ids": ["e1"]}],
            "covered": [EVIDENCE_TEXT, idea["script"]["hook"]]
            + [b["narration"] for b in idea["script"]["narrative"]],
            "outcome_supported": False,
        }

    monkeypatch.setattr(db, "session", session)
    monkeypatch.setattr(db, "read", lambda *a, **k: [])
    monkeypatch.setattr(studio, "current_user", lambda request: state["user"])
    monkeypatch.setattr(ideas, "get_idea", lambda idea_id: state["idea"] if idea_id == IDEA_ID else None)
    monkeypatch.setattr(studio, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ideas, "_invalidate_dashboard", lambda *a, **k: None)
    monkeypatch.setattr(studio, "_claim_slot", claim)
    monkeypatch.setattr(studio, "_update_studio", update)
    monkeypatch.setattr(studio, "_studio_row",
                        lambda idea_id: (state["studio"], state["script_state"], None, None))
    monkeypatch.setattr(ideas, "_store_version", store_version)
    monkeypatch.setattr(studio, "_context", ctx)
    # The background half runs inline so the test sees how it ended.
    monkeypatch.setattr(studio, "_spawn", lambda target, *args: target(*args))
    return state


def _ai(monkeypatch, state, reply, fallback=False):
    def fake(user, page, kind, system, prompt, schema=None, model=None, durable=False):
        state["ai_calls"].append({
            "kind": kind, "prompt": prompt, "system": system,
            "deadline": ai.current_research_deadline(),
            "wait_callback": ai._on_wait.get(),
        })
        return (None, True) if fallback else (reply, False)

    monkeypatch.setattr(studio, "run_ai", fake)


# --- scoping ------------------------------------------------------------------

@pytest.mark.parametrize("call", [
    lambda: studio.studio_improve_hook(IDEA_ID, Req()),
    lambda: studio.studio_verify_claims(IDEA_ID, Req()),
    lambda: studio.studio_rewrite_beat(IDEA_ID, Req(), {"beat_index": 0}),
    lambda: studio.studio_apply_hook(IDEA_ID, Req(), {"hook": "x"}),
])
def test_another_creators_idea_is_not_found(env, call):
    env["user"] = STRANGER
    with pytest.raises(HTTPException) as exc:
        call()
    assert exc.value.status_code == 404
    assert env["studio"] is None and env["stored"] == []


def test_assignee_and_admin_may_act(env, monkeypatch):
    _ai(monkeypatch, env, {"hooks": [{"text": "What does your backup really copy?"}]})
    env["idea"] = _idea(assignee_id=STRANGER["id"])
    env["user"] = STRANGER
    assert studio.studio_improve_hook(IDEA_ID, Req())["accepted"]
    env["studio"] = None
    env["user"] = {"id": "55555555-5555-4555-8555-555555555555", "role": "admin"}
    assert studio.studio_improve_hook(IDEA_ID, Req())["accepted"]


def test_status_read_is_scoped_like_the_idea_page(monkeypatch):
    def load(request, idea_id):
        raise HTTPException(404, "idea not found")

    monkeypatch.setattr(ideas, "load_for_viewer", load)
    with pytest.raises(HTTPException) as exc:
        studio.studio_status(IDEA_ID, Req())
    assert exc.value.status_code == 404


def test_unknown_id_is_not_found(env):
    with pytest.raises(HTTPException) as exc:
        studio.studio_improve_hook("not-a-uuid", Req())
    assert exc.value.status_code == 404


# --- one action at a time --------------------------------------------------------

def test_second_concurrent_action_is_refused(env, monkeypatch):
    # The first action is still running: its thread has not reported back.
    monkeypatch.setattr(studio, "_spawn", lambda target, *args: None)
    first = studio.studio_improve_hook(IDEA_ID, Req())
    assert first["studio"]["state"] == "running"
    with pytest.raises(HTTPException) as exc:
        studio.studio_verify_claims(IDEA_ID, Req())
    assert exc.value.status_code == 409
    assert "Improve hook is already running" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        studio.studio_apply_hook(IDEA_ID, Req(), {"hook": _script()["alternative_hooks"][0] + "x"})
    assert exc.value.status_code in (409, 422)


def test_refused_while_a_complete_script_is_being_written(env):
    env["script_state"] = "generating"
    with pytest.raises(HTTPException) as exc:
        studio.studio_improve_hook(IDEA_ID, Req())
    assert exc.value.status_code == 409
    assert "complete script is being written" in exc.value.detail


def test_stale_running_marker_does_not_lock_the_idea(env, monkeypatch):
    env["studio"] = {"state": "running", "action": "rewrite_beat", "token": "old",
                     "deadline_epoch": time.time() - studio.STALE_GRACE_SECONDS - 5}
    _ai(monkeypatch, env, {"hooks": [{"text": "What does your backup really copy?"}]})
    assert studio.studio_improve_hook(IDEA_ID, Req())["accepted"]


def test_claim_slot_sql_refuses_and_explains(monkeypatch):
    """The real claim statement: no row updated -> report the current state."""
    log = []

    class Cursor:
        def __init__(self):
            self.rows = []

        def execute(self, sql, params=None):
            log.append(sql)
            self.rows = ([({"state": "running", "action": "verify_claims"}, "ready")]
                         if sql.lstrip().startswith("SELECT") else [])

        def fetchone(self):
            return self.rows[0] if self.rows else None

    @contextlib.contextmanager
    def session():
        class Conn:
            def cursor(self):
                return contextlib.nullcontext(Cursor())
        yield Conn()

    monkeypatch.setattr(db, "session", session)
    claimed, current, script_state = studio._claim_slot(IDEA_ID, {"state": "running"})
    assert not claimed and current["action"] == "verify_claims"
    assert "'running'" in log[0] and "deadline_epoch" in log[0]
    assert "script_state" in log[0]
    assert "Verify claims is already running" in studio._busy_detail(current, script_state)


# --- hooks: never overwritten until the creator picks one -------------------------

def test_improve_hook_stores_alternatives_without_touching_the_hook(env, monkeypatch):
    _ai(monkeypatch, env, {"hooks": [
        {"text": "What does your backup really copy every night?", "approach": "question",
         "fact_ids": ["f1", "f9"]},
        {"text": "Postgres 17 adds incremental backup support.", "fact_ids": ["f1"]},
        {"text": "I tested 47 backup tools and only one survived.", "fact_ids": []},
        {"text": "Your nightly backup copies everything, every night."},  # the current hook
    ]})
    studio.studio_improve_hook(IDEA_ID, Req())
    assert env["studio"]["state"] == "done", env["studio"]
    stored = env["stored"][-1]["script"]
    assert stored["hook"] == _script()["hook"]
    assert stored["alternative_hooks"] == [
        "What does your backup really copy every night?",
        "Postgres 17 adds incremental backup support.",
    ]
    # Grounding keeps only fact ids that exist.
    assert stored["alternative_hooks_grounding"][0]["fact_ids"] == ["f1"]
    result = env["studio"]["result"]
    assert result["dropped"] and "not confirmed" in result["dropped"][0]["reason"]
    assert env["stored"][-1]["note"] == "studio: alternative hooks"
    # The prompt carries the anti-fabrication contract and the evidence facts.
    call = env["ai_calls"][0]
    assert "Never invent a personal experience" in call["system"]
    assert EVIDENCE_TEXT in call["prompt"]


def test_apply_hook_only_accepts_a_stored_alternative(env):
    with pytest.raises(HTTPException) as exc:
        studio.studio_apply_hook(IDEA_ID, Req(), {"hook": "A hook nobody checked"})
    assert exc.value.status_code == 422
    assert env["stored"] == []


def test_apply_hook_makes_a_version_and_keeps_the_old_hook(env):
    script = _script()
    script["alternative_hooks"] = ["What does your backup really copy every night?"]
    env["idea"] = _idea(script=script)
    out = studio.studio_apply_hook(
        IDEA_ID, Req(), {"hook": "What does your backup really copy every night?"})
    stored = env["stored"][-1]["script"]
    assert stored["hook"] == "What does your backup really copy every night?"
    assert script["hook"] in stored["alternative_hooks"]
    assert out["version"] == 4
    # The hook column follows and counts as a creator edit.
    assert any("SET hook" in sql and params[1] == ["hook"] for sql, params in env["sql"])


def test_every_hook_fabricated_fails_with_a_reason(env, monkeypatch):
    _ai(monkeypatch, env, {"hooks": [{"text": "I measured a 93% speedup last week."}]})
    studio.studio_improve_hook(IDEA_ID, Req())
    assert env["studio"]["state"] == "failed"
    assert "evidence does not support" in env["studio"]["error"]
    assert env["stored"] == []


# --- rewrite one beat ---------------------------------------------------------------

def test_rewrite_beat_changes_only_that_beat(env, monkeypatch):
    _ai(monkeypatch, env, {"sentences": [
        "A full backup copies every block, even the ones that never changed.",
        "An incremental backup only copies what changed since the last one.",
        "Reported in 2019 by Acme Research Labs, this saves 80 percent.",
    ]})
    studio.studio_rewrite_beat(IDEA_ID, Req(), {"beat_index": 2, "instruction": "plainer"})
    assert env["studio"]["state"] == "done", env["studio"]
    stored = env["stored"][-1]["script"]["narrative"]
    original = _script()["narrative"]
    for i in (0, 1, 3):
        assert stored[i] == original[i]
    assert stored[2]["narration"].startswith("A full backup copies every block")
    assert "Acme" not in stored[2]["narration"]
    result = env["studio"]["result"]
    assert result["before"] == original[2]["narration"]
    assert result["dropped"] and result["beat_index"] == 2
    assert "plainer" in env["ai_calls"][0]["prompt"]


@pytest.mark.parametrize("payload", [{"beat_index": 9}, {"beat_index": -1},
                                     {"beat_index": "1"}, {}, {"beat_index": True},
                                     {"beat_index": 0, "instruction": "x" * 400}])
def test_rewrite_beat_validates_input(env, payload):
    with pytest.raises(HTTPException) as exc:
        studio.studio_rewrite_beat(IDEA_ID, Req(), payload)
    assert exc.value.status_code == 422
    assert env["studio"] is None


def test_actions_need_a_script(env):
    env["idea"] = _idea(script=None)
    with pytest.raises(HTTPException) as exc:
        studio.studio_improve_hook(IDEA_ID, Req())
    assert exc.value.status_code == 409


# --- failure is recorded, never left running ------------------------------------------

def test_model_without_answer_records_a_plain_reason(env, monkeypatch):
    _ai(monkeypatch, env, None, fallback=True)
    studio.studio_improve_hook(IDEA_ID, Req())
    assert env["studio"]["state"] == "failed"
    assert env["studio"]["error"]
    assert env["studio"]["finished_at"]
    assert env["stored"] == []


def test_unexpected_error_is_recorded(env, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(studio, "run_ai", boom)
    studio.studio_rewrite_beat(IDEA_ID, Req(), {"beat_index": 0})
    assert env["studio"]["state"] == "failed"
    assert "disk on fire" in env["studio"]["error"]


def test_version_conflict_is_a_reason_not_a_crash(env, monkeypatch):
    _ai(monkeypatch, env, {"hooks": [{"text": "What does your backup really copy?"}]})

    def conflict(*a, **k):
        raise HTTPException(409, "the script changed while you were editing; reload and retry")

    monkeypatch.setattr(ideas, "_store_version", conflict)
    studio.studio_improve_hook(IDEA_ID, Req())
    assert env["studio"]["state"] == "failed"
    assert "script changed" in env["studio"]["error"]


def test_stranded_marker_is_reported_failed_on_read(env, monkeypatch):
    env["studio"] = {"state": "running", "action": "verify_claims", "token": "t",
                     "deadline_epoch": time.time() - 600}
    monkeypatch.setattr(ideas, "load_for_viewer", lambda r, i: (OWNER, {**_idea(), "versions": []}))
    out = studio.studio_status(IDEA_ID, Req())
    assert out["studio"]["state"] == "failed"
    assert "stopped without reporting back" in out["studio"]["error"]
    assert env["studio"]["state"] == "failed"  # persisted, not only displayed
    assert "token" not in out["studio"]


def test_sweep_sql_targets_only_expired_running_markers(monkeypatch):
    log = []

    class Cursor:
        rowcount = 2

        def execute(self, sql, params=None):
            log.append((sql, params))

    @contextlib.contextmanager
    def session():
        class Conn:
            def cursor(self):
                return contextlib.nullcontext(Cursor())
        yield Conn()

    monkeypatch.setattr(db, "session", session)
    assert studio.fail_stranded_studio() == 2
    sql, params = log[0]
    assert "= 'running'" in sql and "deadline_epoch" in sql
    assert "'failed'" in sql and params[1] == studio.STALE_GRACE_SECONDS


# --- the deadline ------------------------------------------------------------------------

def test_deadline_is_set_for_the_model_call_and_cleared_after(env, monkeypatch):
    _ai(monkeypatch, env, {"hooks": [{"text": "What does your backup really copy?"}]})
    before = time.time()
    studio.studio_improve_hook(IDEA_ID, Req())
    call = env["ai_calls"][0]
    assert call["deadline"] is not None
    assert before + studio.STUDIO_DEADLINE_SECONDS - 1 <= call["deadline"] <= time.time() + studio.STUDIO_DEADLINE_SECONDS
    assert studio.STUDIO_DEADLINE_SECONDS <= 180
    # The job tracker is the wait callback; both are cleared afterwards.
    assert isinstance(call["wait_callback"], studio._JobTracker)
    assert ai.current_research_deadline() is None
    assert ai._on_wait.get() is None
    assert env["studio"]["deadline_seconds"] == studio.STUDIO_DEADLINE_SECONDS


def test_job_id_is_recorded_for_the_live_view(env, monkeypatch):
    monkeypatch.setattr(studio, "_find_job", lambda *a, **k: "99999999-9999-4999-8999-999999999999")

    def fake(user, page, kind, system, prompt, schema=None, model=None, durable=False):
        ai._on_wait.get()(1)  # one poll while the device writes
        return {"hooks": [{"text": "What does your backup really copy?"}]}, False

    monkeypatch.setattr(studio, "run_ai", fake)
    studio.studio_improve_hook(IDEA_ID, Req())
    assert {"job_id": "99999999-9999-4999-8999-999999999999",
            "stage": "model_running"} in env["updates"]
    assert env["studio"]["job_id"] == "99999999-9999-4999-8999-999999999999"


def test_device_queue_timeout_explains_itself(monkeypatch):
    monkeypatch.setattr(studio, "_job_state", lambda job_id: ("queued", None))
    reason = studio._no_answer_reason("hooks", "j", time.time())
    assert "no paired computer picked up" in reason
    monkeypatch.setattr(studio, "_job_state", lambda job_id: ("running", None))
    assert "still writing" in studio._no_answer_reason("hooks", "j", time.time())


# --- verify claims ---------------------------------------------------------------------------

def test_verify_claims_updates_claims_and_reports_counts(env, monkeypatch):
    # Claim-level review: the claims are the script's own factual sentences.
    script = _script()
    script["narrative"][0]["narration"] = EVIDENCE_TEXT + "."
    script["narrative"][1]["narration"] = "It cut restore time by 73 percent at Contoso Bank."
    env["idea"] = _idea(script=script, claims=[
        {"text": EVIDENCE_TEXT + ".", "source_ids": ["e1"], "status": "UNSUPPORTED"},
    ])
    from app import claims as claim_plan

    monkeypatch.setattr(claim_plan, "verify_claims_batch", lambda user, c, r: c)
    studio.studio_verify_claims(IDEA_ID, Req())
    assert env["studio"]["state"] == "done", env["studio"]
    result = env["studio"]["result"]
    assert result["total"] == 2
    assert result["by_status"].get("SUPPORTED") == 1
    assert result["by_status"].get("UNSUPPORTED") == 1
    assert result["changed"] == 1 and result["added"] == 1
    assert result["blocking"] == 1
    updates = [(sql, p) for sql, p in env["sql"] if "SET claims" in sql]
    assert updates and updates[0][1][2] == 3  # guarded by the version it checked
    assert env["stored"] == []  # verification is not a new script version


def test_verify_keeps_deterministic_result_when_the_model_times_out(env, monkeypatch):
    from app import claims as claim_plan
    from app.remote_inference import RunBudgetSpent

    def slow(*a, **k):
        raise RunBudgetSpent("no answer in time")

    monkeypatch.setattr(claim_plan, "verify_claims_batch", slow)
    script = _script()  # one factual sentence, so there is something to check
    script["narrative"][0]["narration"] = EVIDENCE_TEXT + "."
    env["idea"] = _idea(script=script)
    studio.studio_verify_claims(IDEA_ID, Req())
    assert env["studio"]["state"] == "done"
    assert env["studio"]["result"]["model_check"] == "no_answer"


# --- deterministic grounding --------------------------------------------------------------

@pytest.mark.parametrize("text,bad", [
    ("Why does a backup copy everything?", False),
    ("Postgres 17 adds incremental backup support.", False),
    ("Backups got 40% faster.", True),
    ("Back in 2011 this was impossible.", True),
    ("Jane Smith says it is the future.", True),
    ("We tested it on our own cluster.", True),
    ("As one admin put it, “this changes every single restore plan”.", True),
])
def test_fabrication_reason(text, bad):
    assert bool(studio.fabrication_reason(text, [EVIDENCE_TEXT])) is bad


def test_checklist_reports_each_item():
    idea = _idea()
    items = {i["id"]: i for i in studio.checklist(idea)}
    assert items["hook"]["done"]
    assert not items["beats"]["done"]  # 4 short beats: not a recordable script
    assert items["claims"]["done"]
    assert items["package"]["done"]
    idea = _idea(claims=[{"text": "x", "source_ids": [], "status": "UNSUPPORTED"}])
    items = {i["id"]: i for i in studio.checklist(idea)}
    assert not items["claims"]["done"]


def test_checklist_adds_the_full_completeness_item():
    items = {i["id"]: i for i in studio.checklist(_idea())}
    assert "complete" in items
    # 4 short beats: the whole idea is not complete and the detail says why.
    assert not items["complete"]["done"]
    assert "narration" in items["complete"]["detail"]
    assert {"hook", "beats", "claims", "package"} <= set(items)


def test_script_job_finds_the_idea_s_own_running_writer():
    """The live view must stream the job that is actually writing.

    A `script_write` job runs in the API and writes nothing itself; each model
    call is a device job carrying that job's id as its `run_id`, and only the
    device job carries live text. `jobs.user_id` is set only for device jobs,
    so ownership is matched in the payload too.
    """
    idea_id = "55555555-5555-4555-8555-555555555555"
    user_id = "66666666-6666-4666-8666-666666666666"
    other = "88888888-8888-4888-8888-888888888888"
    ids: list[str] = []
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO jobs (kind, capability, payload, state) VALUES "
                    "('script_write.v2','API_RESEARCH',%s,'running') RETURNING id",
                    (json.dumps({"idea_id": idea_id, "user_id": user_id,
                                 "mode": "rewrite", "generation": 1}),),
                )
                writer = str(cur.fetchone()[0])
                ids.append(writer)
                # A deepen job for the same idea is not the script writer.
                cur.execute(
                    "INSERT INTO jobs (kind, capability, payload, state) VALUES "
                    "('research_deepen.v2','API_RESEARCH',%s,'running') RETURNING id",
                    (json.dumps({"idea_id": idea_id, "user_id": user_id,
                                 "run_id": "77777777-7777-4777-8777-777777777777"}),),
                )
                ids.append(str(cur.fetchone()[0]))
        # No device call yet: the durable job is the honest answer.
        assert studio.script_job(user_id, idea_id) == writer
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO jobs (kind, capability, payload, user_id, state) "
                    "VALUES ('CREATIVE_INFERENCE','CREATIVE_INFERENCE',%s,%s,'running') "
                    "RETURNING id",
                    (json.dumps({"run_id": writer, "kind": "video_script"}),
                     user_id),
                )
                child = str(cur.fetchone()[0])
                ids.append(child)
        # The writing call is the one whose live text the page can stream.
        assert studio.script_job(user_id, idea_id) == child
        assert studio.script_parent(user_id, idea_id) == writer
        assert studio.script_job(other, idea_id) is None
        assert studio.script_parent(other, idea_id) is None
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                for jid in ids:
                    cur.execute("DELETE FROM jobs WHERE id = %s", (jid,))
