"""Creator claim resolution: acknowledgement is not verification.

A creator may remove, rewrite, re-source, supply, personally verify or
reclassify a flagged claim, and a genuinely claim-free creative format may be
approved with an explicit recorded reason. None of these change the original
external validation result; they are a separate, auditable ledger.
"""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import claims as claim_plan  # noqa: E402
from app import ideas  # noqa: E402

RECORDS = [
    {"id": "e1", "title": "Free AI tools replace costly software",
     "summary": "A roundup of free developer tools."},
    {"id": "e2", "title": "Copilot review", "summary": "GitHub Copilot helps write code."},
]


def _idea(claims):
    return {"claims": claims, "claim_resolutions": []}


def test_unresolved_unsupported_claim_blocks():
    idea = _idea([{"text": "OpenAI Codex writes code.",
                   "source_ids": [], "status": "UNSUPPORTED"}])
    assert len(ideas.blocking_claims(idea)) == 1


def test_creator_supplied_resolution_clears_the_gate_but_not_the_status():
    idea = _idea([{"text": "OpenAI Codex writes code.",
                   "source_ids": [], "status": "UNSUPPORTED"}])
    claims, resolutions = ideas.apply_claim_actions(
        idea, [{"text": "OpenAI Codex writes code.",
                "action": "creator_supplied"}], "user-1", RECORDS
    )
    assert claims[0]["status"] == "UNSUPPORTED", "resolution never rewrites validation"
    assert ideas.blocking_claims({**idea, "claims": claims,
                                  "claim_resolutions": resolutions}) == []
    assert resolutions[0]["actor_id"] == "user-1"


def test_attached_evidence_revalidates_and_only_then_resolves():
    idea = _idea([{"text": "GitHub Copilot helps write code.",
                   "source_ids": [], "status": "UNSUPPORTED"}])
    claims, resolutions = ideas.apply_claim_actions(
        idea, [{"text": "GitHub Copilot helps write code.",
                "action": "attached_evidence", "evidence_ids": ["e2"]}],
        "user-1", RECORDS
    )
    assert claims[0]["status"] == "SUPPORTED"
    assert resolutions[0]["action"] == "attached_evidence"

    bogus = _idea([{"text": "GitHub Copilot helps write code.",
                    "source_ids": [], "status": "UNSUPPORTED"}])
    claims2, resolutions2 = ideas.apply_claim_actions(
        bogus, [{"text": "GitHub Copilot helps write code.",
                 "action": "attached_evidence", "evidence_ids": ["e1"]}],
        "user-1", RECORDS
    )
    assert claims2[0]["status"] != "SUPPORTED"
    assert resolutions2 == [], "a citation that does not support the claim is not a resolution"


def test_unknown_action_and_missing_claim_are_rejected():
    idea = _idea([{"text": "A claim.", "status": "UNSUPPORTED"}])
    with pytest.raises(ValueError):
        ideas.apply_claim_actions(idea, [{"text": "A claim.",
                                          "action": "approve_it"}], "u", RECORDS)
    with pytest.raises(ValueError):
        ideas.apply_claim_actions(idea, [{"text": "Not there.",
                                          "action": "removed"}], "u", RECORDS)


def test_claim_free_formats_need_an_explicit_allowed_reason():
    assert ideas.valid_claim_free_reason("personal_story") is True
    assert ideas.valid_claim_free_reason("because_i_want") is False


SCRIPT = {
    "hook": "Wait until you see this result",
    "why_now": "It matters this week because of the release.",
    "narrative": [
        {"beat": "one", "narration": "Uncited product claim stays here.",
         "visual": "screen", "duration_seconds": 5},
    ],
    "payoff": "You leave with a result",
}


def test_script_fingerprint_is_stable_and_changes_with_content():
    assert ideas.script_fingerprint(SCRIPT) == ideas.script_fingerprint(dict(SCRIPT))
    assert ideas.script_fingerprint(SCRIPT) != ideas.script_fingerprint(
        {**SCRIPT, "hook": "A different hook"}
    )


def test_claim_presence_uses_actual_script_content():
    assert ideas._claim_text_present("Uncited product claim", SCRIPT) is True


def test_claim_free_approval_requires_a_complete_script():
    assert ideas._script_complete({"script": None}) is False
    assert ideas._script_complete({"script": SCRIPT}) is False, "one short beat"
    complete = {
        **SCRIPT,
        "narrative": [
            {"beat": f"beat {i}",
             "narration": "\n".join(["Spoken words stay short and clear."] * 8),
             "visual": "screen", "duration_seconds": 20}
            for i in range(4)
        ],
    }
    assert ideas._script_complete({"script": complete}) is True
    assert ideas._claim_text_present("absent sentence", SCRIPT) is False


def test_removed_resolution_requires_the_script_to_change_first():
    idea = {"claims": [{"text": "Uncited product claim", "status": "UNSUPPORTED"}],
            "claim_resolutions": [], "script": SCRIPT}
    with pytest.raises(ValueError):
        ideas.apply_claim_actions(
            idea, [{"text": "Uncited product claim", "action": "removed"}],
            "u", [],
        )
    edited = {**SCRIPT, "narrative": []}
    claims, resolutions = ideas.apply_claim_actions(
        {**idea, "script": edited},
        [{"text": "Uncited product claim", "action": "removed"}], "u", [],
    )
    assert resolutions[0]["action"] == "removed"


def test_approval_binding_breaks_on_new_version_or_content():
    fp = ideas.script_fingerprint(SCRIPT)
    current = {"current_version": 2, "approved_version": 2,
               "approval_fingerprint": fp, "script": SCRIPT, "status": "approved",
               "claims": [], "claim_resolutions": []}
    assert ideas.approval_is_current(current) is True
    assert ideas.readiness(current) != "NEEDS_REVALIDATION"
    stale = {**current, "script": {**SCRIPT, "hook": "Changed hook"}}
    assert ideas.approval_is_current(stale) is False
    assert ideas.readiness(stale) == "NEEDS_REVALIDATION"
    assert ideas.readiness({**current, "current_version": 3}) == "NEEDS_REVALIDATION"


def test_readiness_states_keep_creator_information_distinct():
    unsupported = [{"text": "Uncited.", "status": "UNSUPPORTED", "source_ids": []}]
    assert ideas.readiness({"claims": unsupported, "claim_resolutions": []}) == "NEEDS_FACT_CHECK"
    assert ideas.readiness({
        "claims": unsupported,
        "claim_resolutions": [{"claim": "Uncited.", "action": "creator_supplied"}],
    }) == "READY_WITH_CREATOR_VERIFIED_INFORMATION"
    assert ideas.readiness({
        "claims": [{"text": "Disputed.", "status": "DISPUTED", "source_ids": ["e1"]}],
        "claim_resolutions": [],
    }) == "BLOCKED"
    assert ideas.readiness({
        "claims": [{"text": "Cited.", "status": "SUPPORTED", "source_ids": ["e1"]}],
        "claim_resolutions": [],
    }) == "READY_WITH_VERIFIED_CLAIMS"
    assert ideas.readiness({"claims": [], "claim_resolutions": []}) == "NEEDS_FACT_CHECK"
    assert ideas.readiness({
        "claims": [], "claim_resolutions": [{"claim": None, "action": "claim_free_format"}],
    }) == "READY_WITH_CREATOR_VERIFIED_INFORMATION"


def test_missing_citations_detects_evidence_that_no_longer_exists():
    idea = {"claims": [
        {"text": "Kept.", "source_ids": ["e1"], "status": "SUPPORTED"},
        {"text": "Gone.", "source_ids": ["e9"], "status": "SUPPORTED"},
    ]}
    assert [c["text"] for c in ideas.missing_citations(idea, [{"id": "e1"}])] == ["Gone."]
    assert ideas.missing_citations(idea, [{"id": "e1"}, {"id": "e9"}]) == []


def test_edit_introduces_a_new_uncited_specific():
    """A creator edit cannot smuggle a new number past the claim gate."""
    script = {
        "hook": "Look at this",
        "why_now": "The release is out.",
        "narrative": [
            {"beat": "one", "narration": "Revenue grew 42% last quarter.",
             "visual": "screen", "duration_seconds": 5},
        ],
        "payoff": "You leave with a result",
    }
    records = [{"id": "e1", "title": "A release",
                "summary": "A product shipped this month."}]
    flagged = claim_plan.detect_uncited_specifics(
        " ".join([script["hook"], script["narrative"][0]["narration"]]),
        [f"{r['title']} {r['summary']}" for r in records],
    )
    assert any("42%" in f["text"] for f in flagged)



def test_validation_records_name_the_validator_and_time():
    validated = claim_plan.scripts.validate_claims(
        [{"text": "GitHub Copilot helps write code.",
          "source_ids": ["e2"]}], RECORDS
    )
    assert validated[0]["validator"] == claim_plan.scripts.CLAIM_VALIDATOR_VERSION
    assert validated[0]["validated_at"]


def test_idea_access_is_isolated_per_creator():
    own = {"owner_id": "user-1"}
    other = {"owner_id": "user-2"}
    assert ideas._can_view({"id": "user-1"}, own) is True
    assert ideas._can_view({"id": "user-1"}, other) is False
    assert ideas._can_view({"id": "staff", "role": "admin"}, other) is True


def test_repair_hint_attaches_real_evidence_when_it_supports_the_claim():
    claim = {"text": "GitHub Copilot helps write code.",
             "source_ids": [], "status": "UNSUPPORTED"}
    hint = ideas.repair_hint(claim, RECORDS)
    assert hint["action"] == "attach_evidence"
    assert hint["evidence_ids"] == ["e2"]
    assert hint["becomes"] == "SUPPORTED"


def test_repair_hint_refuses_to_invent_a_source():
    claim = {"text": "A totally unrelated quantum claim with 42 percent.",
             "source_ids": [], "status": "UNSUPPORTED"}
    hint = ideas.repair_hint(claim, RECORDS)
    assert hint["action"] == "edit_script"
    assert hint["evidence_ids"] == []


def test_repair_hint_routes_first_person_claims_to_creator_supplied():
    claim = {"text": "I shipped my first app last year.",
             "source_ids": [], "status": "CREATOR_VERIFICATION_REQUIRED"}
    hint = ideas.repair_hint(claim, RECORDS)
    assert hint["action"] == "creator_supplied"


def test_a_claim_correction_rederives_the_script_state():
    """A correction that introduces a first-hand result must not leave the
    script labelled ready: the honesty gate rejects it and the state follows."""
    from app import scripts

    script = {
        "title": "AI Experiments That Don't Make Sense",
        "why_now": "Hacker News discussion of AI experiment flood",
        "audience": "People who already care about developer productivity",
        "angle": "Developer productivity: common mistakes",
        "hook": "Ever wonder why some AI tools create chaos instead of solutions?",
        "alternative_hooks": ["Ever wonder why some AI tools create chaos instead of solutions?"],
        "narrative": [
            {"beat": "Misaligned Problem", "duration_seconds": 15,
             "narration": "I'm going to create an AI tool that predicts user behavior based on fake data points.\n"
                          "We'll see whether this model actually helps developers solve real issues without "
                          "addressing actual user pain points."},
            {"beat": "Over-Engineered Approach", "duration_seconds": 15,
             "narration": "Next, I'll build a system that auto-generates code snippets for common tasks.\n"
                          "I'll test it against real user workflows to check if it's useful in practice."},
            {"beat": "User Feedback Loop", "duration_seconds": 15,
             "narration": "Finally, I'll design an AI that suggests improvements to code quality metrics.\n"
                          "I'll run it through real user scenarios to see if it solves meaningful problems."},
        ],
        "payoff": "A visible test of purpose in software experiments",
        "shot_list": ["a", "b"], "thumbnail_concept": "x",
        "alternative_titles": ["a", "b"], "estimated_minutes": 1,
        "production_effort": "low", "used_fact_ids": [],
        "experiment_status": "PROPOSED_EXPERIMENT",
    }
    assert scripts.completeness(script)[0] is True
    corrected, state = ideas._corrected_script(
        script,
        "I'm going to create an AI tool that predicts user behavior based on fake data points.",
        "In my experience, the tool crashes before you even start.")
    assert corrected is not None
    assert scripts.completeness(corrected)[0] is False
    assert state != "ready", "a corrected script must not stay labelled ready"
