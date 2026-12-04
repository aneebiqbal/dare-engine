"""Channel profile questionnaire, strategy intelligence, review and health
(api/app/channel_profile.py) and its stage in the channel audit job."""
import datetime
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import channel_context as cc  # noqa: E402
from app import channel_profile as cp  # noqa: E402

NOW = datetime.datetime(2026, 12, 3, 12, 0, tzinfo=datetime.timezone.utc)
BP_DESCRIPTION = (
    "Welcome to Breakthrough Pulse!\n\nYour one-stop destination for powerful quotes.\n\n"
    "\U0001f3ac Short Films & Animations – Unique stories that spark imagination.\n"
    "\U0001f602 Funny Clips – Relatable humor and viral moments.\n"
    "\U0001f4ac Quotes That Hit Hard – Motivation, wisdom, and deep thoughts.\n")
ANSWERS = {"interests": ["DaVinci Resolve", "Color Grade"], "expertise": ["experienced"],
           "content": ["tutorials", "stories"], "recording": ["screen", "voice"],
           "time": ["2to5"], "languages": ["en"], "goals": ["teach"],
           "audience": ["intermediate"], "length": ["short"], "cadence": ["twice"],
           "tone": ["calm"], "avoid": ["face", "Brand deals"]}


def _intel(**over):
    base = {
        "answers": dict(ANSWERS),
        "public": {"display_name": "BP", "description": BP_DESCRIPTION, "niches": []},
        "videos": [{"title": "Color grading in DaVinci Resolve for beginners", "url": "v1",
                    "relative_to_median": 2.5}],
        "ideas": [{"id": "i1", "title": "I color grade a clip in DaVinci Resolve", "status": "candidate",
                   "production_status": "idea", "script_state": "none",
                   "updated_at": "2026-11-20T00:00:00+00:00"}],
        "interests": [{"id": "t1", "label": "DaVinci Resolve", "status": "active",
                       "last_researched_at": None},
                      {"id": "t2", "label": "NitroSense RTX 4050 laptop fan", "status": "active",
                       "last_researched_at": "2026-12-01T00:00:00+00:00"}],
        "demand": [{"id": "d1", "provider": "youtube", "subject": "How to color grade in DaVinci Resolve?",
                    "question": "How to color grade in DaVinci Resolve?",
                    "retrieved_at": "2026-12-02T00:00:00+00:00"},
                   {"id": "d2", "provider": "reddit", "subject": "Color grade looks muddy",
                    "question": "Why does my color grade look muddy?",
                    "retrieved_at": "2026-12-01T00:00:00+00:00"},
                   {"id": "d3", "provider": "youtube", "subject": "Top 5 saree colours",
                    "question": None, "retrieved_at": "2026-12-01T00:00:00+00:00"}],
        "evidence": {"count": 40, "titles": ["DaVinci Resolve color page tips"],
                     "newest_at": "2026-12-02T00:00:00+00:00"},
        "competitors": [],
        "runs": {"total": 3, "finished": 2, "last_finished_at": "2026-12-02T00:00:00+00:00"},
        "previous": {"approved": None, "draft": None},
        "partial": [],
    }
    base.update(over)
    return base


# --- questionnaire ----------------------------------------------------------------

def test_description_subjects_and_seeds_come_from_the_channel():
    assert cp.description_subjects(BP_DESCRIPTION) == [
        "Short Films & Animations", "Funny Clips", "Quotes That Hit Hard"]
    seeds = cp.interest_seeds({"interest_labels": ["DaVinci Resolve"], "description": BP_DESCRIPTION})
    assert [s["label"] for s in seeds][:2] == ["DaVinci Resolve", "Short Films & Animations"]
    assert seeds[0]["from"] == "your research topics"
    assert seeds[1]["from"] == "your public channel description"


def test_follow_ups_appear_only_after_the_answer_they_build_on():
    first = [q["id"] for q in cp.questions({})]
    assert first == ["interests", "expertise", "content", "recording", "time", "languages",
                     "goals", "tone", "avoid"]
    assert len(first) * cp.SECONDS_PER_QUESTION <= 180
    ids = [q["id"] for q in cp.questions(ANSWERS)]
    for qid in ("firsthand", "audience", "visuals", "screen_subjects", "length", "cadence"):
        assert qid in ids
    assert "learning_style" not in ids and "monetise" not in ids and "language_strategy" not in ids
    more = cp.questions({**ANSWERS, "expertise": ["learning"], "languages": ["en", "ur"],
                         "goals": ["income"], "recording": ["camera"]})
    more_ids = [q["id"] for q in more]
    assert {"learning_style", "language_strategy", "monetise"} <= set(more_ids)
    assert "firsthand" not in more_ids and "visuals" not in more_ids
    # The whole adaptive questionnaire stays within three minutes.
    assert len(more) * cp.SECONDS_PER_QUESTION <= 180


def test_options_follow_earlier_answers():
    by_id = {q["id"]: q for q in cp.questions({**ANSWERS, "time": ["lt2"]})}
    assert [o["id"] for o in by_id["length"]["options"]] == ["shorts", "short"]
    assert [o["id"] for o in by_id["cadence"]["options"]] == ["monthly", "fortnightly"]
    assert by_id["firsthand"]["options"][0]["label"] == "DaVinci Resolve"
    assert by_id["audience"]["options"][0]["id"] == "pros"
    tones = {q["id"]: q for q in cp.questions({**ANSWERS, "content": ["compilations"]})}["tone"]
    assert "inspirational" in [o["id"] for o in tones["options"]]
    assert all(q["allow_custom"] for q in cp.questions(ANSWERS))


def test_progress_needs_the_required_answers_and_counts_skips():
    qs = cp.questions({"interests": ["x"]})
    prog = cp.progress(qs, {"interests": ["x"]}, ["expertise"])
    assert prog["answered"] == 2 and not prog["ready"]
    assert set(prog["missing_required"]) == {"content", "recording", "time"}
    assert cp.progress(cp.questions(ANSWERS), ANSWERS, [])["ready"]


def test_answers_become_persona_keys_research_prompts_read():
    persona = cp.persona_from_answers(ANSWERS, {"differentiation": "kept"})
    assert persona["differentiation"] == "kept"
    assert isinstance(persona["audience"]["value"], str)        # concatenated as text
    assert isinstance(persona["avoid_topics"]["value"], list)   # merged as a list
    assert persona["avoid_topics"]["provenance"] == "USER_SUPPLIED"   # "Brand deals" is custom
    assert persona["production_capabilities"]["provenance"] == "USER_SELECTED"
    assert persona["equipment"]["value"].startswith("Can record: Screen recording, Voice-over only")
    assert "Cannot: on camera" in persona["equipment"]["value"]
    fields, _ = cc.persona_fields(persona, {})
    assert fields["production"]["provenance"] == "creator_answer"
    assert "equipment" in cc.BRIEF_ORDER and "production" in cc.BRIEF_ORDER


def test_without_audit_context_questionnaire_behavior_is_unchanged():
    first = [q["id"] for q in cp.questions({})]
    assert first == [q["id"] for q in cp.questions({}, audit_context={}, audit_intel={})]
    assert cp.audit_gap_targets(None, None, {}) == []


def test_audit_gaps_inject_audience_and_competitor_questions():
    context = {
        "unknown": ["audience", "equipment"],
        "fields": {"niche": {"value": None}, "audience": {"value": None}},
    }
    intel = {"competitors": []}
    targets = cp.audit_gap_targets(context, intel, {})
    assert {t["qid"] for t in targets} >= {"audience", "recording", "competitor_focus"}
    qs = cp.questions({}, seeds=[], audit_context=context, audit_intel=intel)
    ids = [q["id"] for q in qs]
    assert ids.index("audience") < ids.index("expertise")
    assert "competitor_focus" in ids
    assert qs[ids.index("audience")]["source"] == "audit_context"
    assert len(qs) * cp.SECONDS_PER_QUESTION <= 180


def test_answered_audit_gaps_are_not_re_asked():
    context = {
        "unknown": ["audience"],
        "fields": {"audience": {"value": None}},
    }
    intel = {"competitors": []}
    answered = {"expertise": ["experienced"], "audience": ["beginners"],
                "competitor_focus": ["unsure"]}
    assert "audience" not in {t["qid"] for t in cp.audit_gap_targets(context, intel, answered)}
    assert "competitor_focus" not in {t["qid"] for t in cp.audit_gap_targets(context, intel, answered)}
    qs = cp.questions(answered, seeds=[], audit_context=context, audit_intel=intel)
    assert sum(1 for q in qs if q["id"] == "audience") == 1
    assert "competitor_focus" not in [q["id"] for q in qs]


def test_model_follow_ups_are_filtered_and_capped():
    raw = {"questions": [
        {"prompt": "Which DaVinci page do you use most?", "options": ["Color", "Fusion"]},
        {"prompt": "short", "options": ["a", "b"]},
        {"prompt": "What retention rate do your videos get?", "options": ["a", "b"]},
        {"prompt": "Which grading style do you prefer?", "options": ["Film", "Clean"]},
        {"prompt": "A third valid question here?", "options": ["a", "b"]}]}
    out = cp.shape_followups(raw)
    assert [q["prompt"] for q in out] == ["Which DaVinci page do you use most?",
                                          "Which grading style do you prefer?"]
    assert cp.shape_followups({"answer": "SIMULATED"}) == []
    qs = cp.questions(ANSWERS, model_questions=out)
    assert qs[-1]["source"] == "model_inference" and qs[-1]["group"] == "model"


# --- the strategy -------------------------------------------------------------------

def _all_items(strategy):
    for section in strategy["sections"].values():
        yield section
        yield from section["items"]


def test_every_item_carries_basis_and_an_uncertainty_level():
    s = cp.build_strategy(_intel(), now=NOW)
    assert set(s["sections"]) == set(cp.SECTION_KEYS)
    for item in _all_items(s):
        assert item["uncertainty"] in cp.UNCERTAINTY
        assert item.get("basis") is not None
    for section in s["sections"].values():
        for item in section["items"]:
            assert item["basis"], item["label"]
            assert all(b["kind"] in ("answer", "edit", "video", "demand", "evidence", "competitor",
                                     "idea", "research", "channel", "model") for b in item["basis"])


def test_pillars_rank_by_stored_support_and_constraints_follow_capabilities():
    s = cp.build_strategy(_intel(), now=NOW)
    pillars = s["sections"]["content_pillars"]["items"]
    assert pillars[0]["label"] in ("DaVinci Resolve", "Color Grade")
    assert pillars[0]["support"]["demand"] >= 1 and pillars[0]["uncertainty"] == "low"
    suggested = [p for p in pillars if p.get("role") == "suggested"]
    assert {p["label"] for p in suggested} == {"Short Films & Animations", "Funny Clips",
                                               "Quotes That Hit Hard"}
    assert all(p["uncertainty"] == "high" and p["provenance"] == "youtube_public" for p in suggested)
    formats = {f["label"]: f for f in s["sections"]["formats"]["items"]}
    assert formats["Tutorials and how-tos"]["feasible"] is True
    assert formats["Stories, sketches and short films"]["feasible"] is False
    constraints = [c["label"] for c in s["sections"]["production_constraints"]["items"]]
    assert any("not producible" in c for c in constraints)
    # 2-5 h/week at ~3 h per 3-8 minute video cannot sustain twice a week.
    assert any("needs more time than you have" in c for c in constraints)
    kinds = {n["kind"] for n in s["notes"]}
    assert kinds == {"direction_mismatch", "research_off_strategy"}
    off = next(n for n in s["notes"] if n["kind"] == "research_off_strategy")
    assert off["interest_ids"] == ["t2"]


def test_topics_come_from_matching_audience_questions_and_never_invent_data():
    s = cp.build_strategy(_intel(), now=NOW)
    topics = s["sections"]["initial_topics"]["items"]
    labels = [t["label"] for t in topics]
    assert "How to color grade in DaVinci Resolve?" in labels
    demand_topic = topics[labels.index("How to color grade in DaVinci Resolve?")]
    assert demand_topic["uncertainty"] == "medium"          # inferred match, not stated
    assert all("saree" not in t["label"].lower() for t in topics)
    assert any(u["what"] == "off_subject_questions" for u in s["unavailable"])
    empty = cp.build_strategy(_intel(videos=[], competitors=[], demand=[]), now=NOW)
    missing = {u["what"] for u in empty["unavailable"]}
    assert {"videos", "competitors"} <= missing
    assert empty["sections"]["strengths"]["items"][0]["label"] == "Experienced hobbyist"


def test_model_items_are_never_low_and_cite_real_rows():
    intel = _intel()
    keys = cp.citation_index(intel)
    model = {"positioning_summary": "Calm DaVinci Resolve grading for people who know the basics.",
             "topics": [{"label": "Fix a muddy grade", "based_on": ["demand.2", "bogus"]}],
             "gaps": [{"text": "No pillar for Fusion", "based_on": []}],
             "avoid": [], "strategy": {"creative_approach": [{"text": "Before/after splits",
                                                              "based_on": ["answer.tone"]}],
                                       "audience_segments": []}}
    s = cp.build_strategy(intel, model, now=NOW)
    pos = s["sections"]["positioning"]
    assert pos["provenance"] == "model_inference" and pos["uncertainty"] == "medium"
    assert pos["alternative"]                                  # the deterministic one is kept
    topic = next(t for t in s["sections"]["initial_topics"]["items"] if t["label"] == "Fix a muddy grade")
    assert topic["uncertainty"] == "medium" and topic["basis"][0] == keys["demand.2"]
    gap = next(o for o in s["sections"]["research_opportunities"]["items"]
               if o["label"] == "No pillar for Fusion")
    assert gap["uncertainty"] == "high"                        # cites nothing real
    for item in _all_items(s):
        if item.get("provenance") == "model_inference":
            assert item["uncertainty"] != "low"


def test_shape_model_extras_filters_analytics_and_unknown_keys():
    out = cp.shape_model_extras({"creative_approach": [
        {"text": "Raise retention with jump cuts", "based_on": ["answer.tone"]},
        {"text": "Split-screen before and after", "based_on": ["answer.tone", "made.up"]}],
        "audience_segments": [{"name": "Editors on laptops", "need": "speed", "based_on": ["demand.1"]}]},
        ["answer.tone", "demand.1"])
    assert [c["text"] for c in out["creative_approach"]] == ["Split-screen before and after"]
    assert out["creative_approach"][0]["based_on"] == ["answer.tone"]
    assert out["audience_segments"][0]["based_on"] == ["demand.1"]


# --- incremental refresh ---------------------------------------------------------------

def test_refresh_sends_only_what_changed_plus_a_summary():
    intel = _intel()
    first = cp.model_request(intel)
    assert cp.STRATEGY_MARKER in first["prompt"] and first["delta_counts"]["first"] is True
    assert "Deterministic draft built from the answers" in first["prompt"]
    assert cp.model_request(intel)["prompt"] == first["prompt"]      # stable for re-attach
    approved = cp.build_strategy(intel, now=NOW)
    later = _intel(answers={**ANSWERS, "time": ["5to10"]},
                   demand=intel["demand"] + [{"id": "d9", "provider": "youtube",
                                              "subject": "Resolve 21 crash on export",
                                              "question": "Why does Resolve 21 crash on export?",
                                              "retrieved_at": "2026-12-03T00:00:00+00:00"}])
    later["previous"] = {"approved": {"version": 1, "inputs": cp.fingerprints(intel),
                                      "summary": cp.strategy_summary(approved)}, "draft": None}
    req = cp.model_request(later)
    prompt = req["prompt"]
    assert "Current strategy (compact summary)" in prompt and "Positioning:" in prompt
    assert "[answer.time] time: 5 to 10 hours a week" in prompt
    assert "Why does Resolve 21 crash on export?" in prompt
    # Unchanged answers and old audience questions are NOT sent again.
    assert "answer.interests]" not in prompt and "Why does my color grade look muddy" not in prompt
    assert req["delta_counts"]["answers_changed"] == 1 and req["delta_counts"]["new_demand"] == 1
    assert len(prompt) < 6000


# --- proposals: diff, store, edit, approve --------------------------------------------

def test_diff_compares_labels_not_counts():
    a = cp.build_strategy(_intel(), now=NOW)
    b = json.loads(json.dumps(a))
    b["sections"]["content_pillars"]["items"][0]["detail"] = "999 research results"
    assert cp.diff_strategies(a, b)["changes"] == []
    c = cp.build_strategy(_intel(answers={**ANSWERS, "interests": ["DaVinci Resolve", "Fusion VFX"]}),
                          now=NOW)
    diff = cp.diff_strategies(a, c)
    pillars = next(x for x in diff["changes"] if x["key"] == "content_pillars")
    assert pillars["added"] == ["Fusion VFX"] and "Color Grade" in pillars["removed"]
    assert cp.diff_strategies(None, a)["first"] is True


class _Store:
    """An in-memory channel_strategy_proposals that answers the statements
    store_proposal / edit_section / approve issue."""

    def __init__(self):
        self.rows, self.sql, self._next, self._all = [], [], None, []
        self.legacy = []

    @property
    def rowcount(self):
        return 1

    def execute(self, sql, params=()):
        self.sql.append(sql)
        self._next, self._all = None, []
        if "pg_advisory_xact_lock" in sql:
            return
        if sql.startswith("SELECT id, version, status") or (
                "FROM channel_strategy_proposals WHERE channel_id" in sql and "FOR UPDATE" in sql):
            self._all = [(r["id"], r["version"], r["status"], r["source"], r["strategy"], r["diff"],
                          r["base_version"], r["inputs"], None, None, r.get("approved_at"))
                         for r in self.rows if r["status"] in ("approved", "draft")]
        elif sql.startswith("SELECT coalesce(max(version)"):
            self._next = (max([r["version"] for r in self.rows] or [0]),)
        elif sql.startswith("INSERT INTO channel_strategy_proposals"):
            rid = f"p{len(self.rows) + 1}"
            if "persona_id" in sql:
                version, source = params[2], params[3]
                strategy, diff = params[4], params[5]
                base_version, inputs = params[6], params[7]
            else:
                version, source = params[1], params[2]
                strategy, diff = params[3], params[4]
                base_version, inputs = params[5], params[6]
            self.rows.append({"id": rid, "version": version, "status": "draft", "source": source,
                              "strategy": json.loads(strategy), "diff": json.loads(diff),
                              "base_version": base_version, "inputs": json.loads(inputs)})
            self._next = (rid,)
        elif "SET status = 'superseded'" in sql or "SET status = 'discarded'" in sql:
            status = "superseded" if "superseded" in sql else "discarded"
            self._row(params[-1])["status"] = status
        elif "SET status = 'approved'" in sql:
            row = self._row(params[-1])
            row.update(status="approved", approved_at="2026-12-03T12:00:00+00:00")
            self._next = (row["approved_at"],)
        elif sql.startswith("UPDATE channel_strategy_proposals SET inputs"):
            self._row(params[-1])["inputs"] = json.loads(params[0])
        elif sql.startswith("UPDATE channel_strategy_proposals SET strategy"):
            row = self._row(params[-1])
            row["strategy"], row["diff"] = json.loads(params[0]), json.loads(params[1])

    def _row(self, rid):
        return next(r for r in self.rows if r["id"] == rid)

    def fetchone(self):
        return self._next

    def fetchall(self):
        return self._all

    def by_status(self, status):
        return [r for r in self.rows if r["status"] == status]

    # db.session() / conn.cursor()
    def session(self):
        import contextlib

        @contextlib.contextmanager
        def cm():
            yield self
        return cm()

    def cursor(self):
        return self.session()


def test_a_refresh_never_replaces_the_approved_strategy(monkeypatch):
    from app import creators

    store = _Store()
    monkeypatch.setattr(cp, "db", store)
    monkeypatch.setattr(cp, "_proposal_persona_id", lambda cid, cur: None)
    monkeypatch.setattr(creators, "_save_version",
                        lambda cur, cid, kind, payload, uid: store.legacy.append((kind, payload)) or 1)
    monkeypatch.setattr(cc, "refresh_plan_fields", lambda *a, **k: 1)
    monkeypatch.setattr(cp, "strategy_view", lambda u, c: {"rows": store.rows})
    intel = _intel()
    s1 = cp.build_strategy(intel, now=NOW)
    out = cp.store_proposal(store, "c1", "u1", s1, cp.fingerprints(intel))
    assert out["stored"] and out["version"] == 1 and store.by_status("draft")
    # The same strategy again: no new draft, only the fingerprints move on.
    again = cp.store_proposal(store, "c1", "u1", cp.build_strategy(intel, now=NOW),
                              {"answers": {}, "marker": 1})
    assert again == {"stored": False, "reason": "unchanged", "version": 1, "status": "draft"}
    assert store.rows[0]["inputs"]["marker"] == 1
    cp.approve("u1", "c1", "p1")
    assert store.rows[0]["status"] == "approved"
    kind, legacy = store.legacy[-1]
    assert kind == "strategy" and legacy["pillars"] and legacy["scenario_source"] == "approved_strategy"
    assert legacy["content_pillars"] == legacy["pillars"]
    assert "Short Films & Animations" not in legacy["pillars"]   # a suggestion is not a pillar
    # The creator edits a section: a draft is started; the approved row is untouched.
    cp.edit_section("u1", "c1", "positioning", "Grading lessons for laptop editors.")
    draft = store.by_status("draft")[0]
    assert store.rows[0]["strategy"] == s1 or store.rows[0]["status"] == "approved"
    assert draft["source"] == "creator_edit" and draft["diff"]["changed_sections"] == ["positioning"]
    assert draft["strategy"]["sections"]["positioning"]["edited"] is True
    # A refresh with changed answers: a NEW draft beside the approved one, the
    # creator's edit carried forward, the old draft superseded.
    later = _intel(answers={**ANSWERS, "interests": ["DaVinci Resolve", "Fusion VFX"]})
    out = cp.store_proposal(store, "c1", "u1", cp.build_strategy(later, now=NOW),
                            cp.fingerprints(later))
    assert out["stored"] and out["carried_edits"] == ["positioning"]
    assert [r["status"] for r in store.rows] == ["approved", "superseded", "draft"]
    newest = store.rows[-1]
    assert newest["base_version"] == 1
    assert "content_pillars" in newest["diff"]["changed_sections"]
    assert newest["strategy"]["sections"]["positioning"]["value"] == "Grading lessons for laptop editors."
    # Approving it supersedes the old approved strategy (kept, not deleted).
    cp.approve("u1", "c1")
    assert [r["status"] for r in store.rows] == ["superseded", "superseded", "approved"]
    with pytest.raises(Exception):
        cp.approve("u1", "c1")                     # no open draft any more


def test_edit_section_validates_shape(monkeypatch):
    with pytest.raises(Exception):
        cp._edited_section("positioning", ["a list"], None)
    sec = cp._edited_section("content_pillars", ["Color Grade", {"label": "Fusion", "detail": "new"}],
                             {"items": [{"label": "Color Grade", "basis": [{"kind": "demand"}],
                                         "uncertainty": "medium", "provenance": "research"}]})
    assert sec["items"][0]["basis"] == [{"kind": "demand"}]      # unchanged item keeps its basis
    assert sec["items"][1]["uncertainty"] == "low" and sec["items"][1]["basis"][0]["kind"] == "edit"


# --- the audit job stage ---------------------------------------------------------------

class _AuditStore:
    def __init__(self, state):
        self.state, self.finished = state, []

    def load(self, channel_id):
        return json.loads(json.dumps(self.state))

    def store(self, channel_id, state, expect_job=None):
        if expect_job and (self.state.get("job_id") != expect_job
                           or self.state.get("state") in cc.AUDIT_FINAL):
            return False
        self.state = json.loads(json.dumps(state))
        return True

    def finish(self, user_id, channel_id, job_id, doc, final, proposal=None):
        self.finished.append({"doc": doc, "proposal": proposal})
        self.state = json.loads(json.dumps({**final, "version": len(self.finished)}))
        return len(self.finished)

    def cancelled(self, channel_id, job_id):
        return self.state.get("cancel_requested") is True or self.state.get("job_id") != job_id


def _job_env(monkeypatch, **state_over):
    state = {"state": "queued", "job_id": "j1", "trigger": "strategy", "checkpoint": {},
             "strategy": {"wanted": True},
             "deadline_at": (cc._now() + datetime.timedelta(minutes=20)).isoformat(), **state_over}
    store = _AuditStore(state)
    monkeypatch.setattr(cc, "_load_audit", store.load)
    monkeypatch.setattr(cc, "_store_audit", store.store)
    monkeypatch.setattr(cc, "_finish_audit", store.finish)
    monkeypatch.setattr(cc, "_cancel_requested", store.cancelled)
    row = {"id": "c1", "persona": {}, "strategy": {}, "context": {},
           "connection_method": "manual", "resolved_id": None}
    monkeypatch.setattr(cc, "_channel_row", lambda u, c: row)
    monkeypatch.setattr(cc, "research_facts", lambda c: {})
    monkeypatch.setattr(cc, "sync_memory", lambda c: 0)
    monkeypatch.setattr(cc, "load_memory", lambda c: [])
    from app import channel_research

    monkeypatch.setattr(channel_research, "suggest_topics", lambda c, limit=6: [])
    reads = {"intel": 0}

    def gather(channel_id, row, facts=None, budget=None):
        reads["intel"] += 1
        return _intel()
    monkeypatch.setattr(cp, "gather_intel", gather)
    return store, reads


def test_strategy_stage_checkpoints_sends_one_incremental_call_and_saves_a_draft(monkeypatch):
    store, reads = _job_env(monkeypatch)
    calls = []

    def model(user, fields, unavailable, **kw):
        calls.append(kw)
        return {"status": "ok", "detail": None, "output": {
            "positioning_summary": "Calm grading lessons.", "gaps": [], "avoid": [], "topics": [],
            "strategy": {"creative_approach": [], "audience_segments": []}}}
    monkeypatch.setattr(cc, "model_insights", model)
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert reads["intel"] == 1 and len(calls) == 1
    assert cp.STRATEGY_MARKER in calls[0]["request"]["prompt"] and calls[0]["durable"] is True
    proposal = store.finished[0]["proposal"]
    assert proposal["strategy"]["sections"]["positioning"]["value"] == "Calm grading lessons."
    assert proposal["inputs"]["demand"] == ["d1", "d2", "d3"]
    assert store.state["state"] == "done" and store.state["strategy"]["delta"]["first"] is True
    assert "checkpoint" not in store.state


def test_strategy_stage_parks_resumes_cancels_and_honours_the_deadline(monkeypatch):
    store, reads = _job_env(monkeypatch)
    prompts = []
    monkeypatch.setattr(cc, "model_insights", lambda user, fields, unavailable, **kw:
                        prompts.append(kw["request"]["prompt"]) or {"status": "pending", "output": {}})
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "park"
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "park"
    assert reads["intel"] == 1 and len(set(prompts)) == 1      # same checkpoint, same device job
    # Cancelled while parked: nothing is saved.
    store.state["cancel_requested"] = True
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert store.state["state"] == "cancelled" and not store.finished
    # Past the job's deadline: no model call; the deterministic strategy is saved.
    past = (cc._now() - datetime.timedelta(minutes=1)).isoformat()
    store, _ = _job_env(monkeypatch, deadline_at=past)
    monkeypatch.setattr(cc, "model_insights", lambda *a, **k: pytest.fail("no call past deadline"))
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert store.state["model"] == "timed_out"
    saved = store.finished[0]["proposal"]["strategy"]
    assert saved["model"]["used"] is False and saved["sections"]["content_pillars"]["items"]


def test_audits_without_a_questionnaire_are_unchanged(monkeypatch):
    store, reads = _job_env(monkeypatch, strategy={"wanted": False}, trigger="daily")
    monkeypatch.setattr(cc, "model_insights", lambda user, fields, unavailable, **kw:
                        {"status": "ok", "detail": None, "output": {"gaps": [], "avoid": [],
                                                                    "topics": [],
                                                                    "positioning_summary": "x"}}
                        if "request" not in kw else pytest.fail("no strategy request"))
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert reads["intel"] == 0 and store.finished[0]["proposal"] is None


def test_youtube_is_not_spent_on_a_strategy_refresh_and_public_facts_carry_forward():
    row = {"connection_method": "public_reference", "resolved_id": "UC1"}
    assert cc._youtube_block(row, "strategy", 0)["status"] == "reused"
    previous = {"fields": {"recent_uploads": cc.field("Latest uploads", ["a"], "youtube_public",
                                                      source="x")}}
    doc = cc.build_document(persona={}, strategy={}, youtube={"status": "reused"}, research={},
                            model={"status": "ok", "output": {}}, previous=previous)
    assert doc["fields"]["recent_uploads"]["provenance"] == "youtube_public"


# --- health -----------------------------------------------------------------------------

def test_health_is_counts_and_ages_with_actionable_recommendations():
    intel = _intel()
    intel["ideas"] += [
        {"id": f"a{n}", "title": f"Approved idea {n}", "status": "approved",
         "production_status": "approved", "script_state": "none",
         "updated_at": "2026-11-01T00:00:00+00:00"} for n in range(6)]
    strategy = cp.build_strategy(intel, now=NOW)
    data = {**intel, "approved": {"version": 1, "strategy": strategy,
                                  "approved_at": "2026-11-30T00:00:00+00:00"},
            "draft": None, "answers": {"answers": ANSWERS, "skipped": [],
                                       "completed_at": "2026-11-30T00:00:00+00:00"},
            "audit": {"state": "done"}}
    h = cp.compute_health(data, now=NOW)
    assert h["strategy"]["state"] == "approved" and h["strategy"]["approved_age_days"] == 3.5
    assert h["strategy"]["sections_filled"] <= h["strategy"]["sections_total"]
    stages = {s["id"]: s for s in h["pipeline"]["stages"]}
    assert stages["review"]["count"] == 1 and stages["script"]["count"] == 6
    assert stages["script"]["stuck"] == 6 and h["pipeline"]["bottleneck"] == "script"
    assert h["audience"]["signals"] == 3 and h["audience"]["newest_age_days"] == 1.5
    assert h["research"]["freshness"] == "fresh"
    kinds = [r["action"]["kind"] for r in h["recommendations"]]
    assert "pause_topics" in kinds and "open_production" in kinds
    pause = next(r for r in h["recommendations"] if r["action"]["kind"] == "pause_topics")
    assert pause["action"]["interest_ids"] == ["t2"]
    # Off-strategy topics are paused, never recommended for research.
    assert all(r["action"].get("interest_id") != "t2" for r in h["recommendations"])
    # Off-subject audience questions are not "open questions" of this strategy.
    assert all("saree" not in q["text"].lower() for q in h["coverage"]["open_questions"])
    known = {"open_strategy", "open_questionnaire", "generate_strategy", "review_draft",
             "pause_topics", "add_topic", "research_topic", "research_all", "open_ideas",
             "open_production", "open_topics"}
    assert set(kinds) <= known


def test_health_without_a_strategy_asks_for_the_questionnaire_first():
    h = cp.compute_health({"answers": {"answers": {}, "skipped": []}, "ideas": [], "demand": [],
                           "interests": [], "runs": {}, "evidence": {}}, now=NOW)
    assert h["strategy"]["state"] == "none" and h["research"]["freshness"] == "never"
    assert h["recommendations"][0]["action"]["kind"] == "open_questionnaire"
    assert any(r["id"] == "no_audience" for r in h["recommendations"])


def test_stage_of_an_idea():
    assert cp.idea_stage({"status": "candidate"}) == "review"
    assert cp.idea_stage({"status": "approved", "script_state": "ready"}) == "record"
    assert cp.idea_stage({"status": "approved", "production_status": "editing"}) == "edit"
    assert cp.idea_stage({"status": "approved", "production_status": "published"}) is None
    assert cp.idea_stage({"status": "rejected"}) is None
