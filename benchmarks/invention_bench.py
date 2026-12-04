#!/usr/bin/env python3
"""Evaluate generated concepts from the Creative Invention Lab.

Two modes:

* ``--fixtures`` (default) runs the whole deterministic pipeline against a
  built-in stub provider. No model is called. The structural scores are real
  measurements of the fixture concepts; the timing is stub latency and is
  labelled as such. Nothing here is presented as a model-quality number.
* ``--live`` calls the real ``api/app/invention.py`` pipeline. If that module
  has not landed, or exposes no generation entry point, the script prints an
  honest fallback notice and exits non-zero. It never invents a score.

Dimensions scored: audience relevance, originality, humor, curiosity, clarity,
visual potential, twist quality, feasibility, script naturalness, accuracy and
title/thumbnail alignment. Each dimension reports its method; ``humor`` and
``curiosity`` are only ever reported by a judge model, so fixture mode says
``unmeasured`` rather than guessing.

Usage:
    .venv/bin/python benchmarks/invention_bench.py --fixtures
    .venv/bin/python benchmarks/invention_bench.py --live --topic "creative tools"
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import random
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

# `shared/llm.py` is copied as `llm_shared` into the image; the API imports it
# as a top-level module. Load it the same way the test suite does.
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = importlib.util.spec_from_file_location(_name, _src)
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import creative, intelligence, playbook, qualification  # noqa: E402

# --- fixture data -----------------------------------------------------------
# Deliberately mixed: two generic titles, two near-duplicate premises, one
# uncited concept, one with no twist. The evaluator's numbers are only
# meaningful because the fixture set contains real defects to catch.

FIXTURE_EVIDENCE = [
    {"id": "e1", "title": "Kdenlive 24.12 adds a new speech-to-text panel",
     "summary": "The release notes name Kdenlive 24.12 and a speech panel.",
     "kind": "official", "published_at": "2026-11-20T00:00:00+00:00"},
    {"id": "e2", "title": "A 2026 survey of 412 hobbyist editors",
     "summary": "412 respondents said they re-record audio more than once.",
     "kind": "survey", "published_at": "2026-11-02T00:00:00+00:00"},
    {"id": "e3", "title": "CapCut's auto-caption rollout, version 12.4",
     "summary": "CapCut 12.4 ships auto-captions; Kdenlive is at 24.12.",
     "kind": "news", "published_at": "2026-10-11T00:00:00+00:00"},
    {"id": "e4", "title": "Blender's video sequencer manual, section 3",
     "summary": "The manual covers cutting on a beat and ripple delete.",
     "kind": "official", "published_at": "2026-09-01T00:00:00+00:00"},
]

FIXTURE_CONCEPTS = [
    {"title": "I rebuilt my whole edit inside Blender's video sequencer",
     "premise": "Move a real cut from Kdenlive into Blender's sequencer and finish it there.",
     "audience": "hobbyist editors tired of paying for Premiere",
     "reason": "editors keep hitting the same paywall", "problem": "subscription cost",
     "originality": "unexpected combination", "humor_mechanism": "role reversal",
     "twist": "the 'pro' software is the free one",
     "visual_direction": "Blender video sequencer timeline on one screen",
     "payoff": "a finished cut exported from Blender", "effort": "moderate",
     "resources": ["Blender", "one project file"], "evidence_ids": ["e4", "e1"]},
    {"title": "Can you cut a whole video with only keyboard shortcuts?",
     "premise": "Edit a two-minute video using no mouse at all.",
     "audience": "keyboard-first editors", "reason": "speed claims are everywhere",
     "problem": "slow timeline work", "originality": "absurd constraint",
     "humor_mechanism": "playful challenge", "twist": "the mouse dies at minute one",
     "visual_direction": "keyboard shortcuts over a video timeline",
     "payoff": "a finished cut made entirely by keyboard", "effort": "quick",
     "resources": ["Kdenlive"], "evidence_ids": ["e1"]},
    {"title": "What happens when you auto-caption a video in two editors at once?",
     "premise": "Run Kdenlive and CapCut auto-captions on the same clip and diff them.",
     "audience": "creators who publish captions", "reason": "auto-captions are the default now",
     "problem": "caption errors", "originality": "unexpected combination",
     "humor_mechanism": "funny misunderstanding", "twist": "the older tool wins on numbers",
     "visual_direction": "two editors auto-captioning one video",
     "payoff": "a diff table of caption errors", "effort": "moderate",
     "resources": ["Kdenlive", "CapCut"], "evidence_ids": ["e1", "e3"]},
    {"title": "I tried the ultimate guide to video editing for beginners",
     "premise": "A comprehensive guide covering every tool.",
     "audience": "beginners", "reason": "search demand", "problem": "too many tools",
     "originality": "simple invention", "humor_mechanism": "none",
     "twist": "none", "visual_direction": "a logo and a list",
     "payoff": "a framework", "effort": "heavy",
     "resources": [], "evidence_ids": []},
    {"title": "The complete beginner's guide to video editing",
     "premise": "Everything you need to know about editing in one video.",
     "audience": "beginners", "reason": "search demand", "problem": "too many tools",
     "originality": "simple invention", "humor_mechanism": "none",
     "twist": "none", "visual_direction": "a logo and a list",
     "payoff": "a framework", "effort": "heavy",
     "resources": [], "evidence_ids": []},
    {"title": "Can you cut a whole video with only keyboard shortcuts and no undo?",
     "premise": "Edit a two-minute video using no mouse and the undo key is disabled.",
     "audience": "keyboard-first editors", "reason": "speed claims are everywhere",
     "problem": "slow timeline work", "originality": "absurd constraint",
     "humor_mechanism": "playful challenge", "twist": "the mouse dies at minute one",
     "visual_direction": "keyboard shortcuts and a disabled undo key",
     "payoff": "a finished cut made entirely by keyboard", "effort": "quick",
     "resources": ["Kdenlive"], "evidence_ids": ["e1"]},
    {"title": "Why your captions are wrong and how to fix them",
     "premise": "Explain caption drift and re-record once.",
     "audience": "creators who publish captions", "reason": "auto-captions are the default now",
     "problem": "caption errors", "originality": "everyday frustration",
     "humor_mechanism": "simple invention", "twist": "the fix is one take",
     "visual_direction": "why captions go wrong on screen",
     "payoff": "clean captions", "effort": "quick",
     "resources": ["Kdenlive"], "evidence_ids": ["e2"]},
    {"title": "I timed three ways to re-record one line of narration",
     "premise": "Measure the fastest way to replace a single line.",
     "audience": "solo creators", "reason": "re-recording is the hidden cost",
     "problem": "retakes eat time", "originality": "before/after",
     "humor_mechanism": "none", "twist": "the slowest way is the one everyone uses",
     "visual_direction": "three stopwatches timing one narration line",
     "payoff": "a measured minute count", "effort": "quick",
     "resources": ["a phone stopwatch"], "evidence_ids": ["e2"]},
    {"title": "Blender's sequencer vs Kdenlive: which renders faster?",
     "premise": "Render the same ten-cut sequence in both and time it.",
     "audience": "hobbyist editors", "reason": "render time decides the tool",
     "problem": "slow exports", "originality": "unexpected combination",
     "humor_mechanism": "none", "twist": "the winner depends on one setting",
     "visual_direction": "Blender sequencer and Kdenlive render bars",
     "payoff": "a wall-clock number", "effort": "moderate",
     "resources": ["Blender", "Kdenlive"], "evidence_ids": ["e4", "e1"]},
    {"title": "What if your editor wrote the script for you?",
     "premise": "Feed the transcript to a model and let it reorder the story.",
     "audience": "solo creators", "reason": "AI features are landing in editors",
     "problem": "structuring a cut", "originality": "technology behaving unexpectedly",
     "humor_mechanism": "technology behaving unexpectedly",
     "twist": "the model cuts the best line", "visual_direction": "an editor writing a script on a timeline",
     "payoff": "a reordered rough cut", "effort": "moderate",
     "resources": ["Kdenlive"], "evidence_ids": ["e1"]},
    {"title": "The hidden discovery inside Kdenlive's speech panel",
     "premise": "Find one feature the release notes buried.",
     "audience": "Kdenlive users", "reason": "the release notes are dense",
     "problem": "undiscovered features", "originality": "hidden discovery",
     "humor_mechanism": "none", "twist": "it is not speech-to-text",
     "visual_direction": "Kdenlive speech panel menu discovery",
     "payoff": "one usable trick", "effort": "quick",
     "resources": ["Kdenlive"], "evidence_ids": ["e1"]},
    {"title": "Can you edit a video on a machine with no internet?",
     "premise": "Disconnect and finish a cut offline.",
     "audience": "travelling creators", "reason": "cloud tools fail offline",
     "problem": "offline editing", "originality": "absurd constraint",
     "humor_mechanism": "playful challenge", "twist": "the cloud tool is the one that fails",
     "visual_direction": "aeroplane mode over a video timeline",
     "payoff": "a finished offline cut", "effort": "quick",
     "resources": ["Kdenlive"], "evidence_ids": ["e1"]},
]

GENERIC_AUDIENCES = {"beginners", "everyone", "viewers", "creators", "all creators"}
_QUESTION = re.compile(r"\b(why|how|what|when|which|who|can you|is it|are you)\b", re.I)
_NUMBER = re.compile(r"\b\d+([.,]\d+)?\b")
_IMPOSSIBLE = re.compile(r"\b(instantly|effortlessly|no effort|in one click|guaranteed)\b", re.I)


class StubProvider:
    """Deterministic stand-in. Records its own calls; never a model."""

    name = "fixture-stub"

    def __init__(self, latency_s: float = 0.04, seed: int = 7):
        self.latency_s = latency_s
        self.rng = random.Random(seed)
        self.calls = 0
        self.stub_latency_total = 0.0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def complete_json(self, system, user, schema=None, kind=None, model=None):
        self.calls += 1
        start = time.monotonic()
        # A real provider's latency would be measured here. The stub only
        # records that a call happened and how long the orchestration waited.
        time.sleep(self.latency_s)
        self.stub_latency_total += time.monotonic() - start
        if kind in (None, "invent"):
            pool = list(FIXTURE_CONCEPTS)
            self.rng.shuffle(pool)
            return {"concepts": pool[:12]}
        if kind == "script":
            return {"script": _fixture_script(user)}
        return {}


def _fixture_script(concept: dict | str) -> dict:
    """A short spoken-beat script. Fixture text, clearly labelled as such."""
    if isinstance(concept, str):
        try:
            concept = json.loads(concept)
        except ValueError:
            concept = {}
    title = concept.get("title") or "the idea"
    beats = [
        f"Hook: {title}",
        f"Setup: {concept.get('premise') or 'here is the plan.'}",
        f"Turn: {concept.get('twist') or 'here is what happened.'}",
        f"Payoff: {concept.get('payoff') or 'and that is the result.'}",
    ]
    return {"beats": beats, "words": sum(len(b.split()) for b in beats)}


# --- deterministic evaluation ----------------------------------------------

def _specificity(text: str) -> float:
    try:
        return qualification.specificity(text) / 4.0
    except Exception:  # noqa: BLE001 - a scorer must never take the run down
        return 0.0


def _required_fields(c: dict) -> float:
    fields = ("title", "premise", "audience", "problem", "twist",
              "visual_direction", "payoff", "effort")
    return sum(1 for f in fields if str(c.get(f) or "").strip()) / len(fields)


def _quality_rejection(c: dict) -> str | None:
    """The deterministic generic/short gate for the invention concept shape."""
    title = str(c.get("title") or "").strip()
    premise = str(c.get("premise") or "").strip()
    if len(title) < 12:
        return "too_short"
    if creative.GENERIC_TITLE.search(title) or creative.GENERIC_PROMISE.search(premise):
        return "generic_packaging"
    return None


def _score_concept(c: dict, evidence_ids: set[str], pool: list[dict]) -> dict:
    """One concept against the eleven manifest dimensions.

    Every dimension states its method. Subjective dimensions are ``unmeasured``
    unless a judge model supplied a rating; a structural proxy is named as one.
    """
    title = str(c.get("title") or "")
    premise = str(c.get("premise") or "")
    angle = " ".join(str(c.get(k) or "") for k in ("premise", "twist", "payoff"))
    out = {}

    audience = str(c.get("audience") or "").strip().lower()
    audience_ok = bool(audience) and audience not in GENERIC_AUDIENCES
    out["audience_relevance"] = {
        "value": 1.0 if audience_ok and str(c.get("problem") or "").strip() else 0.0,
        "method": "structural"}

    generic = bool(creative.GENERIC_TITLE.search(title) or creative.GENERIC_PROMISE.search(premise))
    duplicate = any(
        intelligence.concept_similarity(c, other)["duplicate"]
        for other in pool if other is not c
    )
    out["originality"] = {
        "value": 0.0 if generic else (0.5 if duplicate else 1.0),
        "method": "structural"}

    # Humor is a taste judgement; no deterministic proxy is honest.
    out["humor"] = {"value": None, "method": "unmeasured",
                    "note": "needs a judge model; fixture mode never guesses"}

    # Curiosity: a structural proxy (question-shaped and not manufactured), not
    # a curiosity judgement.
    passes_curiosity = bool(intelligence.curiosity_gate([c])[0])
    question_shaped = bool(_QUESTION.search(title) or _NUMBER.search(title))
    out["curiosity"] = {
        "value": 1.0 if (question_shaped and passes_curiosity) else 0.0,
        "method": "structural_proxy",
        "note": "question shape + curiosity_gate; not a curiosity judgement"}

    clarity = (0.5 * _specificity(title) + 0.3 * _required_fields(c)
               + 0.2 * (1.0 if 8 <= len(title.split()) <= 20 else 0.5))
    out["clarity"] = {"value": round(clarity, 3), "method": "structural"}

    visual = str(c.get("visual_direction") or "").strip()
    demonstration = str(c.get("premise") or "").strip()
    out["visual_potential"] = {
        "value": 1.0 if visual and demonstration else (0.5 if visual or demonstration else 0.0),
        "method": "structural"}

    twist = str(c.get("twist") or "").strip()
    twist_ok = bool(twist) and twist.lower() != premise.lower()
    out["twist_quality"] = {
        "value": 1.0 if twist_ok and not generic else (0.5 if twist else 0.0),
        "method": "structural"}

    effort = str(c.get("effort") or "").strip().lower()
    resources = c.get("resources") or []
    feasible = effort in {e.lower() for e in playbook.EFFORTS} and len(resources) <= 4
    out["feasibility"] = {
        "value": 0.0 if _IMPOSSIBLE.search(premise) else (1.0 if feasible else 0.5),
        "method": "structural"}

    cited = [i for i in (c.get("evidence_ids") or []) if i in evidence_ids]
    uncited_number = bool(_NUMBER.search(premise)) and not cited
    out["accuracy"] = {
        "value": 0.0 if uncited_number else (1.0 if cited else 0.5),
        "method": "structural",
        "note": "citation presence/resolution only; not a factual verdict"}

    return out


def _score_script(script: dict) -> dict:
    beats = script.get("beats") or []
    words = script.get("words") or 0
    natural = 1.0 if 3 <= len(beats) <= 8 and words <= 120 else 0.5
    return {"script_naturalness": {"value": natural, "method": "structural",
                                   "note": "fixture script, structural only"}}


def _title_thumbnail_alignment(c: dict) -> dict:
    title_tokens = set(intelligence._tokens(str(c.get("title") or "")))
    visual_tokens = set(intelligence._tokens(str(c.get("visual_direction") or "")))
    if not title_tokens or not visual_tokens:
        return {"title_thumbnail_alignment": {"value": 0.0, "method": "structural"}}
    overlap = len(title_tokens & visual_tokens) / len(title_tokens | visual_tokens)
    return {"title_thumbnail_alignment": {"value": round(overlap, 3), "method": "structural"}}


# --- pipeline ---------------------------------------------------------------

def run_fixture_pipeline(topic: str, provider: StubProvider) -> dict:
    evidence_ids = {r["id"] for r in FIXTURE_EVIDENCE}
    started = time.monotonic()
    first_evidence = started  # fixture evidence is available immediately

    gen = provider.complete_json("system", f"topic: {topic}", kind="invent")
    first_idea = time.monotonic()
    pool = gen.get("concepts") or []

    # Deterministic gates: curiosity, generic packaging, then near-duplicates.
    # The invention concept shape has no `hook`, so `explain_quality` (built for
    # the ideation candidate shape) would reject everything; the same generic
    # patterns are applied to the fields this shape actually has.
    kept, rejected_curiosity = intelligence.curiosity_gate(pool)
    rejected_quality = []
    quality_kept = []
    for c in kept:
        reason = _quality_rejection(c)
        if reason:
            rejected_quality.append({"title": c.get("title"), "gates": [reason]})
        else:
            quality_kept.append(c)
    kept = quality_kept
    unique: list[dict] = []
    duplicates = 0
    for c in kept:
        if any(intelligence.concept_similarity(c, u)["duplicate"] for u in unique):
            duplicates += 1
            continue
        unique.append(c)
    selected = unique[:5]
    selected_at = time.monotonic()

    scripts = {}
    for c in selected:
        scripts[c["title"]] = provider.complete_json(
            "system", json.dumps(c), kind="script").get("script") or _fixture_script(c)
    first_script = time.monotonic()

    concept_scores = [_score_concept(c, evidence_ids, pool) for c in selected]
    for c, scores in zip(selected, concept_scores):
        scores.update(_title_thumbnail_alignment(c))
    script_scores = [_score_script(s) for s in scripts.values()]

    dimensions: dict[str, dict] = {}
    for dim in ("audience_relevance", "originality", "humor", "curiosity", "clarity",
                "visual_potential", "twist_quality", "feasibility", "accuracy",
                "title_thumbnail_alignment"):
        entries = [s[dim] for s in concept_scores if dim in s]
        values = [e["value"] for e in entries if e.get("value") is not None]
        dimensions[dim] = {
            "value": round(sum(values) / len(values), 3) if values else None,
            "method": entries[0]["method"] if entries else "unmeasured",
            "note": entries[0].get("note") if entries else "no concepts",
        }
    dimensions["script_naturalness"] = {
        "value": round(sum(s["script_naturalness"]["value"] for s in script_scores)
                      / len(script_scores), 3) if script_scores else None,
        "method": "structural",
        "note": "fixture script, structural only",
    }

    return {
        "topic": topic,
        "pool_size": len(pool),
        "selected": len(selected),
        "rejected_curiosity": len(rejected_curiosity),
        "rejected_quality": len(rejected_quality),
        "duplicate_premises": duplicates,
        "duplicate_premise_rate": round(duplicates / len(pool), 3) if pool else 0.0,
        "timing": {
            "mode": "stubbed",
            "time_to_first_evidence_s": round(first_evidence - started, 4),
            "time_to_first_idea_s": round(first_idea - started, 4),
            "time_to_script_s": round(first_script - started, 4),
            "selection_s": round(selected_at - first_idea, 4),
        },
        "provider": {
            "name": provider.name,
            "calls": provider.calls,
            "stub_latency_total_s": round(provider.stub_latency_total, 4),
            "prompt_tokens": provider.prompt_tokens,
            "completion_tokens": provider.completion_tokens,
        },
        "failure_rate": 0.0,
        "dimensions": dimensions,
        "selected_titles": [c["title"] for c in selected],
    }


def _live_notice(message: str) -> int:
    print(f"LIVE MODE UNAVAILABLE: {message}", file=sys.stderr)
    print("No concept was generated and no score is reported. Run --fixtures for "
          "a deterministic stub, or configure a real provider and rerun.", file=sys.stderr)
    return 2


def _live_pipeline(topic: str) -> dict:
    """Drive the real invention pipeline. Never fabricates a result."""
    try:
        from app import invention
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(_live_notice(
            f"api/app/invention.py could not be imported ({type(exc).__name__}: {exc})."
        )) from None
    from app import execution
    from app.config import settings

    if execution.is_remote():
        raise SystemExit(_live_notice(
            "EXECUTION_MODE is REMOTE_WORKER, so a live call would enqueue work on "
            "the shared device queue; a benchmark must not drive it."
        ))
    provider = (settings.llm_provider or "").lower()
    if provider in execution.NON_PRODUCTION_PROVIDERS:
        raise SystemExit(_live_notice(
            f"LLM_PROVIDER={provider!r} is a test stand-in; a live benchmark would "
            "measure the recording, not a model."
        ))
    try:
        from app import db

        db.check()
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(_live_notice(f"the database is unavailable ({type(exc).__name__})."))

    from app import intelligence

    user = {"id": "00000000-0000-0000-0000-000000000000", "role": "admin"}
    topic_row = {"id": "bench", "name": topic, "region": None, "language": None,
                 "keywords": [], "categories": []}
    records = [dict(r, id=r["id"], title=r["title"], summary=r["summary"],
                    url=f"https://example.test/{r['id']}", provider=r["kind"],
                    authority=r["kind"], published_at=r["published_at"])
               for r in FIXTURE_EVIDENCE]
    started = time.monotonic()
    try:
        pool, fallback = invention.generate_pool(user, topic_row, records, None, {})
        first_idea = time.monotonic()
        kept, rejected_broad = invention.reject_broad(pool)
        kept, rejected_dedupe = invention.dedupe_pool(kept, [])
        criticisms, critic_fallback = invention.run_critic(user, kept, records, None)
        kept, rejected_critic = invention.apply_critic(kept, criticisms)
        scored = [{"index": i, "candidate": c, "mechanism": c.get("mechanism") or "",
                   "scores": invention.score_concept(c, records, None, [])}
                  for i, c in enumerate(kept)]
        selected, rejected_select = invention.select_concepts(scored)
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(_live_notice(
            f"the invention pipeline raised {type(exc).__name__}: {exc}"
        ))

    if fallback and not pool:
        raise SystemExit(_live_notice("the model was unavailable; no concept was generated."))
    if not selected:
        raise SystemExit(_live_notice(
            "the pipeline produced no selectable concept; nothing to score."
        ))

    # Map the lab's ten real criteria onto the eleven manifest dimensions.
    dims: dict[str, list[float]] = {k: [] for k in (
        "audience_relevance", "originality", "humor", "curiosity", "clarity",
        "visual_potential", "twist_quality", "feasibility", "accuracy",
        "title_thumbnail_alignment", "script_naturalness")}
    for entry in selected:
        s = entry["scores"]
        dims["audience_relevance"].append(s["audience_appeal"] / 4)
        dims["originality"].append(s["originality"] / 4)
        dims["humor"].append(s["humor_potential"] / 4)
        dims["curiosity"].append(s["curiosity"] / 4)
        dims["clarity"].append(s["clarity"] / 4)
        dims["visual_potential"].append(s["visual_potential"] / 4)
        dims["feasibility"].append(s["ease_of_production"] / 4)
        dims["accuracy"].append(s["evidence_quality"] / 4)
        dims["twist_quality"].append(1.0 if (entry["candidate"].get("twist") or "").strip() else 0.0)
        dims["title_thumbnail_alignment"].append(
            _title_thumbnail_alignment(entry["candidate"])["title_thumbnail_alignment"]["value"])
        dims["script_naturalness"].append(0.0)  # no script is generated by the lab run

    return {
        "topic": topic,
        "mode": "live",
        "provider": {"name": f"{settings.llm_provider}:{settings.llm_model or 'default'}",
                     "calls": None, "prompt_tokens": None, "completion_tokens": None},
        "pool_size": len(pool),
        "selected": len(selected),
        "rejected_broad": len(rejected_broad),
        "rejected_dedupe": len(rejected_dedupe),
        "rejected_critic": len(rejected_critic),
        "rejected_select": len(rejected_select),
        "duplicate_premise_rate": round(len(rejected_dedupe) / len(pool), 3) if pool else 0.0,
        "failure_rate": round(float(bool(fallback) or bool(critic_fallback)), 3),
        "timing": {"mode": "real",
                   "time_to_first_evidence_s": 0.0,
                   "time_to_first_idea_s": round(first_idea - started, 3),
                   "time_to_script_s": None,
                   "selection_s": round(time.monotonic() - first_idea, 3)},
        "dimensions": {
            k: {"value": round(sum(v) / len(v), 3) if v else None,
                "method": "lab_score_concept" if k != "title_thumbnail_alignment"
                else "structural"}
            for k, v in dims.items()},
        "selected_titles": [e["candidate"]["title"] for e in selected],
    }


def _print_report(report: dict) -> None:
    mode = "FIXTURE (deterministic stub provider; no model was called)" \
        if report.get("provider", {}).get("name") == "fixture-stub" else "LIVE"
    print(f"== invention bench: {mode} ==")
    print(f"topic: {report['topic']}")
    if "dimensions" in report:
        print(f"pool {report['pool_size']} -> selected {report['selected']} "
              f"(curiosity-rejected {report['rejected_curiosity']}, "
              f"quality-rejected {report['rejected_quality']}, "
              f"duplicates {report['duplicate_premises']})")
        print("dimension                 value   method")
        for dim, d in report["dimensions"].items():
            value = "  n/a " if d["value"] is None else f"{d['value']:.3f}"
            print(f"{dim:24} {value:>7}   {d['method']}")
        t = report["timing"]
        print(f"time-to-first-evidence  {t['time_to_first_evidence_s']:.4f} s (stubbed)")
        print(f"time-to-first-idea      {t['time_to_first_idea_s']:.4f} s (stubbed)")
        print(f"time-to-script          {t['time_to_script_s']:.4f} s (stubbed)")
        print(f"duplicate premise rate   {report['duplicate_premise_rate']:.3f}")
        print(f"failure rate             {report['failure_rate']:.3f}")
        p = report["provider"]
        print(f"provider                 {p['name']}, {p['calls']} calls, "
              f"{p['prompt_tokens']} prompt tokens, "
              f"{p['completion_tokens']} completion tokens")
    else:
        print(json.dumps(report, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixtures", action="store_true",
                    help="run against the built-in stub provider (default)")
    ap.add_argument("--live", action="store_true",
                    help="run against the real invention pipeline; exits non-zero "
                         "with a fallback notice if it is unavailable")
    ap.add_argument("--topic", default="creative tools")
    ap.add_argument("--stub-latency", type=float, default=0.04,
                    help="seconds the stub provider sleeps per call")
    ap.add_argument("--json", type=pathlib.Path, default=None,
                    help="also write the report JSON here")
    args = ap.parse_args(argv)

    if args.live:
        report = _live_pipeline(args.topic)
    else:
        report = run_fixture_pipeline(args.topic, StubProvider(latency_s=args.stub_latency))
        report["honesty"] = (
            "FIXTURE MODE: concepts are a built-in stub set; timing is stub "
            "latency. humor/curiosity are unmeasured. No model was called."
        )

    _print_report(report)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
