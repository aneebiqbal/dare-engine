"""Onboarding intelligence: contextual questions, honest curated content and a
persona that never invents what the creator did not supply."""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import onboarding  # noqa: E402


def _options(category, qid, answers=None):
    questions = onboarding.build_questions(category, ["x"], answers or {})
    return {o["label"] for q in questions if q["id"] == qid for o in q["options"]}


def test_catalogue_is_broad_and_unique():
    assert len(onboarding.CATALOGUE) >= 14
    for cat in onboarding.CATALOGUE:
        ids = [n["id"] for n in cat["niches"]]
        assert 8 <= len(ids) <= 10 and len(set(ids)) == len(ids)
        assert cat["id"] in onboarding.BANK


def test_question_bank_is_contextual():
    finance = _options("finance", "content_type") | _options("finance", "experience")
    gaming = _options("gaming", "content_type") | _options("gaming", "experience")
    food = _options("food", "content_type") | _options("food", "experience")
    # The one option every category shares is the honest "no hands-on experience".
    shared = {"I research it but have no hands-on experience"}
    assert finance & gaming == shared and finance & food == shared and gaming & food == shared
    text = " ".join(finance).lower()
    assert "gameplay" not in text and "speedrun" not in text and "recipe" not in text
    food_text = " ".join(food).lower()
    assert "coding" not in food_text and "programming" not in food_text
    assert "coding" in " ".join(_options("technology", "content_type")).lower()


def test_questions_are_capped_and_exhaust():
    first = onboarding.next_questions("finance", ["Investing basics"], {})
    assert len(first["questions"]) <= 5 and first["done"] is False
    assert first["round"] == "core"
    # Rounds of at most five continue with adaptive follow-ups until nothing is
    # unknown (or the interview cap is reached); none is ever asked twice.
    answers, seen = {}, set()
    out = first
    for _ in range(10):
        if out["done"]:
            break
        assert 0 < len(out["questions"]) <= onboarding.ROUND_SIZE
        for q in out["questions"]:
            assert q["id"] not in seen
            seen.add(q["id"])
            answers[q["id"]] = [q["options"][0]["id"]]
        out = onboarding.next_questions("finance", ["Investing basics"], answers)
    assert out == {**out, "questions": [], "done": True}
    assert len(seen) <= onboarding.MAX_INTERVIEW_QUESTIONS


def test_questions_adapt_to_earlier_answers():
    learner = onboarding._slug(onboarding.BANK["finance"]["experience"][2])
    pro = onboarding._slug(onboarding.BANK["finance"]["experience"][0])
    base = {q["id"]: q for q in onboarding.build_questions("finance", [], {"experience": [pro]})}
    adapted = {q["id"]: q for q in onboarding.build_questions(
        "finance", [], {"experience": [learner],
                        "content_type": ["spreadsheet-and-calculation-walkthroughs"]})}
    assert not any(o.get("recommended") for o in base["capacity"]["options"])
    assert [o["id"] for o in adapted["capacity"]["options"] if o.get("recommended")] == ["up-to-2h"]
    assert "screen recording" in adapted["capacity"]["prompt"]
    assert "screen recording" not in base["capacity"]["prompt"]
    # No other question carries a recommendation.
    for q in adapted.values():
        if q["id"] != "capacity":
            assert not any(o.get("recommended") for o in q["options"])


def test_curated_niches_never_claim_observed_demand():
    for cat in onboarding.CATALOGUE:
        for horizon in onboarding.HORIZONS:
            for niche in onboarding.curated_niches(cat["id"], horizon):
                assert niche["opportunity_type"] != "CURRENT_OBSERVED_OPPORTUNITY"
                assert "guarantee" not in niche["why"].lower()
                assert niche["source"] == "curated"
                if horizon == "now":
                    assert niche["opportunity_type"] in (
                        "EVERGREEN_OPPORTUNITY", "EMERGING_OPPORTUNITY")
    kinds = {n["opportunity_type"] for n in onboarding.curated_niches("technology", "2030")}
    assert "LONG_TERM_HYPOTHESIS" in kinds and "EMERGING_OPPORTUNITY" not in kinds


def test_curated_niches_multi_merges_categories():
    tech = onboarding.curated_niches("technology", "now")
    finance = onboarding.curated_niches("finance", "now")
    merged = onboarding.curated_niches_multi(["technology", "finance"], "now")
    assert len(merged) == len(tech) + len(finance)
    assert len({n["id"] for n in merged}) == len(merged)
    assert {n["category_id"] for n in merged} == {"technology", "finance"}
    assert onboarding._categories(
        {"category": "technology", "categories": ["finance", "technology"]}
    ) == ["technology", "finance"]


def test_scenarios_use_only_selections_and_support_exclude():
    niches = ["Investing basics", "Tax explainers"]
    first = onboarding.curated_scenarios("finance", niches, {})
    assert 3 <= len(first) <= 4
    assert len({s["concept"] for s in first}) == len(first)
    for scenario in first:
        assert scenario["source"] == "curated"
        assert scenario["primary_niche"] in niches
        assert set(scenario["supporting_niches"]) <= set(niches)
        assert scenario["effort"] is None  # no time budget was selected
        for field in onboarding.SCENARIO_FIELDS:
            assert field in scenario
    more = onboarding.curated_scenarios("finance", niches, {}, exclude=[s["id"] for s in first])
    assert more and not {s["id"] for s in more} & {s["id"] for s in first}


def test_persona_never_fabricates():
    out = onboarding.build_persona("finance", ["investing-basics"], {})
    persona = out["persona"]
    assert set(onboarding.PERSONA_FIELDS) <= set(persona)
    assert persona["niche"] == {"value": "Investing basics", "provenance": "USER_SELECTED"}
    assert persona["interests"]["value"] == ["Investing basics"]
    for field in ("expertise", "audience", "audience_knowledge_level", "language", "region",
                  "tone", "formats", "production_capabilities", "equipment",
                  "avoid_subjects", "goals", "preferred_duration", "differentiation",
                  "recording_constraints"):
        assert persona[field] == {"value": None, "provenance": None}, field
    assert out["strategy"]["cadence"] is None and out["strategy"]["pillars"] == []


def test_persona_provenance_tracks_each_source():
    pro = onboarding._slug(onboarding.BANK["finance"]["experience"][0])
    answers = {
        "experience": [pro], "content_type": ["to-camera-explanations", "My own format"],
        "capacity": ["3-5h"], "language_region": ["en", "United Kingdom"],
        "goal": ["improve-financial-literacy"], "avoid_subjects": ["Crypto tips"],
    }
    ai = {"id": "ai-x", "source": "ai", "audience": "People planning a first budget",
          "differentiation": "Uses UK examples", "primary_niche": "Investing basics",
          "pillars": ["ISAs explained"], "tone": "Calm"}
    out = onboarding.build_persona(
        "finance", ["Investing basics"], answers, [ai],
        {"display_name": "My Channel", "country": "GB", "default_language": "en-GB"})
    p = out["persona"]
    assert p["expertise"] == {"value": onboarding.BANK["finance"]["experience"][0],
                              "provenance": "USER_SELECTED"}
    assert p["formats"]["provenance"] == "USER_SUPPLIED"  # includes custom text
    assert p["language"] == {"value": "English", "provenance": "USER_SELECTED"}
    assert p["region"] == {"value": "United Kingdom", "provenance": "USER_SUPPLIED"}
    assert p["audience"]["provenance"] == "AI_SUGGESTED"
    assert p["tone"] == {"value": "Calm", "provenance": "AI_SUGGESTED"}
    assert p["avoid_subjects"] == {"value": ["Crypto tips"], "provenance": "USER_SUPPLIED"}
    assert p["channel_name"]["provenance"] == "PUBLIC_CHANNEL_OBSERVED"
    assert p["equipment"]["value"] is None
    assert out["strategy"]["cadence"] == {"weekly_time": "3 to 5 hours a week"}
    labels = [i["label"] for i in out["suggested_interests"]]
    assert labels == ["Investing basics", "ISAs explained"]
    assert all(i["question"] for i in out["suggested_interests"])
    # With no language answer, the public channel's own setting is used and labelled.
    del answers["language_region"]
    q = onboarding.build_persona("finance", [], answers, [], {"country": "GB",
                                                             "default_language": "en-GB"})["persona"]
    assert q["language"] == {"value": "en-GB", "provenance": "PUBLIC_CHANNEL_OBSERVED"}
    assert q["region"] == {"value": "GB", "provenance": "PUBLIC_CHANNEL_OBSERVED"}


def test_ai_results_are_validated_and_cannot_claim_demand():
    good = {"niches": [
        {"label": "Index funds for beginners", "why": "Consider that rules differ by country.",
         "opportunity_type": "EVERGREEN_OPPORTUNITY"},
        {"label": "Hot stocks", "why": "Guaranteed views, high demand.",
         "opportunity_type": "EMERGING_OPPORTUNITY"},
    ]}
    shaped = onboarding.shape_result("onboarding_niches", good, "m", "2027")
    assert [n["label"] for n in shaped["niches"]] == ["Index funds for beginners"]
    assert shaped["source"] == "ai" and shaped["niches"][0]["horizon"] == "2027"
    bad = {"niches": [{"label": "X niche", "why": "y",
                       "opportunity_type": "CURRENT_OBSERVED_OPPORTUNITY"}]}
    with pytest.raises(Exception):
        onboarding.shape_result("onboarding_niches", bad)
    with pytest.raises(Exception):
        onboarding.shape_result("onboarding_scenarios", {"scenarios": [{"concept": "only"}]})


def test_no_job_is_queued_outside_remote_worker_mode(monkeypatch):
    monkeypatch.setattr(onboarding.execution, "is_remote", lambda: False)
    assert onboarding.enqueue_ai("u1", "onboarding_niches", "p") == (None, None)


def test_job_status_is_owner_scoped_and_honest(monkeypatch):
    import contextlib

    state = {"row": None, "online": False}

    class Cur:
        def execute(self, sql, params=()):
            self.last = sql
            self.params = params

        def fetchone(self):
            if "FROM jobs" in self.last:
                assert "user_id = %s" in self.last and self.params == ("j1", "u1")
                return state["row"]
            return (1,) if state["online"] else None

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield Cur()

    monkeypatch.setattr(onboarding, "db", DB())
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        onboarding.job_status("u1", "j1")
    payload = {"kind": "onboarding_niches", "model": "m", "horizon": "now"}
    state["row"] = ("queued", None, None, payload)
    assert onboarding.job_status("u1", "j1")["status"] == "waiting_for_worker"
    state["online"] = True
    assert onboarding.job_status("u1", "j1")["status"] == "queued"
    state["row"] = ("done", {"output": "not json at all"}, None, payload)
    out = onboarding.job_status("u1", "j1")
    assert out["status"] == "failed" and out["result"] is None
    output = json.dumps({"niches": [{"label": "Budgeting for students",
                                     "why": "Consider that prices are local.",
                                     "opportunity_type": "EVERGREEN_OPPORTUNITY"}]})
    state["row"] = ("done", {"output": output}, None, payload)
    out = onboarding.job_status("u1", "j1")
    assert out["status"] == "done" and out["result"]["niches"][0]["source"] == "ai"
    # A job that is not an onboarding job is never exposed through this route.
    state["row"] = ("done", {"output": output}, None, {"kind": "video_script"})
    with pytest.raises(HTTPException):
        onboarding.job_status("u1", "j1")


# --- the AI chain, with the result shape the worker client really stores ----

class _Cur:
    """A cursor over one job row and a device-online flag."""

    def __init__(self, state):
        self.state = state

    def execute(self, sql, params=()):
        self.last, self.params = sql, params
        self.state.setdefault("sql", []).append((sql, params))

    def fetchone(self):
        if "FROM jobs" in self.last:
            return self.state.get("row")
        if "count(*)" in self.last:
            return self.state.get("devices", (1, 1))
        if "onboarding_drafts" in self.last:
            return self.state.get("draft")
        return (1,) if self.state.get("online", True) else None


def _fake_db(monkeypatch, state):
    import contextlib

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield _Cur(state)

    monkeypatch.setattr(onboarding, "db", DB())


def _worker_result(output, model="qwen2.5-coder:14b"):
    # Exactly what local/worker_client.py `_run_job` posts to /complete.
    return {"kind": "creative_inference", "model": model, "output": output[:8000]}


SCENARIO = {
    "concept": "Index funds, one question at a time", "audience": "People opening a first account",
    "positioning": "Plain answers with sources", "primary_niche": "Investing basics",
    "supporting_niches": ["Tax explainers"], "pillars": ["Fees", "Accounts"],
    "formats": ["Spreadsheet and calculation walkthroughs"], "differentiation": "Shows the maths",
    "example_videos": ["What a 1% fee costs over 30 years"], "effort": "3 to 5 hours a week",
    "production_requirements": ["Screen recording"], "advantages": ["Evergreen questions"],
    "limitations": ["Rules differ by country"],
}


def test_prompt_carries_the_creators_answers_and_a_strict_json_contract():
    pro = onboarding._slug(onboarding.BANK["finance"]["experience"][0])
    followups = [{"id": "ai-depth", "prompt": "How deep should episodes go?",
                  "options": [{"id": "deep", "label": "Deep dives"}]}]
    context = onboarding._context_text(
        "finance", ["investing-basics", "My own niche"],
        {"experience": [pro], "capacity": ["3-5h"], "ai-depth": ["deep"]},
        None, followups,
        {"display_name": "Money Desk", "subscriber_count": 1200, "video_count": 40})
    assert "Category: Finance" in context
    assert "Investing basics; My own niche" in context
    assert onboarding.BANK["finance"]["experience"][0] in context
    assert "3 to 5 hours a week" in context
    assert "How deep should episodes go? -> Deep dives" in context
    assert "observed facts" in context and "subscribers: 1200" in context
    for kind in onboarding.JOB_KINDS:
        prompt = onboarding.build_prompt(kind, context, "Do the task.")
        assert context in prompt and "exactly one JSON object" in prompt
        assert onboarding._SHAPES[kind] in prompt
    assert "CURRENT_OBSERVED" not in onboarding._SHAPES["onboarding_niches"]
    assert "exactly one JSON object" in onboarding.SYSTEM


@pytest.mark.parametrize("wrap", [
    lambda body: body,
    lambda body: "```json\n" + body + "\n```",
    lambda body: "Here is the plan:\n\n```\n" + body + "\n```\nHope this helps!",
    lambda body: "<think>the user wants json</think>\nSure. " + body + " Let me know.",
])
def test_model_output_is_parsed_through_fences_and_prose(wrap):
    body = json.dumps({"scenarios": [SCENARIO]})
    parsed = onboarding.parse_model_output(wrap(body), "scenarios")
    assert parsed["scenarios"][0]["concept"] == SCENARIO["concept"]


def test_bare_array_and_truncated_output_keep_only_complete_items():
    bare = json.dumps([SCENARIO])
    assert onboarding.parse_model_output(bare, "scenarios")["scenarios"] == [SCENARIO]
    second = dict(SCENARIO, concept="A second complete one")
    cut = json.dumps({"scenarios": [SCENARIO, second, SCENARIO]})[:-200]
    kept = onboarding.parse_model_output(cut, "scenarios")["scenarios"]
    assert [s["concept"] for s in kept] == [SCENARIO["concept"], "A second complete one"]
    with pytest.raises(ValueError):
        onboarding.parse_model_output("I could not do that.", "scenarios")


def test_scenarios_reject_invented_experience_and_demographics():
    context = "experience: I manage my own money carefully"
    invented = dict(SCENARIO, concept="Expert desk",
                    differentiation="Built on your 10 years of experience in banking")
    demographic = dict(SCENARIO, concept="For the young", audience="Men aged 18-34")
    demand = dict(SCENARIO, concept="Hot takes", advantages=["High demand right now"])
    partial = {"concept": "Only a concept"}
    shaped = onboarding.shape_result(
        "onboarding_scenarios",
        {"scenarios": [invented, demographic, demand, partial, SCENARIO]}, "m", None, context)
    assert [s["concept"] for s in shaped["scenarios"]] == [SCENARIO["concept"]]
    assert shaped["scenarios"][0]["source"] == "ai" and shaped["model"] == "m"
    assert set(onboarding.SCENARIO_FIELDS) <= set(shaped["scenarios"][0])
    with pytest.raises(ValueError):
        onboarding.shape_result("onboarding_scenarios", {"scenarios": [invented]}, "m", None, context)
    # Years the creator actually stated are theirs, not an invention.
    stated = onboarding.shape_result(
        "onboarding_scenarios", {"scenarios": [invented]}, "m", None,
        "Creator's own note: I have 10 years of experience in banking")
    assert stated["scenarios"][0]["concept"] == "Expert desk"


def test_ai_niches_never_carry_observed_demand():
    out = onboarding.shape_result("onboarding_niches", {"niches": [
        {"label": "ISAs for first-time savers", "why": "Consider that rules change yearly.",
         "opportunity_type": "evergreen"},
        {"label": "What is hot", "why": "It is popular.",
         "opportunity_type": "CURRENT_OBSERVED_OPPORTUNITY"},
    ]}, "m", "now")
    assert [(n["label"], n["opportunity_type"], n["horizon"]) for n in out["niches"]] == [
        ("ISAs for first-time savers", "EVERGREEN_OPPORTUNITY", "now")]


def test_ai_followup_questions_are_optional_selectable_and_never_personal():
    out = onboarding.shape_result("onboarding_questions", {"questions": [
        {"prompt": "How old are you?", "options": ["18", "30"]},
        {"prompt": "Which account types will you cover?", "multi": True,
         "options": ["ISAs", {"label": "Pensions"}, "General accounts"]},
        {"prompt": "How deep should each episode go?", "options": ["Overview", "Deep dive"]},
        {"prompt": "A third question that is one too many?", "options": ["a", "b"]},
    ]}, "m")
    assert len(out["questions"]) == 2
    first = out["questions"][0]
    assert first["id"].startswith("ai-") and first["multi"] is True and first["optional"] is True
    assert [o["label"] for o in first["options"]] == ["ISAs", "Pensions", "General accounts"]
    assert first["allow_skip"] is True and first["source"] == "ai"
    with pytest.raises(ValueError):
        onboarding.shape_result("onboarding_questions", {"questions": [
            {"prompt": "What is your income?", "options": ["low", "high"]}]}, "m")


def test_persona_ai_fills_only_empty_ai_fields_and_user_selections_win():
    pro = onboarding._slug(onboarding.BANK["finance"]["experience"][0])
    answers = {"experience": [pro], "tone": ["Dry and precise"]}
    base = onboarding.build_persona("finance", ["Investing basics"], answers)
    proposal = {
        "audience": "People choosing a first index fund", "tone": "Hype",
        "audience_knowledge_level": "Beginner", "preferred_duration": "8 to 12 minutes",
        "differentiation": "As a certified adviser you bring authority",
        "expertise": "20 years on Wall Street", "equipment": ["Sony FX3"],
        "region": "United States", "interests": [{"label": "Fund fees"}],
    }
    merged, filled = onboarding.merge_persona_ai(base, proposal, "")
    p = merged["persona"]
    assert p["tone"] == {"value": "Dry and precise", "provenance": "USER_SUPPLIED"}
    assert p["expertise"]["provenance"] == "USER_SELECTED"
    assert p["equipment"]["value"] is None and p["region"]["value"] is None
    assert p["differentiation"]["value"] is None  # invented credential was dropped
    for field in ("audience", "audience_knowledge_level", "preferred_duration"):
        assert p[field]["provenance"] == "AI_SUGGESTED", field
    assert p["audience_knowledge_level"]["value"] == "beginner"
    assert set(filled) == {"audience", "audience_knowledge_level", "preferred_duration",
                           "suggested_interests"}
    assert merged["suggested_interests"][-1]["label"] == "Fund fees"
    assert base["persona"]["audience"]["value"] is None  # the base is not mutated
    for field, value in p.items():
        if value["provenance"] == "AI_SUGGESTED":
            assert field in onboarding.AI_PERSONA_FIELDS
    with pytest.raises(ValueError):
        onboarding.shape_result("onboarding_persona", {"audience": "Women aged 25-40"},
                                "m", None, "", base)


def test_job_status_end_to_end_with_a_fake_worker_result(monkeypatch):
    state = {}
    _fake_db(monkeypatch, state)
    prompt = onboarding.build_prompt("onboarding_scenarios", "Category: Finance", "task")
    payload = {"kind": "onboarding_scenarios", "model": "requested-model",
               "prompt": prompt, "context": prompt, "schema": onboarding.SCENARIOS_SCHEMA}
    state["row"] = ("running", None, None, payload, "loading local model")
    out = onboarding.job_status("u1", "j1")
    assert out["status"] == "running" and out["stage"] == "loading local model"
    assert out["model"] == "requested-model"
    fenced = "```json\n" + json.dumps({"scenarios": [SCENARIO]}) + "\n```"
    state["row"] = ("done", _worker_result(fenced), None, payload, None)
    out = onboarding.job_status("u1", "j1")
    assert out["status"] == "done" and out["error"] is None
    # The label shows the model the worker reported, not the one requested.
    assert out["model"] == "qwen2.5-coder:14b" and out["result"]["model"] == "qwen2.5-coder:14b"
    assert out["result"]["scenarios"][0]["id"].startswith("ai-")
    state["row"] = ("done", _worker_result("Sorry, I cannot help."), None, payload, None)
    out = onboarding.job_status("u1", "j1")
    assert out["status"] == "failed" and out["result"] is None and "unusable" in out["error"]
    # Persona: the base stored in the job payload is merged server-side.
    base = onboarding.build_persona("finance", ["Investing basics"], {})
    payload = {"kind": "onboarding_persona", "model": "m", "base": base, "context": ""}
    state["row"] = ("done", _worker_result(json.dumps({"tone": "Calm and exact"})), None,
                    payload, None)
    out = onboarding.job_status("u1", "j1")
    assert out["result"]["persona"]["tone"] == {"value": "Calm and exact",
                                                "provenance": "AI_SUGGESTED"}
    assert out["result"]["ai_fields"] == ["tone"] and out["result"]["source"] == "ai"


def test_no_job_is_queued_when_no_device_is_online(monkeypatch):
    state = {"devices": (0, 0)}
    _fake_db(monkeypatch, state)
    monkeypatch.setattr(onboarding.execution, "is_remote", lambda: True)
    called = []
    monkeypatch.setattr(onboarding, "enqueue_ai", lambda *a, **k: called.append(a) or ("j", "m"))
    assert onboarding._ai("u1", "onboarding_niches", "p") == {
        "job_id": None, "job_model": None, "ai_status": "no_device"}
    state["devices"] = (1, 0)
    assert onboarding._ai("u1", "onboarding_niches", "p")["ai_status"] == "device_offline"
    assert called == []
    state["devices"] = (1, 1)
    assert onboarding._ai("u1", "onboarding_niches", "p") == {
        "job_id": "j", "job_model": "m", "ai_status": "queued"}
    monkeypatch.setattr(onboarding.execution, "is_remote", lambda: False)
    assert onboarding._ai("u1", "onboarding_niches", "p")["ai_status"] == "not_configured"


def test_enqueue_uses_the_typed_worker_contract(monkeypatch):
    seen = {}
    _fake_db(monkeypatch, {"row": ("queued",)})
    monkeypatch.setattr(onboarding.execution, "is_remote", lambda: True)

    def fake_enqueue(cur, user_id, capability, key, body):
        seen.update(user_id=user_id, capability=capability, key=key, body=body)
        return "job-1"

    monkeypatch.setattr(onboarding.remote_inference, "_enqueue", fake_enqueue)
    job_id, _ = onboarding.enqueue_ai("u1", "onboarding_scenarios", "PROMPT", {"context": "c"})
    assert job_id == "job-1" and seen["user_id"] == "u1"
    assert seen["capability"] == "CREATIVE_INFERENCE"
    body = seen["body"]
    # Every key the worker client reads, plus the kind the status route gates on.
    assert body["system"] == onboarding.SYSTEM and body["prompt"] == "PROMPT"
    assert body["schema"] is onboarding.SCENARIOS_SCHEMA
    assert body["kind"] == "onboarding_scenarios" and "model" in body
    onboarding.enqueue_ai("u1", "onboarding_niches", "PROMPT")
    assert seen["capability"] == "TEXT_INFERENCE"


def test_draft_round_trip_is_per_user_and_survives_a_missing_table(monkeypatch):
    state = {"draft": None}
    _fake_db(monkeypatch, state)
    assert onboarding.get_draft("u1") == {"state": None, "updated_at": None, "persisted": True}
    state["draft"] = ({"step": 3, "category": "finance"}, "2026-12-02T10:00:00+00:00")
    out = onboarding.get_draft("u1")
    assert out["state"]["step"] == 3 and out["persisted"] is True
    sql, params = state["sql"][-1]
    assert "WHERE user_id = %s" in sql and params == ("u1",)
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        onboarding.save_draft("u1", {"blob": "x" * (onboarding.DRAFT_MAX_BYTES + 1)})

    class Broken:
        def session(self):
            raise RuntimeError("relation onboarding_drafts does not exist")

    monkeypatch.setattr(onboarding, "db", Broken())
    assert onboarding.get_draft("u1")["persisted"] is False
    assert onboarding.save_draft("u1", {"step": 1})["ok"] is False
    assert onboarding.clear_draft("u1") is False


def test_inferred_and_rejected_persona_fields_are_not_asked_again():
    inferred = onboarding.known_answers(
        None, {"tone": {"value": "Playful", "provenance": "inferred"}})
    assert inferred["tone"]["source"] == "inferred"
    assert inferred["tone"]["values"] == ["Playful"]
    assert "tone" not in onboarding.effective_answers({}, inferred)
    asked = onboarding.next_questions("technology", ["AI tools"], {}, inferred)
    assert "tone" not in asked["unknown"]

    rejected = onboarding.known_answers(
        None, {"tone": {"value": None, "provenance": "rejected"}})
    assert rejected["tone"]["source"] == "rejected"
    assert rejected["tone"]["values"] == []
    assert "tone" not in onboarding.effective_answers({}, rejected)
    asked = onboarding.next_questions("technology", ["AI tools"], {}, rejected)
    assert "tone" not in asked["unknown"]
