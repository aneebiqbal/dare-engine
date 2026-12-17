"""Three-tier calibration: hard rejection, uncertainty, repairable weakness.

The owner's directive (2026-12-07): the gates had collapsed into one pile, so a
concept with an original experiment and no historical audience was refused
outright. These are different kinds of problem and must be handled differently:

* **hard** rejects now. A fabricated factual claim that is still unresolved, a
  plagiarised or substantially duplicated concept, an impossible production, a
  fundamentally misleading premise.
* **uncertainty** is recorded, not refused. Limited audience evidence, unproven
  demand, an original experimental outcome, an emerging format. An original
  experiment must not require direct historical evidence that the exact
  experiment already has an audience.
* **repairable** is a weakness a bounded creative pass can fix: missing humor, a
  weak opening, generic packaging, a weak demonstration, a poor payoff, an
  uninteresting title.

The classification is deterministic and labelled. `selectable` is the bar for
leading: no hard blocker and no unresolved repairable weakness. Uncertainty
survives on the candidate so the product can show it honestly.
"""
from __future__ import annotations

HARD = "hard"
UNCERTAINTY = "uncertainty"
REPAIRABLE = "repairable"

# Gates (qualification.hard_gates / score, invention, opportunities).
HARD_GATES = frozenset({
    "fabricated_evidence",       # only when a factual claim is made (see below)
    "unsupported_urgency",       # a recency claim with no fresh source
    "near_duplicate",            # duplicates another concept in the same answer
    "near_duplicate_premise",    # repeats a stored/rejected premise
    "near_duplicate_existing_idea",
    "already_covered",
    "incompatible_creator_preferences",
    "too_short",                 # a title/hook with nothing to repair into a video
    "simulation_as_proof",       # a simulation claims a real software result
})

UNCERTAINTY_GATES = frozenset({
    "no_evidenced_demand",       # unproven demand; indirect demand is enough
    "weak_differentiation",      # an emerging format, not a copy
})

REPAIRABLE_GATES = frozenset({
    "missing_audience",
    "missing_audience_value",
    "generic_premise",
    "video_only_evidence",       # a weak citation a better source can replace
    "generic_entertainment_packaging",
    "boring_tech_entertainment",
    "low_curiosity",
    "broad_subject",
    "thin_premise",
    "generic_packaging",
    "missing_reason_to_watch",
    "missing_mechanism",
    "no_viewer_experience",         # citations and relevance are not a video
    # Editorial fit, not integrity: a literal token match cannot know that a
    # PCB concept belongs to an electronics channel. The concept is repaired
    # or shown as exploratory, never silently accepted as on-channel.
    "off_channel_subject",
    # Entertainment packaging: a format weakness, not an integrity problem.
    "TECHNICAL_EXPLANATION", "BORING_SUMMARY", "ARTICLE_RECOMMENDATION",
    "PREDICTABLE_TRY", "EMPTY_HUMOR", "GENERIC_TUTORIAL",
})

# Creative defects (creative.DEFECTS). Anything not listed is repairable: the
# default is the owner's "repairable weakness", and only an explicit integrity
# code is a hard blocker.
HARD_DEFECTS = frozenset({
    "UNSUPPORTED_URGENCY",
    "IMPLAUSIBLE_PRODUCTION",    # impossible production
    "CLICKBAIT_MISMATCH",        # fundamentally misleading premise
    "COPIED_CONCEPT",            # plagiarised
    "NEAR_DUPLICATE_PREMISE",    # substantially duplicated
})


def gate_class(code: str) -> str:
    """The tier for a gate code. Unknown codes are repairable, never hidden."""
    if code in HARD_GATES:
        return HARD
    if code in UNCERTAINTY_GATES:
        return UNCERTAINTY
    return REPAIRABLE


def defect_class(code: str) -> str:
    """The tier for a creative defect code."""
    return HARD if code in HARD_DEFECTS else REPAIRABLE


def is_declared_experiment(candidate: dict) -> bool:
    """True when the concept says it is a proposal and names its archetype.

    That is the owner's "original experiment": it asserts no fact a historical
    source must carry, so it is kept without a citation and its lack of audience
    evidence is uncertainty rather than a rejection.
    """
    concept = candidate.get("concept")
    concept = concept if isinstance(concept, dict) else {}
    status = concept.get("experiment_status") or candidate.get("experiment_status")
    declared = str(concept.get("archetype") or candidate.get("archetype") or "").strip()
    return status == "PROPOSED_EXPERIMENT" and bool(declared)


def fabricated_is_hard(candidate: dict) -> bool:
    """`fabricated_evidence` is a hard rejection only for a factual claim.

    A concept that declares itself a proposed experiment and names an archetype
    is a proposal, not a factual claim: the owner's directive is explicit that
    an original experiment must not need a historical citation to exist. A
    concept with claims, or one that never says it is a proposal, still needs a
    real source.
    """
    if candidate.get("claims"):
        return True
    return not is_declared_experiment(candidate)


def partition(gates: list[str], candidate: dict | None = None) -> dict:
    """Split a raw gate list into its three tiers.

    ``fabricated_evidence`` is hard only when the candidate makes a factual
    claim; otherwise it is uncertainty (an original experiment needs no
    historical citation).
    """
    candidate = candidate or {}
    hard, uncertainty, repairable = [], [], []
    for code in gates or []:
        if code == "fabricated_evidence" and not fabricated_is_hard(candidate):
            uncertainty.append(code)
        else:
            {"hard": hard, "uncertainty": uncertainty,
             "repairable": repairable}[gate_class(code)].append(code)
    return {"gates": sorted(set(hard)),
            "uncertainty": sorted(set(uncertainty)),
            "repairable": sorted(set(repairable))}


def hard_blockers(candidate: dict) -> dict:
    """The hard gates and hard defects on one assessed candidate."""
    qualification = candidate.get("qualification") or {}
    gates = partition(list(qualification.get("gates") or []), candidate)["gates"]
    defects = [d for d in (candidate.get("creative_defects") or [])
               if defect_class(d) == HARD]
    return {"gates": sorted(set(gates)), "defects": sorted(set(defects))}


def repairable_findings(candidate: dict) -> list[str]:
    """Every repairable gate or defect code, deduplicated, in a stable order."""
    qualification = candidate.get("qualification") or {}
    codes = [c for c in (qualification.get("gates") or [])
             if gate_class(c) == REPAIRABLE]
    codes += list(qualification.get("repairable") or [])
    codes += [d for d in (candidate.get("creative_defects") or [])
              if defect_class(d) == REPAIRABLE]
    return sorted(set(codes))


def uncertainty_findings(candidate: dict) -> list[str]:
    """Every uncertainty gate code (recorded, never a blocker)."""
    qualification = candidate.get("qualification") or {}
    codes = [c for c in (qualification.get("gates") or [])
             if gate_class(c) == UNCERTAINTY]
    codes += list(qualification.get("uncertainty") or [])
    return sorted(set(codes))


def selectable(candidate: dict) -> bool:
    """The bar for leading: no hard blocker and no unresolved repairable weakness.

    Uncertainty is allowed — it is recorded on the candidate and shown, not
    hidden, and it is what an original experiment honestly carries.
    """
    return not hard_blockers(candidate)["gates"] and \
        not hard_blockers(candidate)["defects"] and \
        not repairable_findings(candidate)
