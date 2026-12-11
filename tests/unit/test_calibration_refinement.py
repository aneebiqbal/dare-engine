"""Three-tier calibration and the bounded refinement pass.

The owner's directive (2026-12-07): an original experiment must not be refused
for lacking a historical audience, a repairable weakness must be repaired rather
than treated as a rejection, and only a hard integrity problem refuses a concept
outright. These tests pin that split and the one-pass improvement that clears it.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import calibration, intelligence, qualification  # noqa: E402

RECORD = {
    "provider": "rss", "method": "test",
    "source_url": "https://www.federalreserve.gov/p1", "external_id": None,
    "title": "FOMC statement", "summary": "", "published_at": None,
    "fingerprint": "x",
}


def _experiment(title="AI Directed A Movie With Two Words", **concept_extra):
    concept = {
        "premise": "Can a model direct a coherent scene from two words?",
        "demonstration": "Screen-record the generator and show the render.",
        "visible_result": "The rendered clip, shown in full.",
        "unique_contribution": "Tests the floor of the tool, not its showcase.",
        "audience_problem": "Viewers doubt the tool can tell a story.",
        "experiment_status": "PROPOSED_EXPERIMENT",
        "archetype": "absurd_constraint",
    }
    concept.update(concept_extra)
    return {
        "title": title,
        "angle": "Give the model two words and film what it renders.",
        "audience": "curious adults",
        "why_now": "The tools moved fast this year.",
        "hook": "Two words in, one scene out — which two?",
        "promise": "A clear read on what the tool can and cannot do.",
        "sources": [],
        "evidence_refs": [],
        "concept": concept,
        "platform": "youtube_long",
    }


def test_a_declared_experiment_without_sources_is_uncertainty_not_hard():
    candidate = _experiment()
    _ed, block = qualification.score(candidate, [], [], None, [])
    assert "fabricated_evidence" not in block["gates"]
    assert "fabricated_evidence" in block["uncertainty"]
    assert "no_evidenced_demand" in block["uncertainty"]


def test_a_factual_claim_without_sources_is_still_hard():
    candidate = _experiment()
    candidate["concept"] = dict(candidate["concept"], experiment_status=None,
                                archetype="REAL_WORLD_STORY")
    _ed, block = qualification.score(candidate, [], [], None, [])
    assert "fabricated_evidence" in block["gates"]


def test_repairable_weaknesses_are_recorded_and_do_not_lead():
    candidate = _experiment()
    candidate["concept"]["humor_mechanism"] = "be funny"
    assessed = intelligence.assess_candidates([candidate], [RECORD], [], None, [],
                                              record_rules=False)[0]
    codes = calibration.repairable_findings(assessed)
    assert "EMPTY_HUMOR" in codes
    assert calibration.selectable(assessed) is False
    passed, rejected = intelligence.split_qualified([assessed])
    assert passed == [] and rejected[0]["stage"] == "repairable"


def test_an_unresolved_duplicate_is_a_hard_blocker():
    candidate = _experiment()
    candidate["qualification"] = {"gates": ["near_duplicate_premise"]}
    candidate["creative_defects"] = []
    assert calibration.hard_blockers(candidate)["gates"] == ["near_duplicate_premise"]
    assert calibration.selectable(candidate) is False


def test_uncertainty_alone_does_not_block_a_clean_concept():
    candidate = _experiment()
    assessed = intelligence.assess_candidates([candidate], [RECORD], [], None, [],
                                              record_rules=False)[0]
    # The concept is clean apart from the uncertainty every original experiment
    # carries; it must be selectable so the refinement pass can develop it.
    assert calibration.hard_blockers(assessed)["gates"] == []
    assert calibration.hard_blockers(assessed)["defects"] == []
    assert calibration.selectable(assessed) is True


def test_refinement_skips_fundamentally_broken_concepts(monkeypatch):
    broken = _experiment()
    broken["qualification"] = {"gates": ["near_duplicate_premise"]}
    broken["creative_defects"] = []
    promising = _experiment("A Different Mechanism Entirely")
    # Repairable, not already selectable: the pass spends its slots on concepts
    # that need them, and a selectable one is already good enough to lead.
    promising["creative_defects"] = ["EMPTY_HUMOR"]
    seen = []

    def fake_run_ai(*args, **kwargs):
        seen.append(args[3])
        return {"concepts": [{"title": promising["title"]}]}, False

    monkeypatch.setattr(intelligence, "run_ai", fake_run_ai)
    out = intelligence.refine_candidates({"id": "u"}, {"name": "AI", "id": "t"},
                                         [broken, promising], [RECORD])
    assert out["stats"]["promising"] == 1
    assert out["stats"]["refined"] == 1
    assert len(seen) == 1


def test_refinement_is_one_pass_and_reassesses(monkeypatch):
    candidate = _experiment()
    candidate["concept"]["humor_mechanism"] = "be funny"
    assessed = intelligence.assess_candidates([candidate], [RECORD], [], None, [],
                                              record_rules=False)[0]
    calls = []

    def fake_run_ai(*args, **kwargs):
        calls.append(1)
        return {"concepts": [{
            "title": "AI Directed A Movie With Two Words, Under a Five-Second Limit",
            "hook": "Two words and five seconds: can it make a scene?",
            "premise": assessed["concept"]["premise"],
            "demonstration": assessed["concept"]["demonstration"],
            "visible_result": assessed["concept"]["visible_result"],
            "humor_mechanism": "The joke is the model's literal reading of the "
                               "two words, blocked like an awkward stage direction.",
            "unique_contribution": assessed["concept"]["unique_contribution"],
            "experiment_status": "PROPOSED_EXPERIMENT",
            "archetype": "absurd_constraint",
        }]}, False

    monkeypatch.setattr(intelligence, "run_ai", fake_run_ai)
    out = intelligence.refine_candidates({"id": "u"}, {"name": "AI", "id": "t"},
                                         [assessed], [RECORD])
    assert len(calls) == 1  # one bounded pass, not a regeneration loop
    assert out["stats"]["refined"] == 1
    assert out["candidates"][0]["refined"] is True
    assert out["candidates"][0]["refinement_plan"]


def test_pick_mechanisms_takes_one_per_cluster():
    from app import candidate_recovery

    a = _experiment("AI Directed A Movie With Two Words")
    b = _experiment("AI Directed A Movie With Two Words, Again")
    c = _experiment("A Completely Different Mechanism")
    c["concept"] = dict(c["concept"], premise="Can a sourdough starter survive a freezer?",
                        demonstration="Freeze one starter, revive it, bake two loaves.",
                        visible_result="Two baked loaves side by side.",
                        unique_contribution="A freezer test no baker has filmed.",
                        archetype="USEFUL_EXPERIMENT")
    c["promise"] = "Whether a frozen starter still leavens."
    for item in (a, b, c):
        item["editorial"] = {"score": 60}
    picked = candidate_recovery.pick_mechanisms([a, b, c], limit=3)
    assert len(picked) == 2


def test_develop_ideas_refines_once_and_does_not_approve_a_weak_rewrite(monkeypatch):
    from app import candidate_recovery

    row = {
        "id": "i1", "topic_id": "t1", "channel_id": "c1", "owner_id": "u1",
        "title": "AI Directed A Movie With Two Words", "angle": "two words",
        "audience": "curious adults", "why_now": "", "hook": "h", "promise": "p",
        "platform": "youtube_long", "sources": [], "concept": {
            "premise": "Can a model direct a coherent scene from two words?",
            "demonstration": "Screen-record the generator and show the render.",
            "visible_result": "The rendered clip, shown in full.",
            "unique_contribution": "Tests the floor of the tool, not its showcase.",
            "experiment_status": "PROPOSED_EXPERIMENT",
            "archetype": "absurd_constraint",
        },
        "qualification": {}, "editorial": {}, "name": "AI", "region": None,
        "language": None,
    }
    monkeypatch.setattr(candidate_recovery, "_load_candidate_ideas",
                        lambda *a, **k: [row])
    monkeypatch.setattr(candidate_recovery, "_topic_row",
                        lambda _id: {"id": "t1", "slug": "ai", "name": "AI",
                                     "region": None, "language": None,
                                     "channel_id": "c1"})
    monkeypatch.setattr(candidate_recovery, "_context_for",
                        lambda *a: ([RECORD], [], None, [], {"id": "t1"}))

    def fake_refine(user, topic, candidates, records, **kwargs):
        refined = dict(candidates[0])
        refined["title"] = "AI Directed A Movie With Two Words, Under a Limit"
        refined["_source_title"] = candidates[0].get("title")
        refined["refinement_plan"] = ["humor: name the comic logic"]
        return {"candidates": [refined], "stats": {"refined": 1}}

    monkeypatch.setattr(candidate_recovery.intelligence, "refine_candidates",
                        fake_refine)
    monkeypatch.setattr(candidate_recovery.intelligence, "_creator_context",
                        lambda *a, **k: None)
    out = candidate_recovery.develop_ideas(topic_id="t1", dry_run=True)
    assert out["examined"] == 1 and out["refined"] == 1
    assert out["ideas"][0]["id"] == "i1"
    assert out["ideas"][0]["plan"] == ["humor: name the comic logic"]

