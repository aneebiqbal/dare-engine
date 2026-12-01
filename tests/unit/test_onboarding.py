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
    answers = {q["id"]: [q["options"][0]["id"]] for q in first["questions"]}
    assert onboarding.next_questions("finance", ["Investing basics"], answers) == {
        "questions": [], "done": True}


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
