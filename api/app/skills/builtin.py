"""Executable implementations of the built-in skills.

Each function has the runtime signature ``fn(inputs: dict, ctx) -> dict`` and
wraps code that already exists in the pipeline; none of them re-implements a
gate. Where a skill has tunable parameters (declared, bounded in its
manifest), the function reads them from ``ctx.params`` — that is the only
surface the improvement pipeline can change.

Module imports are local to each function: ``intelligence`` imports this
package lazily, and a skill must never create an import cycle.
"""
from __future__ import annotations

import re

LOAD_ERRORS: dict[str, str] = {}

BUILTINS = (
    "curiosity-check", "freshness-check", "candidate-qualification",
    "claim-validation", "clip-scoring", "originality-check",
    "feasibility-check", "title-validation", "fact-check",
    "preference-learning",
)


def register_all() -> None:
    from .registry import ManifestError, register

    for name in BUILTINS:
        try:
            register(name, replace=True)
        except (ManifestError, ImportError, AttributeError, OSError, ValueError) as exc:
            LOAD_ERRORS[name] = f"{type(exc).__name__}: {exc}"[:300]


def _plain_phrases(values) -> list[str]:
    """Learned phrases are matched as lower-case plain text, never as regex."""
    out = []
    for v in values or []:
        v = " ".join(re.findall(r"[a-z0-9'’]+", str(v).lower()))
        if v and v not in out:
            out.append(v)
    return out


def _starts_with_phrase(text: str, phrases: list[str]) -> str | None:
    norm = " ".join(re.findall(r"[a-z0-9'’]+", (text or "").lower()))
    for p in phrases:
        if norm == p or norm.startswith(p + " "):
            return p
    return None


# --- curiosity-check --------------------------------------------------------

def curiosity_check(inputs: dict, ctx) -> dict:
    from .. import creative, intelligence

    candidates = inputs.get("candidates") or []
    kept, rejected = intelligence.curiosity_gate(candidates)
    extra = _plain_phrases(ctx.params.get("extra_sensational_openers"))
    if extra:
        still = []
        for c in kept:
            hit = _starts_with_phrase(c.get("title") or "", extra)
            remainder = (c.get("title") or "")[len(hit or ""):]
            if hit and not creative.names_subject(remainder):
                c = dict(c)
                c["rejection_reason"] = "sensational_without_substance"
                rejected.append(c)
            else:
                still.append(c)
        kept = still
    ctx.metrics.update({"in": len(candidates), "kept": len(kept),
                        "rejected": len(rejected),
                        "weak": bool(candidates) and not kept})
    return {"kept": kept, "rejected": rejected}


# --- freshness-check --------------------------------------------------------

def freshness_check(inputs: dict, ctx) -> dict:
    from .. import intelligence

    records = inputs.get("records") or []
    freshness = intelligence.classify_freshness(records)
    ctx.metrics.update({"records": len(records), "label": freshness.get("label")})
    return {"freshness": freshness, "note": intelligence.freshness_note(freshness)}


# --- candidate-qualification ------------------------------------------------

def candidate_qualification(inputs: dict, ctx) -> dict:
    from .. import intelligence

    ctx.use_tool("model")
    outcome = intelligence.ideate(
        inputs["user"], inputs["topic"], inputs.get("records") or [],
        creator=inputs.get("creator"), signals=inputs.get("signals"),
        prior=inputs.get("prior"), steer=inputs.get("steer"),
        preferences=inputs.get("preferences"),
        evidence_limit=inputs.get("evidence_limit"),
        tournament=inputs.get("tournament"),
    )
    stats = outcome.get("stats") or {}
    # ideate() makes its model calls through run_ai directly; the count is
    # observed from its own stats (one develop call per round, plus the
    # premise tournament when it ran), not metered call by call.
    ctx.observe_usage(provider_calls=int(stats.get("rounds") or 0)
                      + (1 if stats.get("tournament_premises") else 0))
    ctx.metrics.update({
        "generated": stats.get("generated", 0), "rounds": stats.get("rounds", 0),
        "qualified": len(outcome.get("candidates") or []),
        "rejected": len(outcome.get("rejected") or []),
        "rescued": stats.get("rescued", 0), "fallback": bool(outcome.get("fallback")),
        "weak": bool(outcome.get("fallback")) or not outcome.get("candidates"),
    })
    return outcome


# --- claim-validation -------------------------------------------------------

def claim_validation(inputs: dict, ctx) -> dict:
    from .. import claims

    review = claims.review_script(
        inputs.get("script") or {}, inputs.get("records") or [],
        topic_name=inputs.get("topic_name") or "",
        concept=inputs.get("concept") or {}, plan=inputs.get("plan"),
        previous=inputs.get("previous"),
    )
    counts: dict[str, int] = {}
    for c in review.get("claims") or []:
        counts[c.get("status") or "?"] = counts.get(c.get("status") or "?", 0) + 1
    ctx.metrics.update({"claims": len(review.get("claims") or []),
                        "by_status": counts,
                        "blocking": sum(counts.get(s, 0) for s in claims.BLOCKING_STATUSES)})
    return review


# --- fact-check (optional model second opinion) -----------------------------

_LOCKED = ("UNSUPPORTED", "DISPUTED", "CREATOR_VERIFICATION_REQUIRED")


def fact_check(inputs: dict, ctx) -> dict:
    """``claims.verify_claims_batch`` with its integrity rule enforced here too:
    a deterministic UNSUPPORTED/DISPUTED/CREATOR_VERIFICATION_REQUIRED status is
    never changed by the model's opinion."""
    from .. import claims
    from .runtime import SkillOutputError

    items = inputs.get("claims") or []
    records = inputs.get("records") or []
    if items and records:
        ctx.charge(provider_calls=1)
    out = claims.verify_claims_batch(inputs.get("user") or {}, items, records)
    for before, after in zip(items, out):
        if before.get("status") in _LOCKED and after.get("status") != before.get("status"):
            raise SkillOutputError(
                "fact-check: a model verdict tried to override a deterministic "
                f"{before.get('status')} status")
    ctx.metrics.update({
        "claims": len(out),
        "model_verdicts": sum(1 for c in out if c.get("model_status")),
        "changed": sum(1 for a, b in zip(items, out) if a.get("status") != b.get("status")),
    })
    return {"claims": out}


# --- originality-check ------------------------------------------------------

def originality_check(inputs: dict, ctx) -> dict:
    """Premise-level near-duplicate check against the channel's own ideas
    (including rejected/archived) and within the batch. Token/field overlap,
    a labelled heuristic — not semantic embedding similarity."""
    from .. import creative, intelligence

    threshold = float(ctx.params.get("threshold", creative.NEAR_DUPLICATE_THRESHOLD))
    prior = inputs.get("prior") or []
    topic = inputs.get("topic")
    results, seen = [], []
    for c in inputs.get("candidates") or []:
        if threshold == creative.NEAR_DUPLICATE_THRESHOLD:
            hits = creative.near_duplicates(c, prior, topic)
        else:
            hits = creative.near_duplicates(c, prior, topic, threshold=threshold)
        similar = [{"title": h.get("title"), "similarity": round(float(h.get("similarity") or 0), 2),
                    "basis": h.get("basis") or "premise", "status": h.get("status")}
                   for h in hits[:3]]
        batch = next((o.get("title") for o in seen
                      if intelligence.concept_similarity(c, o)["duplicate"]), None)
        results.append({"title": c.get("title") or "",
                        "duplicate": bool(similar) or bool(batch),
                        "similar_to": similar, "repeats_in_batch": batch})
        seen.append(c)
    dup = sum(1 for r in results if r["duplicate"])
    ctx.metrics.update({"checked": len(results), "duplicates": dup})
    return {"results": results, "threshold": threshold}


# --- feasibility-check ------------------------------------------------------

def feasibility_check(inputs: dict, ctx) -> dict:
    """How hard each concept is to record by one creator in one sitting, from
    ``creative.quality_scores``'s feasibility score and ``playbook``'s effort
    estimate. The level thresholds are the tunable surface."""
    from .. import creative

    easy_min = float(ctx.params.get("easy_min", 3))
    hard_max = float(ctx.params.get("hard_max", 1))
    creator = inputs.get("creator")
    records = inputs.get("records") or []
    results = []
    for c in inputs.get("candidates") or []:
        try:
            feas = creative.quality_scores(c, records, creator)["feasibility"]
        except Exception as exc:  # noqa: BLE001 - one malformed concept
            results.append({"title": c.get("title") or "", "score": None,
                            "level": "unknown", "reasons": [f"not scored: {exc}"[:160]]})
            continue
        score = feas["score"]
        level = "easy" if score >= easy_min else "hard" if score <= hard_max else "moderate"
        results.append({"title": c.get("title") or "", "score": score,
                        "level": level, "reasons": feas.get("reasons") or []})
    levels = [r["level"] for r in results]
    ctx.metrics.update({"checked": len(results),
                        **{lvl: levels.count(lvl) for lvl in ("easy", "moderate", "hard")}})
    return {"results": results}


# --- title-validation -------------------------------------------------------

def title_validation(inputs: dict, ctx) -> dict:
    """Deterministic title gate: the same generic-packaging, sensational-opener
    and specificity rules the ideation gates use, as one reusable check (e.g.
    for D's three packaging options per idea)."""
    from .. import creative, intelligence

    min_spec = int(ctx.params.get("min_specificity", 2))
    max_len = int(ctx.params.get("max_length", 90))
    banned = _plain_phrases(ctx.params.get("extra_banned_phrases"))
    results = []
    for raw in inputs.get("titles") or []:
        title = (raw or "").strip()
        defects = []
        if len(title) < 12:
            defects.append("too_short")
        if len(title) > max_len:
            defects.append("too_long")
        if creative.GENERIC_TITLE.search(title) or intelligence._GENERIC.search(title):
            defects.append("generic_packaging")
        opener = intelligence._SENSATIONAL_ONLY.match(title)
        if opener and not creative.names_subject(title[opener.end():]):
            defects.append("sensational_without_substance")
        norm = " ".join(re.findall(r"[a-z0-9'’]+", title.lower()))
        hit = next((p for p in banned if f" {p} " in f" {norm} "), None)
        if hit:
            defects.append("learned_banned_phrase")
        spec = creative.title_specificity(title)
        if spec < min_spec:
            defects.append("low_specificity")
        results.append({"title": title, "specificity": spec,
                        "passed": not defects, "defects": defects,
                        **({"phrase": hit} if hit else {})})
    ctx.metrics.update({"checked": len(results),
                        "passed": sum(1 for r in results if r["passed"])})
    return {"results": results}


# --- preference-learning ----------------------------------------------------

def preference_learning(inputs: dict, ctx) -> dict:
    """What one explicit feedback signal teaches: bounded weight deltas and
    memory items. Pure; ``creative_memory.record_signal`` persists it."""
    from .. import creative_memory

    plan = creative_memory.plan_learning(
        inputs["signal"], inputs.get("idea") or {}, inputs.get("note"),
        step=float(ctx.params.get("step", creative_memory.DEFAULT_STEP)),
    )
    ctx.metrics.update({"signal": inputs["signal"], "deltas": len(plan["deltas"]),
                        "items": len(plan["items"]), "learned": plan["learned"]})
    return plan
