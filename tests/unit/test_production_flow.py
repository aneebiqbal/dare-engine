"""Production flow: valid board moves, bulk validation, the recording plan and
checklist, the export package, outcome reviews, and the dossier PDF with Urdu
and mixed English + Urdu text."""
import contextlib
import datetime
import json
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from fastapi import HTTPException  # noqa: E402

from app import dossier, ideas, pdf, production, users  # noqa: E402
from app.config import settings  # noqa: E402


# --------------------------------------------------------------- fixtures

def _script(narrative=None) -> dict:
    return {
        "hook": "Here is the exact migration error and the one command that fixes it.",
        "estimated_minutes": 6,
        "narrative": narrative if narrative is not None else [
            {"beat": "Cold open", "duration_seconds": 20,
             "narration": "میں نے ایک درست پروجیکٹ کو پانچ بار توڑا۔",
             "visual": "terminal close-up with the red error"},
            {"beat": "The five failures", "duration_seconds": 240,
             "narration": "Here are the five failures I triggered, one by one.",
             "visual": "five terminal windows side by side"},
            {"beat": "Payoff", "duration_seconds": 30,
             "narration": "Match the error to the fix — اب یہ جدول آپ کا ہے۔",
             "visual": "five-row table: error, cause, fix"},
        ],
        "payoff": "Match the error to the fix and confirm with showmigrations.",
        "shot_list": ["terminal close-up with the red error", "hands on keyboard from above"],
        "broll_requirements": ["code editor opening settings.py"],
        "demo_requirements": ["a Django project with a broken migration"],
        "recording_prep": ["Reset the database before each failure"],
        "thumbnail_concept": "the error and the fix command side by side",
        "alternative_titles": ["I broke Django migrations 5 ways"],
        "shorts": [{"title": "The one-command fix", "hook": "One command.", "from_beat": "Payoff"}],
    }


def _idea(**kw) -> dict:
    base = {
        "id": "00000000-0000-0000-0000-000000000001", "run_id": None,
        "current_version": 3, "status": "approved", "production_status": "approved",
        "title": "I broke Django migrations 5 ways and fixed each one",
        "angle": "", "audience": "Urdu-speaking beginners", "why_now": "",
        "hook": "", "promise": "match any migration error to a fix",
        "platform": "youtube_long", "sources": [], "concept": {},
        "script": _script(), "checklist": {}, "claims": [
            {"text": "migrate --fake marks a migration applied", "status": "SUPPORTED",
             "source_ids": ["e1"]},
        ],
        "claim_resolutions": [], "qualification": {}, "editorial": {}, "angles": [],
        "recording_id": None, "owner_id": "u1", "assignee_id": None,
    }
    base.update(kw)
    return base


def _card(**kw) -> dict:
    base = {"id": "i1", "lane": "ready", "production_status": "approved",
            "open_claims": 0, "project": None, "action": {"kind": "start"}}
    base.update(kw)
    return base


# ------------------------------------------------------- transitions/moves

def test_production_path_walks_ideas_transitions():
    assert production.production_path("approved", "recorded") == ["ready_to_record", "recorded"]
    assert production.production_path("ready_to_record", "recorded") == ["recorded"]
    assert production.production_path("assigned", "recorded") == ["ready_to_record", "recorded"]
    # Never backwards, never through archived.
    assert production.production_path("published", "recorded") is None
    assert production.production_path("recorded", "recorded") == []
    for path_from in ideas.TRANSITIONS:
        path = production.production_path(path_from, "recorded") or []
        prev = path_from
        for step in path:
            assert step in ideas.TRANSITIONS[prev]
            prev = step


def test_ready_to_editing_needs_every_scene_ticked():
    card = _card()
    blocked = production.move_check(card, "editing", scenes_total=3, scenes_recorded=1)
    assert not blocked["allowed"] and "2 of 3 scenes" in blocked["reason"]
    ok = production.move_check(card, "editing", scenes_total=3, scenes_recorded=3)
    assert ok["allowed"] and ok["kind"] == "status"
    assert ok["steps"] == ["ready_to_record", "recorded"]
    none = production.move_check(card, "editing", scenes_total=0, scenes_recorded=0)
    assert not none["allowed"]


def test_ready_to_editing_refused_when_status_cannot_reach_recorded():
    card = _card(production_status="published")
    out = production.move_check(card, "editing", scenes_total=2, scenes_recorded=2)
    assert not out["allowed"] and "cannot move to recorded" in out["reason"]


def test_fact_check_can_only_be_rewritten_not_skipped():
    card = _card(lane="fact_check", open_claims=2, action={"kind": "link"})
    assert production.move_check(card, "script")["kind"] == "rewrite"
    ready = production.move_check(card, "ready")
    assert not ready["allowed"] and "2 open claims" in ready["reason"]
    assert not production.move_check(card, "editing")["allowed"]


def test_invalid_drops_explain_why():
    script_card = _card(lane="script", action={"kind": "post"})
    assert "Write the script first" in production.move_check(script_card, "ready")["reason"]
    editing = _card(lane="editing", production_status="recorded")
    back = production.move_check(editing, "ready")
    assert not back["allowed"] and "backwards" in back["reason"]
    assert not production.move_check(editing, "fact_check")["allowed"]
    assert not production.move_check(_card(), "ready")["allowed"]          # same lane
    busy = _card(lane="script", action={"kind": "busy"})
    assert "being written" in production.move_check(busy, "fact_check")["reason"]
    orphan = _card(project_only=True, lane="editing")
    assert not production.move_check(orphan, "done")["allowed"]
    assert not production.move_check(_card(), "nowhere")["allowed"]


def test_review_approval_drop_needs_a_reviewer_role():
    card = _card(lane="editing", production_status="review_required")
    assert not production.move_check(card, "done", role="creator")["allowed"]
    out = production.move_check(card, "done", role="editor")
    assert out["allowed"] and out["kind"] == "review"
    plain = production.move_check(_card(lane="editing", production_status="recorded"), "done",
                                  role="admin")
    assert not plain["allowed"]


def test_recorded_status_places_card_in_editing():
    base = {"id": "i1", "script_state": "ready", "open_claims": 0, "due_date": None}
    out = production.place({**base, "production_status": "recorded"}, None)
    assert out["lane"] == "editing" and out["action"]["kind"] == "start"
    with_project = production.place({**base, "production_status": "changes_requested"},
                                    {"id": "p1", "stage": "planned", "clips": {}})
    assert with_project["lane"] == "editing"
    assert "Changes requested" in with_project["blockers"]
    assert with_project["action"]["href"] == "/production/p1"


def test_annotate_moves_never_offers_own_lane():
    cards = [_card(id="a"), _card(id="b", lane="script", action={"kind": "post"})]
    production.annotate_moves(cards, {"a": (2, 2)}, role="creator")
    assert "ready" not in cards[0]["moves"]
    assert cards[0]["moves"]["editing"]["allowed"] is True
    assert cards[0]["scenes"] == {"total": 2, "recorded": 2}
    assert cards[1]["moves"]["editing"]["allowed"] is False
    assert cards[0]["bulk"] == {"start_production": None,
                                "write_script": cards[0]["bulk"]["write_script"]}
    assert cards[1]["bulk"]["write_script"] is None


# -------------------------------------------------------------------- bulk

def test_bulk_check_matrix():
    assert production.bulk_check(_card(), "start_production") is None
    assert production.bulk_check(_card(project={"id": "p"}, action={"kind": "link"}),
                                 "start_production") == "Production already started."
    assert "script" in production.bulk_check(
        _card(lane="script", action={"kind": "post"}), "start_production")
    assert production.bulk_check(_card(lane="script", action={"kind": "post"}),
                                 "write_script") is None
    assert production.bulk_check(_card(lane="script", action={"kind": "busy"}),
                                 "write_script") == "Already writing."
    assert production.bulk_check(_card(), "write_script")
    assert production.bulk_check(_card(), "delete_everything") == "Unknown action."
    assert production.bulk_check(_card(project_only=True), "start_production")


class _Req:
    pass


def test_bulk_endpoint_skips_ineligible_and_caps_scripts(monkeypatch):
    cards = [_card(id=f"s{i}", lane="script", action={"kind": "post"}) for i in range(7)]
    cards += [_card(id="r1"), _card(id="f1", lane="fact_check", action={"kind": "link"})]
    board = {"cards": cards}
    monkeypatch.setattr(production, "current_user", lambda r: {"id": "u1", "role": "creator"})
    monkeypatch.setattr(production, "build_board", lambda u: board)
    monkeypatch.setattr(production, "audit", lambda *a, **k: None)
    written = []
    monkeypatch.setattr(ideas, "regenerate_idea", lambda i, r, p: written.append(i))
    out = production.production_bulk(_Req(), {
        "action": "write_script", "idea_ids": [c["id"] for c in cards] + ["missing"],
    })
    by_id = {r["id"]: r for r in out["results"]}
    assert written == ["s0", "s1", "s2", "s3", "s4"]
    assert not by_id["s5"]["ok"] and "At most 5" in by_id["s5"]["reason"]
    assert not by_id["r1"]["ok"] and "Already has a script" in by_id["r1"]["reason"]
    assert by_id["missing"]["reason"] == "Not on your production board."
    with pytest.raises(HTTPException):
        production.production_bulk(_Req(), {"action": "write_script", "idea_ids": []})
    with pytest.raises(HTTPException):
        production.production_bulk(_Req(), {"action": "nuke", "idea_ids": ["s0"]})


def test_bulk_start_uses_canonical_project_creation(monkeypatch):
    board = {"cards": [_card(id="r1"), _card(id="r2", project={"id": "p"},
                                             action={"kind": "link"})]}
    monkeypatch.setattr(production, "current_user", lambda r: {"id": "u1", "role": "creator"})
    monkeypatch.setattr(production, "build_board", lambda u: board)
    monkeypatch.setattr(production, "audit", lambda *a, **k: None)

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Conn(Cur):
        def cursor(self):
            return Cur()

    monkeypatch.setattr(production.db, "session", lambda: Conn())
    from app import projects

    monkeypatch.setattr(projects, "create_from_idea", lambda cur, user, i: (f"proj-{i}", False))
    out = production.production_bulk(_Req(), {"action": "start_production",
                                              "idea_ids": ["r1", "r2"]})
    assert out["results"][0] == {"id": "r1", "ok": True, "project_id": "proj-r1",
                                 "duplicate": False}
    assert out["results"][1]["ok"] is False


# ------------------------------------------------------ plan and checklist

def test_recording_plan_derives_scenes_shots_and_lists():
    plan = production.recording_plan(_idea())
    assert [s["beat"] for s in plan["scenes"]] == ["Cold open", "The five failures", "Payoff"]
    assert [s["start_seconds"] for s in plan["scenes"]] == [0, 20, 260]
    assert plan["planned_seconds"] == 290
    # A shot that is a beat's visual note belongs to that scene; others are "any".
    shots = {s["text"]: s["scene"] for s in plan["shots"]}
    assert shots["terminal close-up with the red error"] == 1
    assert shots["hands on keyboard from above"] is None
    assert plan["scenes"][0]["shots"][0]["text"].startswith("terminal")
    assert plan["scenes"][2]["shorts"] == ["The one-command fix"]
    assert [x["text"] for x in plan["broll"]] == ["code editor opening settings.py"]
    assert [x["text"] for x in plan["prep"]] == ["Reset the database before each failure"]
    assert plan["progress"] == {"done": 0, "total": 3 + 2 + 1 + 1 + 1 + 4,
                                "scenes_recorded": 0, "scenes_total": 3}
    gates = {g["id"]: g["ok"] for g in plan["gates"]}
    assert gates["script"] and gates["claims"] and not gates["recording"]


def test_checklist_ticks_are_read_back_and_keys_follow_content():
    plan = production.recording_plan(_idea())
    first = plan["scenes"][0]["key"]
    ticked = production.recording_plan(_idea(checklist={first: True, "free text": True}))
    assert ticked["scenes"][0]["recorded"] is True
    assert ticked["progress"]["scenes_recorded"] == 1
    # Rewriting the beat produces a fresh, unticked item.
    rewritten = _script()
    rewritten["narrative"][0]["narration"] = "A different opening line."
    again = production.recording_plan(_idea(script=rewritten, checklist={first: True}))
    assert again["scenes"][0]["recorded"] is False


def test_plan_reports_the_stored_script_marker_not_the_absent_idea_key():
    """The teleprompter plan must say "generating" while a script is written.

    `load_for_viewer` selects IDEA_COLUMNS only, which omit `script_state`, so
    the endpoint reads the marker itself. Deriving it from the body alone left
    a script mid-write reporting "none" and the teleprompter telling the creator
    there was nothing to read.
    """
    from types import SimpleNamespace

    from app import db

    token = "test-plan-marker"
    ids: dict[str, str] = {}
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (role) VALUES ('creator') RETURNING id")
                ids["user"] = str(cur.fetchone()[0])
                cur.execute("INSERT INTO creator_profiles (user_id) VALUES (%s) RETURNING id",
                            (ids["user"],))
                profile_id = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO creator_channels (profile_id, platform, channel_ref, "
                    "connection_method, verified_ownership, scopes, persona, strategy, "
                    "persona_version, strategy_version) VALUES "
                    "(%s,'youtube','ref','public_reference',false,%s,'{}'::jsonb,"
                    "'{}'::jsonb,1,1) RETURNING id",
                    (profile_id, []),
                )
                ids["channel"] = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO video_ideas (fingerprint, title, angle, audience, why_now, "
                    "hook, promise, status, current_version, script, script_state, "
                    "channel_id, owner_id, qualification) VALUES "
                    "(%s,'T','a','developers','why','h','p','approved',1,'{}'::jsonb,"
                    "'generating',%s,%s,%s::jsonb) RETURNING id",
                    (f"test-plan-{uuid.uuid4().hex[:8]}", ids["channel"], ids["user"],
                     json.dumps({"origin": "test"})),
                )
                ids["idea"] = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO jobs (kind, capability, payload, state) VALUES "
                    "('script_write.v2','API_RESEARCH',%s,'running') RETURNING id",
                    (json.dumps({"idea_id": ids["idea"], "user_id": ids["user"],
                                 "mode": "rewrite", "generation": 1}),),
                )
                ids["job"] = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO sessions (token, user_id, user_agent, ip, last_seen_at) "
                    "VALUES (%s, %s, '', '', now())",
                    (users.hash_token(token), ids["user"]),
                )
        # Committed, so the endpoint's own pooled reads see the row.
        request = SimpleNamespace(cookies={settings.session_cookie: token})
        plan = production.production_plan(ids["idea"], request)
        assert plan["script_state"] == "generating"
        assert plan["script_complete"] is False
        assert plan["script_parent_id"] == ids["job"]
        assert plan["script_job_id"] == ids["job"]
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                if ids.get("job"):
                    cur.execute("DELETE FROM jobs WHERE id = %s", (ids["job"],))
                if ids.get("idea"):
                    cur.execute("DELETE FROM video_ideas WHERE id = %s", (ids["idea"],))
                if ids.get("channel"):
                    cur.execute("DELETE FROM creator_channels WHERE id = %s",
                                (ids["channel"],))
                if ids.get("user"):
                    cur.execute("DELETE FROM sessions WHERE user_id = %s", (ids["user"],))
                    cur.execute("DELETE FROM creator_profiles WHERE user_id = %s",
                                (ids["user"],))
                    cur.execute("DELETE FROM users WHERE id = %s", (ids["user"],))


def test_studio_script_state_is_the_canonical_derivation():
    """A complete body is ready even if a stale marker still says generating.

    The research run can save a complete script body while the marker is still
    `generating`; the studio used the raw marker and disagreed with the plan.
    Both must use `scripts.script_state`.
    """
    from types import SimpleNamespace

    from app import db, script_studio, users
    from app.config import settings

    def beat(words):
        lines, remaining = [], words
        while remaining > 0:
            take = min(20, remaining)
            lines.append(" ".join(["word"] * take))
            remaining -= take
        return {"beat": "b", "visual": "v", "duration_seconds": 10,
                "narration": "\n".join(lines)}

    body = {"hook": "A hook", "narrative": [beat(40)] * 4}
    token = "test-studio-state"
    ids: dict[str, str] = {}
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (role) VALUES ('creator') RETURNING id")
                ids["user"] = str(cur.fetchone()[0])
                cur.execute("INSERT INTO creator_profiles (user_id) VALUES (%s) RETURNING id",
                            (ids["user"],))
                profile_id = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO creator_channels (profile_id, platform, channel_ref, "
                    "connection_method, verified_ownership, scopes, persona, strategy, "
                    "persona_version, strategy_version) VALUES "
                    "(%s,'youtube','ref','public_reference',false,%s,'{}'::jsonb,"
                    "'{}'::jsonb,1,1) RETURNING id",
                    (profile_id, []),
                )
                ids["channel"] = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO video_ideas (fingerprint, title, angle, audience, why_now, "
                    "hook, promise, status, current_version, script, script_state, "
                    "channel_id, owner_id, qualification) VALUES "
                    "(%s,'T','a','developers','why','h','p','approved',1,%s::jsonb,"
                    "'generating',%s,%s,%s::jsonb) RETURNING id",
                    (f"test-studio-state-{uuid.uuid4().hex[:8]}", json.dumps(body),
                     ids["channel"], ids["user"], json.dumps({"origin": "test"})),
                )
                ids["idea"] = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO sessions (token, user_id, user_agent, ip, last_seen_at) "
                    "VALUES (%s, %s, '', '', now())",
                    (users.hash_token(token), ids["user"]),
                )
        request = SimpleNamespace(cookies={settings.session_cookie: token})
        status = script_studio.studio_status(ids["idea"], request)
        assert status["script_state"] == "ready"
        assert status["script_parent_id"] is None
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                if ids.get("idea"):
                    cur.execute("DELETE FROM video_ideas WHERE id = %s", (ids["idea"],))
                if ids.get("channel"):
                    cur.execute("DELETE FROM creator_channels WHERE id = %s",
                                (ids["channel"],))
                if ids.get("user"):
                    cur.execute("DELETE FROM sessions WHERE user_id = %s", (ids["user"],))
                    cur.execute("DELETE FROM creator_profiles WHERE user_id = %s",
                                (ids["user"],))
                    cur.execute("DELETE FROM users WHERE id = %s", (ids["user"],))


def test_checklist_patch_validation():
    plan = production.recording_plan(_idea())
    key = plan["scenes"][1]["key"]
    assert production.checklist_patch(plan, {key: True}) == {key: True}
    for bad in (None, {}, [key], {key: "yes"}, {"scene:9:nope": True}):
        with pytest.raises(ValueError):
            production.checklist_patch(plan, bad)


def test_checklist_endpoint_merges_atomically(monkeypatch):
    idea = _idea()
    key = production.recording_plan(idea)["scenes"][0]["key"]
    executed = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            executed.append((sql, params))

    class Conn(Cur):
        def cursor(self):
            return Cur()

    monkeypatch.setattr(production, "_owned_idea", lambda r, i: ({"id": "u1"}, idea))
    monkeypatch.setattr(production.db, "session", lambda: Conn())
    monkeypatch.setattr(production, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ideas, "_invalidate_dashboard", lambda *a: None)
    monkeypatch.setattr(ideas, "get_idea", lambda i: _idea(checklist={key: True}))
    out = production.production_checklist(idea["id"], _Req(), {"set": {key: True}})
    sql, params = executed[0]
    assert "checklist = coalesce(checklist, '{}'::jsonb) || %s::jsonb" in sql
    assert json.loads(params[0]) == {key: True}
    assert out["scenes"][0]["recorded"] is True
    with pytest.raises(HTTPException) as exc:
        production.production_checklist(idea["id"], _Req(), {"set": {"bogus": True}})
    assert exc.value.status_code == 422


# ------------------------------------------------ package and outcome

def test_chapters_from_beats_and_youtube_rules():
    ch = production.chapters(_script()["narrative"])
    assert ch["text"].splitlines() == ["0:00 Cold open", "0:20 The five failures", "4:20 Payoff"]
    assert ch["valid"]
    short = production.chapters([{"beat": "A", "duration_seconds": 5}])
    assert not short["valid"] and len(short["problems"]) == 2


def test_tags_come_only_from_existing_words():
    tags = production.suggested_tags(_idea(), _script(), ["python"])
    assert tags[0] == "python"
    assert "django" in tags and "migrations" in tags
    assert not ({"and", "the", "each", "one"} & set(tags))
    words = set(" ".join([_idea()["title"]] + _script()["alternative_titles"]).lower().split())
    assert all(t in words or t == "python" for t in tags)


def test_export_package_gathers_everything_from_records():
    idea = _idea()
    doc = dossier.build(idea)
    pkg = production.export_package(
        idea, publishing={"title": idea["title"], "alternative_titles": ["Alt"],
                          "description": "desc", "format": "youtube_long", "ready": True},
        dossier=doc, project=None, publications=[], outcomes=[],
    )
    assert pkg["chapters"]["items"][0]["timecode"] == "0:00"
    assert pkg["thumbnail_concepts"] == ["the error and the fix command side by side"]
    assert pkg["shorts_candidates"][0]["title"] == "The one-command fix"
    assert pkg["claims"]["by_status"] == {"SUPPORTED": 1} and pkg["claims"]["open"] == []
    assert pkg["handoff"]["cut_order"] == ["Cold open", "The five failures", "Payoff"]
    assert pkg["can_record_outcome"] is False
    # the shoot, not just the edit: what to bring and what to check
    assert pkg["preparation"]["setup_checklist"] == list(production.SETUP_ITEMS)
    assert pkg["preparation"]["recording_prep"] == doc["preparation"]["recording_prep"]
    assert pkg["preparation"]["demo_requirements"] == (idea["script"].get("demo_requirements") or [])


PUBS = [{"id": "pub-1", "platform": "youtube_long", "url": "https://youtu.be/x"}]


def test_outcome_requires_a_real_publication_and_creator_numbers():
    with pytest.raises(ValueError, match="record the publication first"):
        production.validate_outcome({"views": 10}, [])
    with pytest.raises(ValueError, match="at least one"):
        production.validate_outcome({}, PUBS)
    with pytest.raises(ValueError):
        production.validate_outcome({"views": -1}, PUBS)
    with pytest.raises(ValueError):
        production.validate_outcome({"ctr_percent": 140}, PUBS)
    with pytest.raises(ValueError):
        production.validate_outcome({"views": "lots"}, PUBS)
    with pytest.raises(ValueError):
        production.validate_outcome({"views": 1, "publication_id": "other"}, PUBS)
    future = (datetime.datetime.now(datetime.timezone.utc)
              + datetime.timedelta(days=5)).isoformat()
    with pytest.raises(ValueError, match="future"):
        production.validate_outcome({"views": 1, "measured_at": future}, PUBS)
    entry = production.validate_outcome({"views": "1200", "notes": "  hook worked  "}, PUBS)
    assert entry["views"] == 1200 and entry["notes"] == "hook worked"
    # Blank metrics stay null: nothing is estimated.
    assert entry["likes"] is None and entry["ctr_percent"] is None
    assert entry["publication_id"] == "pub-1" and entry["platform"] == "youtube_long"


# -------------------------------------------------------------------- PDF

URDU_BEATS = [
    {"beat": "تعارف", "duration_seconds": 20,
     "narration": "السلام علیکم! آج ہم ایک درست پروجیکٹ کو پانچ بار توڑیں گے۔",
     "visual": "ٹرمینل میں سرخ رنگ کی غلطی کا پیغام"},
    {"beat": "پہلی غلطی: table already exists", "duration_seconds": 60,
     "narration": "پہلے ہم python manage.py migrate --fake چلائیں گے۔",
     "visual": "split screen"},
]


def _page_count(data: bytes) -> int:
    import re

    return len(re.findall(rb"/Type\s*/Page\b", data))


@pytest.mark.parametrize("narrative", [
    URDU_BEATS,
    _script()["narrative"],                     # mixed English + Urdu
    [{"beat": "Only English", "duration_seconds": 30, "narration": "Plain text.",
      "visual": "a desk"}],
    [],                                         # no beats at all
])
def test_pdf_renders_urdu_mixed_and_empty_without_exceptions(narrative):
    idea = _idea(script=_script(narrative), title="جینگو مائیگریشن کی پانچ غلطیاں")
    data = pdf.render(dossier.build(idea), records=[
        {"title": "Django docs", "source_url": "https://docs.djangoproject.com/"},
    ], claims=idea["claims"] + [
        {"text": "یہ غلطی سب سے عام ہے۔", "status": "UNSUPPORTED", "reason": "no ranking",
         "source_ids": ["e9"]},
    ])
    assert data[:5] == b"%PDF-"
    assert b"NotoNaskhArabic" in data
    # Cover + at least the brief, script, shots and fact-check pages.
    assert _page_count(data) >= 5


def test_pdf_still_renders_from_dossier_alone():
    data = pdf.render(dossier.build(_idea()))
    assert data[:5] == b"%PDF-"


def test_pdf_long_script_breaks_across_pages():
    long_beats = [{"beat": f"Beat {i}", "duration_seconds": 30,
                   "narration": ("This sentence repeats to fill the page. " * 40),
                   "visual": "wide shot"} for i in range(8)]
    data = pdf.render(dossier.build(_idea(script=_script(long_beats))))
    assert _page_count(data) >= 9


def test_direction_and_shot_matching_helpers():
    assert pdf.is_rtl("میں نے Django")
    assert not pdf.is_rtl("Django میں")
    assert not pdf.is_rtl("123 ...")
    assert pdf.timecode(0) == "0:00" and pdf.timecode(3725) == "1:02:05"
    beats = _script()["narrative"]
    assert pdf.match_shot_to_beat("Terminal close-up with the red error.", beats) == 0
    assert pdf.match_shot_to_beat("a drone shot", beats) is None


def test_bold_text_mode_never_leaks(monkeypatch):
    """Faux bold must be scoped to a q/Q graphics state: fpdf2 writes the text
    render mode into the stream without resetting it."""
    doc = pdf.DossierPDF("t", 1)
    pdf._setup(doc)
    doc.add_page()
    with contextlib.ExitStack():
        pdf._mc(doc, "Heading", bold=True)
    pdf._mc(doc, "Body")
    assert doc.text_mode == pdf.TextMode.FILL
    stream = doc.pages[1].contents.decode("latin-1") if isinstance(
        doc.pages[1].contents, (bytes, bytearray)) else str(doc.pages[1].contents)
    if "Tr" in stream:
        before = stream[: stream.index("Tr")]
        assert before.rfind("q") > before.rfind("Q")


def test_export_package_reports_a_missing_treatment(monkeypatch):
    """A package is not complete without its treatment; the gap is named."""
    from app import storytelling

    monkeypatch.setattr(storytelling, "treatment_version", lambda *_a, **_k: None)
    pkg = production.export_package(
        _idea(), publishing={"title": "t", "alternative_titles": ["a", "b"],
                             "description": "d", "format": "youtube_long", "ready": True},
        dossier=dossier.build(_idea()), project=None, publications=[], outcomes=[],
    )
    assert pkg["treatment"]["present"] is False
    assert "treatment" in pkg["missing"]
    assert pkg["complete"] is False


def test_export_package_is_complete_with_a_real_treatment(monkeypatch):
    from app import storytelling

    row = {"id": "tr1", "version": 1, "fallback": False, "source": "model",
           "payload": {
               "premise": "a premise", "viewer_promise": "a promise", "tone": "warm",
               "humor_beats": ["a beat"], "twist_beat": "the twist",
               "title_options": [{"title": "T", "thumbnail": "Th", "curiosity": "C"}],
           }}
    monkeypatch.setattr(storytelling, "treatment_version", lambda *_a, **_k: row)
    pkg = production.export_package(
        _idea(), publishing={"title": "t", "alternative_titles": ["a", "b"],
                             "description": "d", "format": "youtube_long", "ready": True},
        dossier=dossier.build(_idea()), project=None, publications=[], outcomes=[],
    )
    assert pkg["treatment"]["present"] is True
    assert pkg["treatment"]["fallback"] is False
    assert pkg["treatment"]["creative_direction"]["humor_beats"] == ["a beat"]
    assert pkg["complete"] is True and pkg["missing"] == []


def test_a_fallback_treatment_is_named_not_counted_complete(monkeypatch):
    from app import storytelling

    row = {"id": "tr1", "version": 1, "fallback": True, "source": "derived_structure",
           "payload": {}}
    monkeypatch.setattr(storytelling, "treatment_version", lambda *_a, **_k: row)
    pkg = production.export_package(
        _idea(), publishing={"title": "t", "alternative_titles": ["a", "b"],
                             "description": "d", "format": "youtube_long", "ready": True},
        dossier=dossier.build(_idea()), project=None, publications=[], outcomes=[],
    )
    assert "treatment_fallback" in pkg["missing"] and pkg["complete"] is False
