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
