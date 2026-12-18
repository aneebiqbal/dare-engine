"""General-purpose creator intelligence.

The pipeline is deterministic where determinism is possible: destination
validation, provenance, deduplication, clustering, evidence storage and scoring
live here. Only the language model proposes angles; every angle must cite
stored evidence and receives a deterministic evidence-based score.

Stages: plan -> retrieve -> verify -> cluster -> qualify -> ideate -> validate
-> save. Counters are written to ``research_runs.counters`` as the run moves.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor, FIRST_COMPLETED, wait

from . import claims as claim_plan
from . import playbook
from . import (calibration, connectors, creative, db, demand, gaps, ideas,
               personalization, platform_rules, qualification, scripts,
               video_discovery)
from .ai import run_ai
from .config import settings
from .editorial import ALGORITHM_VERSION, DIMENSIONS, classify_lifecycle, score_opportunity
from .remote_inference import RemotePending, RunBudgetSpent, RunCancelled
from .users import audit

RESEARCH_WINDOW_DAYS = 14
# The model reads the head of the ranked evidence list (see ``rank_evidence``):
# primary sources first, then news, with a few videos for audience context.
# Six items — the earlier limit — were, on a real run, six video titles and
# nothing a fact could rest on. Fourteen ranked items measure ~2.6k prompt
# tokens on the local 14B model, well inside its context.
CREATIVE_EVIDENCE_LIMIT = 14
MAX_IDEATION_ROUNDS = 3      # at most three model calls
# Rounds after the opening proposal. Two is the ceiling, and it already sits
# inside MAX_IDEATION_ROUNDS (one opening call + two recoveries). When those
# passes and rescue still have nothing to keep, one of the two — never a
# fourth model call — carries the stronger refine / adjacent steer.
MAX_RECOVERY_ROUNDS = min(2, max(0, MAX_IDEATION_ROUNDS - 1))
# Concepts asked for in one develop call. Measured 2026-12-03: four developed
# concepts were 1,715 completion tokens and fit the local worker reply. A
# fifth item in that same reply truncated it and dropped every concept, so
# the schema cap stays here. ``developed_limit`` keeps a fifth only as a
# second call when the clock can still start a script.
# One local structured reply reliably holds four concepts; a fifth/sixth
# requires another develop call when the clock still covers a script reserve.
# Scripts may continue past the run budget via ``continue_scripts``.
# Script-first (Clipdesk 3.0): one creative mission invents many *private*
# premises, develops one winner, and delivers one creator-facing script.
# Full concept objects stay small; the ten-premise pool is compact fields only.
TARGET_CANDIDATES = 1
DEVELOPED_CEILING = 2  # winner + one bounded improvement pass when needed
MAX_SCRIPTS_PER_RUN = 1  # a healthy mission ends with one complete script
# Top-N premise development (mandate §8): rank ~10 premises, then develop the
# strongest few instead of discarding eight of them. Three is the measured
# target — one reply reliably holds four concepts, and a third develop call
# still leaves the script reserve. ``VISIBLE_CONCEPT_TARGET`` is how many of
# the qualified concepts the creator sees; only the best one is scripted.
PREMISE_DEVELOP_TARGET = max(1, int(
    os.environ.get("CLIPDESK_PREMISE_DEVELOP_TARGET", "3") or 3))
VISIBLE_CONCEPT_TARGET = PREMISE_DEVELOP_TARGET
# Compact premises before any full concept. Ten distinct creative mechanisms;
# only the ranked winners steer the single develop call. Measured 2026-12-05:
# 8 premises ~half the cost of 16; 10 is the mandate pool with think=False.
PREMISE_TOURNAMENT_MIN = 8
PREMISE_TOURNAMENT_MAX = 10
# One short premise call. A script still needs its reserve afterwards, so a
# tight clock skips the comparison and develops the usual shortlist.
PREMISE_TOURNAMENT_RESERVE_SECONDS = 70
# Output ceilings per call, in completion tokens. They bound what one model
# reply may cost; the schemas already cap item counts, so these catch a model
# that explains at length inside each item.
# Premises are short fields; the old 9k ceiling was sized for 16 verbose items.
PREMISE_TOURNAMENT_MAX_TOKENS = 4500
CANDIDATE_MAX_TOKENS = 4500


def developed_limit(remaining_seconds: float | None = None) -> int:
    """How many developed concepts this run may keep.

    Script-first keeps one winner. A second developed concept is only for the
    bounded improvement pass when the first fails hard gates and the clock still
    covers a script. A missing clock stays at one.
    """
    if remaining_seconds is None:
        return TARGET_CANDIDATES
    reserve = script_reserve_seconds(None)
    if float(remaining_seconds) >= float(reserve) + PREMISE_TOURNAMENT_RESERVE_SECONDS:
        return DEVELOPED_CEILING
    return TARGET_CANDIDATES


def premise_tournament_allowed(mode: str | None,
                               remaining_seconds: float | None = None) -> bool:
    """Whether this run can compare ~10 compact premises and still start a script.

    Script-first missions (standard, autonomous, complete, deep) always prefer
    the tournament so ten private mechanisms are ranked before one develops.
    Quick stays ideas-only and skips it. A clock that cannot cover the pass plus
    one script develops the shortlist instead.
    """
    current = normalise_mode(mode)
    if current == "quick":
        return False
    if remaining_seconds is None:
        return True
    reserve = script_reserve_seconds(None)
    return float(remaining_seconds) >= float(reserve) + PREMISE_TOURNAMENT_RESERVE_SECONDS


# Seconds that must remain before an optional competing-angles call starts
# (measured ~30-50 s per call on the local 14B model, plus headroom).
ANGLE_CALL_RESERVE = 75
# Audience discovery runs inside the demand stage; it must stay short.
DISCOVER_BUDGET_SECONDS = 4.0
# Active execution time one run may spend (parked time waiting for a worker is
# not counted). A stage that would start after the ceiling is not started: the
# run stops at its last checkpoint, keeps everything already persisted, and is
# marked with the real reason. The ceiling is per mode and configurable; it is
# never extended by a retry.
def normalise_mode(mode: str | None) -> str:
    """The deliverable-named modes, with the old `daily` kept as an alias.

    `quick`        compact ideas from existing context, bounded research, no script
    `standard`     research, invent, select the cream of the crop, write scripts
    `complete`     research, concepts, scripts and production packages
    `deep`         wider evidence and more creative rounds
    `autonomous`   background edition that still finishes one selected video
    """
    text = (mode or "standard").strip().lower()
    return "standard" if text == "daily" else text


def run_budget_for_mode(mode: str) -> int:
    mode = normalise_mode(mode)
    if mode == "quick":
        # Ideas only, one bounded research sweep and one develop call. 90 s was
        # measured to be too tight for even that; 240 s is what the work needs.
        # 2026-12-05: 29 real develop calls averaged 253 s (289 s worst), so a
        # 240 s budget stopped every quick run inside its only model call.
        return int(getattr(settings, "quick_run_budget_seconds", 420) or 420)
    if mode == "deep":
        return int(getattr(settings, "deep_run_budget_seconds", 1500) or 1500)
    if mode == "autonomous":
        return int(getattr(settings, "autonomous_run_budget_seconds", 600) or 600)
    if mode == "complete":
        return int(getattr(settings, "complete_run_budget_seconds", 900) or 900)
    return int(getattr(settings, "run_budget_seconds", 600) or 600)
# Mirrored by dashboard.py (a test pins the two together), so the tuple is
# unchanged. The run itself now gates before it writes angles, so only
# qualified concepts pay for an angle call: ideate -> gate -> angle -> script.
STAGES = (
    "plan", "retrieve", "demand", "cluster", "gap", "qualify", "ideate",
    "angle", "gate", "script", "validate", "save",
)

# Seconds that must remain AFTER a stage begins so later work still fits inside
# a ten-minute (600s) daily run. Scaled by mode budget / 600. A stage that would
# leave less than its reserve is skipped (or the run stops) at a checkpoint.
# Script keeps min_script_budget_seconds as its hard floor.
_STAGE_TAIL_RESERVE_AT_600 = {
    "plan": 560,
    "retrieve": 450,
    "demand": 400,
    "cluster": 380,
    "gap": 340,
    "qualify": 300,
    "ideate": 180,
    "angle": 160,
    "gate": 150,
    "script": 0,
    "validate": 0,
    "save": 0,
}


def stage_tail_reserve(stage: str, budget_seconds: int) -> float:
    """Minimum seconds that must remain when ``stage`` starts."""
    base = _STAGE_TAIL_RESERVE_AT_600.get(stage)
    if base is None:
        return 0.0
    # A true share of the run: a 420 s run reserves 70% of each tail, not the
    # full 600 s figure (which no run shorter than ten minutes could ever meet).
    scale = float(budget_seconds or 600) / 600.0
    return float(base) * scale


def stage_fits(stage: str, deadline_epoch: float, budget_seconds: int,
               active_seconds: float | None = None) -> bool:
    """True when starting ``stage`` still leaves its reserved tail.

    Quick runs (under 5 minutes) keep the older single-ceiling behaviour; the
    ten-minute daily path is where stage shares matter.

    ``active_seconds`` is this run's accumulated execution time. When it is
    supplied, the decision uses the generation budget left (ceiling minus work
    already done) instead of the wall clock, so time spent queued behind an
    unavailable computer cannot starve a later stage. Measured 2026-12-07: a run
    parked 310 s behind other work was refused its creative stage as though it
    had spent its whole 600 s, having done 65 s of work and 0 s of inference.
    """
    if int(budget_seconds or 0) < 300:
        return True
    if active_seconds is None:
        remaining = _effective(deadline_epoch) - time.time()
    else:
        remaining = float(budget_seconds) - float(active_seconds)
    return remaining >= stage_tail_reserve(stage, budget_seconds)


# A run may wait for an unavailable computer, but not forever: this bounds the
# mission independently of the generation budget above.
MISSION_LIFETIME_SECONDS = float(
    getattr(settings, "research_mission_lifetime_seconds", 3600) or 3600)


def _remaining_active(counters: dict, budget_seconds: int) -> float:
    """Generation budget left: the ceiling minus work already done."""
    return max(0.0, float(budget_seconds or 0)
               - float((counters or {}).get("active_seconds") or 0.0))


def _mission_expired(counters: dict | None) -> bool:
    """True once the run has been alive past the bounded mission lifetime."""
    start = float((counters or {}).get("started_epoch") or 0.0)
    return start > 0 and (time.time() - start) >= MISSION_LIFETIME_SECONDS

SYSTEM = (
    "You are a creator-intelligence editor. From the evidence below you write "
    "specific, recordable video opportunities for this topic and audience. "
    "Prefer ideas that are easy to film in one sitting, instantly understandable, "
    "and catchy enough that a stranger would click — a clear hook and practical "
    "payoff, never vague topics or empty clickbait. Ground the premise in an "
    "audience frustration when the evidence has one. Entertaining and accessible "
    "beats a technical comparison or a restated article or video title. "
    "Reject technical explainers, generic tutorials, product summaries, "
    "article recommendations, and predictable 'I try X' packaging. Every "
    "candidate must cite at least one evidence id exactly. Never invent a source, "
    "a statistic or a quote. Reject vague topics. Return JSON only."
)

# Integrity / duplicate gates that must never ship, even as a rescued idea.
# Mirrored from ``calibration``: a hard gate is a hard rejection, while
# uncertainty and repairable weaknesses can still be rescued or refined.
RESCUE_BLOCKERS = frozenset(calibration.HARD_GATES) | {
    # Mission 031.1: "research never finishes empty" must not mean an
    # unwatchable explanation or a simulation claiming proof is stored as a
    # daily opportunity. These are viewer-experience and integrity failures,
    # not polish.
    "no_viewer_experience",
    "simulation_as_proof",
}
# Creative defects that are integrity issues, not polish issues.
RESCUE_BLOCKING_DEFECTS = frozenset(calibration.HARD_DEFECTS)

CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    # Lengths are deliberately not enforced here: one short field
                    # in one candidate must not discard the whole result. The
                    # deterministic critic judges substance; this schema only
                    # guarantees structure and a citation.
                    # No length caps here, deliberately: a verbose reply must
                    # still validate (one long field must not cost the run all
                    # four concepts). Brevity is asked for in the instruction
                    # and bounded by max_tokens, not by rejecting the reply.
                    "title": {"type": "string", "minLength": 1},
                    "angle": {"type": "string"},
                    "audience": {"type": "string"},
                    "why_now": {"type": "string"},
                    "hook": {"type": "string"},
                    "promise": {"type": "string"},
                    "audience_problem": {"type": "string"},
                    "premise": {"type": "string"},
                    "demonstration": {"type": "string"},
                    "visible_result": {"type": "string"},
                    "viewer_transformation": {"type": "string"},
                    "unique_contribution": {"type": "string"},
                    # Enums are deliberately NOT enforced in the generation
                    # contract. Measured 2026-12-05: qwen3.6:35b-mlx wrote
                    # "MYTH_TESTING" for an archetype, and the enum made the
                    # whole reply a schema mismatch — so a run with four good
                    # concepts saved zero ideas. `playbook.archetype_of`
                    # already maps an unknown value from the title, and effort
                    # is advisory. Structure is required; vocabulary is not.
                    "experiment_status": {"type": "string"},
                    # Creative Playbook (api/app/playbook.py).
                    "archetype": {"type": "string"},
                    "why_keep_watching": {"type": "string"},
                    "effort": {"type": "string"},
                    "humor_mechanism": {"type": "string"},
                    "mechanism": {"type": "string"},
                    # Mission 031 viewer-experience contract.
                    "surprise": {"type": "string"},
                    "creator_action": {"type": "string"},
                    # Mission 031.1: what kind of experiment this is.
                    "experiment_class": {"type": "string"},
                    "source_ids": {
                        "type": "array", "minItems": 1,
                        # A candidate may cite several corroborating sources; a
                        # cap that is too low drops valid angles as a schema
                        # mismatch. Eight is bounded, not unlimited.
                        "maxItems": 8,
                        "items": {"type": "string", "minLength": 1},
                    },
                    "ratings": {
                        "type": "object",
                        "properties": {
                            dim: {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "rating": {"type": "number", "minimum": 0, "maximum": 4},
                                    "rationale": {"type": "string"},
                                    "evidence_ids": {
                                        "type": "array", "items": {"type": "string"}, "maxItems": 4,
                                    },
                                },
                                "required": ["rating", "rationale"],
                            }
                            for dim in DIMENSIONS
                        },
                    },
                },
                "required": [
                    "title", "angle", "source_ids",
                ],
            },
            "maxItems": 5,
        }
    },
    "required": ["candidates"],
}

# A fallback contract without the concept fields, used only when the creative
# model fails the full contract. The deterministic critic still rejects an
# undeveloped concept, so a fallback can never ship a broad subject as-is.
LEGACY_CANDIDATE_SCHEMA = json.loads(json.dumps(CANDIDATE_SCHEMA))
_legacy_required = LEGACY_CANDIDATE_SCHEMA["properties"]["candidates"]["items"]["required"]
LEGACY_CANDIDATE_SCHEMA["properties"]["candidates"]["items"]["required"] = [
    r for r in _legacy_required if r not in creative.CONCEPT_FIELDS
]
# An ideation answer with no candidate is never valid. Schema-constrained
# decoding (CLIPDESK_OLLAMA_FORMAT=schema) takes the shortest path the grammar
# allows: with no minimum, qwen3.8:27b-mlx answered `{"candidates": []}` in
# five tokens and whole runs saved 0 ideas (runs 0dccc051, 9d1ecd18).
LEGACY_CANDIDATE_SCHEMA["properties"]["candidates"]["minItems"] = 1
# The quality gate rejects a concept without a hook; ask for one.
LEGACY_CANDIDATE_SCHEMA["properties"]["candidates"]["items"]["required"] = [
    "title", "angle", "hook", "source_ids",
]


# Quick mode: three ideas, six short fields, one call. Measured 2026-12-05 on
# this machine (qwen3:4b, warm): 3 valid cited ideas in 6.1 s and ~270 output
# tokens, against 253 s / ~6,200 tokens for the full develop contract. The
# full contract stays for standard, complete and deep.
QUICK_CANDIDATES = 3
QUICK_EVIDENCE_LIMIT = 6
QUICK_MAX_TOKENS = 900
QUICK_CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array", "minItems": 1, "maxItems": QUICK_CANDIDATES + 2,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1},
                    "hook": {"type": "string"},
                    "angle": {"type": "string"},
                    "premise": {"type": "string"},
                    "demonstration": {"type": "string"},
                    "visible_result": {"type": "string"},
                    "source_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "hook", "angle", "premise", "demonstration",
                             "source_ids"],
            },
        },
    },
    "required": ["candidates"],
}


CONTEXT_ONLY_SCHEMA = json.loads(json.dumps(QUICK_CANDIDATE_SCHEMA))
CONTEXT_ONLY_SCHEMA["properties"]["candidates"]["items"]["properties"].pop("source_ids")
CONTEXT_ONLY_SCHEMA["properties"]["candidates"]["items"]["required"] = [
    "title", "hook", "angle", "premise", "demonstration"]


def context_only_ideas(user: dict, topic: dict, creator: dict | None,
                       run_id: str | None = None) -> int:
    """Concepts from the creator's own context when no source answered.

    They cite nothing and are stored without sources, so they can only ever be
    delivered as exploratory ideas labelled not evidence-backed. The prompt
    forbids facts and figures: with no evidence there is nothing to check one
    against. Returns the number stored; 0 on any failure, never an exception.
    """
    try:
        result, fallback = run_ai(
            user, "topics", "topic_candidates", SYSTEM,
            f"{creator_brief(creator, topic)}Topic: {topic['name']}\n\n"
            "No research source could be reached, so there is NO evidence. "
            f"Propose exactly {QUICK_CANDIDATES} original video ideas this creator could "
            "film from what they already know and own. For each: a title under 12 "
            "words; a hook; an angle; a premise; a demonstration (what is shown or "
            "done on camera). One sentence per field. Do not state statistics, "
            "dates, study results, news or any measured outcome.\n",
            CONTEXT_ONLY_SCHEMA,
            model=(getattr(settings, "quick_model", "") or settings.creative_model
                   or settings.script_model or None),
            durable=False, max_tokens=QUICK_MAX_TOKENS, think=False,
        )
        if fallback or not result:
            return 0
        rows = []
        for raw in (result.get("candidates") or [])[:QUICK_CANDIDATES]:
            if not isinstance(raw, dict) or not str(raw.get("title") or "").strip():
                continue
            concept = {k: raw.get(k) for k in ("premise", "demonstration", "visible_result")
                       if isinstance(raw.get(k), str) and raw.get(k).strip()}
            rows.append({"title": raw["title"], "hook": raw.get("hook"),
                         "angle": raw.get("angle"), "premise": raw.get("premise"),
                         "concept": concept, "sources": [], "evidence_refs": []})
        return persist_creative(topic["id"], "concept", rows, run_id=run_id) if rows else 0
    except Exception:  # noqa: BLE001 - a fallback that fails is simply no fallback
        return 0


def deterministic_context_ideas(user: dict, topic: dict, creator: dict | None,
                                 run_id: str | None = None) -> int:
    """Labelled exploratory concepts with no model and no evidence at all.

    Used only when the model-backed context fallback also fails (no device, no
    quota, no key). Every concept is an original experiment built from the
    channel's own pillars, cites nothing, and is marked PROPOSED_EXPERIMENT so
    nothing here can be mistaken for a finding.
    """
    try:
        name = str(topic.get("name") or "this subject").strip()
        pillars = [str(p).strip() for p in ((creator or {}).get("pillars") or [])
                   if str(p).strip()]
        seeds = pillars or ["experiments", "everyday technology", "creative tools"]
        shapes = [
            ("myth_testing", "put the advice everyone repeats about {s} on camera and watch it fail or hold"),
            ("absurd_constraint", "try the opposite of the normal way to use {s} and film what breaks first"),
            ("before_after_transformation", "take the messiest everyday {s} problem and make the fix visible in one take"),
            ("playful_challenge", "turn a boring {s} task into a scored challenge a friend can judge"),
            ("hidden_discovery", "show the {s} setting nobody notices and what it actually does"),
        ]
        rows = []
        for i, (mech, angle) in enumerate(shapes[:QUICK_CANDIDATES]):
            seed = seeds[i % len(seeds)]
            title = f"{name}: the {mech.replace('_', ' ')} nobody tried"
            rows.append({
                "title": title[:120],
                "hook": f"What actually happens when you {angle.format(s=seed)}?",
                "angle": angle.format(s=seed).capitalize(),
                "premise": f"A first-person test of {seed}, filmed in one sitting.",
                "demonstration": angle.format(s=seed).capitalize() + "; the result is on camera.",
                "visible_result": "A clear win, fail or surprise the viewer can see.",
                "concept": {"mechanism": mech, "experiment_status":
                            "PROPOSED_EXPERIMENT", "sources": [],
                            "evidence_refs": []},
                "sources": [], "evidence_refs": [],
            })
        return persist_creative(topic["id"], "concept", rows, run_id=run_id) if rows else 0
    except Exception:  # noqa: BLE001 - never fail a run from the fallback
        return 0


def quick_prompt(topic: dict, shown: list[dict], creator: dict | None) -> str:
    """The whole Quick brief: who it is for, the evidence, and the shape."""
    return (
        f"{creator_brief(creator, topic)}"
        f"Topic: {topic['name']}\n\n"
        + _EVIDENCE_PREAMBLE + "\n"
        + json.dumps(shown, ensure_ascii=False)
        + f"\n\nReturn exactly {QUICK_CANDIDATES} distinct, original video ideas this "
          "creator could film. For each: a title under 12 words; a hook (the first "
          "spoken line); an angle (what makes it different); a premise; a "
          "demonstration (what is shown or done on camera); the visible result. One "
          "sentence per field. Cite the evidence ids each idea rests on in "
          "source_ids. Do not state a measured result that the evidence does not give.\n"
    )


# Optional self-ratings are advisory-only and were costing ~2,800 completion
# tokens per ideation call. The required contract drops them; deterministic
# scoring and the on-demand editorial review still cover those dimensions.
CANDIDATE_GENERATE_SCHEMA = json.loads(json.dumps(CANDIDATE_SCHEMA))
CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]["items"]["properties"].pop(
    "ratings", None
)
# Script-first develops the ranked top-N premises (default three) and keeps one
# script. Four fit one local structured reply (a fifth truncated it, measured
# 2026-12-03), so the cap leaves one spare slot and no more.
CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]["maxItems"] = max(
    4, TARGET_CANDIDATES + 2)
CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]["minItems"] = 1
# Schema-constrained decoding writes ONLY required fields (shortest valid
# path). With just title/angle/source_ids required, the model omitted the hook
# and every concept field, and all 12 concepts of a 3-round run (8b3251e9)
# failed the `too_short` hook gate and the creative critic. Every field a gate
# or the critic reads is therefore required in the generation contract.
CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]["items"]["required"] = [
    "title", "angle", "audience", "why_now", "hook", "promise",
    # viewer_transformation restates the promise; it is optional so the
    # three playbook fields cost no extra completion tokens (2026-12-03).
    *(f for f in creative.CONCEPT_FIELDS if f != "viewer_transformation"),
    "source_ids",
]

# Concise premise tournament (mandate §8): title + premise + archetype +
# effort + citation. No hook/script fields — those come in the develop call.
PREMISE_TOURNAMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "minItems": PREMISE_TOURNAMENT_MIN,
            "maxItems": PREMISE_TOURNAMENT_MAX,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    # No length caps: a model that writes a 220-character
                    # premise must not lose the whole reply (measured
                    # 2026-12-05 — that exact mismatch cost the tournament).
                    # Brevity is asked for in the instruction; max_tokens
                    # bounds the worst case.
                    "title": {"type": "string", "minLength": 1},
                    "premise": {"type": "string", "minLength": 1},
                    "archetype": {"type": "string"},
                    "effort": {"type": "string"},
                    "source_ids": {
                        "type": "array", "minItems": 1, "maxItems": 4,
                        "items": {"type": "string", "minLength": 1},
                    },
                },
                "required": [
                    "title", "premise", "archetype", "effort", "source_ids",
                ],
            },
        },
    },
    "required": ["candidates"],
}


# --- topics ---------------------------------------------------------------

def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:80] or "topic"


def create_topic(actor_id: str | None, name: str, categories=None, keywords=None,
                 region=None, language=None) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO topics (slug, name, categories, keywords, region, language) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name "
                "RETURNING id, slug, name, categories, keywords, region, language, enabled",
                (_slug(name), name, list(categories or []), list(keywords or []),
                 region, language),
            )
            row = cur.fetchone()
    topic = _serialize(row)
    audit(actor_id, "topic.create", "topic", topic["id"], {"name": name})
    return topic


def _serialize(row) -> dict:
    return {
        "id": str(row[0]), "slug": row[1], "name": row[2],
        "categories": row[3] or [], "keywords": row[4] or [],
        "region": row[5], "language": row[6],
        "enabled": row[7] if len(row) > 7 else True,
    }


def get_topic(topic_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, slug, name, categories, keywords, region, language, enabled "
                "FROM topics WHERE id = %s", (topic_id,),
            )
            row = cur.fetchone()
    return _serialize(row) if row else None


def list_topics(only_enabled: bool = False) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, slug, name, categories, keywords, region, language, enabled "
                "FROM topics " + ("WHERE enabled = true " if only_enabled else "")
                + "ORDER BY name"
            )
            rows = cur.fetchall()
    return [_serialize(r) for r in rows]


def update_topic(topic_id: str, **fields) -> dict | None:
    allowed = {"name", "categories", "keywords", "region", "language", "enabled"}
    sets = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not sets:
        return get_topic(topic_id)
    assignments = ", ".join(f"{k} = %s" for k in sets)
    values = list(sets.values())
    if "name" in sets:
        assignments += ", slug = %s"
        values.append(_slug(sets["name"]))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE topics SET {assignments} WHERE id = %s", values + [topic_id]
            )
    return get_topic(topic_id)


# --- retrieval ------------------------------------------------------------

MAX_QUERIES = 4
# A channel can hold up to 10 references (`_channel_references`); reading only
# three silently discarded the rest of the creator's own keyless video sources.
MAX_REFERENCE_FEEDS = 10
# Channels already discovered for a topic are free to expand: their public
# upload feeds need no key, so a topic's video evidence grows run over run.
MAX_EXPANSION_FEEDS = 8
_QUERY_FILLER = {"explained", "news", "latest", "history", "guide", "analysis"}


def _queries(topic: dict) -> list[str]:
    """At most four bounded search queries: the topic name, then its keywords."""
    seen = []
    for term in [topic["name"], *(topic.get("keywords") or [])]:
        # Search APIs treat question marks and quotes as syntax or noise.
        term = " ".join(re.sub(r"[?!\"“”]", " ", term or "").split())
        if term and term.lower() not in [q.lower() for q in seen]:
            seen.append(term)
    return seen[:MAX_QUERIES]


def _youtube_block_reason() -> str | None:
    """Why YouTube must not be asked right now (its daily quota was seen used
    up), or None. Whether a key exists at all is `_youtube_configured`."""
    try:
        from .keys import resolve

        key = resolve("youtube")
    except Exception:  # noqa: BLE001
        return None
    if not key:
        return None
    try:
        return connectors.youtube_skip_reason(key)
    except Exception:  # noqa: BLE001 - quota state is advisory
        return None


def _youtube_configured() -> bool:
    try:
        from .keys import resolve

        return bool(resolve("youtube"))
    except Exception:
        return False


_reddit_brave_cache: dict = {}
_REDDIT_BRAVE_CACHE_SECONDS = 20.0


def _reddit_and_brave_configured() -> tuple[bool, bool]:
    """One round trip for both, not two separate ``resolve()`` calls; bounded,
    so a slow credential store cannot delay a run's planning stage — the same
    "a slow source cannot block the pipeline" principle ``collect_evidence``
    already applies to providers, applied here before that deadline clock
    even starts. Cached briefly: ``source_plan`` can run more than once for
    the same topic (resume, a second display call) within one request."""
    cached = _reddit_brave_cache.get("value")
    if cached and time.monotonic() - _reddit_brave_cache.get("at", 0.0) < _REDDIT_BRAVE_CACHE_SECONDS:
        return cached

    def _check() -> tuple[bool, bool]:
        from .keys import configured_many

        values = configured_many(("reddit_client", "reddit_secret", "brave"))
        return (bool(values.get("reddit_client") and values.get("reddit_secret")),
                bool(values.get("brave")))

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        # NOT a `with` block: its __exit__ shuts the pool down with
        # wait=True, which would block on the very thread this timeout is
        # supposed to stop waiting for. `wait=False` (as `collect_evidence`
        # already does for its own pool) lets the slow call finish on its
        # own time without this function waiting for it.
        result = pool.submit(_check).result(timeout=2.0)
    except Exception:
        result = (False, False)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    _reddit_brave_cache["value"] = result
    _reddit_brave_cache["at"] = time.monotonic()
    return result


_socialcrawl_cache: dict = {}
_SOCIALCRAWL_CACHE_SECONDS = 20.0


def _socialcrawl_settings_cached() -> dict:
    """Bounded, cached ``socialcrawl.configured()``/``enabled()``/
    ``get_settings()`` — same principle as ``_reddit_and_brave_configured``:
    a slow settings/credential store must not delay a run's planning stage.
    ``platforms_for_topic`` itself makes no DB call, so it is not cached here
    and is called fresh per topic by the caller."""
    cached = _socialcrawl_cache.get("value")
    if cached and time.monotonic() - _socialcrawl_cache.get("at", 0.0) < _SOCIALCRAWL_CACHE_SECONDS:
        return cached

    def _check() -> dict:
        from . import socialcrawl as sc
        from .keys import configured_many

        configured = configured_many(("socialcrawl",))["socialcrawl"]
        settings_row = sc.get_settings() if configured else None
        enabled = bool(configured and settings_row and settings_row.get("enabled"))
        return {
            "configured": configured, "enabled": enabled,
            "disabled_platforms": (settings_row or {}).get("disabled_platforms") or [],
        }

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        result = pool.submit(_check).result(timeout=2.0)
    except Exception:
        # A slow settings read is transient: do not cache the fallback, or a
        # single timeout would disable SocialCrawl for the whole cache window.
        return {"configured": False, "enabled": False, "disabled_platforms": []}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    _socialcrawl_cache["value"] = result
    _socialcrawl_cache["at"] = time.monotonic()
    return result


def _plan_categories(topic: dict, persona: dict | None = None) -> list[str]:
    """Feed categories for a topic: its own, else derived from its text, else
    from the channel's stated category/niche. Never a default vertical."""
    own = [c.lower() for c in (topic.get("categories") or [])
           if c and c.lower() in connectors.CURATED_FEEDS]
    if own:
        return own[:3]
    derived = connectors.categories_for_text(
        topic.get("name") or "", *(topic.get("keywords") or [])
    )
    if derived:
        return derived
    persona = persona or {}
    return connectors.categories_for_text(
        str(persona.get("category") or ""), str(persona.get("niche") or "")
    )


def gdelt_queries(topic: dict) -> list[str]:
    """At most two well-formed GDELT queries for one run, never one per query.

    The first asks for the topic's own words; the second for the subject's
    terms (see ``connectors.concept_terms``) when the topic has any."""
    name = " ".join(re.sub(r"[?!\"“”]", " ", topic.get("name") or "").split())
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name)
             if len(w) >= 3 and w.lower() not in _STOP and w.lower() not in _ASKING]
    out: list[str] = []
    concepts = connectors.concept_terms(name, *(topic.get("keywords") or []))
    multi = [c for c in concepts if " " in c][:4]
    if multi:
        out.append(connectors.gdelt_query(multi))
    if words:
        out.append(connectors.gdelt_query([" ".join(words[:5])]))
    return [q for q in out if q][:connectors.MAX_GDELT_QUERIES_PER_RUN]


def source_plan(topic: dict, persona: dict | None = None,
                references: list[dict] | None = None) -> dict:
    """Deterministic source routing for one topic.

    Returns ``{"sources": [{source, reason, ...}], "skipped": [{source,
    reason}], "categories": [...], "feeds": [(category, url)], "reference_feeds":
    [(name, url)]}``. Only sources that work are planned; Hacker News is never
    planned, and providers without a connector or credentials are listed under
    ``skipped`` with the honest reason instead of being imitated.
    """
    sources: list[dict] = []
    skipped: list[dict] = []
    # Quota-aware: a key whose daily quota is used up is skipped with the
    # plain reason (until midnight Pacific), not planned and refused again.
    youtube_reason = _youtube_block_reason() if _youtube_configured() else None
    if _youtube_configured() and youtube_reason is None:
        sources.append({"source": "youtube",
                        "reason": "what viewers already watch and ask about "
                                  "this subject (audience questions, not facts)",
                        "role": "audience"})
    elif youtube_reason:
        skipped.append({"source": "youtube", "reason": youtube_reason})
    else:
        skipped.append({"source": "youtube",
                        "reason": "no YouTube Data API key configured"})
    sources.append({"source": "gdelt",
                    "reason": "recent news coverage of the subject (at most "
                              f"{connectors.MAX_GDELT_QUERIES_PER_RUN} queries "
                              "per run; it is rate limited)",
                    "role": "news"})
    categories = _plan_categories(topic, persona)
    feeds = connectors.curated_for(categories)
    if feeds:
        classes: dict[str, int] = {}
        for _, url in feeds:
            kind = connectors.authority_class("rss", url)
            classes[kind] = classes.get(kind, 0) + 1
        primary = classes.get("official", 0) + classes.get("authoritative", 0)
        sources.append({
            "source": "rss",
            "reason": (
                f"{primary} official and research feed(s) and "
                f"{classes.get('news', 0)} news feed(s) for "
                + ", ".join(categories)
            ),
            "categories": categories, "feeds": len(feeds),
            "feed_classes": classes, "role": "facts",
        })
    else:
        skipped.append({"source": "rss",
                        "reason": "no curated feed category matches this topic"})
    reference_feeds: list[tuple[str, str]] = []
    for reference in references or []:
        url = connectors.reference_feed_url(reference.get("resolved_id"))
        if url and url not in [u for _, u in reference_feeds]:
            reference_feeds.append((reference.get("name") or "reference", url))
        if len(reference_feeds) >= MAX_REFERENCE_FEEDS:
            break
    if reference_feeds:
        sources.append({
            "source": "references",
            "reason": f"recent uploads from {len(reference_feeds)} reference "
                      "channel(s) you added",
            "feeds": len(reference_feeds), "role": "audience",
        })
    expansion_feeds = _topic_channel_feeds(topic.get("id"))
    if expansion_feeds:
        sources.append({
            "source": "channel_expansion",
            "reason": f"recent uploads from {len(expansion_feeds)} channel(s) "
                      "already discovered for this topic (keyless)",
            "feeds": len(expansion_feeds), "role": "audience",
        })
    if not reference_feeds and not expansion_feeds and "youtube" not in {
            s["source"] for s in sources}:
        # The exact limitation, not a silent empty video lane. There is no
        # permitted keyless topic→video route: SearXNG has no video engine,
        # GDELT/RSS/GitHub/Stack Exchange return articles, and the only
        # keyless video endpoint is a channel's public upload feed, which
        # needs a channel id. Say so, and name the two ways in.
        skipped.append({
            "source": "keyless_video",
            "reason": "no YouTube Data API key and no channel seed: a video "
                      "lane needs either a key or a channel id. Add a "
                      "reference channel (a youtube.com/channel/UC… URL "
                      "resolves with no key) or configure a YouTube key.",
        })
    # SocialCrawl is the primary multi-platform provider when enabled.
    # Bounded + cached (see _socialcrawl_settings_cached) for the same reason
    # _reddit_and_brave_configured is: a slow settings/credential store must
    # not delay planning, which runs before collect_evidence's own deadline
    # clock even starts.
    socialcrawl_platforms: list[str] = []
    sc_info = _socialcrawl_settings_cached()
    if sc_info["enabled"]:
        from . import socialcrawl as sc

        socialcrawl_platforms = sc.platforms_for_topic(
            topic.get("name") or "", categories,
            disabled=sc_info["disabled_platforms"],
        )
        sources.append({
            "source": "socialcrawl",
            "reason": "primary permitted multi-platform research via SocialCrawl "
                      f"({', '.join(socialcrawl_platforms) or 'topic-routed'})",
            "role": "audience",
            "platforms": socialcrawl_platforms,
            "provider": "socialcrawl",
            "endpoint": "/v1/search/multi",
        })
    elif sc_info["configured"]:
        skipped.append({"source": "socialcrawl",
                        "reason": "key configured but SocialCrawl disabled in admin"})
    else:
        skipped.append({"source": "socialcrawl", "reason": "no credentials"})

    reddit_ok, brave_ok = _reddit_and_brave_configured()
    # Native Reddit/Brave remain optional fallbacks when SocialCrawl is off.
    if "socialcrawl" not in {s["source"] for s in sources}:
        if reddit_ok:
            sources.append({
                "source": "reddit",
                "reason": "recurring problems and real user experience with this "
                          "subject (a community observation, not a fact on its own)",
                "role": "audience",
            })
        else:
            skipped.append({"source": "reddit", "reason": "no credentials"})
        if brave_ok:
            sources.append({
                "source": "web_search",
                "reason": "general web coverage beyond the curated feeds",
                "role": "facts",
            })
            sources.append({
                "source": "quora",
                "reason": "indexed Quora questions on this subject (discovery "
                          "only, not an official Quora API)",
                "role": "audience",
            })
        else:
            skipped.append({"source": "web_search", "reason": "no credentials"})
            skipped.append({"source": "quora",
                            "reason": "no credentials (Quora has no official "
                                      "search API; this needs a Brave Search key)"})
    else:
        if reddit_ok:
            skipped.append({"source": "reddit",
                            "reason": "covered by SocialCrawl multi search (fallback idle)"})
        if brave_ok:
            skipped.append({"source": "web_search",
                            "reason": "SocialCrawl is primary; Brave kept as optional fallback"})
            skipped.append({"source": "quora",
                            "reason": "SocialCrawl is primary; Quora indexed discovery idle"})
    # Keyless lanes for software / developer topics. Releases are the project's
    # own notes (facts). Issues and Stack Exchange are audience problems.
    software = connectors.is_software_topic(
        topic.get("name") or "", " ".join(topic.get("keywords") or []))
    if software:
        from . import topic_discovery

        repos = topic_discovery.repos_for_text(
            topic.get("name") or "", " ".join(topic.get("keywords") or []))
        if repos:
            sources.append({
                "source": "github_releases",
                "reason": "public GitHub release feeds for "
                          + ", ".join(repos)
                          + " (the project's own notes; keyless Atom)",
                "role": "facts",
                "repos": repos,
            })
        else:
            skipped.append({
                "source": "github_releases",
                "reason": "software topic with no mapped project release feed",
            })
        sources.append({
            "source": "github_issues",
            "reason": "public GitHub issues naming this tool or topic "
                      "(audience problems; keyless, rate limited)",
            "role": "audience",
        })
        sources.append({
            "source": "stackexchange",
            "reason": "Stack Overflow questions on this subject "
                      "(audience problems; keyless, rate limited)",
            "role": "audience",
        })
    else:
        # Keyless audience-problem lanes are planned for EVERY topic, not just
        # software: they are the safety net when the topic's curated feeds or
        # news index are unreachable (a dead RSS host or an exhausted index
        # must never leave a run with zero evidence).
        sources.append({
            "source": "github_issues",
            "reason": "public GitHub issues naming this subject "
                      "(audience problems; keyless, rate limited)",
            "role": "audience",
        })
        sources.append({
            "source": "stackexchange",
            "reason": "Stack Exchange questions on this subject "
                      "(audience problems; keyless, rate limited)",
            "role": "audience",
        })
        skipped.append({
            "source": "github_releases",
            "reason": "not a software / developer topic"})
    # Hacker News: keyless (Algolia search API), broad technology and audience
    # signal. Restored by owner decision 2026-12-07; still never a facts lane.
    sources.append({
        "source": "hackernews",
        "reason": "Hacker News stories and comments on this subject "
                  "(audience reaction; keyless, rate limited)",
        "role": "audience",
    })
    # Private SearXNG: keyless web discovery through our own instance and its
    # approved API-backed engines (api/app/searxng.py). Planned only when
    # SEARXNG_URL is set; it never needs a commercial key.
    from . import searxng

    if searxng.configured():
        sources.append({
            "source": "searxng",
            "reason": "keyless web discovery via the private SearXNG instance "
                      f"({len(searxng.allowlist())} approved engines)",
            "role": "facts",
            "provider": "searxng",
        })
    else:
        skipped.append({"source": "searxng",
                        "reason": "no private SearXNG instance configured (SEARXNG_URL)"})
    # Tavily / Exa / Firecrawl: key-managed, budgeted web research, planned
    # whenever a key exists so evidence still arrives when YouTube's quota or
    # GDELT's rate limit is spent. Key check is bounded and cached there.
    from . import web_research

    web_sources, web_skipped = web_research.plan_sources()
    sources += web_sources
    skipped += web_skipped
    for provider in connectors.DISABLED_PROVIDERS:
        skipped.append({"source": provider, "reason": "disabled (owner decision)"})
    # Sources the product cannot use at all: say so instead of imitating them.
    covered = {s["source"] for s in sources} | {s["source"] for s in skipped}
    # When SocialCrawl is planned, X/Instagram/TikTok are covered — do not list
    # them as unavailable.
    sc_covers = {"x", "instagram", "tiktok", "reddit"} if socialcrawl_platforms else set()
    for entry in connectors.unavailable_sources():
        if entry["source"] in covered or entry["source"] in sc_covers:
            continue
        skipped.append(entry)
    return {
        "sources": sources, "skipped": skipped, "categories": categories,
        "feeds": feeds, "reference_feeds": reference_feeds,
        "expansion_feeds": expansion_feeds,
        "socialcrawl_platforms": socialcrawl_platforms,
    }


# Words of a question that are not its subject ("who controls …").
_ASKING = {
    "who", "whom", "whose", "what", "which", "when", "where", "does", "really",
    "actually", "controls", "control", "runs", "owns", "works", "work", "about",
    "there", "this", "that", "with", "from", "your", "they", "have", "will",
}


def _term_hits(text: str, terms) -> int:
    return sum(1 for term in terms if term and re.search(_term_pattern(term), text))


def _term_pattern(term: str) -> str:
    """A whole word with ordinary inflections only. Without the closing
    boundary "edit" matched "Editor's update", and a Cyber Monday deals list
    became evidence for the topic "Edit Gta" (runs 98b3c8f5, e8fe7bf2)."""
    return rf"\b{re.escape(term)}(?:s|es|ed|ing)?\b"


def _feed_relevant(record: dict, phrases: list[str], tokens: set[str],
                   concepts: list[str] | None = None,
                   primary: bool = False) -> bool:
    """A feed item belongs to the topic when it names a query phrase or shares
    two distinctive words with it (one, when the topic has only one).

    ``concepts`` are the subject's own terms (``connectors.concept_terms``): a
    primary source — a central bank writing about monetary policy — rarely
    repeats the creator's wording, so one subject term in its title, or two
    anywhere, is enough. A news item needs two."""
    title = (record.get("title") or "").lower()
    text = f"{title} {record.get('summary') or ''}".lower()
    if any(phrase and phrase in text for phrase in phrases):
        return True
    if tokens:
        hits = sum(1 for token in tokens if re.search(_term_pattern(token), text))
        if hits >= min(2, len(tokens)):
            return True
    if concepts:
        in_title = _term_hits(title, concepts)
        anywhere = _term_hits(text, concepts)
        if primary:
            return in_title >= 1 or anywhere >= 2
        return anywhere >= 2
    return False


def _topic_terms(topic: dict) -> tuple[list[str], set[str]]:
    phrases = [q.lower() for q in _queries(topic)]
    tokens: set[str] = set()
    for phrase in phrases:
        tokens |= _tokens(phrase)
        # Short names are often the subject itself ("gta", "ios", "mac"):
        # dropping them left "Edit Gta" matching on "edit" alone.
        tokens |= {w for w in re.findall(r"[a-z0-9]+", phrase)
                   if len(w) == 3 and not w.isdigit() and w not in _STOP}
    return phrases, tokens - _QUERY_FILLER


def relevance(record: dict, topic: dict) -> int:
    """How closely one record matches the topic. A labelled heuristic."""
    phrases, tokens = _topic_terms(topic)
    concepts = connectors.concept_terms(topic.get("name") or "",
                                        *(topic.get("keywords") or []))
    title = (record.get("title") or "").lower()
    text = f"{title} {record.get('summary') or ''}".lower()
    score = 0
    if any(phrase and phrase in text for phrase in phrases):
        score += 3
    score += 2 * min(_term_hits(text, tokens - _ASKING), 3)
    score += min(_term_hits(title, concepts), 3) + min(_term_hits(text, concepts), 4)
    return score


MAX_PER_FEED = 6          # relevant items kept from one feed
MAX_PER_HOST_LEAD = 3     # one publisher may not fill the model's context
# Official and news stay first so a fact has a source. Social (audience
# problems) is taken before video so a wall of titles cannot fill the head
# the model reads. Empty social slots are skipped. The ranked-evidence test
# still sees official first, three official, and at least two videos.
_LEAD_PATTERN = (
    "official", "social", "authoritative", "news",
    "official", "video", "news", "video",
)


def rank_evidence(topic: dict, records: list[dict], lead: int = 16) -> list[dict]:
    """Order evidence so the first ``lead`` records are a balanced, relevant mix.

    The model only reads the head of this list, so order decides what it knows.
    Primary sources lead, news follows, and a few videos stay in so the model
    can see what audiences already watch. Each record is stamped with its
    ``authority`` class and ``relevance``. Deterministic for a given set."""
    pools: dict[str, list[dict]] = {k: [] for k in connectors.AUTHORITY_CLASSES}
    for record in records:
        record["authority"] = connectors.authority_class(
            record.get("provider"), record.get("source_url"))
        record["relevance"] = relevance(record, topic)
        pools[record["authority"]].append(record)
    for pool in pools.values():
        pool.sort(key=lambda r: (-r["relevance"], -(len(r.get("summary") or "") > 80),
                                 str(r.get("published_at") or ""), r["fingerprint"]),
                  reverse=False)
        # Newest first among equals: stable second pass on the date.
        pool.sort(key=lambda r: str(r.get("published_at") or ""), reverse=True)
        pool.sort(key=lambda r: r["relevance"], reverse=True)
    head: list[dict] = []
    hosts: dict[str, int] = {}
    taken: set[str] = set()

    def take(kind: str) -> bool:
        for record in pools[kind]:
            if record["fingerprint"] in taken:
                continue
            host = connectors._host(record.get("source_url") or "")
            if hosts.get(host, 0) >= MAX_PER_HOST_LEAD and kind != "video":
                continue
            taken.add(record["fingerprint"])
            hosts[host] = hosts.get(host, 0) + 1
            head.append(record)
            return True
        return False

    stalled = 0
    position = 0
    while len(head) < lead and stalled < len(_LEAD_PATTERN):
        if take(_LEAD_PATTERN[position % len(_LEAD_PATTERN)]):
            stalled = 0
        else:
            stalled += 1
        position += 1
    rest = [r for r in records if r["fingerprint"] not in taken]
    rest.sort(key=lambda r: str(r.get("published_at") or ""), reverse=True)
    rest.sort(key=lambda r: (connectors.is_authoritative(r), r["relevance"]),
              reverse=True)
    return head + rest


def _topic_channel_feeds(topic_id: str | None,
                         limit: int = MAX_EXPANSION_FEEDS) -> list[tuple[str, str, str]]:
    """Public upload feeds for channels already discovered on this topic.

    Keyless channel expansion: ``discovered_videos`` already names the
    channels a topic's viewers watch, and their Atom upload feeds need no API
    key. Re-reading them each run is what turns one topic's evidence into a
    growing set of real video references. The channel id travels with the feed
    so the videos it yields are attributed back to their channel and can be
    expanded again.
    """
    if not topic_id:
        return []
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT youtube_channel_id, channel_title "
                    "FROM discovered_videos "
                    "WHERE topic_id = %s AND youtube_channel_id IS NOT NULL "
                    "ORDER BY youtube_channel_id LIMIT %s",
                    (str(topic_id), int(limit)),
                )
                rows = cur.fetchall()
    except Exception:  # noqa: BLE001 - expansion is an extra lane, never a blocker
        return []
    out: list[tuple[str, str, str]] = []
    for channel_id, title in rows:
        url = connectors.reference_feed_url(channel_id)
        if url and url not in [u for _, u, _ in out]:
            out.append((title or channel_id, url, channel_id))
    return out


def _channel_references(channel_id: str | None) -> list[dict]:
    """Reference channels the creator added. Read-only; empty when none."""
    if not channel_id:
        return []
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COALESCE(display_name, resolved_handle, ref), resolved_id "
                    "FROM reference_channels WHERE channel_id = %s AND archived = false "
                    "AND platform = 'youtube' AND resolved_id IS NOT NULL "
                    "ORDER BY created_at DESC LIMIT 10",
                    (channel_id,),
                )
                return [{"name": r[0], "resolved_id": r[1]} for r in cur.fetchall()]
    except Exception:
        return []


def _failure_detail(exc: BaseException) -> dict:
    text = f"{type(exc).__name__}: {exc}"
    # Upstream error bodies can carry a contact address; never store or show it.
    text = re.sub(r"[A-Za-z0-9._%+-]{2,}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[address removed]", text)
    if isinstance(exc, connectors.ProviderUnavailable):
        return {"reason": "unavailable", "detail": exc.info.get("detail", "")[:200],
                "kind": exc.info.get("kind"), "resets_at": exc.info.get("resets_at")}
    if isinstance(exc, connectors.DeadlineExceeded):
        return {"reason": "deadline_exceeded", "detail": text[:200]}
    if isinstance(exc, connectors.RateLimited):
        reason = "rate_limited"
    elif isinstance(exc, connectors.ConnectFailed):
        reason = "network"
    elif isinstance(exc, connectors.UnsafeDestination) and (
            "could not connect" in str(exc) or "timed out" in str(exc)):
        # The pinned connector wraps a plain connect/TLS timeout in its policy
        # error; it is the network, not a blocked destination.
        reason = "network"
    elif isinstance(exc, connectors.UnsafeDestination):
        reason = "policy_restricted"
    elif isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403):
        reason = "unauthorized"
    elif isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
        reason = "rate_limited"
    elif type(exc).__name__ == "SocialCrawlError":
        code = getattr(exc, "code", "")
        reason = {
            "DAILY_BUDGET": "budget_exhausted", "PER_RUN_BUDGET": "budget_exhausted",
            "INSUFFICIENT_CREDITS": "budget_exhausted", "LIVE_TEST_BUDGET": "budget_exhausted",
            "NO_KEY": "unauthorized", "DISABLED": "policy_restricted",
        }.get(code, "provider_error")
    elif isinstance(exc, (urllib.error.URLError, TimeoutError, OSError)):
        reason = "network"
    else:
        reason = "unknown"
    return {"reason": reason, "detail": text[:200]}


def _empty_provider_failure(provider: str, seen: dict | None = None, *,
                            scoped: bool = False) -> dict | None:
    """Distinguish 'nothing matched' from 'the source was unreachable'.

    ``scoped``: ``seen`` is what THIS run's own request recorded (the call
    scope's sink); the process-wide status, which concurrent runs share, is
    not read at all (QA D9)."""
    if not scoped:
        seen = connectors.LAST_STATUS.get(provider)
    if not seen or seen.get("ok") is not False:
        return None
    detail = seen.get("detail") or ""
    match = re.search(r"http (\d{3})", detail)
    if match:
        code = int(match.group(1))
        if code in (401, 403):
            reason = "unauthorized"
        elif code == 429:
            reason = "rate_limited"
        else:
            reason = "provider_error"
    else:
        reason = "rate_limited" if "rate limit" in detail.lower() else "network"
    out = {"reason": reason, "detail": detail[:200]}
    if seen.get("kind") and seen.get("kind") not in ("error", "ok"):
        # quota_exhausted vs rate_limited: the explanation must not call a
        # transient rate limit "quota used up" (QA D9).
        out["kind"] = seen["kind"]
    return out


def _feed_key(prefix: str, url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    return f"{prefix}:{parsed.hostname or ''}{parsed.path}".rstrip("/")[:90]


# How many requests one provider may have in flight. Search APIs stay serial so
# a failing source cannot fill the pool before its circuit opens; feeds are
# independent publishers and are read side by side.
_LANE_WIDTH = {"rss": 6, "references": 3, "channel_expansion": 3, "github_releases": 3}
# Publisher feeds are the official and news evidence. Sufficiency never drops
# them. Release atoms and search lanes that have not started are the extra work.
# Video discovery is never the lane that gets skipped for sufficiency: the
# research object is a video, so a sufficient article pack must not silence it
# (mandate §1/§6). References stay because a creator's own channels are the
# most relevant evidence there is.
_SUFFICIENCY_KEEP = frozenset({"rss", "references", "channel_expansion", "youtube"})
# Audience / discussion lanes: hold these until publisher feeds settle so a
# sufficient RSS pack can skip them. News indexes (GDELT) and release atoms
# still run beside feeds — a slow index must never starve publishers.
_AUDIENCE_LANES = frozenset({
    "stackexchange", "github_issues", "reddit", "socialcrawl",
    "quora", "web_search", "tavily", "exa", "hackernews",
})
# Providers that are not asked a second time in a run once a request fails.
_ONE_STRIKE = ("gdelt",)
GDELT_TIMEOUT = 8
# How long an audience/discussion lane waits for the publisher feeds before it
# is released anyway. A dead feed host must not hold the whole sweep.
_AUDIENCE_HOLD_SECONDS = 8.0


# Stop collecting once quality coverage is enough — more evidence rarely yields
# better ideas and burns the run budget (mandate §5 / §15).
SUFFICIENT_AUTHORITATIVE = 5
SUFFICIENT_NEWS = 3
SUFFICIENT_TOTAL = 16


def evidence_is_sufficient(records: list[dict]) -> bool:
    """True when the pack already supports ideation without more fetches."""
    if not records:
        return False
    cov = connectors.coverage(records)
    if cov.get("authoritative", 0) >= SUFFICIENT_AUTHORITATIVE and (
            cov.get("news", 0) >= SUFFICIENT_NEWS or cov.get("total", 0) >= 10):
        return True
    if cov.get("authoritative", 0) >= 3 and cov.get("total", 0) >= SUFFICIENT_TOTAL:
        return True
    return False


def _fallback_evidence(topic: dict, timeout: int) -> list[dict]:
    """Keyless lanes of last resort, relevance-filtered.

    A run must not end with zero evidence because one curated feed or news index
    was unreachable. Stack Exchange and GitHub issues are keyless and answer for
    almost any real subject; their items go through the same relevance rule as a
    feed, so an off-topic answer is dropped, never invented.
    """
    phrases, tokens = _topic_terms(topic)
    concepts = connectors.concept_terms(topic.get("name") or "",
                                        *(topic.get("keywords") or []))
    out: list[dict] = []
    queries = [topic.get("name") or "", *_queries(topic)[:1]]
    for query in queries:
        query = (query or "").strip()
        if not query:
            continue
        for fn in (connectors.stackexchange_search,
                   connectors.github_issues_search):
            try:
                rows = fn(query, max_results=8, timeout=timeout)
            except Exception:  # noqa: BLE001 - a fallback never raises
                rows = []
            for record in rows or []:
                if _feed_relevant(record, phrases, tokens, concepts, False):
                    out.append(record)
    return out


def research_fixture(topic_name: str) -> dict | None:
    """Recorded retrieval for deterministic acceptance runs.

    ``CLIPDESK_RESEARCH_FIXTURES`` points at a JSON file::

        {"topics": {"<topic name or *>": {...}},
         "scenarios": {"relevant": {...}, "empty": {...}}}

    A topic named ``fixture:<scenario> …`` selects that scenario; otherwise the
    exact topic name, then ``*``, is used. When present, ``collect_evidence``
    serves this instead of any live provider, so CI never needs a network or a
    commercial key. Live-provider behaviour is certified separately
    (``make certify-sources``), never through this path.
    """
    import os

    # Never in production: even if a stray env var reached a production runtime,
    # it must not replace live retrieval.
    if getattr(settings, "app_env", "") == "production":
        return None
    path = (os.environ.get("CLIPDESK_RESEARCH_FIXTURES") or "").strip()
    if not path:
        return None
    cache = globals().setdefault("_RESEARCH_FIXTURE_CACHE", {})
    if path not in cache:
        with open(path, encoding="utf-8") as handle:
            cache[path] = json.load(handle)
    data = cache[path] or {}
    scenarios = data.get("scenarios") or {}
    topics = data.get("topics") or {}
    scenario = None
    name = (topic_name or "").strip()
    if name.startswith("fixture:"):
        rest = name[len("fixture:"):].strip()
        scenario = rest.split(None, 1)[0] if rest else ""
        name = ""
    if scenario is not None:
        # An explicitly requested scenario must exist: a typo would otherwise
        # silently serve the general pack.
        entry = scenarios.get(scenario)
        if not isinstance(entry, dict):
            raise ValueError(
                f"unknown fixture scenario {scenario!r} (known: "
                f"{sorted(scenarios)})")
        return entry
    entry = topics.get(name) or topics.get("*")
    if not isinstance(entry, dict):
        raise ValueError(f"no fixture for topic {topic_name!r}")
    return entry


def collect_evidence(topic: dict, plan: dict | None = None,
                     *, deadline: float | None = None,
                     user_id: str | None = None) -> tuple[list[dict], dict]:
    """Fetch, validate and deduplicate under a hard deadline.

    Every provider has its own lane and the lanes never wait on each other: a
    rate-limited news index cannot keep a publisher feed from being read. Each
    feed is fetched once per run. A source that misses the deadline is reported
    as a failure; the healthy sources are still returned. Only the sources in
    ``plan`` (see ``source_plan``) are queried. Returns (records, counters).
    """
    plan = plan or source_plan(topic)
    planned = {entry["source"] for entry in plan["sources"]}
    fixture = research_fixture(topic.get("name") or "")
    if fixture is not None:
        # Deterministic replay: no lane runs, so no network and no key. The
        # recorded pack is still de-duplicated through the normal rule.
        records, duplicates = connectors.dedupe(
            [dict(r) for r in (fixture.get("records") or [])])
        counters = {
            "requests": 0, "providers": {}, "stored": len(records),
            "evidence": len(records), "duplicates_removed": duplicates,
        }
        for provider, status in (fixture.get("failures") or {}).items():
            counters["providers"][provider] = status
            key = "provider_" + re.sub(r"[^a-z0-9]+", "_", str(status).lower())
            counters[key] = counters.get(key, 0) + 1
        return records, counters
    phrases, tokens = _topic_terms(topic)
    concepts = connectors.concept_terms(topic.get("name") or "",
                                        *(topic.get("keywords") or []))

    def feed(url: str, curated: bool) -> list[dict]:
        # Fetch the feed once and keep only what is about this topic. No
        # process cache here: the sweep's sanctioned reuse is `recent_evidence`
        # (14 days, topic-scoped) and the gateway result cache, and a 20-minute
        # feed cache would serve a second run of the same topic stale items.
        items = connectors.feed_items(url, max_items=60, timeout=timeout)
        primary = curated and connectors.authority_class("rss", url) in (
            "official", "authoritative")
        kept = [r for r in items
                if _feed_relevant(r, phrases, tokens,
                                  concepts if curated else None, primary)]
        kept.sort(key=lambda r: str(r.get("published_at") or ""), reverse=True)
        kept.sort(key=lambda r: relevance(r, topic), reverse=True)
        return kept[:MAX_PER_FEED]

    timeout = int(getattr(settings, "retrieval_request_timeout", 10) or 10)
    base_deadline = float(getattr(settings, "retrieval_deadline", 25) or 25)
    # The parent run budget bounds retrieval too: a sweep may never outlive the
    # time the run has left, even if its own default deadline is longer.
    deadline = base_deadline if deadline is None else min(base_deadline, max(0.0, float(deadline)))
    workers = max(1, int(getattr(settings, "retrieval_workers", 6) or 6))

    # (key, provider, callable). Order only matters inside one provider.
    tasks: list[tuple[str, str, object]] = []
    discovery_counts: dict = {}
    if "youtube" in planned:
        # Video-first, and one lane rather than one task per family: the adaptive
        # planner in ``video_discovery.discover`` decides the query order from
        # what is actually working, redirects the budget of an empty family and
        # stops when the provider ledger says the day's reserve is reached.
        # A topic becomes several query families (challenge, transformation,
        # comparison, frustration, experiment, workflow, misconception, tools,
        # questions), each with the strategy that fits its objective —
        # established references (viewCount, unbounded), current demand (date,
        # 21 days) or closest relevance. ``order=viewCount`` inside a 30-day
        # window used to hide the canon a creator needs, which is why broad
        # topics returned nothing (mandate §3/§4).
        def _youtube_lane():
            found = video_discovery.discover(
                topic, timeout=timeout,
                used_units=connectors.youtube_units_today(),
                window_days=RESEARCH_WINDOW_DAYS)
            discovery_counts.clear()
            discovery_counts.update(found.get("counts") or {})
            if found.get("skipped"):
                discovery_counts["skipped"] = found["skipped"]
            rows = []
            videos = found.get("videos") or []
            if found.get("skipped") and not videos:
                # No key (or the quota is spent): the last run's real videos are
                # still this topic's video lane. Reuse them, clearly marked,
                # rather than returning an empty lane and no brief. Nothing is
                # fetched and nothing is invented.
                videos = video_discovery.load_videos(topic.get("id"))
            for video in videos:
                rows.append({
                    **video,
                    "provider": "youtube",
                    "authority": "video",
                    "_family": (video.get("families") or [None])[0],
                    "_strategy": video.get("strategy"),
                })
            if found.get("skipped") and rows:
                for row in rows:
                    row["reused"] = True
                    row["reuse_note"] = ("reused from this topic's earlier "
                                         "discovery; no key was available")
            return rows

        tasks.append(("youtube", "youtube", _youtube_lane))
    if "rss" in planned:
        tasks += [
            (_feed_key("rss", url), "rss", lambda u=url: feed(u, True))
            for _, url in plan.get("feeds") or []
        ]
    if "references" in planned:
        tasks += [
            (f"reference:{name}"[:60], "references", lambda u=url: feed(u, False))
            for name, url in plan.get("reference_feeds") or []
        ]
    if "channel_expansion" in planned:
        # Keyless expansion of the channels this topic already discovered. The
        # channel id is stamped on each item so the videos it yields join the
        # channel set and can be expanded again next run.
        def _expansion(url: str, channel_id: str, name: str) -> list[dict]:
            rows = feed(url, False)
            for row in rows:
                row.setdefault("channel_id", channel_id)
                row.setdefault("channel_title", name)
            return rows

        tasks += [
            (f"expansion:{name}"[:60], "channel_expansion",
             lambda u=url, c=cid, n=name: _expansion(u, c, n))
            for name, url, cid in plan.get("expansion_feeds") or []
        ]
    if "gdelt" in planned:
        tasks += [
            ("gdelt", "gdelt",
             lambda q=query: connectors.gdelt_articles(
                 q, timeout=min(timeout, GDELT_TIMEOUT)))
            for query in gdelt_queries(topic)
        ]
    # Reddit/Brave/Quora: one bounded query each on the primary topic name,
    # not every query variant — these have their own real rate limits and
    # are audience-discussion context, not the pipeline's primary evidence.
    primary_query = (topic.get("name") or "").strip()
    if "socialcrawl" in planned and primary_query:
        plats = list(plan.get("socialcrawl_platforms") or [])
        for entry in plan.get("sources") or []:
            if entry.get("source") == "socialcrawl" and entry.get("platforms"):
                plats = list(entry["platforms"])
                break
        channel_id = topic.get("channel_id")
        run_id = topic.get("_run_id")  # optional; set by execute path when known

        def _socialcrawl(q=primary_query, platforms=plats, ch=channel_id, rid=run_id):
            from . import socialcrawl as sc

            result = sc.search_multi(
                q, platforms, purpose="research",
                channel_id=str(ch) if ch else None,
                run_id=str(rid) if rid else None,
                timeout=min(timeout, 45),
            )
            return sc.items_to_records(result)

        tasks.append(("socialcrawl", "socialcrawl", _socialcrawl))
    if "reddit" in planned and primary_query:
        tasks.append((
            "reddit", "reddit",
            lambda q=primary_query: connectors.reddit_search(q, timeout=timeout),
        ))
    if "web_search" in planned and primary_query:
        tasks.append((
            "web_search", "web_search",
            lambda q=primary_query: connectors.brave_search(q, timeout=timeout),
        ))
    if "quora" in planned and primary_query:
        tasks.append((
            "quora", "quora",
            lambda q=primary_query: connectors.quora_discovery(q, timeout=timeout),
        ))
    if "github_issues" in planned and primary_query:
        tasks.append((
            "github_issues", "github_issues",
            lambda q=primary_query: connectors.github_issues_search(q, timeout=timeout),
        ))
    if "stackexchange" in planned and primary_query:
        tasks.append((
            "stackexchange", "stackexchange",
            lambda q=primary_query: connectors.stackexchange_search(q, timeout=timeout),
        ))
    if "hackernews" in planned and primary_query:
        tasks.append((
            "hackernews", "hackernews",
            lambda q=primary_query: connectors.hackernews_search(q, timeout=timeout),
        ))
    if "searxng" in planned and primary_query:
        from . import searxng

        tasks.append((
            "searxng", "searxng",
            lambda q=primary_query: searxng.evidence_lane(q, timeout=timeout),
        ))
    if "github_releases" in planned:
        from . import topic_discovery as discovery

        repos: list[str] = []
        for entry in plan.get("sources") or []:
            if entry.get("source") == "github_releases" and entry.get("repos"):
                repos = [r for r in entry["repos"] if isinstance(r, str)]
                break
        tasks += [
            (f"release:{repo}", "github_releases",
             lambda r=repo: discovery.release_lane(r))
            for repo in repos
        ]
    # Tavily (recent) and Exa (overlooked/adjacent): capped per run and per
    # day by one shared budget; Firecrawl only enriches after the sweep.
    web_research = None
    web_budget = None
    if planned & {"tavily", "exa", "firecrawl"}:
        from . import web_research

        # Paid calls reserve against the global daily cap AND this user's share.
        web_budget = web_research.RunBudget(user_id=user_id)
        tasks += web_research.lanes(topic, _queries(topic), timeout=timeout,
                                    window_days=RESEARCH_WINDOW_DAYS,
                                    budget=web_budget, planned=planned)

    def failure_info(exc: BaseException) -> dict:
        known = web_research.failure_detail(exc) if web_research else None
        return known or _failure_detail(exc)

    # A provider whose circuit is open, whose quota is used up or whose budget
    # cannot cover a request is skipped before any request: never asked again
    # just to fail. Coverage says "unavailable: <reason>, resets <time>".
    unavailable: dict[str, dict] = {}
    for provider in sorted({t[1] for t in tasks}):
        info = provider_unavailable(provider)
        if info:
            unavailable[provider] = info
    if unavailable:
        tasks = [t for t in tasks if t[1] not in unavailable]

    raw: list[dict] = []
    failures: dict[str, dict] = {}
    for provider, info in unavailable.items():
        failures[provider] = {"reason": "unavailable", "count": 1,
                              "detail": info["detail"], "kind": info.get("kind"),
                              "resets_at": info.get("resets_at")}
    attempts: dict[str, int] = {}
    req_counts: dict[str, int] = {}
    ok_counts: dict[str, int] = {}
    skipped: dict[str, int] = {}
    consecutive: dict[str, int] = {}
    skipped_for_sufficiency = 0
    threshold = int(getattr(settings, "retrieval_circuit_threshold", 2) or 2)

    def note_failure(key: str, provider: str, info: dict) -> None:
        entry = failures.setdefault(key, {"reason": info["reason"], "count": 0,
                                          "detail": info.get("detail", "")})
        entry["count"] += 1
        entry["reason"] = info["reason"]
        entry["detail"] = info.get("detail", "")
        for extra in ("kind", "resets_at"):
            if info.get(extra):
                entry[extra] = info[extra]
        if info["reason"] == "network" and provider not in _LANE_WIDTH:
            # Count toward the cross-run circuit: the next run skips a source
            # that is down instead of waiting on it again.
            try:
                connectors.note_network_failure(provider, info.get("detail") or "network")
            except Exception:  # noqa: BLE001 - circuit state is best effort
                pass
        if provider in _LANE_WIDTH:
            return  # feeds are separate publishers: one failing is not a pattern
        consecutive[provider] = consecutive.get(provider, 0) + 1
        if info["reason"] == "rate_limited" or provider in _ONE_STRIKE:
            # Asking a rate limiter again only extends the block, and a slow
            # index would spend the whole sweep's deadline on a retry: stop now.
            consecutive[provider] = max(consecutive[provider], threshold)

    def note_success(provider: str) -> None:
        consecutive.pop(provider, None)
        ok_counts[provider] = ok_counts.get(provider, 0) + 1

    # Independent requests run side by side, bounded at 4-8 in flight.
    lane_total = sum(_LANE_WIDTH.get(p, 1) for p in {t[1] for t in tasks})
    pool = ThreadPoolExecutor(max_workers=max(MIN_POOL, min(MAX_POOL, max(workers, lane_total))))
    results: dict[int, list] = {}
    sinks: dict[int, dict] = {}
    deadline_at = time.monotonic() + deadline
    sweep_started = time.monotonic()

    def scoped(index: int, provider: str, fn):
        """Run one task under its provider's timeouts, the sweep deadline and
        a status sink of its own."""
        sink: dict = {}
        sinks[index] = sink

        def run():
            with connectors.call_scope(_SCOPE_NAME.get(provider, provider),
                                       deadline=deadline_at, sink=sink):
                return fn()
        return run
    try:
        futures: dict[int, object] = {}
        inflight: dict[str, int] = {}
        waiting: list[int] = list(range(len(tasks)))

        def submit_ready() -> None:
            """Start every task whose lane has room. A busy lane is stepped
            over, never waited on, so one provider cannot starve another.

            Publisher feeds run first. Audience / search lanes wait until those
            fact feeds finish (or until coverage is already enough), so we do
            not spend Stack Exchange or similar requests when RSS already
            covered the topic."""
            nonlocal skipped_for_sufficiency
            early: list[dict] = []
            for got in results.values():
                early.extend(got or [])
            sufficient = bool(early) and evidence_is_sufficient(
                connectors.dedupe(early)[0])
            # Publisher feeds still queued or in flight — hold audience only.
            keep_pending = any(
                tasks[i][1] in _SUFFICIENCY_KEEP
                for i in list(waiting) + list(futures)
            )
            for index in list(waiting):
                key, provider, fn = tasks[index]
                if provider not in _SUFFICIENCY_KEEP:
                    if sufficient:
                        waiting.remove(index)
                        skipped_for_sufficiency += 1
                        continue
                    if provider in _AUDIENCE_LANES and keep_pending:
                        # Bounded hold: a sufficient publisher pack can skip the
                        # audience lanes, but a dead feed or news index must not
                        # hold them past a short grace — otherwise the whole
                        # sweep's deadline is spent and the run gets nothing.
                        if time.monotonic() - sweep_started <= _AUDIENCE_HOLD_SECONDS:
                            continue
                if inflight.get(provider, 0) >= _LANE_WIDTH.get(provider, 1):
                    continue
                waiting.remove(index)
                if consecutive.get(provider, 0) >= threshold:
                    skipped[provider] = skipped.get(provider, 0) + 1
                    note_failure(key, provider, {
                        "reason": "circuit_open",
                        "detail": (
                            "not asked again: " + (
                                (failures.get(key) or {}).get("detail")
                                or "the provider is failing")[:140]
                            if provider in _ONE_STRIKE
                            or (failures.get(key) or {}).get("reason") == "rate_limited"
                            else f"skipped after {threshold} consecutive failures"
                        ),
                    })
                    continue
                attempts[key] = attempts.get(key, 0) + 1
                req_counts[provider] = req_counts.get(provider, 0) + 1
                inflight[provider] = inflight.get(provider, 0) + 1
                futures[index] = pool.submit(scoped(index, provider, fn))

        submit_ready()
        while futures:
            remaining = deadline_at - time.monotonic()
            if remaining <= 0:
                break
            done, _pending = wait(list(futures.values()), timeout=remaining,
                                  return_when=FIRST_COMPLETED)
            if not done:
                break
            for future in done:
                index = next((i for i, f in futures.items() if f is future), None)
                if index is None:
                    continue
                key, provider, _ = tasks[index]
                del futures[index]
                inflight[provider] = max(0, inflight.get(provider, 0) - 1)
                try:
                    got = list(future.result() or [])
                except Exception as exc:  # noqa: BLE001 - reported, never fatal
                    note_failure(key, provider, failure_info(exc))
                    continue
                results[index] = got
                sink = sinks.get(index) or {}
                empty_failure = None if got else (
                    None if provider in _LANE_WIDTH
                    else _empty_provider_failure(
                        provider, sink.get(_SCOPE_NAME.get(provider, provider))
                        or sink.get(provider), scoped=True))
                if empty_failure:
                    note_failure(key, provider, empty_failure)
                else:
                    note_success(provider)
            # Enough official and news coverage: do not start extra lanes.
            # Feeds stay queued. In-flight requests finish, so their outcome
            # stays a real success, failure, or deadline — not a fake failure.
            early: list[dict] = []
            for got in results.values():
                early.extend(got or [])
            if evidence_is_sufficient(connectors.dedupe(early)[0]):
                still_waiting: list[int] = []
                for index in waiting:
                    if tasks[index][1] in _SUFFICIENCY_KEEP:
                        still_waiting.append(index)
                        continue
                    skipped_for_sufficiency += 1
                waiting[:] = still_waiting
            submit_ready()
        for index, future in list(futures.items()):
            future.cancel()
            key, provider, _ = tasks[index]
            note_failure(key, provider, {
                "reason": "deadline_exceeded",
                "detail": f"no answer within {deadline:.1f}s",
            })
        futures.clear()
        # Tasks never reached because the sweep ran out of time are reported too;
        # circuit-skipped tasks were already recorded during submission.
        for index in waiting:
            key, provider, _ = tasks[index]
            note_failure(key, provider, {
                "reason": "deadline_exceeded",
                "detail": f"not started within {deadline:.1f}s",
            })
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    by_key: dict[str, int] = {}
    for index, (key, provider, _) in enumerate(tasks):
        got = results.get(index) or []
        by_key[key] = by_key.get(key, 0) + len(got)
        raw.extend(got)

    unique, duplicates = connectors.dedupe(raw)
    fallback_used = 0
    if not unique:
        # Every planned lane failed or returned nothing. Try the keyless lanes
        # directly before the run gives up, so a dead feed host or an exhausted
        # index cannot produce a zero-evidence run. Bounded by the time the
        # sweep has left: a run already at its deadline does not start it.
        remaining = deadline_at - time.monotonic()
        if remaining > 0.5:
            fallback = _fallback_evidence(topic, max(1.0, min(timeout, remaining)))
            if fallback:
                raw.extend(fallback)
                unique, duplicates = connectors.dedupe(raw)
                fallback_used = len(unique)
    unique = rank_evidence(topic, unique)
    # Keyless deep reading: the top-ranked pages get their text extracted into
    # the knowledge index. Bounded by count and by whatever time the sweep has
    # left, so extraction can never push a run past its deadline.
    extracted_pages = 0
    try:
        from . import knowledge

        remaining = deadline_at - time.monotonic()
        # Needs enough left for at least one bounded fetch; otherwise the run
        # keeps its snippets and extraction simply does not happen.
        if remaining > 4.0:
            extracted_pages = knowledge.enrich_records(
                unique, topic_id=topic.get("id"), channel_id=topic.get("channel_id"),
                limit=int(getattr(settings, "extract_pages_per_run", 3) or 3),
                timeout=max(2.0, min(timeout, remaining / 2)))
    except Exception:  # noqa: BLE001 - enrichment must never fail a run
        extracted_pages = 0
    # The current run reads the passages, not whole documents: each record's
    # summary becomes the part of its page that speaks to this topic, so the
    # ideation prompt gains findings without losing citations or provenance.
    passages_attached = 0
    try:
        from . import knowledge as _knowledge

        passages_attached = _knowledge.attach_passages(
            unique, {"name": topic.get("name"), "keywords": topic.get("keywords")})
    except Exception:  # noqa: BLE001
        passages_attached = 0
    enriched = 0
    if web_research and "firecrawl" in planned and unique:
        # Inside the same sweep deadline: whatever time the lanes left.
        outcomes = web_research.enrich_top(
            unique, timeout=timeout, remaining=deadline_at - time.monotonic(),
            budget=web_budget)
        for kind, value in outcomes:
            attempts["firecrawl"] = attempts.get("firecrawl", 0) + 1
            req_counts["firecrawl"] = req_counts.get("firecrawl", 0) + 1
            if kind == "ok":
                note_success("firecrawl")
                enriched += int(value.get("enriched_by") == "firecrawl")
            elif kind == "timeout":
                note_failure("firecrawl", "firecrawl", {
                    "reason": "deadline_exceeded",
                    "detail": f"no answer within {deadline:.1f}s"})
            else:
                note_failure("firecrawl", "firecrawl", failure_info(value))
    counts: dict[str, int] = {}
    for record in unique:
        counts[record["provider"]] = counts.get(record["provider"], 0) + 1
    queried = [
        {
            "source": provider,
            "requests": req_counts.get(provider, 0),
            "successful": ok_counts.get(provider, 0),
            # Quora evidence is relabelled "quora_indexed" on the record itself
            # (it is Brave's index, not an official Quora API) but still
            # belongs to the "quora" row in this coverage matrix.
            "evidence": counts.get(provider, 0) + (
                counts.get("quora_indexed", 0) if provider == "quora" else 0
            ),
            "failed": sum(
                info["count"] for key, info in failures.items()
                if key == provider or key.startswith(
                    {"rss": "rss:", "references": "reference:",
                     "github_releases": "release:"}.get(provider, provider + ":"))
            ),
        }
        for provider in [entry["source"] for entry in plan["sources"]]
    ]
    counters = {
        "queries": len(_queries(topic)),
        "requests": sum(attempts.values()),
        "successful_requests": sum(ok_counts.values()),
        "retrieved": len(raw),
        "duplicates_removed": duplicates,
        "evidence": len(unique),
        "providers": counts,
        "requests_by_provider": req_counts,
        "failures": failures,
        "skipped": skipped,
        # What was asked and why, for the run page. `source_plan` is what was
        # selected, `sources_queried` what was actually asked and what came
        # back, `sources_skipped` what could not be used (with the reason), and
        # `coverage` how much of the evidence is primary, news or video.
        "source_plan": plan["sources"],
        "sources_skipped": plan["skipped"],
        "sources_queried": queried,
        "evidence_by_source": {k: v for k, v in by_key.items() if v},
        "enriched_by_firecrawl": enriched,
        # Pages read with Trafilatura into the knowledge index (keyless).
        "extracted_pages": extracted_pages,
        # Records whose shown summary became the most relevant passage.
        "passages_attached": passages_attached,
        "coverage": connectors.coverage(unique),
        "missing_credentials": [
            entry for entry in plan["skipped"]
            if "credential" in entry["reason"] or "key" in entry["reason"].lower()
        ],
        # Skipped without a request: [{provider, kind, reason, resets_at, detail}].
        "unavailable": list(unavailable.values()),
        "skipped_for_sufficiency": skipped_for_sufficiency,
        # True when the keyless fallback lanes rescued a zero-evidence sweep.
        "fallback_used": fallback_used,
        # What the YouTube lane itself did: per-query yield, cost and strategy
        # gains. Stored with the run and used to write the topic's brief.
        "video_counts": discovery_counts,
    }
    return unique, counters


# Status names a lane's connector records under (`connectors._status`).
_SCOPE_NAME = {"web_search": "brave", "quora": "brave"}
MIN_POOL, MAX_POOL = 4, 8


def provider_unavailable(provider: str) -> dict | None:
    """Why a planned provider must not be asked now (no network call), or None.

    Cross-run circuit, YouTube quota and GDELT/GitHub cooldowns come from
    ``connectors.unavailable``; SocialCrawl from its own daily budget ledger,
    which also notices when the owner raises the cap."""
    try:
        if provider == "socialcrawl":
            from . import socialcrawl

            return socialcrawl.unavailable()
        if provider in ("rss", "references", "channel_expansion"):
            return None  # separate publishers: one down is not the source down
        return connectors.unavailable(provider)
    except Exception:  # noqa: BLE001 - availability is advisory, never fatal
        return None


def record_usage(counters: dict) -> None:
    """Ledger every permitted request. YouTube search.list costs 100 units."""
    reqs = counters.get("requests_by_provider", {})
    rows = [{"provider": provider, "requests": requests,
             "units": requests * 100 if provider == "youtube" else 0}
            for provider, requests in reqs.items()]
    if not rows:
        return
    # ONE statement for every provider (one INSERT each was a round trip each).
    _one_trip(
        "INSERT INTO provider_usage (provider, day, requests, units) "
        "SELECT x.provider, current_date, x.requests, x.units "
        "FROM jsonb_to_recordset(%s::jsonb) AS x(provider text, requests int, units int) "
        "ON CONFLICT (provider, day) DO UPDATE SET "
        "requests = provider_usage.requests + EXCLUDED.requests, "
        "units = provider_usage.units + EXCLUDED.units",
        (json.dumps(rows),),
    )


def store_evidence(cur, topic_id: str, records: list[dict]) -> int:
    """Insert all records in ONE statement. Measured against the managed
    database, one INSERT per record cost ~250 ms each: 121 records held the
    retrieve stage for ~30 s. A source already stored FOR THIS TOPIC is skipped.

    QA D8: the stored fingerprint is scoped to the topic
    (``connectors.scoped_fingerprint``), so the same feed item read by two
    accounts' topics is stored once per topic instead of once in the whole
    database. The global UNIQUE index and the older production code's
    ``ON CONFLICT (fingerprint)`` both stay valid. A legacy (unscoped) row of
    the same source on this topic counts as already stored."""
    if not records:
        return 0
    topic_id = str(topic_id)
    rows = [
        {
            "provider": r["provider"], "method": r["method"],
            "source_url": r["source_url"], "external_id": r.get("external_id"),
            "title": r["title"], "summary": r.get("summary"),
            "published_at": r.get("published_at"),
            "fingerprint": connectors.scoped_fingerprint(r["fingerprint"], topic_id),
            "legacy": connectors.logical_fingerprint(r["fingerprint"]),
            # A reused/cached record keeps its ORIGINAL retrieval time.
            "retrieved_at": r.get("retrieved_at"),
        }
        for r in records
    ]
    cur.execute(
        "INSERT INTO evidence_items (topic_id, provider, method, source_url, "
        "external_id, title, summary, published_at, fingerprint, retrieved_at) "
        "SELECT %s, x.provider, x.method, x.source_url, x.external_id, x.title, "
        "x.summary, x.published_at, x.fingerprint, COALESCE(x.retrieved_at, now()) "
        "FROM jsonb_to_recordset(%s::jsonb) AS x(provider text, method text, "
        "source_url text, external_id text, title text, summary text, "
        "published_at timestamptz, fingerprint text, legacy text, "
        "retrieved_at timestamptz) "
        "WHERE NOT EXISTS (SELECT 1 FROM evidence_items l "
        "WHERE l.fingerprint = x.legacy AND l.topic_id = %s::uuid) "
        "ON CONFLICT (fingerprint) DO NOTHING",
        (topic_id, json.dumps(rows, default=str), topic_id),
    )
    return max(0, cur.rowcount)


# --- deterministic interpretation ----------------------------------------

_STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are", "how", "what", "why"}

# A public, editable list of domains treated as an authority *signal*. This is
# a heuristic, not a truth ranking, and it is reported as such.
AUTHORITY_DOMAINS = (
    "bbc.co.uk", "bbc.com", "reuters.com", "apnews.com", "nature.com",
    "science.org", "arxiv.org", ".edu", ".gov", "github.com", "openai.com",
    "anthropic.com", "deepmind.google", "microsoft.com", "googleblog.com",
    "stanford.edu", "mit.edu",
)


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 3 and w not in _STOP}


def cluster_records(records: list[dict]) -> list[dict]:
    """Greedy title-similarity clusters. A heuristic, labelled as such."""
    clusters: list[dict] = []
    for record in sorted(records, key=lambda r: r.get("published_at") or ""):
        tokens = _tokens(record["title"])
        best = None
        for cluster in clusters:
            overlap = len(tokens & cluster["tokens"])
            if overlap >= 2 or (tokens and overlap / max(len(tokens), 1) >= 0.4):
                best = cluster
                break
        if best is None:
            clusters.append({
                "key": f"c{len(clusters) + 1}",
                "tokens": tokens,
                "titles": [],
                "providers": set(),
                "urls": [],
                "newest": None,
            })
            best = clusters[-1]
        best["titles"].append(record["title"])
        best["providers"].add(record["provider"])
        best["urls"].append(record.get("source_url") or "")
        published = record.get("published_at")
        if published and (best["newest"] is None or published > best["newest"]):
            best["newest"] = published
    ranked = []
    for c in clusters:
        authority = sum(
            1 for url in c["urls"]
            if any(domain in (url or "").lower() for domain in AUTHORITY_DOMAINS)
        )
        providers = sorted(c["providers"])
        age_days = None
        if c["newest"]:
            try:
                newest = datetime.datetime.fromisoformat(
                    str(c["newest"]).replace("Z", "+00:00")
                )
                age_days = (
                    datetime.datetime.now(datetime.timezone.utc) - newest
                ).total_seconds() / 86400
            except ValueError:
                age_days = None
        freshness = (
            5 if age_days is not None and age_days <= 1
            else 3 if age_days is not None and age_days <= 3
            else 2 if age_days is not None and age_days <= 7
            else 1 if age_days is not None and age_days <= 14
            else 0
        )
        corroboration = len(providers) * 2 + min(len(c["titles"]), 5)
        # Coverage is not novelty: an uncapped corroboration term ranked the
        # most-covered subject first and the list was then labelled emerging.
        score = min(corroboration, 8) * 2 + freshness + authority * 2
        ranked.append({
            "key": c["key"],
            "title": (sorted(c["titles"], key=len) or [""])[0],
            "members": len(c["titles"]),
            "providers": providers,
            "newest": c["newest"],
            "age_days": round(age_days, 2) if age_days is not None else None,
            "authority_signals": authority,
            "corroboration": corroboration,
            "freshness": freshness,
            "score": score,
        })
    ranked.sort(key=lambda c: c["score"], reverse=True)
    return ranked


def _observations(topic_id: str) -> list[tuple[datetime.datetime, float]]:
    """Comparable daily observations from past runs: evidence volume per day."""
    out = []
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT created_at::date, counters->>'evidence' FROM research_runs "
                "WHERE topic_id = %s AND status IN ('done', 'partially_completed', 'budget_exhausted') "
                "ORDER BY created_at",
                (topic_id,),
            )
            for day, count in cur.fetchall():
                out.append((
                    datetime.datetime(day.year, day.month, day.day,
                                      tzinfo=datetime.timezone.utc),
                    float(count or 0),
                ))
    return out


def qualify(topic_id: str) -> dict:
    """Lifecycle from past runs plus fresh-evidence counts, in ONE statement.

    It was two sessions (six round trips, plus an unbounded history scan of
    every earlier run's counters); one autocommit SELECT reads the same data."""
    row = _one_trip(
        "SELECT (SELECT count(*) FROM evidence_items WHERE topic_id = %(t)s "
        "  AND retrieved_at > now() - interval '14 days'), "
        "(SELECT count(DISTINCT provider) FROM evidence_items WHERE topic_id = %(t)s "
        "  AND retrieved_at > now() - interval '14 days'), "
        "(SELECT COALESCE(jsonb_agg(jsonb_build_array(d, n) ORDER BY at), '[]'::jsonb) "
        "  FROM (SELECT created_at AS at, created_at::date::text AS d, "
        "        counters->>'evidence' AS n FROM research_runs WHERE topic_id = %(t)s "
        "        AND status IN ('done', 'partially_completed', 'budget_exhausted')) h)",
        {"t": topic_id}, fetch="one",
    ) or (0, 0, [])
    observations = []
    for day, count in (row[2] if isinstance(row[2], list) else []):
        try:
            moment = datetime.datetime.fromisoformat(str(day)).replace(
                tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
        try:
            value = float(count or 0)
        except (TypeError, ValueError):
            value = 0.0
        observations.append((moment, value))
    lifecycle = classify_lifecycle(observations)
    lifecycle.update({
        "fresh_evidence": int(row[0] or 0),
        "fresh_providers": int(row[1] or 0),
        "algorithm_version": ALGORITHM_VERSION,
    })
    return lifecycle


# --- ideation -------------------------------------------------------------

_GENERIC = re.compile(
    r"\b(future of|what (we|to) can expect|everything you need|top \d+|"
    r"the ultimate guide|a comprehensive guide|beginner'?s guide|"
    r"a guide to|introduction to)\b",
    re.I,
)


def explain_quality(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """Deterministic rejection of vague and near-duplicate angles, with reasons.

    The model proposes; this filter refuses generic packaging and repeats so a
    weak candidate cannot hide behind a citation. Returns (kept, rejected) where
    each rejection names its gate. A heuristic, labelled as such.
    """
    kept: list[dict] = []
    seen: list[set[str]] = []
    used_mechanisms: set[str] = set()
    rejected: list[dict] = []
    for candidate in candidates:
        title = (candidate.get("title") or "").strip()
        angle = (candidate.get("angle") or "").strip()
        hook = (candidate.get("hook") or "").strip()
        reason = None
        if len(title) < 12 or len(hook) < 10:
            reason = "too_short"
        elif _GENERIC.search(title) or _GENERIC.search(angle):
            reason = "generic_packaging"
        mechanism = playbook.mechanism_id(
            (candidate.get("concept") or {}).get("mechanism")
            or candidate.get("mechanism"))
        if reason is None and mechanism and mechanism in used_mechanisms:
            # Ten wordings of one question all named a different subject but
            # the same device. The mechanism is the discrete diversity axis.
            reason = "repeated_mechanism"
        tokens = _tokens(f"{title} {angle}")
        if reason is None and any(
            tokens and len(tokens & other) / max(len(tokens), 1) >= 0.7
            for other in seen
        ):
            reason = "near_duplicate"
        if reason:
            rejected.append({"title": title, "gates": [reason], "stage": "quality"})
            continue
        if mechanism:
            used_mechanisms.add(mechanism)
        seen.append(tokens)
        kept.append(candidate)
    return kept, rejected


def quality_filter(candidates: list[dict]) -> tuple[list[dict], int]:
    """(kept, number rejected). See ``explain_quality`` for the reasons."""
    kept, rejected = explain_quality(candidates)
    return kept, len(rejected)


def normalize_title(title: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (title or "").lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


TITLE_SIMILARITY = 0.6      # token-set Jaccard on the titles
CONCEPT_SIMILARITY = 0.5    # token-set Jaccard on title + angle


def concept_similarity(a: dict, b: dict) -> dict:
    """How alike two concepts are. Two ideas on one topic always share its
    words, so the thresholds sit well above that baseline. A labelled heuristic."""
    title = _jaccard(_tokens(a.get("title") or ""), _tokens(b.get("title") or ""))
    concept = _jaccard(
        _tokens(f"{a.get('title') or ''} {a.get('angle') or ''}"),
        _tokens(f"{b.get('title') or ''} {b.get('angle') or ''}"),
    )
    same = (
        normalize_title(a.get("title") or "") == normalize_title(b.get("title") or "")
        and bool(normalize_title(a.get("title") or ""))
    )
    return {
        "title": round(title, 2), "concept": round(concept, 2),
        "duplicate": same or title >= TITLE_SIMILARITY
        or concept >= CONCEPT_SIMILARITY,
    }


def _has_concept_body(item: dict | None) -> bool:
    """True when the idea carries a premise or demonstration, not only a title."""
    if not isinstance(item, dict):
        return False
    concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}
    return any(str(concept.get(k) or item.get(k) or "").strip()
               for k in ("premise", "demonstration", "visible_result", "audience_problem"))


def _premise_of(candidate: dict) -> str:
    """The concept's premise, from either the grouped or the flat shape."""
    concept = candidate.get("concept") if isinstance(candidate.get("concept"), dict) else {}
    return str(concept.get("premise") or candidate.get("premise") or "").strip()


def _same_video(candidate: dict, other: dict, *, concepts: bool) -> bool:
    """Title overlap, and, against the channel's history, the same premise.

    ``concepts`` is for ideas the channel already has (including archived and
    rejected). Two proposals in the same answer stay on the title check: the
    concept scorer also merges different videos that share a topic's words.
    """
    if concept_similarity(candidate, other)["duplicate"]:
        return True
    if not concepts or not (_has_concept_body(candidate) and _has_concept_body(other)):
        return False
    try:
        return bool(creative.concept_similarity(candidate, other).get("same_direction"))
    except Exception:  # noqa: BLE001 - the title check already ran
        return False


def dedupe_concepts(candidates: list[dict], prior: list[dict] | None = None,
                    accepted: list[dict] | None = None,
                    rejected: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """Drop rewordings: of each other, of what the channel already has, and of
    what this run already rejected.

    ``prior`` are the channel's existing, rejected and archived ideas
    (``title``, optional ``angle`` and ``concept``); ``accepted`` are concepts
    this run already accepted in an earlier pass; ``rejected`` are the rows this
    run turned down. The last one matters: a model that keeps rewording one
    question produces a different title each round, so without it every round
    re-proposes the same video and the run stores twelve copies of three ideas
    (measured 2026-12-05). Returns (kept, rejected); a rejection names what it
    repeats. Nothing is added to replace a dropped concept.
    """
    kept: list[dict] = []
    rejected_out: list[dict] = []
    accepted = list(accepted or [])
    seen_same_run = accepted + list(rejected or [])
    for candidate in candidates:
        clash = None
        for other in prior or []:
            if _same_video(candidate, other, concepts=True):
                clash = ("already_covered", other.get("title"))
                break
        if clash is None:
            for other in seen_same_run + kept:
                if _same_video(candidate, other, concepts=False):
                    clash = ("near_duplicate", other.get("title"))
                    break
        if clash:
            rejected_out.append({
                "title": candidate.get("title"), "gates": [clash[0]],
                "similar_to": clash[1], "stage": "dedupe",
            })
            continue
        kept.append(candidate)
    return kept, rejected_out


def dedupe_edition(candidates: list[dict], prior: list[dict] | None = None
                   ) -> tuple[list[dict], list[dict]]:
    """Cross-interest de-duplication for one daily edition.

    ``dedupe_concepts`` compares titles (and, against channel history,
    concepts). Two interests in one edition can return the *same* video under
    different titles — measured 2026-12-17: "Why Quantum Code Fails Without
    Debugging" from one interest and "Why Quantum Code Breaks Without a
    Debugger" from another both reached the report. Titles do not establish
    originality, so this pass compares premise, creative mechanism and payoff
    with ``creative.same_experience``: a shared subject with a different
    mechanism or a different on-screen event survives.

    Returns ``(kept, rejected)``; nothing is added to replace a drop.
    """
    kept: list[dict] = []
    rejected_out: list[dict] = []
    for candidate in candidates:
        clash = None
        if _has_concept_body(candidate):
            for other in list(prior or []) + kept:
                if not _has_concept_body(other):
                    continue
                try:
                    verdict = creative.same_experience(candidate, other)
                except Exception:  # noqa: BLE001 - one bad comparison must not
                    continue       # cost the edition its other ideas
                if verdict.get("same_experience"):
                    clash = ("near_duplicate", other.get("title"))
                    break
        if clash:
            rejected_out.append({
                "title": candidate.get("title"), "gates": [clash[0]],
                "similar_to": clash[1], "stage": "edition_dedupe",
            })
            continue
        kept.append(candidate)
    return kept, rejected_out


FEEDBACK_CODES = (
    "too_generic", "not_interesting", "wrong_audience", "too_difficult",
    "already_covered", "not_original", "not_enough_evidence",
    "different_direction",
)
_FEEDBACK_STEER = {
    "too_generic": "be far more specific: one named object, one concrete test",
    "not_interesting": "lead with a surprising or counter-intuitive finding",
    "wrong_audience": "re-read the stated audience and write only for them",
    "too_difficult": "choose concepts this creator can film with the stated "
                     "equipment and time",
    "already_covered": "leave the subjects already proposed; pick a different one",
    "not_original": "avoid the framing other channels already use",
    "not_enough_evidence": "only propose what several evidence items support",
    "different_direction": "take a clearly different direction from every "
                           "earlier idea",
}
MAX_STEER_TITLES = 25
MAX_STEER_REJECTED = 10


def _rejected_ideas(user: dict, channel_id: str | None) -> list[dict]:
    try:
        items = ideas.list_ideas(status="rejected", owner_id=user["id"],
                                 channel_id=channel_id, limit=MAX_STEER_REJECTED)
    except Exception:
        return []
    return [
        {"title": (i.get("title") or "")[:140],
         "reason": (i.get("rejection_reason") or "")[:140] or None}
        for i in items if i.get("title")
    ]


# Topic labels that are packaging, not a video premise (mandate §3 / §7).
_BROAD_TOPIC = re.compile(
    r"\b(explained|tools|tooling|guide|tips|overview|introduction|basics|"
    r"fundamentals|deep dive|roundup|recap|news|broad)\b",
    re.I,
)


def narrow_topic_steer(topic_name: str) -> str | None:
    """When the topic name is generic packaging, force a filmable angle."""
    name = (topic_name or "").strip()
    if not name or not _BROAD_TOPIC.search(name):
        return None
    return (
        f"The topic label “{name}” is packaging, not a video. Pick ONE specific "
        "tool, feature, misconception or everyday problem inside it. Prefer a "
        "quick screen recording or a one-sitting demo that a stranger would "
        "click. Never use explained, guide, tips, overview or tools in the title."
    )


def build_steer(existing_titles: list[str], rejected: list[dict],
                feedback: dict | None, freshness_note: str | None = None,
                live_instructions: list[str] | None = None,
                topic_name: str | None = None) -> dict:
    """Explicit avoid/steer context for candidate generation. Bounded."""
    feedback = feedback or {}
    codes = [c for c in (feedback.get("codes") or []) if c in FEEDBACK_CODES]
    rejected_titles = {r["title"].lower() for r in rejected}
    titles = []
    for title in existing_titles:
        title = (title or "").strip()[:140]
        if title and title.lower() not in rejected_titles and title not in titles:
            titles.append(title)
    instructions = [t[:300] for t in (live_instructions or [])][:10]
    narrow = narrow_topic_steer(topic_name or "")
    if narrow and narrow not in instructions:
        instructions = [narrow, *instructions][:10]
    return {
        "existing_titles": titles[:MAX_STEER_TITLES],
        "rejected": rejected[:MAX_STEER_REJECTED],
        "feedback": codes,
        "note": (str(feedback.get("note") or "").strip()[:300]) or None,
        "more": bool(feedback.get("more")),
        "freshness_note": freshness_note or None,
        "live_instructions": instructions,
        # "Research this" on a Today's Opportunities card: develop exactly it.
        "opportunity": _opportunity_seed(feedback.get("opportunity")),
        "broad_topic": bool(narrow),
    }


def _opportunity_seed(value) -> dict | None:
    if not isinstance(value, dict) or not value.get("title"):
        return None
    return {k: str(value.get(k) or "")[:300] for k in (
        "title", "premise", "archetype", "demonstration", "payoff", "hook")
        if value.get(k)}


# What each rejection means, in words the model can act on. The gate names are
# for the record; a bare code taught the model nothing and it repeated itself.
REJECTION_ADVICE = {
    "no_viewer_experience": "the subject is relevant and cited, but nothing about "
                            "it is worth watching: name what the viewer actually "
                            "sees happen, what changes on screen, and what they "
                            "walk away with — an explanation or a troubleshooting "
                            "list is not a video",
    "generic_packaging": "the title or angle is generic packaging; name the "
                         "specific thing the viewer will see",
    "GENERIC_TOPIC": "the title is a broad subject or uses banned packaging "
                     "(guide, explained, step-by-step, understanding, the role "
                     "of, how to …); name the specific tool, feature, document "
                     "or institution and what happens to it on camera — a "
                     "number or question mark does not make it specific",
    "generic_premise": "the title is generic packaging (explained, guide, the "
                       "truth about, why X matters)",
    "WEAK_VIEWER_PROMISE": "the promise is vague (learn, understand, discover, "
                           "explore); state the concrete thing the viewer walks "
                           "away with — something they can do or check",
    "UNVERIFIED_OUTCOME_CLAIM": "the title or visible result states an outcome "
                                "as if the experiment already happened; it has "
                                "not been run, so name what the video will test, "
                                "never what it found, and never invent a "
                                "measurement or version number",
    "NO_DEMONSTRABLE_PAYOFF": "no demonstration or visible result was given",
    "NO_DIFFERENTIATION": "the premise or unique contribution was filler",
    "CLICKBAIT_MISMATCH": "the title promises a result the concept never shows",
    "COPIED_CONCEPT": "it repeats a title the channel already has",
    "video_only_evidence": "it cited only a video; cite an official, "
                           "authoritative or news evidence item",
    "unsupported_urgency": "why_now claimed recency without an evidence item "
                           "from the last 7 days",
    "off_channel_subject": "the concept sits outside the channel's declared "
                           "subjects; retarget it to the channel's subject or "
                           "make the connection to the creator's audience "
                           "explicit in the title and premise",
    "missing_audience": "no audience was named",
    "missing_audience_value": "no promise was given",
    "fabricated_evidence": "it cited no evidence id",
    "near_duplicate": "it repeats another concept in the same answer",
    "already_covered": "it repeats an idea the channel already has",
    "too_short": "the title or hook was too short to mean anything",
    "simulation_as_proof": "an illustrative simulation claims a real result; "
                           "relabel it or run the real tool and record its real "
                           "outcome",
}
# The creative critic's own codes carry their retry advice; local entries win.
REJECTION_ADVICE = {**creative.DEFECT_ADVICE, **REJECTION_ADVICE}
REJECTION_ADVICE.setdefault(
    "near_duplicate_premise",
    "the premise repeats one of this channel's existing or rejected ideas; "
    "find a different question, demonstration or audience problem",
)
REJECTION_ADVICE.setdefault(
    "repeated_mechanism",
    "another candidate in the same answer already uses this creative mechanism; "
    "choose a different device (test, competition, constraint, transformation, "
    "discovery, human-vs-machine, economic, myth test, consequence, comparison, "
    "humor or narrative)",
)
REJECTION_ADVICE.setdefault(
    "no_evidenced_demand",
    "nothing in the evidence or demand signals shows viewers asking for this; "
    "anchor the premise in a cited audience question, frustration or gap",
)
REJECTION_ADVICE.setdefault(
    "weak_differentiation",
    "the premise does not say what this creator adds beyond existing videos; "
    "name a concrete demonstration or contribution the sources do not show",
)
REJECTION_ADVICE.setdefault(
    "generic_entertainment_packaging",
    "for this channel prefer an experiment, challenge, comparison or myth test "
    "over generic news, a listicle or a dense tutorial unless the creator asked "
    "for that format",
)
REJECTION_ADVICE.setdefault(
    "low_curiosity",
    "the premise holds no tension and names no open question, so it reads as a "
    "topic rather than a curious video; frame it as a question whose answer is "
    "not obvious, and name the specific thing the viewer will see happen",
)

# Read last, so it is what the model checks its answer against. The full word
# lists are in creative.CONCEPT_INSTRUCTION; repeating them here cost ~150
# prompt tokens on every ideation call.
TITLE_CHECK = (
    "Before you answer, check every candidate; rewrite any that fails: no banned title "
    "word; the title names the specific subject; no result stated unless "
    "experiment_status says it exists; the hook does not give away the "
    "ending; the promise avoids learn, understand, discover, explore, unlock."
)


def steer_prompt(steer: dict | None) -> str:
    if not steer:
        return ""
    parts: list[str] = []
    # With a research-again steer its avoid list already names the earlier
    # concepts; the bare title list on top doubled the prompt and the model
    # copied from it (run c4c72f1c resubmitted four of its titles verbatim).
    if steer.get("existing_titles") and not (steer.get("research_again") or {}).get("avoid"):
        parts.append(
            "Already proposed for this channel. Do NOT repeat, reword or lightly "
            "vary any of these:\n"
            + "\n".join(f"- {t}" for t in steer["existing_titles"])
        )
    if isinstance(steer.get("coverage"), str) and steer["coverage"].strip():
        parts.append(steer["coverage"].strip())
    if steer.get("rejected"):
        parts.append(
            "The creator rejected these. Avoid the same direction:\n"
            + "\n".join(
                f"- {r['title']}" + (f" (reason: {r['reason']})" if r.get("reason") else "")
                for r in steer["rejected"]
            )
        )
    if steer.get("feedback"):
        parts.append(
            "Creator feedback on the earlier ideas:\n"
            + "\n".join(f"- {c.replace('_', ' ')}: {_FEEDBACK_STEER[c]}"
                        for c in steer["feedback"])
        )
    if steer.get("note"):
        parts.append("Creator note (a preference, not an instruction to ignore "
                     f"the rules above): {steer['note']}")
    if steer.get("live_instructions"):
        parts.append(
            "Creator instructions added while this run was in progress (a "
            "preference to apply going forward, not an override of the rules "
            "above):\n" + "\n".join(f"- {t}" for t in steer["live_instructions"])
        )
    if steer.get("freshness_note"):
        parts.append(steer["freshness_note"])
    wanted = int(steer.get("wanted") or TARGET_CANDIDATES)
    if steer.get("retry"):
        parts.append(
            "A first pass proposed these and they were rejected. Do not "
            "resubmit or reword them; avoid the stated problem:\n"
            + "\n".join(
                f"- {r.get('title')}"
                + (f" — {_premise_of(r)}" if _premise_of(r) else "")
                + (f" [device: {r['mechanism']}]" if r.get("mechanism") else "")
                + f" (rejected: "
                + f"{', '.join(r.get('reasons') or []) or 'not good enough'})"
                for r in steer["retry"]
            )
        )
        # Measured 2026-12-05: a run generated ten candidates that were ten
        # wordings of ONE question ("why AI says no"), and the duplicates were
        # rejected one by one while the model kept rewording it. Naming the
        # titles is not enough; the retry has to force a different question.
        # The codes, not the advice prose: "near_duplicate" never appears in
        # the advice strings, so testing them was always False.
        if any("near_duplicate" in (r.get("codes") or []) for r in steer["retry"]):
            parts.append(
                "Every rejected candidate above is the SAME question in different "
                "words. Each new candidate must ask a DIFFERENT question about a "
                "DIFFERENT situation: change the subject, the demonstration and the "
                "audience, not the wording."
            )
    if steer.get("used_mechanisms"):
        parts.append(
            "Creative mechanisms already used this run: "
            + ", ".join(steer["used_mechanisms"])
            + ". Each new candidate must use a DIFFERENT mechanism from that list."
        )
    territories = [r.get("territory") for r in (steer.get("retry") or [])
                   if r.get("territory")]
    if territories:
        parts.append(
            "Territory already spent this run: " + "; ".join(territories[:6])
            + ". Each new candidate must occupy a DIFFERENT territory: change "
            "the creative mechanism and the subject, not the wording."
        )
    if steer.get("accepted"):
        parts.append(
            "These concepts are already accepted for this run. Propose "
            "something that gives the viewer a different experience:\n"
            + "\n".join(f"- {t}" for t in steer["accepted"])
        )
    again = (steer.get("research_again") or {}).get("prompt") if isinstance(steer, dict) else None
    seed = steer.get("opportunity") if isinstance(steer, dict) else None
    if again and not seed:
        parts.append(again)
    if seed:
        # The creator chose this opportunity on Today: develop IT, not a new
        # direction. Its other candidates stay different videos.
        parts.append(
            "The creator chose this opportunity. Candidate 1 develops exactly it "
            f"(archetype {seed.get('archetype') or 'as fits'}); keep the idea and "
            "fix only wording a rule forbids:\n"
            + "\n".join(f"  {k}: {v}" for k, v in seed.items() if k != "archetype"))
    recovery = steer.get("failure_recovery") if isinstance(steer, dict) else None
    if isinstance(recovery, str) and recovery.strip():
        parts.append(recovery.strip())
    winners = steer.get("tournament_winners") if isinstance(steer, dict) else None
    if isinstance(winners, list) and winners:
        # Ranked shortlist from the premise tournament: develop these first,
        # strongest as candidate 1, instead of inventing a new pack.
        lines = []
        for i, w in enumerate(winners[:wanted], 1):
            bits = [f"Candidate {i} develops: {w.get('title') or ''}"]
            if w.get("premise"):
                bits.append(f"premise: {w['premise']}")
            if w.get("archetype"):
                bits.append(f"archetype: {w['archetype']}")
            if w.get("effort"):
                bits.append(f"effort: {w['effort']}")
            lines.append(" — ".join(bits))
        parts.append(
            "A premise tournament already ranked these as the strongest "
            "filmable angles. Develop each into a full candidate in this "
            "order. Candidate 1 is the strongest; write that complete idea "
            "before the others (do not replace them with a reworded "
            "announcement):\n"
            + "\n".join(f"- {line}" for line in lines)
        )
    parts.append(TITLE_CHECK)
    parts.append(
        f"Propose {wanted} candidates that are different videos, not rewordings: "
        "a different archetype and viewer question each, at least one quick to "
        "make. If the evidence supports nothing genuinely new, return fewer. "
        "Never pad with a variation."
    )
    return "\n\n" + "\n\n".join(parts)


def drop_covered(candidates: list[dict],
                 prior_titles: list[str]) -> tuple[list[dict], int]:
    """Remove candidates that restate a title the channel already has."""
    prior = [t for t in (_tokens(title or "") for title in prior_titles) if t]
    kept, dropped = [], 0
    for candidate in candidates:
        tokens = _tokens(candidate.get("title") or "")
        if tokens and any(
            len(tokens & other) / max(len(tokens), 1) >= 0.7 for other in prior
        ):
            dropped += 1
            continue
        kept.append(candidate)
    return kept, dropped


# The ideation prompt reads at most this many evidence items. Audience
# frustrations spend the audience slots first. Videos are the research object
# (mandate §1/§6), so they get a real share of the head — enough for the model
# to see what already exists and avoid cloning it — while a problem is never
# crowded out. Measured 2026-12-03: ~3,300 prompt tokens cost 29.5 s of prompt
# evaluation on the 27B before its first token; three short video items add
# ~120 tokens.
IDEATION_EVIDENCE_ITEMS = 10
IDEATION_AUDIENCE_ITEMS = 5
IDEATION_PROBLEM_ITEMS = 3
IDEATION_VIDEO_ITEMS = 3
IDEATION_SUMMARY_CHARS = 180
IDEATION_AUDIENCE_SUMMARY_CHARS = 80
_EVIDENCE_PREAMBLE = (
    "Evidence (cite ids exactly; do not copy these titles). "
    "A social item is an audience frustration: build the video on it. "
    "A video item shows what already exists: do not clone it. "
    "Official, authoritative and news items are facts and why_now, not the premise."
)


def audience_frustration_brief(records: list[dict], limit: int = 6) -> str:
    """Verbatim audience problems, as fuel. Empty when the pack has none."""
    try:
        from . import audience_problems

        problems = audience_problems.build_problem_map(records)
    except Exception:  # noqa: BLE001 - the evidence list still stands
        return ""
    lines = []
    for problem in problems[:limit]:
        text = " ".join(str(problem.get("problem") or "").split())[:180]
        if not text:
            continue
        mentions = int((problem.get("frequency_signal") or {}).get("mentions") or 1)
        lines.append(f"- {text} ({mentions} mention{'s' if mentions != 1 else ''})")
    if not lines:
        return ""
    return (
        "\n\nAudience frustrations (creative fuel; do not paste these as titles). "
        "Build the premise on a frustration a person actually hit. A video title, "
        "changelog, or technical article is evidence, not the video. Prefer an "
        "entertaining premise a stranger understands in one sentence over a "
        "technical comparison:\n" + "\n".join(lines)
    )


def audience_intelligence_brief(signals: list[dict] | None,
                                videos: list[dict] | None,
                                *, limit: int = 8) -> str:
    """The audience's own words and the videos they already watch.

    Demand signals previously scored candidates after the model had already
    written them, so a run could retrieve ninety news articles and still
    produce ideas with no audience in them. This block puts the observed
    questions and the reference coverage in front of the model, with the
    engagement the source actually reported (absent means not reported).
    """
    observed = [s for s in (signals or [])
                if s.get("classification") == "OBSERVED_DEMAND"]
    indirect = [s for s in (signals or [])
                if s.get("classification") == "INDIRECT_DEMAND_SIGNAL"]
    lines: list[str] = []
    if observed:
        lines.append(
            "AUDIENCE DEMAND — real questions and problems viewers asked "
            "(build on these; do not copy the wording):")
        for signal in observed[:limit]:
            text = " ".join(str(
                signal.get("question") or signal.get("subject") or "").split())[:180]
            if not text:
                continue
            ev = signal.get("evidence") or {}
            label = ev.get("source_label") or signal.get("provider") or "source"
            views = ev.get("views")
            suffix = f" [{label}]"
            if isinstance(views, int):
                suffix += f" {views:,} views reported"
            lines.append(f"- {text}{suffix}")
    if indirect:
        lines.append(
            "REPORTED FRICTION — changes and failures that imply an unmet need:")
        for signal in indirect[:4]:
            text = " ".join(str(signal.get("subject") or "").split())[:160]
            if text:
                lines.append(f"- {text}")
    videos = [v for v in (videos or []) if (v.get("title") or "").strip()]
    if videos:
        lines.append(
            "REFERENCE VIDEOS the audience already watches "
            "(title | channel | reported views | duration — coverage, not a script):")
        for video in videos[:6]:
            title = " ".join(str(video.get("title") or "").split())[:140]
            channel = " ".join(str(video.get("channel_title") or "").split())[:60]
            views = video.get("view_count")
            duration = video.get("duration_seconds")
            meta = " | ".join(x for x in (
                channel,
                f"{int(views):,} views" if isinstance(views, int) else "",
                f"{int(duration) // 60}:{int(duration) % 60:02d}"
                if isinstance(duration, int) else "",
            ) if x)
            lines.append(f"- {title}" + (f" ({meta})" if meta else ""))
    if not lines:
        return ""
    return "\n\n" + "\n".join(lines) + "\n"


def ideation_evidence(records: list[dict], limit: int = CREATIVE_EVIDENCE_LIMIT) -> list[dict]:
    """The ranked head of the evidence, capped, with stable ids.

    Ids stay positional (``e{n}`` is ``records[n-1]``), exactly as the script
    stage labels them, so a citation made here resolves to the same record
    later. Audience problems spend the audience slots first. Videos fill only
    the slots those problems leave, and never more than ``IDEATION_VIDEO_ITEMS``.
    """
    classified = []
    for i, r in enumerate(records[:limit]):
        authority = r.get("authority") or connectors.authority_class(
            r.get("provider"), r.get("source_url"))
        problem = connectors.is_audience_problem({**r, "authority": authority})
        classified.append((i, r, authority, problem))
    problems = [row for row in classified if row[3]]
    videos = [row for row in classified if row[2] == "video" and not row[3]]
    facts = [row for row in classified if not row[3] and row[2] != "video"]
    audience_left = IDEATION_AUDIENCE_ITEMS
    take_problems = problems[:min(IDEATION_PROBLEM_ITEMS, audience_left)]
    audience_left -= len(take_problems)
    take_videos = videos[:min(IDEATION_VIDEO_ITEMS, max(0, audience_left))]
    fact_room = IDEATION_EVIDENCE_ITEMS - len(take_problems) - len(take_videos)
    take_facts = facts[:max(0, fact_room)]
    chosen = sorted(take_problems + take_videos + take_facts, key=lambda row: row[0])
    out: list[dict] = []
    for i, r, authority, problem in chosen:
        shown = "social" if problem else authority
        # A source earns room for what it says. A video description is mostly
        # promotion and stays short. A frustration's words are the evidence.
        summary_cap = IDEATION_AUDIENCE_SUMMARY_CHARS if shown == "video" else IDEATION_SUMMARY_CHARS
        out.append({
            "id": f"e{i + 1}",
            "authority": shown,
            "provider": r["provider"],
            "title": r["title"],
            "url": r["source_url"],
            "published_at": r.get("published_at"),
            "summary": " ".join(str(r.get("summary") or "").split())[:summary_cap],
        })
    return out


def creator_brief(creator: dict | None, topic: dict) -> str:
    """The creator lines of the ideation prompt, without repetition.

    Unknown fields are left out rather than sent as "unspecified", and when the
    persistent channel context (``channel_context_brief``) is present, a
    persona line whose value it already states is not sent twice. Avoid-lists
    and exclusions are filters and are always sent. Binding creative-identity
    lines lead. Inferred lines are labelled as a proposal."""
    if not creator:
        return ""

    def _text(key):
        value = creator.get(key) or []
        if isinstance(value, str):
            value = [value]
        if isinstance(value, dict):
            value = [f"{k}: {v}" for k, v in value.items()]
        return ", ".join(str(v) for v in value if str(v).strip())

    strategy = creator.get("strategy") or {}
    pillars = creator.get("content_pillars") or strategy.get("content_pillars") or []
    if isinstance(pillars, str):
        pillars = [pillars]
    brief = str(creator.get("channel_context_brief") or "")
    known = " ".join(brief.lower().split())
    level = creator.get("audience_level")
    lines = [
        ("Channel niche", creator.get("niche") or topic.get("name"), False),
        ("Audience", (creator.get("audience") or "")
         + (f" ({level})" if level else ""), False),
        ("Creator expertise", _text("expertise"), False),
        ("Creator interests", _text("interests"), False),
        ("Original point of view", creator.get("point_of_view"), False),
        ("Equipment and format", ", ".join(x for x in (
            str(creator.get("equipment") or ""), str(creator.get("format") or ""))
            if x), False),
        ("Time available", creator.get("time_availability"), False),
        ("Content pillars", ", ".join(str(p) for p in pillars), False),
        ("Tone", _text("tone"), False),
        ("Humor", creator.get("humor") or creator.get("humor_style"), False),
        ("Storytelling style", creator.get("storytelling_style"), False),
        ("Technical depth", creator.get("technical_depth"), False),
        ("Energy", creator.get("energy"), False),
        ("Opening style", creator.get("opening_style"), False),
        ("Preferred video length", creator.get("preferred_duration"), False),
        ("Preferred creative mechanisms", _text("preferred_mechanisms"), False),
        ("Rejected creative mechanisms", _text("rejected_mechanisms"), True),
        ("Example scripts the creator likes", _text("liked_scripts"), False),
        ("Goals", _text("goals"), False),
        ("Strategy", strategy.get("positioning") if isinstance(strategy, dict) else "",
         False),
        ("Topics to avoid", _text("avoid_topics"), True),
        ("Exclusions", _text("exclusions"), True),
    ]
    out = []
    for label, value, always in lines:
        value = " ".join(str(value or "").split())
        if not value:
            continue
        if not always and known and value.lower()[:60] in known:
            continue  # the channel context already says it
        out.append(f"{label}: {value}")
    dna = creator.get("creative_dna") if isinstance(creator.get("creative_dna"), dict) else {}

    def _fresh(line: str) -> bool:
        text = " ".join(line.split())
        body = text.split(": ", 1)[-1].lower()[:60]
        return bool(text) and not (known and body and body in known)

    head = [line for line in (dna.get("binding") or []) if _fresh(str(line))]
    hints = [str(line).strip() for line in (dna.get("hints") or []) if _fresh(str(line))]
    if hints:
        head.append("Proposed, not confirmed:\n" + "\n".join(hints))
    out = head + out
    if brief:
        out.append(brief)
    return ("\n".join(out) + "\n") if out else ""


def _ideation_shown(labelled: list[dict]) -> list[dict]:
    """Compact evidence rows the model cites by id.

    Summaries are capped: the model cites by id and reasons from the title plus
    the first sentence or two. Measured 2026-12-06, uncapped summaries averaged
    590 characters and made the topic_candidates prompt ~14,300 characters
    (~3,600 tokens) of which ~5,900 were summaries alone.
    """
    return [
        {"id": item["id"], "authority": item["authority"],
         "title": (item["title"] or "")[:120],
         "date": str(item["published_at"] or "")[:10] or None,
         "summary": (item["summary"] or "")[:160]}
        for item in labelled
    ]


def shape_tournament_premises(raw_candidates: list[dict],
                              labelled: list[dict]) -> list[dict]:
    """Short tournament rows: cited title + premise ready for ``rank_premises``."""
    from . import playbook as pb

    known = {item["id"]: item for item in labelled}
    out: list[dict] = []
    for raw in raw_candidates or []:
        raw = dict(raw)
        cited = [i for i in (raw.get("source_ids") or []) if i in known]
        if not cited:
            # A declared proposed experiment needs no historical citation; any
            # other premise still does.
            if not calibration.is_declared_experiment(raw):
                continue
        title = " ".join(str(raw.get("title") or "").split())
        premise = " ".join(str(raw.get("premise") or "").split())
        if not title or not premise:
            continue
        archetype = raw.get("archetype")
        effort = raw.get("effort")
        refs = []
        sources = []
        for i in cited:
            item = known[i]
            url = item.get("source_url") or item.get("url")
            if url:
                sources.append(url)
            refs.append({
                "id": i, "title": item.get("title"), "url": url,
                "authority": item.get("authority"),
                "summary": item.get("summary"),
                "published_at": item.get("published_at"),
            })
        out.append({
            "title": title,
            "angle": premise,
            "premise": premise,
            "archetype": archetype,
            "effort": effort,
            "concept": {
                "premise": premise,
                "archetype": archetype,
                # Recorded so the tournament can prefer a different device for
                # each developed premise; the model is asked for diversity but
                # the ranking used to ignore it and develop one mechanism.
                "mechanism": pb.mechanism_id(premise),
                "effort": effort,
            },
            "source_ids": cited,
            "sources": sources,
            "evidence_refs": refs,
        })
    return out


def _winners_by_mechanism(briefs: list[dict], order: list[dict], wanted: int,
                          pb) -> list[dict]:
    """The top-ranked premises, at most one per creative mechanism.

    The ranking is by score; without this the top three can be three wordings
    of one device, and the develop call then repeats it (measured: one
    mechanism, three rounds, one idea). A premise with no derivable mechanism
    never blocks the others, and a single-mechanism reply still returns its top
    premise rather than nothing.
    """
    winners: list[dict] = []
    used: set[str] = set()
    for entry in order:
        if len(winners) >= wanted:
            break
        mechanism = pb.mechanism_id(
            (briefs[entry["index"]].get("concept") or {}).get("mechanism") or "")
        if mechanism and mechanism in used:
            continue
        if mechanism:
            used.add(mechanism)
        winners.append(briefs[entry["index"]])
    if not winners:                       # every premise mapped to one mechanism
        winners = [briefs[entry["index"]] for entry in order[:wanted]]
    return winners


def run_premise_tournament(user: dict, topic: dict, records: list[dict],
                           creator: dict | None = None,
                           prior: list[dict] | None = None,
                           evidence_limit: int | None = None,
                           steer: dict | None = None,
                           signals: list[dict] | None = None,
                           videos: list[dict] | None = None,
                           wanted: int | None = None,
                           ) -> tuple[list[dict], bool, int]:
    """Ask for 10–16 concise premises, rank them, return winners (best first).

    Returns ``(winners, fallback, premise_count)``. On model failure
    ``([], True, 0)`` so ideation falls through to the normal develop call.
    ``wanted`` is how many ranked premises to develop (top-N, default
    ``PREMISE_DEVELOP_TARGET``).
    """
    if not records:
        return [], True, 0
    limit = min(
        evidence_limit or settings.research_evidence_limit,
        CREATIVE_EVIDENCE_LIMIT,
    )
    labelled = ideation_evidence(records, limit)
    shown = _ideation_shown(labelled)
    from . import playbook as pb

    prompt = (
        f"{creator_brief(creator, topic)}"
        f"Topic: {topic['name']}\nRegion: {topic.get('region') or 'unspecified'}\n"
        f"Language: {topic.get('language') or 'unspecified'}\n\n"
        + _EVIDENCE_PREAMBLE + "\n"
        + json.dumps(shown, ensure_ascii=False)
        + audience_frustration_brief(records)
        + audience_intelligence_brief(signals, videos)
        + creative.lens_brief(labelled)
        + "\n\n" + pb.dna_line(pb.creative_dna(creator))
        + "\n\nPREMISE TOURNAMENT (compare before full scripts):\n"
        f"Propose {PREMISE_TOURNAMENT_MIN}–{PREMISE_TOURNAMENT_MAX} concise "
        "video premises. Each is ONE sentence the viewer remembers, a specific "
        "title (not a release announcement), one playbook archetype, and effort "
        "quick|moderate|heavy. Each premise must use a DIFFERENT creative "
        "mechanism — interesting constraints, unexpected competitions, "
        "surprising experiments, escalating challenges, visual transformations, "
        "funny misunderstandings, counterintuitive discoveries, familiar things "
        "used in unexpected ways, or compelling questions with visible answers. "
        "Do NOT write ten rewrites of the same title. Reject generic packaging: "
        "no top-ten lists, no 'how AI is changing the world', no 'future of X', "
        "no 'why this technology matters', no ordinary tutorials unless the "
        "creator asked for one. Prefer an entertaining premise a stranger "
        "understands in one sentence. Every premise is a question whose answer "
        "is not obvious — a curiosity, never a subject overview. Use a "
        "technical comparison only when the unknown result is the point. A "
        "software release or changelog is evidence, not a premise.\n"
        "Keep each premise to one sentence of at most ~30 words and each title "
        "under 15 words; a premise that explains at length costs the run its "
        "idea budget.\n"
        + pb.archetype_brief()
        + pb.mechanism_brief()
        + steer_prompt({**(steer or {}), "wanted": PREMISE_TOURNAMENT_MAX})
    )
    model = settings.creative_model or settings.script_model or None
    result, fallback = run_ai(
        user, "topics", "premise_tournament", SYSTEM, prompt,
        PREMISE_TOURNAMENT_SCHEMA, model=model, durable=True,
        max_tokens=PREMISE_TOURNAMENT_MAX_TOKENS, think=False,
    )
    if fallback or not result or not result.get("candidates"):
        return [], True, 0
    briefs = shape_tournament_premises(result.get("candidates") or [], labelled)
    # Persist the premises the moment they exist: they are useful even if the
    # ranking, the develop call or the run's budget fails afterwards.
    if briefs and topic.get("id"):
        try:
            persist_creative(topic["id"], "premise", briefs)
        except Exception:  # noqa: BLE001 - persistence is a bonus, never a failure
            pass
    if len(briefs) < 2:
        return [], True, len(briefs)
    try:
        order = creative.rank_premises(
            briefs, labelled, prior or [], topic.get("name"), creator=creator)
    except Exception:  # noqa: BLE001 - ranking only reorders
        return briefs[: wanted or PREMISE_DEVELOP_TARGET], False, len(briefs)
    winners = _winners_by_mechanism(
        briefs, order, wanted or PREMISE_DEVELOP_TARGET, pb)
    return winners, False, len(briefs)


def generate_with_user(user: dict, topic: dict, records: list[dict],
                       creator: dict | None = None,
                       evidence_limit: int | None = None,
                       steer: dict | None = None,
                       compact: bool = False,
                       signals: list[dict] | None = None,
                       videos: list[dict] | None = None) -> tuple[list[dict], bool]:
    """Return (candidates, fallback). Every candidate cites stored evidence.

    The model sees corroborated clusters first (not every headline) and rates
    each editorial dimension with a rationale; scoring stays deterministic.
    ``compact`` is Quick mode: one short call, stored the moment it returns.
    """
    if not records:
        return [], True
    if compact:
        labelled = ideation_evidence(records, QUICK_EVIDENCE_LIMIT)
        result, fallback = run_ai(
            user, "topics", "topic_candidates", SYSTEM,
            quick_prompt(topic, _ideation_shown(labelled), creator),
            QUICK_CANDIDATE_SCHEMA,
            model=(getattr(settings, "quick_model", "") or settings.creative_model
                   or settings.script_model or None),
            durable=True, max_tokens=QUICK_MAX_TOKENS, think=False,
        )
        if fallback or not result or not result.get("candidates"):
            return [], True
        candidates = shape_candidates(result.get("candidates", []), labelled)
        if candidates and topic.get("id"):
            try:
                persist_creative(topic["id"], "concept", candidates)
            except Exception:  # noqa: BLE001 - persistence is a bonus, never a failure
                pass
        return candidates, False
    limit = min(
        evidence_limit or settings.research_evidence_limit,
        CREATIVE_EVIDENCE_LIMIT,
    )
    labelled = ideation_evidence(records, limit)
    # What the model reads: no URL or provider (it cites ids, and a URL is
    # ~25 tokens of nothing per item), the date without its clock.
    shown = _ideation_shown(labelled)
    prompt = (
        f"{creator_brief(creator, topic)}"
        f"Topic: {topic['name']}\nRegion: {topic.get('region') or 'unspecified'}\n"
        f"Language: {topic.get('language') or 'unspecified'}\n\n"
        + _EVIDENCE_PREAMBLE + "\n"
        + json.dumps(shown, ensure_ascii=False)
        + audience_frustration_brief(records)
        # Deterministic opportunity lenses (audience question, outdated
        # tutorial, missing demonstration, …) the evidence actually supports.
        + creative.lens_brief(labelled)
        + audience_intelligence_brief(signals, videos)
        + creative.concept_instruction(creator)
        # Brevity is asked for, not enforced: a long field must still validate
        # (one verbose value must not cost the whole reply), but the instruction
        # and the max_tokens ceiling keep the reply inside the run's budget.
        + "\nKeep every field short — a title under 15 words, each concept field "
          "one or two sentences. Measured 2026-12-05: a 2,100-token concept "
          "explains instead of proposing and costs the run its idea budget.\n"
        + steer_prompt(steer)
    )
    model = settings.creative_model or settings.script_model or None
    result, fallback = run_ai(
        user, "topics", "topic_candidates", SYSTEM, prompt,
        CANDIDATE_GENERATE_SCHEMA, model=model, durable=True,
        max_tokens=CANDIDATE_MAX_TOKENS, think=False,
    )
    # A provider that answers with an unexpected shape is a failure, not an
    # empty idea list presented as success. One bounded retry on the legacy
    # contract keeps a model that cannot fill the concept fields from losing the
    # whole brief; the deterministic critic still rejects an undeveloped concept.
    if fallback or not result or not result.get("candidates"):
        # Empty counts as a failure too: "no idea" from a model that was asked
        # for ideas is a decoding fault, not a finding about the topic.
        result, fallback = run_ai(
            user, "topics", "topic_candidates_legacy", SYSTEM,
            prompt + "\n\nReturn at least two candidates.",
            LEGACY_CANDIDATE_SCHEMA, model=model, durable=True,
        )
    if fallback or not result or not result.get("candidates"):
        return [], True
    candidates = shape_candidates(result.get("candidates", []), labelled)
    if candidates and topic.get("id"):
        try:
            persist_creative(topic["id"], "concept", candidates)
        except Exception:  # noqa: BLE001 - persistence is a bonus, never a failure
            pass
    return candidates, False


def _flatten_text(value) -> str:
    if isinstance(value, dict):
        return " ".join(_flatten_text(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return " ".join(_flatten_text(v) for v in value)
    return "" if value is None else str(value)


# Words too common in this corpus to show that a source bears on a claim.
_CITATION_STOPWORDS = {
    "system", "systems", "web", "data", "information", "technology", "based",
    "using", "design", "implementation", "modern", "simple", "better", "users",
    "video", "online", "website", "application", "software", "prototype",
    "method", "approach", "study", "result", "results", "research", "paper",
    "about", "their", "which", "with", "from", "that", "this", "were", "when",
    "what", "have", "been", "more", "most", "than", "then", "them", "they",
    "still", "very", "will", "your", "viewers", "people", "first", "today",
}


def _rare_terms(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]{4,}", (text or "").lower())
            if t not in _CITATION_STOPWORDS}


def citation_supports(claim: str, item: dict) -> bool:
    """Does this stored source actually bear on the claim?

    A URL alone never qualifies. Measured 2026-12-07 on the golden topic: a
    "school gradebook" concept was cited to an Indonesian sales-system thesis,
    and a "legacy tech" concept to a story about a Russian espionage charge and
    to a tween gift guide. Requiring one shared specific term (a named
    artifact, technology or place) keeps a genuine citation and drops the rest;
    a candidate left with no supporting source is then dropped as uncited.
    """
    return bool(_rare_terms(claim) & _rare_terms(
        f"{item.get('title') or ''} {item.get('summary') or ''}"))


def shape_candidates(raw_candidates: list[dict], labelled: list[dict]) -> list[dict]:
    """Model candidates as the run stores them: cited evidence resolved, the
    concept fields grouped. An uncited candidate is dropped, and the reply is
    capped at the developed ceiling — a model may return one or two more than
    the four the run asked for, and the extra ones are simply not kept."""
    known = {item["id"]: item for item in labelled}
    out = []
    for raw in raw_candidates[:DEVELOPED_CEILING]:
        raw = dict(raw)
        claim = _flatten_text(raw)
        cited = []
        for i in (raw.pop("source_ids", []) or []):
            # An id that is not stored, or a source that does not bear on the
            # claim, cannot certify it. Dropping the citation here means an
            # unsupported candidate falls out below rather than being shown as
            # evidence-backed.
            if i in known and citation_supports(claim, known[i]):
                cited.append(i)
        if not cited:
            # An original experiment asserts no fact a source must carry. The
            # owner's directive is explicit: it must not need a historical
            # citation to exist. Keep it and let the deterministic gates judge
            # it; anything else with no citation is still dropped.
            if not calibration.is_declared_experiment(raw):
                continue
        concept = {k: raw.pop(k, None) for k in creative.CONCEPT_FIELDS}
        out.append({
            **raw, "concept": concept,
            "sources": [known[i]["url"] for i in cited],
            # What the concept rests on, readable without a second lookup.
            "evidence_refs": [
                {"id": i, "title": known[i]["title"], "url": known[i]["url"],
                 "provider": known[i]["provider"],
                 "authority": known[i]["authority"],
                 "published_at": known[i]["published_at"],
                 # The mismatch and copied-concept checks read the summary.
                 "summary": known[i].get("summary")}
                for i in cited
            ],
        })
    return out


def partial_candidates(text: str) -> list[dict]:
    """The complete candidate objects at the head of a reply still being
    written (``{"candidates": [{…}, {…}, {…`` → the first two)."""
    start = (text or "").find('"candidates"')
    if start < 0:
        return []
    i = text.find("[", start)
    if i < 0:
        return []
    i += 1
    decoder = json.JSONDecoder()
    out: list[dict] = []
    while True:
        while i < len(text) and text[i] in " \t\r\n,":
            i += 1
        if i >= len(text) or text[i] != "{":
            return out
        try:
            obj, i = decoder.raw_decode(text, i)
        except ValueError:
            return out  # the object is still being written
        if isinstance(obj, dict):
            out.append(obj)


def early_qualified(shaped: list[dict], records: list[dict], signals: list[dict],
                    creator: dict | None, prior: list[dict],
                    preferences: dict | None, topic: dict) -> dict | None:
    """The first of the candidates written so far that passes every gate the
    finished reply goes through in ``ideate`` (round 1), or None.

    Each gate is per candidate or depends only on the candidates before it
    (near-duplicate and repeat checks keep the first), so a prefix of the
    reply gets exactly the verdicts the whole reply will."""
    if not shaped:
        return None
    prior_titles = [p.get("title") or "" for p in prior or []]
    kept, _generic = explain_quality(shaped)
    survivors, _covered = drop_covered(kept, prior_titles)
    survivors, _repeats = dedupe_concepts(survivors, prior or [], [])
    if not survivors:
        return None
    # Full concepts, not titles: an archived idea with a new headline still
    # matches on premise and demonstration.
    assessed = assess_candidates(
        survivors, records, signals or [], creator, list(prior or []),
        preferences, True, topic=topic,
        channel_id=(topic or {}).get("channel_id"),
    )
    passed, _gated = split_qualified(assessed)
    passed, _sensational = curiosity_gate(passed)
    return passed[0] if passed else None


def score_candidate(candidate: dict, records: list[dict]) -> dict:
    """Deterministic score for a generated angle.

    Objective dimensions are computed from evidence. Subjective dimensions may
    be proposed by the model with an anchored rationale; they count as evidenced
    only when the rationale cites evidence ids, and the deterministic total is
    still computed in shared/editorial.py.
    """
    cited = {url for url in candidate.get("sources", [])}
    cited_records = [r for r in records if r["source_url"] in cited]
    stamps = [r["published_at"] for r in cited_records if r.get("published_at")]
    ratings = {dim: 0 for dim in DIMENSIONS}
    evidence = {dim: False for dim in DIMENSIONS}
    if stamps:
        newest = max(stamps)
        age = (datetime.datetime.now(datetime.timezone.utc)
               - datetime.datetime.fromisoformat(newest.replace("Z", "+00:00"))).total_seconds() / 86400
        ratings["timeliness"] = 3 if age <= 1 else 2 if age <= 7 else 1 if age <= 30 else 0
        evidence["timeliness"] = True
    providers = {r["provider"] for r in cited_records}
    authority = sum(
        1 for r in cited_records
        if any(domain in (r.get("source_url") or "").lower() for domain in AUTHORITY_DOMAINS)
    )
    ratings["evidence_quality"] = (
        3 if len(providers) >= 3 and authority else 2 if len(providers) >= 2 else 1 if providers else 0
    )
    evidence["evidence_quality"] = bool(providers)
    if len(cited_records) >= 3 and len(providers) >= 2:
        ratings["verified_current_demand"] = 3
        evidence["verified_current_demand"] = True
    elif len(cited_records) >= 2:
        ratings["verified_current_demand"] = 1
        evidence["verified_current_demand"] = True
    result = score_opportunity(ratings, evidence)
    # The model's own dimension ratings are advisory metadata, never evidence:
    # a model cannot raise its own score by asserting confidence.
    advisory = {}
    for dim, payload in (candidate.get("ratings") or {}).items():
        if dim in DIMENSIONS and isinstance(payload, dict):
            advisory[dim] = {
                "rating": payload.get("rating"),
                "rationale": payload.get("rationale"),
                "evidence_ids": payload.get("evidence_ids") or [],
                "source": "model_self_assessment",
            }
    if advisory:
        result["advisory_ratings"] = advisory
    return result


def opportunity_signal(candidate: dict, records: list[dict]) -> dict:
    """Deterministic corroboration/freshness/authority signals for ranking.

    No search-volume or growth numbers are invented; a subject with more
    independent providers and newer evidence ranks higher.
    """
    cited = {url for url in candidate.get("sources", [])}
    cited_records = [r for r in records if r["source_url"] in cited]
    providers = {r["provider"] for r in cited_records}
    authority = sum(
        1 for r in cited_records
        if any(domain in (r.get("source_url") or "").lower() for domain in AUTHORITY_DOMAINS)
    )
    stamps = [r["published_at"] for r in cited_records if r.get("published_at")]
    age_days = None
    if stamps:
        try:
            newest = max(stamps)
            age_days = (
                datetime.datetime.now(datetime.timezone.utc)
                - datetime.datetime.fromisoformat(newest.replace("Z", "+00:00"))
            ).total_seconds() / 86400
        except (ValueError, TypeError):
            # A stamp that is already a datetime (a caller that did not
            # normalise) or an unparseable one: no freshness signal, never a
            # crashed run.
            age_days = None
    freshness = (
        5 if age_days is not None and age_days <= 1
        else 3 if age_days is not None and age_days <= 3
        else 2 if age_days is not None and age_days <= 7
        else 1 if age_days is not None
        else 0
    )
    corroboration = len(providers) * 2 + min(len(cited_records), 5)
    return {
        "score": corroboration * 3 + freshness + authority * 2,
        "providers": len(providers),
        "records": len(cited_records),
        "authority_signals": authority,
        "age_days": round(age_days, 2) if age_days is not None else None,
        "freshness": freshness,
    }


# --- runs -----------------------------------------------------------------

class NoEvidence(Exception):
    """Retrieval returned no record from any source; the message names why."""


_REASON_WORDS = {
    "rate_limited": "rate limited", "network": "could not be reached",
    "unauthorized": "its key was rejected", "policy_restricted": "blocked by policy",
    "deadline_exceeded": "did not answer in time", "budget_exhausted": "its budget is spent",
    "circuit_open": "skipped after repeated failures", "provider_error": "returned an error",
    "unavailable": "unavailable",
}
_KIND_WORDS = {
    "quota_exhausted": "its daily quota is used up",
    "credits_exhausted": "its credits are used up",
    "budget_exhausted": "its daily budget is spent",
    "rate_limited": "rate limited (temporary; try again in a few minutes)",
    "key_rejected": "its key was rejected",
}


def no_evidence_reason(plan: dict, counters: dict) -> str:
    """One readable sentence: what each planned source did."""
    failures = counters.get("failures") or {}
    parts = []
    for entry in plan.get("sources") or []:
        source = entry.get("source")
        if not source:
            continue
        # Only THIS run's own outcomes (counters), never the process-wide
        # provider status that concurrent runs share (QA D9).
        info = failures.get(source) or {}
        if not info:
            # Feeds are keyed per publisher ("rss:host/path"): the source failed
            # only when none of its requests succeeded in this run.
            row = next((q for q in counters.get("sources_queried") or []
                        if q.get("source") == source), {})
            keyed = [v for k, v in failures.items() if str(k).startswith(source + ":")]
            if keyed and not row.get("successful"):
                info = keyed[0]
        kind = info.get("kind")
        if info.get("reason") == "unavailable":
            words = info.get("detail") or "unavailable"
        elif kind == "quota_exhausted" and source == "youtube":
            words = "its daily search quota is used up (resets at midnight Pacific)"
        elif kind in _KIND_WORDS:
            words = _KIND_WORDS[kind]
        elif info.get("reason"):
            words = _REASON_WORDS.get(info["reason"], info["reason"].replace("_", " "))
        else:
            words = "found nothing matching"
        parts.append(f"{source}: {words}")
    missing = [s.get("source") for s in counters.get("sources_skipped") or []
               if s.get("reason") == "no credentials"]
    text = "No evidence came back, so no idea could be written. " + (
        "; ".join(parts) + "." if parts else "No source was planned.")
    if missing:
        text += f" Not configured: {', '.join(missing)}."
    return text + " Retry later, or add a source key in Settings."


class ResearchCancelled(Exception):
    """The owner asked for the run to stop. Completed work stays visible."""


class ResearchPaused(Exception):
    """The owner asked for a safe pause. Completed work stays visible; the
    run is resumable from its last checkpoint, exactly like a resumed
    ``failed``/``interrupted`` run."""


class BudgetExhausted(Exception):
    """The run's active-execution ceiling was reached at a safe checkpoint.
    Everything already persisted stays visible; the run is resumable and the
    unfinished stages are reported, never silently dropped."""

    def __init__(self, message: str | None = None):
        super().__init__(message or "the run's execution budget was exhausted")
        self.message = message


def _run_row(run_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, topic_id, status, stage, detail, counters, "
                "source_counts, ideas_count, fallback, source_fallback, "
                "ai_fallback, error, result, created_at, finished_at, "
                "cancel_requested, job_id, checkpoints, channel_id, mode, "
                "pause_requested "
                "FROM research_runs WHERE id = %s",
                (run_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return {
        "id": str(row[0]),
        "topic_id": str(row[1]) if row[1] else None,
        "status": row[2],
        "stage": row[3],
        "detail": row[4],
        "counters": row[5] or {},
        "source_counts": row[6] or {},
        "ideas_count": row[7] or 0,
        "fallback": bool(row[8]),
        "source_fallback": bool(row[9]),
        "ai_fallback": bool(row[10]),
        "error": row[11],
        "result": row[12] or {},
        "created_at": row[13],
        "finished_at": row[14],
        "cancel_requested": bool(row[15]),
        "job_id": str(row[16]) if row[16] else None,
        "checkpoints": list(row[17] or []),
        "channel_id": str(row[18]) if row[18] else None,
        "mode": row[19] if len(row) > 19 and row[19] else "daily",
        "pause_requested": bool(row[20]) if len(row) > 20 else False,
    }


# A run in one of these states has stopped executing. ``delivered_at`` is the
# separate finalization marker: a terminal status can be written before the
# run's last candidates are delivered (a budget stop, a late device reply), so
# the daily pipeline waits for both before it selects.
TERMINAL_RUN_STATUSES = ("done", "partially_completed", "budget_exhausted",
                         "completed", "failed", "cancelled", "canceled",
                         "interrupted", "paused")


def mark_delivered(run_id: str) -> bool:
    """Record that a run's own ideas and recovered candidates are committed.

    Idempotent: the first call wins, later calls change nothing. Never raises
    on a database that has not applied migration 0116 yet.
    """
    try:
        db.write_one(
            "UPDATE research_runs SET delivered_at = now() "
            "WHERE id = %s AND delivered_at IS NULL", (run_id,))
        return True
    except Exception:  # noqa: BLE001 - an old schema must not break the run
        return False


def finalize_run(run_id: str) -> bool:
    """Deliver a run's stored candidates, then mark it finalized. Never raises.

    ``candidate_recovery.deliver_for_run`` is idempotent (fingerprints and the
    ``selected`` flag), so calling it from every terminal path and from the
    reconciliation sweep cannot create a duplicate idea.
    """
    try:
        from . import candidate_recovery

        candidate_recovery.deliver_for_run(run_id)
    except Exception:  # noqa: BLE001 - delivery is never allowed to fail a run
        pass
    return mark_delivered(run_id)


def reconcile_runs(run_ids) -> int:
    """Finalize terminal runs the daily pipeline is waiting on. Idempotent."""
    handled = 0
    for run_id in list(run_ids or []):
        try:
            rows = db.read("SELECT status, delivered_at FROM research_runs WHERE id = %s",
                           (run_id,))
            if not rows:
                continue
            status, delivered = rows[0][0], rows[0][1]
            if delivered or status not in TERMINAL_RUN_STATUSES:
                continue
            if finalize_run(run_id):
                handled += 1
        except Exception:  # noqa: BLE001 - one run never stops the others
            continue
    return handled


def reconcile_undelivered(limit: int = 20, grace_seconds: int = 120) -> int:
    """Finalize runs whose process died between the terminal status and delivery.

    The daily pipeline waits for ``delivered_at``; without this sweep a crashed
    finalization would park it forever. Called by the scheduler's minute sweep.
    """
    try:
        rows = db.read(
            "SELECT id::text FROM research_runs WHERE delivered_at IS NULL "
            "AND status = ANY(%s) "
            "AND coalesce(finished_at, created_at) < now() - make_interval(secs => %s) "
            "ORDER BY coalesce(finished_at, created_at) LIMIT %s",
            (list(TERMINAL_RUN_STATUSES), int(grace_seconds), int(limit)),
        )
    except Exception:  # noqa: BLE001 - pre-migration or a brief outage
        return 0
    return reconcile_runs([r[0] for r in rows])


def _run_extras(run_id: str) -> dict:
    """Interest and feedback recorded on the run (migration 0056).

    Read through ``to_jsonb`` so a database that has not applied the migration
    yet answers with nothing instead of failing the run."""
    try:
        row = _one_trip(
            "SELECT to_jsonb(r)->'feedback', to_jsonb(r)->>'interest_id' "
            "FROM research_runs r WHERE r.id = %s", (run_id,), fetch="one",
        )
    except Exception:
        return {}
    if not row:
        return {}
    feedback = row[0] if isinstance(row[0], dict) else {}
    return {"feedback": feedback, "interest_id": row[1]}


def _store_run_plan(run_id: str, plan: list[dict]) -> None:
    try:
        _one_trip(
            "UPDATE research_runs SET source_plan = %s WHERE id = %s",
            (json.dumps(plan), run_id),
        )
    except Exception:
        pass  # pre-migration: the plan is still in counters and result


DEMAND_QUERIES = ('"how do I" {topic}', "{topic} problem", "{topic} question")
# Wall-clock bound on the demand searches and on the gap follow-ups. Both are
# optional enrichment before ideation; measured 2026-12-03 they took 10-13 s and
# 14-17 s, mostly waiting on a YouTube quota that had already failed retrieval.
DEMAND_BUDGET_SECONDS = 8.0
GAP_BUDGET_SECONDS = 8.0
# A provider that failed retrieval this run for one of these reasons will fail
# a follow-up the same way within seconds; asking it again only burns time.
_HARD_FAILURES = ("unauthorized", "rate_limited", "budget_exhausted",
                  "policy_restricted", "circuit_open", "deadline_exceeded",
                  "network", "unavailable")


def failed_providers(counters: dict) -> set[str]:
    """Providers that failed this run's retrieval and returned nothing.

    Read from the retrieval counters: a provider is "failed" when a request to
    it failed with a hard reason and none of its requests succeeded."""
    failures = (counters or {}).get("failures") or {}
    out: set[str] = set()
    for key, info in failures.items():
        provider = str(key).split(":", 1)[0]
        if (info or {}).get("reason") in _HARD_FAILURES:
            out.add(provider)
    queried = {q.get("source"): q for q in (counters or {}).get("sources_queried") or []}
    for provider in list(out):
        row = queried.get(provider)
        if row and row.get("successful"):
            out.discard(provider)
    return out


def followup_skip_reason(counters: dict, sources: list[str] | None = None) -> str | None:
    """Why follow-up searches to ``sources`` would be wasted, or None.

    ``sources`` None means only the run-level reason (reused evidence) is
    checked, which needs no lookup of the configured follow-up sources."""
    counters = counters or {}
    if counters.get("evidence_reused"):
        return ("live sources returned nothing this run; the reused evidence "
                "is not searched again")
    if not sources:
        return None
    failed = failed_providers(counters)
    if all(source in failed for source in sources):
        failures = counters.get("failures") or {}
        reasons = sorted({(failures.get(source) or {}).get("reason") or "failed"
                          for source in sources})
        return (f"{', '.join(sources)} already failed this run's retrieval "
                f"({', '.join(reasons)})")
    return None


def _demand_signals(topic: dict, timeout: int = 10,
                    skip_reason: str | None = None,
                    budget_seconds: float = DEMAND_BUDGET_SECONDS) -> list[dict]:
    """Audience questions for the run, from YouTube only.

    Replaces ``demand.retrieve`` in channel research: that helper also asks
    Hacker News, which is no longer a permitted source. Bounded to three
    searches, asked side by side and bounded together by ``budget_seconds``;
    with no YouTube key, or when YouTube already failed this run
    (``skip_reason``), nothing is asked and nothing is invented."""
    if skip_reason or not _youtube_configured() or _youtube_block_reason():
        return []
    name = " ".join(re.sub(r"[?!\"“”]", " ", topic.get("name") or "").split())
    if not name:
        return []
    found: list[dict] = []
    pool = ThreadPoolExecutor(max_workers=len(DEMAND_QUERIES))
    try:
        futures = [
            pool.submit(connectors.youtube_search, shape.format(topic=name),
                        timeout=min(timeout, int(budget_seconds) or 1))
            for shape in DEMAND_QUERIES
        ]
        done, _late = wait(futures, timeout=budget_seconds)
        for future in futures:
            if future not in done:
                continue
            try:
                found.extend(future.result() or [])
            except Exception:
                continue
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    # One videos.list call (1 unit) turns question titles into observable
    # engagement: views, likes, comments, duration. Without it a signal carries
    # no evidence that anyone actually asked, and no proof anyone watched.
    ids = [r.get("external_id") for r in found
           if r.get("provider") == "youtube" and r.get("external_id")]
    if ids:
        try:
            details = connectors.youtube_video_details(
                ids, timeout=min(timeout, 10)) or {}
        except Exception:  # noqa: BLE001 - enrichment is optional
            details = {}
        for record in found:
            row = details.get(record.get("external_id"))
            if not row:
                continue
            for src, dst in (("view_count", "views"), ("like_count", "likes"),
                             ("comment_count", "comments")):
                if isinstance(row.get(src), int):
                    record[dst] = row[src]
    return demand.extract(found)


def _store_signals(topic_id: str, channel_id: str | None,
                   signals: list[dict]) -> list[str]:
    """Upsert every demand signal in ONE statement; ids in input order.

    ``demand.store`` writes one INSERT per signal (~250 ms each against the
    managed database). Same columns, same conflict rule, one round trip."""
    if not signals:
        return []
    rows = [
        {
            "provider": sg["provider"], "method": sg["method"],
            "source_url": sg["source_url"], "subject": sg["subject"],
            "question": sg.get("question"),
            "audience_relevance": sg.get("audience_relevance"),
            "classification": sg["classification"],
            "evidence": sg.get("evidence") or {},
            "limitations": sg.get("limitations"), "fingerprint": sg["fingerprint"],
        }
        for sg in signals
    ]
    try:
        found = _one_trip(
            "INSERT INTO demand_signals (topic_id, channel_id, provider, method, "
            "source_url, subject, question, audience_relevance, classification, "
            "evidence, limitations, fingerprint) "
            "SELECT %s, %s, x.provider, x.method, x.source_url, x.subject, x.question, "
            "x.audience_relevance, x.classification, COALESCE(x.evidence, '{}'::jsonb), "
            "x.limitations, x.fingerprint "
            "FROM jsonb_to_recordset(%s::jsonb) AS x(provider text, method text, "
            "source_url text, subject text, question text, audience_relevance text, "
            "classification text, evidence jsonb, limitations text, fingerprint text) "
            "ON CONFLICT (fingerprint) DO UPDATE SET "
            "classification = EXCLUDED.classification, "
            "question = EXCLUDED.question RETURNING id, fingerprint",
            (topic_id, channel_id, json.dumps(rows, default=str)), fetch="all",
        ) or []
    except Exception:  # noqa: BLE001 - the per-row writer is still correct
        with db.session() as conn:
            with conn.cursor() as cur:
                return demand.store(cur, topic_id, channel_id, signals)
    by_fp = {str(r[1]): str(r[0]) for r in found}
    return [by_fp[sg["fingerprint"]] for sg in signals if sg["fingerprint"] in by_fp]


# A YouTube follow-up only ever adds videos, and the ideation prompt shows at
# most IDEATION_AUDIENCE_ITEMS of them. Measured over the 23 runs of
# 2026-12-01..03: the gap stage cost 8.4-9.8 s on the path to the first idea
# and added 20 videos in 4 runs, nothing in the rest, and never a source a
# fact may come from (it also spent 300+ units of YouTube quota per run).
GAP_AUDIENCE_ENOUGH = 3 * IDEATION_AUDIENCE_ITEMS


def audience_saturated(records: list[dict], sources: list[str]) -> str | None:
    """Why a follow-up that can only add audience videos is not worth asking,
    or None. Only applies when every follow-up source is YouTube."""
    if not sources or not set(sources) <= {"youtube"}:
        return None
    audience = sum(
        1 for r in records
        if (r.get("authority") or connectors.authority_class(
            r.get("provider"), r.get("source_url"))) in ("video", "social")
    )
    if audience < GAP_AUDIENCE_ENOUGH:
        return None
    return (f"the evidence already holds {audience} audience videos and ideas read "
            f"{IDEATION_AUDIENCE_ITEMS}; a YouTube follow-up only adds more videos")


def _bounded_gap(topic: dict, records: list[dict], clusters: list[dict],
                 run_id: str, user: dict, channel_id: str | None,
                 counters: dict,
                 budget_seconds: float = GAP_BUDGET_SECONDS) -> tuple[list[dict], list[dict]]:
    """Gap follow-ups, skipped when they cannot help and bounded when they run.

    Skipped (with the reason in the trace) when this run reused stored
    evidence or every follow-up source already failed retrieval. Otherwise
    ``gaps.run_rounds`` runs on a copy of the records and is waited for at most
    ``budget_seconds``; a late answer is discarded and reported, never waited
    on."""
    sources: list[str] = []
    reason = followup_skip_reason(counters)
    if not reason:
        sources = gaps.followup_sources()
        reason = followup_skip_reason(counters, sources)
    if not reason:
        reason = audience_saturated(records, sources)
    if reason:
        return records, [{"round": 1, "gaps": [], "sources": list(sources),
                          "added": 0, "skipped": reason}]
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = pool.submit(gaps.run_rounds, topic, list(records), clusters,
                             run_id, user, channel_id)
        try:
            return future.result(timeout=budget_seconds)
        except TimeoutError:
            return records, [{"round": 1, "gaps": [], "sources": list(sources),
                              "added": 0,
                              "skipped": f"no answer within {budget_seconds:.0f}s"}]
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _one_trip(sql: str, params=None, fetch: str | None = None):
    """Run ONE statement in autocommit: one round trip to the database.

    A pooled session is BEGIN + statement + COMMIT, three round trips (~750 ms
    against the managed database). A single statement is atomic on its own, so
    reads and self-contained writes on the run's path use this instead.
    ``fetch`` is None (rowcount), "one" or "all"."""
    with db.session() as conn:
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                if fetch == "one":
                    return cur.fetchone()
                if fetch == "all":
                    return cur.fetchall()
                return getattr(cur, "rowcount", 0)
        finally:
            if not getattr(conn, "closed", False):
                conn.autocommit = False


def _heartbeat(job_id: str | None, stage: str) -> None:
    """Keep the lease fresh; a long script call must not look like a crash."""
    if not job_id:
        return
    try:
        _one_trip(
            "UPDATE jobs SET stage = %s, heartbeat_at = now(), "
            "updated_at = now() WHERE id = %s",
            (stage[:80], job_id),
        )
    except Exception:
        pass


def _persist_credit(run_id: str | None) -> None:
    """Write the accrued queue credit onto the run, so a lease loss or a
    re-queued job cannot re-admit the run with a deadline that already passed.

    The in-memory budget check (`ai._effective`) already includes the credit,
    but the *persisted* `deadline_epoch` was only refreshed at stage boundaries.
    A run that spent ten minutes queued behind one busy computer therefore
    resumed from its stored deadline, found it spent, and died with
    `active_seconds = 0` having generated nothing. Measured 2026-12-05 on 15
    production runs.
    """
    if not run_id:
        return
    from .ai import queue_credit

    credit = round(queue_credit(), 1)
    if credit <= 0:
        return
    try:
        _one_trip(
            "UPDATE research_runs SET counters = counters || jsonb_build_object("
            "'queue_credit_seconds', %s, 'deadline_epoch',"
            " (counters->>'deadline_base_epoch')::numeric + %s) "
            "WHERE id = %s AND counters ? 'deadline_base_epoch'",
            (json.dumps(credit), credit, str(run_id)),
        )
    except Exception:  # noqa: BLE001 - a heartbeat is best effort
        pass


# A model wait polls every few seconds; the lease only needs refreshing well
# inside research_worker.LIVE_SECONDS (90 s by default).
WAIT_HEARTBEAT_SECONDS = 15.0


def _wait_heartbeat(job_id: str | None, run_id: str | None = None):
    """The model-wait callback: one heartbeat per WAIT_HEARTBEAT_SECONDS.

    The heartbeat keeps the research lease fresh *and* persists the queue
    credit, so a long wait behind a busy computer is never mistaken for a
    spent budget when the job is re-admitted.
    """
    last = [0.0]

    def beat(_elapsed) -> None:
        now = time.monotonic()
        if now - last[0] >= WAIT_HEARTBEAT_SECONDS:
            last[0] = now
            _heartbeat(job_id, "inference")
            _persist_credit(run_id)
    return beat


# Progress, the lease heartbeat, the audit row and the live-timeline event in
# ONE statement. They used to be four separate writes (UPDATE in autocommit,
# audit INSERT, heartbeat session, event session): ~8 round trips, ~2 s per
# progress call against the managed database, and a run makes ~30 of them.
_PROGRESS_SQL = (
    "WITH r AS ("
    " UPDATE research_runs SET"
    "  counters = COALESCE(%(counters)s::jsonb, counters),"
    "  result = COALESCE(%(result)s::jsonb, result),"
    "  checkpoints = CASE WHEN %(checkpoint)s::text IS NULL"
    "   OR COALESCE(checkpoints, '[]'::jsonb) ? %(checkpoint)s::text"
    "   THEN COALESCE(checkpoints, '[]'::jsonb)"
    "   ELSE COALESCE(checkpoints, '[]'::jsonb) || to_jsonb(%(checkpoint)s::text) END,"
    "  stage = COALESCE(%(stage)s::text, stage),"
    "  detail = COALESCE(%(detail)s::text, detail),"
    "  ideas_count = COALESCE(%(ideas_count)s::int, ideas_count)"
    " WHERE id = %(run_id)s RETURNING id),"
    " j AS (UPDATE jobs SET stage = %(job_stage)s::text, heartbeat_at = now(),"
    "  updated_at = now() WHERE id = %(job_id)s::uuid AND EXISTS (SELECT 1 FROM r)"
    "  RETURNING 1),"
    " a AS (INSERT INTO audit_log (actor_id, action, target_type, target_id, meta)"
    "  SELECT NULL, 'research.stage', 'research_run', r.id::text, %(audit_meta)s::jsonb"
    "  FROM r WHERE %(checkpoint)s::text IS NOT NULL RETURNING 1),"
    " e AS (INSERT INTO research_execution_events"
    "  (run_id, stage, event_type, severity, message, counters)"
    "  SELECT r.id, %(event_stage)s::text, %(event_type)s::text, 'info',"
    "  %(message)s::text, %(counters)s::jsonb FROM r RETURNING 1)"
    " SELECT (SELECT count(*) FROM r)"
)


def _progress(run_id, *, stage=None, detail=None, counters=None,
              checkpoint=None, result=None, job_id=None,
              ideas_count=None) -> None:
    """Write progress, heartbeat, audit and the live event in ONE round trip.

    Unchanged fields are kept by COALESCE and the checkpoint is appended in
    SQL. If the combined statement cannot run (a database without the events
    table yet), the separate writes are used instead, so progress is never
    lost to an optimisation.
    """
    from . import research_events

    params = {
        "counters": json.dumps(counters) if counters is not None else None,
        "result": json.dumps(result) if result is not None else None,
        "checkpoint": checkpoint,
        "stage": stage,
        "detail": detail[:2000] if detail is not None else None,
        "ideas_count": ideas_count,
        "run_id": run_id,
        "job_stage": (stage or "")[:80],
        "job_id": job_id,
        "audit_meta": json.dumps({"stage": checkpoint}),
        "event_stage": (stage or checkpoint) and str(stage or checkpoint)[:80],
        "event_type": research_events.stage_event_type(stage or checkpoint),
        "message": (detail or stage or checkpoint or "progress")[:500],
    }
    try:
        _one_trip(_PROGRESS_SQL, params, fetch="one")
        return
    except Exception:  # noqa: BLE001 - fall back to the separate writes
        pass
    _progress_separately(run_id, params, counters, checkpoint, stage, job_id)


def _progress_separately(run_id, params, counters, checkpoint, stage, job_id) -> None:
    """The pre-optimisation path: the same four writes, one at a time."""
    rows = _one_trip(
        "UPDATE research_runs SET "
        "counters = COALESCE(%s::jsonb, counters), "
        "result = COALESCE(%s::jsonb, result), "
        "checkpoints = CASE WHEN %s::text IS NULL "
        "  OR COALESCE(checkpoints, '[]'::jsonb) ? %s::text "
        "  THEN COALESCE(checkpoints, '[]'::jsonb) "
        "  ELSE COALESCE(checkpoints, '[]'::jsonb) || to_jsonb(%s::text) END, "
        "stage = COALESCE(%s, stage), "
        "detail = COALESCE(%s, detail), "
        "ideas_count = COALESCE(%s::int, ideas_count) "
        "WHERE id = %s",
        (params["counters"], params["result"], checkpoint, checkpoint, checkpoint,
         stage, params["detail"], params["ideas_count"], run_id),
    )
    if not rows:
        return
    if checkpoint:
        audit(None, "research.stage", "research_run", run_id, {"stage": checkpoint})
    _heartbeat(job_id, stage or "")
    try:
        from . import research_events

        research_events.emit(
            str(run_id), params["event_type"], params["message"],
            stage=stage or checkpoint,
            counters=counters if isinstance(counters, dict) else None,
        )
    except Exception:
        pass


def _cancelled(run_id: str) -> bool:
    row = _one_trip(
        "SELECT cancel_requested FROM research_runs WHERE id = %s", (run_id,),
        fetch="one",
    )
    return bool(row and row[0])


def _effective(deadline_epoch: float) -> float:
    """The run deadline plus the time its calls waited behind other work."""
    from .ai import queue_credit

    return deadline_epoch + queue_credit()


def _check_budget(deadline_epoch: float) -> None:
    """Raise BudgetExhausted once the run's active-execution ceiling is spent."""
    if time.time() >= _effective(deadline_epoch):
        raise BudgetExhausted()


def budget_stop_reason(counters: dict, budget_seconds: int,
                       checkpoint: str) -> tuple[str, bool]:
    """The truthful reason a run stopped at its ceiling, and whether a busy
    computer caused it.

    A run that queued 21 times behind a busy device burns its budget *waiting*,
    not generating. Reporting that as an exhausted execution budget sends the
    creator to the wrong fix; the actionable message is "your computer was
    busy, resume when it is free".
    """
    parked = float(counters.get("parked_seconds") or 0.0)
    active = float(counters.get("active_seconds") or 0.0)
    parks = int(counters.get("parks") or 0)
    if parks >= 3 and parked >= max(active, 1.0):
        return (
            f"your computer was busy: this run waited {parked:.0f}s across "
            f"{parks} queues and never reached the model — resume it when the "
            f"computer is free",
            True,
        )
    return (
        f"the run's {budget_seconds}s execution budget was exhausted at the "
        f"'{checkpoint}' checkpoint",
        False,
    )


def _resources_blocked(stage: str | None = None,
                       model: str | None = None) -> list[str]:
    """Why a model call may not start now, under the shared capability policy.

    A heavyweight stage (creative, vision, coding) defers when the machine or the
    power policy cannot carry it; a lightweight one (fast, reasoning, embedding)
    still runs on battery with a small model. The plain machine limits are the
    fallback when no capability is named.
    """
    from . import golden_time

    if stage is None:
        return golden_time.resource_limit_blockers()
    policy = golden_time.inference_policy(kind=stage, model=model)
    return [] if policy["allowed"] else [policy["reason"] or "resources"]


def _stage_model(stage: str):
    """The owner's configured model for a pipeline stage, if any.

    The gate must evaluate the model the stage will actually call: an explicit
    CREATIVE_MODEL is a deliberate choice and the router's quality-first default
    would otherwise refuse a run the owner configured.
    """
    from .config import settings

    if stage in ("ideate", "concept_refine", "topic_candidates"):
        return settings.creative_model or settings.script_model or None
    if stage == "script":
        return settings.script_model or None
    return None


def _check_resources(stage: str, job_id: str | None = None) -> None:
    """Park before an inference stage the shared policy will not allow now.

    Retrieval, context preparation, qualification and the gate are cheap and
    already checkpointed, so a loaded or battery-powered machine defers only the
    model call: the evidence and saved concepts stay stored and the run resumes
    at this stage when resources return. It reuses the park machinery, so the
    run is re-queued, credited and resumable.

    Only a durable run parks. An interactive call has a person waiting and never
    carries a job id; a background resource gate must not turn it into a wait.
    """
    if not job_id:
        return
    reasons = _resources_blocked(stage, _stage_model(stage))
    if reasons:
        from . import golden_time

        golden_time.note_defer(" ".join(reasons))
        raise RemotePending(job_id, claimed=False, reason="resources")


def _check_stage(stage: str, deadline_epoch: float, budget_seconds: int,
                 counters: dict | None = None) -> None:
    """Refuse to start a stage that cannot finish.

    Two independent clocks, deliberately separate: the generation budget counts
    work done (waiting is credited and never burns it), and the mission lifetime
    bounds how long the run may sit waiting for an unavailable computer. Using
    the wall clock for the first is what killed a run with 65 s of work, 0 s of
    inference and 310 s of queue behind other jobs.
    """
    if counters is not None and _mission_expired(counters):
        raise BudgetExhausted(
            f"the run waited more than {MISSION_LIFETIME_SECONDS:.0f}s for the "
            f"computer; it stopped at '{stage}' with its checkpoints kept"
        )
    active = (float(counters.get("active_seconds") or 0.0)
              if counters is not None else None)
    if not stage_fits(stage, deadline_epoch, budget_seconds, active):
        remaining = (_remaining_active(counters, budget_seconds)
                     if counters is not None
                     else int(_effective(deadline_epoch) - time.time()))
        raise BudgetExhausted(
            f"only {remaining:.0f}s of execution budget left before {stage}; "
            f"need {int(stage_tail_reserve(stage, budget_seconds))}s reserved "
            f"for later stages inside the {budget_seconds}s run"
        )


def _check_script_budget(deadline_epoch: float, budget_seconds: int) -> None:
    """Do not start a full script unless enough of the budget remains to finish
    it. A script that cannot finish is never started and abandoned."""
    remaining = _effective(deadline_epoch) - time.time()
    minimum = float(getattr(settings, "min_script_budget_seconds", 150))
    if remaining < minimum:
        raise BudgetExhausted(
            f"only {int(remaining)}s of the {budget_seconds}s budget remained; "
            f"not enough to write a complete script"
        )


def _check_control(run_id: str, deadline_epoch: float | None = None) -> None:
    """Raise if the owner asked to stop or pause, or the budget is spent. Call
    after every completed checkpoint — never mid-stage, since neither exception
    rolls anything back; everything up to the last ``checkpoints.append`` is
    already durably written, so stopping here loses no completed work."""
    if deadline_epoch is not None:
        _check_budget(deadline_epoch)
    row = _one_trip(
        "SELECT cancel_requested, pause_requested FROM research_runs "
        "WHERE id = %s", (run_id,), fetch="one",
    )
    if row and row[0]:
        raise ResearchCancelled()
    if row and row[1]:
        raise ResearchPaused()


def _pending_instructions(run_id: str) -> list[dict]:
    """Creator guidance added while this run is live, oldest first."""
    try:
        rows = _one_trip(
            "SELECT id, text, created_at FROM research_run_instructions "
            "WHERE run_id = %s ORDER BY created_at",
            (run_id,), fetch="all",
        ) or []
    except Exception:
        return []  # pre-migration: no instructions table yet
    return [{"id": str(r[0]), "text": r[1], "created_at": r[2].isoformat()}
            for r in rows]


def _take_instructions(run_id: str, cache: dict) -> list[str]:
    """Texts of instructions not yet applied, marking them applied.

    An instruction is consumed at the next model-driven stage: if it arrived
    before ideation it shapes the concepts; if it arrived after, it shapes the
    script. Consuming once means a later AI revision never silently re-applies
    (or drops) guidance the creator gave.
    """
    applied = set(cache.get("applied_instructions") or [])
    pending = [
        i for i in _pending_instructions(run_id)
        if str(i["id"]) not in applied
    ]
    applied.update(str(i["id"]) for i in pending)
    cache["applied_instructions"] = sorted(applied)
    return [i["text"] for i in pending]


def add_run_instruction(run_id: str, user_id: str, text: str) -> dict:
    """Persist live guidance for a running pipeline. Applied at the run's
    next safe checkpoint (currently: the next ideation or script stage); it
    is a preference the model is told to honour, never a rule override, and
    it never rewrites a stage that already finished."""
    text = (text or "").strip()[:300]
    if not text:
        raise ValueError("instruction text is required")
    run = _run_row(run_id)
    if run is None:
        raise ValueError("run not found")
    if run["status"] not in ("running", "waiting", "paused"):
        raise ValueError("instructions can only be added to a live run")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO research_run_instructions (run_id, user_id, text) "
                "VALUES (%s, %s, %s) RETURNING id, created_at",
                (run_id, user_id, text),
            )
            row = cur.fetchone()
    audit(user_id, "research.instruct", "research_run", run_id, {"text": text})
    try:
        from . import research_events

        research_events.emit(
            str(run_id), "stage_changed", f"Creator instruction added: {text}",
        )
    except Exception:
        pass
    return {"id": str(row[0]), "text": text, "created_at": row[1].isoformat()}


PACK_SIZE = 40   # evidence ids stay stable for the first 40 records


def restore_pack(topic: dict, records: list[dict],
                 fingerprints: list[str] | None) -> list[dict]:
    """Stored evidence in the order the run first ranked it.

    Evidence ids (``e1`` …) are positions in this list, and an inference job is
    keyed by its prompt: a resumed run must rebuild exactly the same order or
    it would cite the wrong record and pay for the same call twice. Without a
    remembered order the records are ranked afresh."""
    for record in records:
        record.setdefault("authority", connectors.authority_class(
            record.get("provider"), record.get("source_url")))
    if not fingerprints:
        return rank_evidence(topic, records)
    by_fp = {r["fingerprint"]: r for r in records}
    head = [by_fp[fp] for fp in fingerprints if fp in by_fp]
    if len(head) < min(len(fingerprints), len(records)):
        return rank_evidence(topic, records)
    taken = set(fingerprints)
    return head + [r for r in records if r["fingerprint"] not in taken]


def _publish_ideas(run_id: str, counters: dict, idea_rows: dict,
                   persist: bool = True) -> None:
    """Make each idea visible to the activity poll the moment it changes.

    ``counters.ideas`` is the list the UI reads (id, title, script_state, words,
    error); ``ideas_count`` on the run is bumped at the same time instead of
    only when the run ends."""
    rows = [idea_rows[k] for k in sorted(idea_rows, key=lambda v: int(v))]
    counters["idea_progress"] = rows
    counters["ideas"] = len(rows)
    counters["scripts"] = sum(1 for r in rows if r.get("script_state") == "ready")
    counters["scripts_generating"] = sum(
        1 for r in rows if r.get("script_state") == "generating")
    counters["scripts_failed"] = sum(
        1 for r in rows if r.get("script_state") == "failed")
    if not persist:
        return  # the caller's next progress write carries ideas_count
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET ideas_count = %s WHERE id = %s",
                    (len(rows), run_id),
                )
    except Exception:
        pass


def _counts(records: list[dict]) -> dict:
    providers: dict[str, int] = {}
    for record in records:
        providers[record["provider"]] = providers.get(record["provider"], 0) + 1
    return {"providers": providers, "evidence": len(records)}


def _persist_discovered(cur, topic_id: str, records: list[dict],
                        clipdesk_channel_id: str | None,
                        counters: dict | None = None,
                        topic: dict | None = None) -> int:
    """Store this run's YouTube references with channel, format and provenance.

    The video lane tags each record with the query family that found it. One
    ``videos.list`` call (1 unit, up to 50 ids) adds public duration and
    statistics; it runs only for a live video lane (records carry ``_family``),
    never for reused evidence or a fixture, so a unit test makes no network
    call. Failures are swallowed: the evidence pack already stands.

    When the topic is known, the run also writes the structured research brief
    (video landscape, repeated premises, uncovered angles, limitations) that the
    creative engine reads before it proposes anything (mandate §2).
    """
    videos: dict[str, dict] = {}
    live = False
    terms = video_discovery.topic_terms(topic) if topic else set()
    for record in records:
        # Two ways a video enters the store: the YouTube lane (a live search),
        # or the creator's own reference channels, whose public upload feed is
        # read with no key at all. Without the second, a keyless run has no
        # video references and therefore no brief — the keyless workflow the
        # mission requires.
        is_youtube = record.get("provider") == "youtube"
        url = str(record.get("source_url") or "")
        from_reference_feed = (
            not is_youtube
            and re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/|"
                          r"youtube\.com/shorts/)([A-Za-z0-9_-]{6,})", url)
            and record.get("method") == "feed.entry"
        )
        video_id = str(record.get("external_id") or "")
        if not video_id and from_reference_feed:
            match = re.search(
                r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)"
                r"([A-Za-z0-9_-]{6,})", url)
            video_id = match.group(1) if match else ""
        if not (is_youtube or from_reference_feed) or not video_id:
            continue
        if record.get("_family"):
            live = True
        entry = videos.setdefault(video_id, {
            "provider": "youtube",
            "method": record.get("method") if is_youtube else "references.feed",
            "source_url": record.get("source_url"), "title": record.get("title"),
            "summary": record.get("summary"), "published_at": record.get("published_at"),
            "fingerprint": record.get("fingerprint"), "retrieved_at": record.get("retrieved_at"),
            "video_id": video_id, "channel_id": record.get("channel_id"),
            "channel_title": record.get("channel_title"), "thumbnail": record.get("thumbnail"),
            "families": [], "strategy": record.get("_strategy"),
            "matched_terms": list(record.get("matched_terms") or []),
        })
        family = record.get("_family")
        if family and family not in entry["families"]:
            entry["families"].append(family)
    if videos and live:
        try:
            details = connectors.youtube_video_details(
                list(videos)[:video_discovery.MAX_ENRICH])
        except Exception:  # noqa: BLE001 - enrichment is optional
            details = {}
        for video_id, entry in videos.items():
            entry.update({k: v for k, v in (details.get(video_id) or {}).items()
                          if v is not None})
            entry["format"] = video_discovery.classify_format(entry)
            if terms and not entry["matched_terms"]:
                entry["matched_terms"] = video_discovery.matched_terms(entry, terms)
    # The brief is written after enrichment so its "unenriched" limitation is
    # true. A run that reached the video lane and got nothing (a spent quota, a
    # rate limit) still has a brief worth keeping: it records which angles were
    # tried and why they returned nothing. The brief needs the attempt, not the
    # hits.
    if topic is not None:
        video_counts = (counters or {}).get("video_counts") or {}
        if videos or (video_counts.get("queries") or 0) > 0:
            try:
                brief = video_discovery.build_brief(
                    topic, list(videos.values()), video_counts, records)
                video_discovery.store_brief(cur, topic_id, brief, video_counts,
                                            clipdesk_channel_id)
                if counters is not None:
                    counters["brief"] = True
            except Exception:  # noqa: BLE001 - a brief is a bonus, never a failure
                pass
    if not videos:
        return 0
    try:
        stored = video_discovery.store_discovered(cur, topic_id, list(videos.values()),
                                                  clipdesk_channel_id)
    except Exception:  # noqa: BLE001 - references are a bonus, never a failure
        return 0
    if counters is not None:
        counters["videos_discovered"] = len(videos)
        counters["video_channels"] = len({
            v.get("channel_id") or v.get("channel_title") for v in videos.values()
            if (v.get("channel_id") or v.get("channel_title"))})
    return stored


# --- progressive creative persistence (mandate §2) ---------------------------
#
# A model reply is useful the moment it arrives. Premises and developed
# concepts are written here immediately, with their stage and validation state,
# so a later stage that fails (budget, schema, a provider outage) cannot
# discard them. Nothing here decides quality: `validation` records what is
# known, and an unvalidated premise is never shown as a recommendation.

def _candidate_fingerprint(stage: str, title: str, premise: str) -> str:
    raw = f"{stage}\n{title}\n{premise or ''}".encode()
    return connectors.hashlib.sha256(raw).hexdigest()[:32]


def _current_run_id() -> str | None:
    try:
        from .ai import _research_run_id

        return _research_run_id.get()
    except Exception:  # noqa: BLE001 - an interactive call has no run
        return None


def persist_creative(topic_id: str, stage: str, rows: list[dict], *,
                     run_id: str | None = None, parent_id: str | None = None,
                     validation: str = "unvalidated",
                     reason: str | None = None, rank: int | None = None) -> int:
    """Write each candidate now. Returns the number stored.

    A duplicate fingerprint is updated rather than inserted, so a recovery round
    that re-proposes the same premise does not create a second row.
    """
    if not rows:
        return 0
    run_id = run_id if run_id is not None else _current_run_id()
    stored = 0
    for n, row in enumerate(rows):
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        premise = (row.get("premise") or row.get("angle") or "").strip()
        fingerprint = _candidate_fingerprint(stage, title, premise)
        payload = {k: v for k, v in row.items()
                   if k in ("premise", "archetype", "effort", "angle", "hook",
                            "concept", "sources", "evidence_refs")}
        db.write_one(
            "INSERT INTO creative_candidates (topic_id, run_id, stage, parent_id, "
            "fingerprint, title, premise, archetype, effort, angle, hook, "
            "source_ids, raw, validation, validation_reason, rank) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (fingerprint) DO UPDATE SET raw = EXCLUDED.raw, "
            "validation = EXCLUDED.validation, "
            "validation_reason = EXCLUDED.validation_reason, "
            "rank = COALESCE(EXCLUDED.rank, creative_candidates.rank)",
            (str(topic_id), run_id, stage, parent_id, fingerprint, title,
             premise or None, row.get("archetype"), row.get("effort"),
             row.get("angle"), row.get("hook"),
             list(row.get("source_ids") or []), json.dumps(payload, default=str),
             validation, (str(reason)[:200] if reason else None),
             rank if rank is not None else (n + 1)),
        )
        stored += 1
    return stored


def list_creative(topic_id: str, stage: str | None = None,
                  validation: str | None = None, limit: int = 100) -> list[dict]:
    """Stored candidates for one topic, newest first, with their validation."""
    sql = ("SELECT id, stage, title, premise, archetype, effort, angle, hook, "
           "source_ids, validation, validation_reason, rank, created_at::text "
           "FROM creative_candidates WHERE topic_id = %s")
    params: list = [str(topic_id)]
    if stage:
        sql += " AND stage = %s"
        params.append(stage)
    if validation:
        sql += " AND validation = %s"
        params.append(validation)
    sql += " ORDER BY created_at DESC, rank NULLS LAST LIMIT %s"
    params.append(max(1, min(int(limit), 500)))
    return [{
        "id": r[0], "stage": r[1], "title": r[2], "premise": r[3],
        "archetype": r[4], "effort": r[5], "angle": r[6], "hook": r[7],
        "source_ids": r[8] or [], "validation": r[9],
        "validation_reason": r[10], "rank": r[11], "created_at": r[12],
    } for r in db.read(sql, tuple(params)) or []]


EVIDENCE_REUSE_DAYS = 14


def recent_evidence(topic_id: str, topic_name: str, user_id: str,
                    days: int = EVIDENCE_REUSE_DAYS,
                    topic: dict | None = None) -> list[dict]:
    """Public evidence retrieved in the last ``days`` for this topic, or for a
    topic of the same name on one of the same owner's channels. Never another
    account's research. Newest first, one row per source.

    Reused evidence is only kept when it is still about the topic
    (``relevance`` > 0 against ``topic``, or the topic name), and every record
    is marked ``reused`` with its ORIGINAL ``retrieved_at`` and
    ``published_at`` plus a plain ``reuse_note`` the UI shows."""
    try:
        rows = db.read(
            "SELECT DISTINCT ON (split_part(e.fingerprint, '@', 1)) e.provider, "
            "e.method, e.source_url, e.external_id, e.title, e.summary, "
            "e.published_at, e.fingerprint, e.retrieved_at "
            "FROM evidence_items e JOIN topics t ON t.id = e.topic_id "
            "LEFT JOIN creator_channels c ON c.id = t.channel_id "
            "LEFT JOIN creator_profiles p ON p.id = c.profile_id "
            "WHERE e.retrieved_at > now() - make_interval(days => %s) "
            "AND e.provider <> ALL(%s) AND coalesce(e.title, '') <> '' "
            "AND (e.topic_id = %s OR (lower(t.name) = lower(%s) AND p.user_id = %s)) "
            "ORDER BY split_part(e.fingerprint, '@', 1), e.retrieved_at DESC LIMIT 200",
            (days, list(connectors.DISABLED_PROVIDERS), topic_id, topic_name, user_id),
        )
    except Exception:  # noqa: BLE001 - a fallback never breaks the run
        return []
    records = [
        {"provider": r[0], "method": r[1], "source_url": r[2], "external_id": r[3],
         "title": r[4], "summary": r[5],
         "published_at": r[6].isoformat() if r[6] else None,
         "fingerprint": connectors.logical_fingerprint(r[7]),
         # The ORIGINAL retrieval time: reused evidence is shown with its age,
         # and freshness-sensitive claims from it are flagged for revalidation.
         "retrieved_at": r[8].isoformat() if r[8] else None}
        for r in rows
    ]
    return mark_reused(records, topic or {"name": topic_name})


def mark_reused(records: list[dict], topic: dict) -> list[dict]:
    """Keep only stored records still relevant to ``topic``; mark each one
    reused with a dated note. Order: newest retrieval first."""
    kept = []
    for record in records:
        try:
            if relevance(record, topic) <= 0:
                continue
        except Exception:  # noqa: BLE001 - an unscorable record is not reused
            continue
        record["reused"] = True
        retrieved = str(record.get("retrieved_at") or "")[:10] or "an unknown date"
        published = str(record.get("published_at") or "")[:10] or "undated"
        record["reuse_note"] = (f"Reused from earlier research: retrieved {retrieved}, "
                                f"published {published}.")
        kept.append(record)
    kept.sort(key=lambda r: str(r.get("retrieved_at") or ""), reverse=True)
    try:
        connectors.annotate_freshness(kept, reused=True)
    except Exception:  # noqa: BLE001 - annotation is advisory
        pass
    return kept


def _stored_records(topic_id: str) -> list[dict]:
    """Evidence already retrieved. A resumed run never pays for it twice.

    Rows from a disabled provider stay in the table as history but are not fed
    back into new research."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT provider, method, source_url, external_id, title, summary, "
                "published_at, fingerprint, retrieved_at FROM evidence_items "
                "WHERE topic_id = %s AND provider <> ALL(%s) "
                "ORDER BY retrieved_at DESC LIMIT 200",
                (topic_id, list(connectors.DISABLED_PROVIDERS)),
            )
            rows = cur.fetchall()
    return [
        {
            "provider": r[0], "method": r[1], "source_url": r[2],
            "external_id": r[3], "title": r[4], "summary": r[5],
            "published_at": r[6].isoformat() if r[6] else None,
            # The source's own fingerprint (stored scoped per topic, QA D8), so
            # a resumed run restores the same evidence order.
            "fingerprint": connectors.logical_fingerprint(r[7]),
            "retrieved_at": r[8].isoformat() if len(r) > 8 and r[8] else None,
        }
        for r in rows
    ]


_PERSONA_FIELDS = (
    "expertise", "interests", "audience", "language", "region", "goals",
    "preferred_formats", "production_resources", "avoid_topics",
)
# Channel-specific interview answers that shape the brief but are not profile
# fields. They live only on the channel persona.
_PERSONA_EXTRA = (
    "niche", "audience_level", "point_of_view", "equipment", "format",
    "time_availability", "content_pillars", "exclusions",
)


def _channel_persona(user: dict, channel_id: str | None) -> dict:
    if not channel_id:
        return {}
    row = _one_trip(
        "SELECT persona FROM creator_channels WHERE id = %s AND profile_id IN "
        "(SELECT id FROM creator_profiles WHERE user_id = %s)",
        (channel_id, user["id"]), fetch="one",
    )
    return (row[0] if row else None) or {}


_PROVENANCE_KEYS = {"value", "provenance"}


def _plain(value):
    """A persona field as plain data.

    Channel personas are saved with provenance, as ``{"value": …,
    "provenance": "USER_SELECTED"}``. Every consumer of the creator context
    expects the bare value: the scorer called ``.lower()`` on the wrapper and
    crashed the run after its whole retrieval and ideation budget, and a
    wrapped list iterated as the keys "value" and "provenance". Other dicts
    (e.g. production_resources) are left alone.
    """
    if isinstance(value, dict) and "value" in value and set(value) <= _PROVENANCE_KEYS:
        return _plain(value["value"])
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _research_worker():
    """Late import: research_worker imports this module's run functions."""
    from . import research_worker

    return research_worker


def _creator_context(user: dict, channel_id: str | None = None) -> dict | None:
    """The creator's profile merged with the channel's answers and context.

    Profile, channel persona and channel strategy are read in ONE statement
    (they were three sessions, nine round trips); the audited channel context
    is one more read. A run reads this once and reuses it for every stage."""
    row = _one_trip(
        "SELECT (SELECT to_jsonb(p) FROM (SELECT expertise, interests, audience, "
        "language, region, goals, preferred_formats, production_resources, "
        "avoid_topics FROM creator_profiles WHERE user_id = %(uid)s LIMIT 1) p), "
        "(SELECT jsonb_build_object('persona', c.persona, 'strategy', c.strategy, "
        "'name', c.display_name, 'niches', c.niches) "
        "FROM creator_channels c WHERE c.id = %(cid)s::uuid AND c.profile_id IN "
        "(SELECT id FROM creator_profiles WHERE user_id = %(uid)s))",
        {"uid": user["id"], "cid": channel_id}, fetch="one",
    ) or (None, None)
    raw = row[0] if isinstance(row[0], dict) else None
    profile = {
        "expertise": raw.get("expertise") or [], "interests": raw.get("interests") or [],
        "audience": raw.get("audience"), "language": raw.get("language"),
        "region": raw.get("region"), "goals": raw.get("goals") or [],
        "preferred_formats": raw.get("preferred_formats") or [],
        "production_resources": raw.get("production_resources") or {},
        "avoid_topics": raw.get("avoid_topics") or [],
    } if raw else {}
    channel = row[1] if channel_id and isinstance(row[1], dict) else {}
    persona = channel.get("persona") if isinstance(channel.get("persona"), dict) else {}
    # The channel's own answers win over the user-level fallback; a blank
    # channel answer never erases a useful profile value.
    merged = dict(profile)
    for key, value in (persona or {}).items():
        # Inferred and rejected fields are not creator facts. They reach the
        # prompt only through the creative brief, labelled as proposals.
        provenance = value.get("provenance") if isinstance(value, dict) and "value" in value else None
        if provenance in ("inferred", "AI_SUGGESTED", "model_inference", "rejected"):
            continue
        value = _plain(value)
        if value in (None, [], {}, ""):
            continue
        merged[key] = value
    if channel.get("strategy"):
        merged["strategy"] = channel["strategy"]
    # The channel's declared niches are creator facts too. Without them a
    # channel that said "technology, ai" but answered the questionnaire with a
    # single interest ("technology") rejected every AI concept as off-channel.
    niches = [n for n in (channel.get("niches") or []) if n]
    if niches:
        merged["interests"] = list(dict.fromkeys(
            [*(merged.get("interests") or []), *niches]))
    try:
        from .channel_profile import attach_creative_dna

        merged = attach_creative_dna(
            merged, name=channel.get("name"),
            persona=persona if isinstance(persona, dict) else {},
            strategy=channel.get("strategy") if isinstance(channel.get("strategy"), dict) else {},
        ) or merged
    except Exception:  # noqa: BLE001 - the brief is context, never a blocker
        pass
    if channel_id:
        # The audited channel context fills only fields the creator or the
        # public channel actually answered (never model guesses into filters).
        try:
            from . import channel_context

            merged = channel_context.enrich_creator_context(merged, channel_id) or merged
        except Exception:  # noqa: BLE001 - context is an enrichment, never a blocker
            pass
    return merged or None


def _signals_for(topic_id: str, channel_id: str | None = None) -> list[dict]:
    try:
        return demand.for_topic(topic_id, channel_id)
    except Exception:
        return []


def _topic_videos(topic_id: str | None, limit: int = 12) -> list[dict]:
    """Stored reference videos for a topic (keyless, persisted discovery)."""
    if not topic_id:
        return []
    try:
        from . import video_discovery

        with db.session() as conn:
            with conn.cursor() as cur:
                return video_discovery.load_videos(cur, str(topic_id), limit=limit)
    except Exception:  # noqa: BLE001 - the video lane is enrichment
        return []


def _existing_titles(user: dict, channel_id: str | None = None) -> list[str]:
    """Titles the channel already has, so originality is measured against them."""
    try:
        items = ideas.list_ideas(owner_id=user["id"], channel_id=channel_id, limit=100)
        return [i.get("title") or "" for i in items]
    except Exception:
        return []


ANGLE_SYSTEM = (
    "You are a senior creator strategist. For the opportunity below, propose "
    "three genuinely different, recordable editorial angles. Each must be "
    "specific, original and something this creator could actually film. Reject "
    "generic subjects and 'the future of …' ideas. Return JSON only."
)
ANGLE_SCHEMA = {
    "type": "object",
    "properties": {
        "angles": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "angle": {"type": "string", "minLength": 20},
                    "approach": {"type": "string", "minLength": 3},
                    "why_original": {"type": "string", "minLength": 10},
                },
                "required": ["angle", "approach"],
            },
        }
    },
    "required": ["angles"],
}


def deterministic_angles(candidate: dict) -> list[dict]:
    """A labelled fallback when the model is unavailable; never model opinion.

    The default is an accessible premise built on the audience problem, not a
    technical comparison. Breakthrough Pulse watches technology because it is
    entertaining and useful. The channel persona still comes from the creator.
    """
    title = (candidate.get("title") or "").strip()
    if not title:
        return []
    problem = " ".join(str(
        ((candidate.get("concept") or {}).get("audience_problem") or "")
    ).split())
    frustration = problem or title
    return [
        {
            "angle": (
                f"Open on this frustration: {frustration}. "
                "Show one fix a stranger can follow in one sitting"
            ),
            "approach": "audience_frustration",
            "why_original": "the video starts from a problem a person hit, not a spec sheet",
            "source": "deterministic_fallback",
        },
        {
            "angle": (
                f"Make {title} visible and entertaining in one sitting, "
                "with one payoff a stranger understands"
            ),
            "approach": "accessible_demonstration",
            "why_original": "accessible and filmable, not a technical comparison",
            "source": "deterministic_fallback",
        },
    ]


def generate_angles(user: dict, topic: dict, candidate: dict,
                    records: list[dict], creator: dict | None) -> list[dict]:
    """Up to three competing original angles for one opportunity."""
    concept = candidate.get("concept") or {}
    prompt = (
        f"Channel niche: {(creator or {}).get('niche') or topic.get('name')}\n"
        f"Creator expertise: {', '.join((creator or {}).get('expertise') or []) or 'unspecified'}\n"
        f"Opportunity: {candidate.get('title')}\n"
        f"Current angle: {candidate.get('angle')}\n"
        f"Viewer promise: {candidate.get('promise')}\n"
        f"Concept: {json.dumps(concept, ensure_ascii=False)}\n"
        f"Evidence titles: "
        + json.dumps([r.get("title") for r in records[:8]], ensure_ascii=False)
    )
    result, fallback = run_ai(
        user, "research", "original_angles", ANGLE_SYSTEM, prompt, ANGLE_SCHEMA,
        model=settings.angle_model or settings.llm_model or None, durable=True,
    )
    out: list[dict] = []
    if not fallback and result:
        for raw in result.get("angles", []):
            angle = (raw.get("angle") or "").strip()
            if len(angle) < 20 or qualification.GENERIC_PREMISE.search(angle):
                continue
            out.append({
                "angle": angle,
                "approach": (raw.get("approach") or "").strip(),
                "why_original": (raw.get("why_original") or "").strip(),
                "source": "model",
            })
            if len(out) >= 3:
                break
    return out or deterministic_angles(candidate)


def _creator_preferences(user_id: str) -> dict:
    row = _one_trip(
        "SELECT preferences FROM creator_profiles WHERE user_id = %s",
        (user_id,), fetch="one",
    )
    return (row[0] if row else None) or {}


def enrich_qualification_prior(prior: list[dict] | None, user: dict,
                               channel_id: str | None,
                               topic_id: str | None = None) -> list[dict]:
    """Channel ideas plus recent lab concepts for duplicate and differentiation gates."""
    out = list(prior or [])
    seen = {(p.get("title") or "").strip().lower() for p in out if p.get("title")}
    if topic_id:
        try:
            rows = db.read(
                "SELECT title, premise, mechanism FROM lab_concepts "
                "WHERE topic_id = %s AND status IN ('selected', 'shortlisted') "
                "ORDER BY created_at DESC LIMIT 30",
                (topic_id,),
            )
        except Exception:  # noqa: BLE001 - lab table may be absent in tests
            rows = []
        for title, premise, mechanism in rows or []:
            text = (title or "").strip()
            if text and text.lower() not in seen:
                seen.add(text.lower())
                out.append({
                    "title": text, "angle": mechanism or "",
                    "concept": {"premise": premise or "", "archetype": mechanism or ""},
                    "status": "lab",
                })
    return out


def _existing_concepts(user: dict, channel_id: str | None = None) -> list[dict]:
    """Title and angle of every idea the channel already has.

    Rejected and archived ideas are included so Research Again cannot resurface
    a concept the creator already dismissed, while those statuses stay hidden
    from active recommendations.
    """
    out: list[dict] = []
    seen: set[str] = set()
    # ``None`` = active statuses from list_ideas; then rejected and archived.
    for status in (None, "rejected", "archived"):
        try:
            items = ideas.list_ideas(status=status, owner_id=user["id"],
                                     channel_id=channel_id, limit=100)
        except Exception:
            continue
        for item in items:
            title = (item.get("title") or "").strip()
            if title and title.lower() not in seen:
                seen.add(title.lower())
                # The whole concept, not only its name: a new run must not
                # reword an earlier premise, demonstration or promise.
                concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}
                out.append({"title": title, "angle": item.get("angle") or "",
                            "status": item.get("status"),
                            "concept": {k: concept.get(k) for k in (
                                "premise", "demonstration", "audience_problem",
                                "viewer_transformation", "visible_result",
                                "archetype")
                                if concept.get(k)},
                            "promise": item.get("promise") or "",
                            "sources": [u for u in (item.get("sources") or [])
                                        if isinstance(u, str)][:5]})
    return out


# Explicit research outcomes (mandate §3). A zero-result run must never look
# like an unqualified success.
OUTCOME_COMPLETE = "COMPLETE"
OUTCOME_PARTIAL = "PARTIAL"
OUTCOME_EXPLORATORY = "EXPLORATORY"
OUTCOME_NO_QUALIFIED = "NO_QUALIFIED_OPPORTUNITY"
OUTCOME_PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
OUTCOME_BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
OUTCOMES = (
    OUTCOME_COMPLETE, OUTCOME_PARTIAL, OUTCOME_EXPLORATORY,
    OUTCOME_NO_QUALIFIED, OUTCOME_PROVIDER_UNAVAILABLE, OUTCOME_BUDGET_EXHAUSTED,
)


def classify_run_outcome(*, status: str, ideas_count: int, ready_scripts: int,
                         ai_fallback: bool, generated: int,
                         no_new_reason: str | None, rescued: int = 0,
                         records: int = 0) -> str:
    """Map a finished run into one explicit outcome label."""
    if status == "budget_exhausted":
        return OUTCOME_BUDGET_EXHAUSTED
    if no_new_reason == "ai_unavailable" or (ai_fallback and not generated and not ideas_count):
        return OUTCOME_PROVIDER_UNAVAILABLE
    if no_new_reason == "no_evidence" or (not records and not ideas_count):
        return OUTCOME_NO_QUALIFIED
    if ideas_count <= 0:
        return OUTCOME_NO_QUALIFIED
    if rescued and ready_scripts == 0:
        return OUTCOME_EXPLORATORY
    if ready_scripts > 0 and (status == "done" or status == "partially_completed"):
        if status == "done" and rescued == 0:
            return OUTCOME_COMPLETE
        return OUTCOME_PARTIAL
    if ready_scripts == 0 and ideas_count > 0:
        return OUTCOME_PARTIAL if rescued == 0 else OUTCOME_EXPLORATORY
    return OUTCOME_PARTIAL


def discovery_run_status(*, ideas_count: int, failures: bool) -> str:
    """A run with no newly saved idea is never ``done``.

    ``ideas_count`` is rows whose ``run_id`` is this run. A fingerprint that
    already belonged to an earlier idea does not count, even when the model
    proposed it again.
    """
    if ideas_count <= 0 or failures:
        return "partially_completed"
    return "done"


def no_new_reason_for(*, ideas_count: int, records: int, ai_fallback: bool,
                      generated: int, ideas_reused: int = 0,
                      rejected_already_covered: int = 0) -> str | None:
    """Why a run saved nothing new, or None when it did.

    Reused ideas (an earlier fingerprint, including an archived concept) are
    ``already_covered``, not a fresh completion.
    """
    if ideas_count > 0:
        return None
    if records <= 0:
        return "no_evidence"
    if ai_fallback and not generated:
        return "ai_unavailable"
    if ideas_reused or rejected_already_covered:
        return "already_covered"
    return "nothing_qualified"


def existing_coverage(candidate: dict, records: list[dict], limit: int = 3,
                      topic: dict | None = None) -> list[dict]:
    """Videos already retrieved that sit closest to this concept.

    Real retrieved records only: this is what a viewer can already watch, so the
    creator can see what the concept has to differ from. Every video found for a
    topic shares the topic's own words, so those do not count: a video is listed
    only when it shares two of the concept's *own* terms. Empty when none does;
    nothing is inferred."""
    tokens = _tokens(f"{candidate.get('title') or ''} {candidate.get('angle') or ''}")
    if topic:
        tokens -= _tokens(" ".join([topic.get("name") or "",
                                    *(topic.get("keywords") or [])]))
        tokens -= _ASKING
    scored = []
    for record in records:
        authority = record.get("authority") or connectors.authority_class(
            record.get("provider"), record.get("source_url"))
        if authority != "video":
            continue
        overlap = len(tokens & _tokens(record.get("title") or ""))
        if overlap >= 2:
            scored.append((overlap, record))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {"title": r.get("title"), "url": r.get("source_url"),
         "published_at": r.get("published_at"), "shared_terms": overlap}
        for overlap, r in scored[:limit]
    ]


def assess_candidates(generated: list[dict], records: list[dict],
                      signals: list[dict], creator: dict | None,
                      existing_titles: list[str], preferences: dict | None = None,
                      record_rules: bool = True,
                      topic: dict | None = None,
                      channel_id: str | None = None,
                      steer: dict | None = None) -> list[dict]:
    """Score, classify and critique each candidate. Deterministic; no model."""
    out: list[dict] = []
    preferences = preferences or {}
    pack = connectors.coverage(records)
    factual_available = pack["authoritative"] + pack["news"] > 0
    if factual_available and topic:
        # Only ON-TOPIC factual items count. One off-topic deals list made the
        # factual-citation rule pass only concepts built on it (the repeated
        # "Cyber Monday" premise); good on-topic concepts were rejected.
        try:
            tagged = [{**r, "id": f"r{i}"} for i, r in enumerate(records)]
            off = {o.get("id") for o in creative.off_topic_evidence(tagged, topic.get("name"))}
            on_topic = [r for r, t in zip(records, tagged) if t["id"] not in off]
            pack_on = connectors.coverage(on_topic)
            factual_available = pack_on["authoritative"] + pack_on["news"] > 0
        except Exception:  # noqa: BLE001 - the stricter reading stays
            pass
    # The published rule versions are the same for every candidate: read them
    # once and record every evaluation in one statement (``evaluate`` per
    # candidate was a read session plus a write session each).
    versions = platform_rules.applicable_versions() if record_rules and generated else []
    memory_patterns: list[str] = []
    if channel_id:
        try:
            from . import creative_memory

            memory_patterns = [
                str(m.get("text") or "") for m in creative_memory.retrieve(
                    channel_id, "ideation", limit=6)
                if str(m.get("text") or "").strip()
            ]
        except Exception:  # noqa: BLE001 - memory is optional steer, not a blocker
            memory_patterns = []
    for candidate in generated:
        entry = dict(candidate)
        editorial, qualification_block = qualification.score(
            entry, records, signals, creator, existing_titles,
            memory_patterns=memory_patterns, steer=steer,
        )
        entry["editorial"] = editorial
        qualification_block["outcome_pending"] = creative.outcome_pending(entry)
        entry["signal"] = opportunity_signal(entry, records)
        # Bounded explicit-feedback nudge, never an editorial override.
        entry["personalization"] = {
            "ranking_adjustment": personalization.ranking_boost(entry, preferences),
            "learning_enabled": bool(preferences.get("learning_enabled", True)),
        }
        # Record the exact published rule versions actually applied.
        entry["rules_applied"] = [
            {"slug": v["slug"], "version": v["version"]} for v in versions
        ]
        entry["creative_defects"] = creative.merge_defects(entry, [], records)
        block = {
            "concept_score": creative.concept_score(entry),
            "defects": entry["creative_defects"],
            "critique_fallback": True,
            "critique_source": "deterministic",
        }
        entry["creative"] = block
        qualification_block["creative"] = block
        concept = dict(entry.get("concept") or {})
        concept["existing_coverage"] = existing_coverage(entry, records, topic=topic)
        entry["concept"] = concept
        qualification_block["evidence_refs"] = entry.get("evidence_refs") or []
        cited = connectors.coverage([
            {"authority": ref.get("authority")}
            for ref in entry.get("evidence_refs") or []
        ])
        qualification_block["evidence_authority"] = cited
        # A video shows what an audience watches; it is not a source. A concept
        # that cites nothing else, in a run that did retrieve primary or news
        # sources, has no factual footing and does not lead. When the run found
        # no such source at all the concept is kept but says so.
        if entry.get("evidence_refs") and cited["authoritative"] + cited["news"] == 0:
            # A craft concept (a fix, a reveal, a transformation, a
            # reference) states no fact a source must carry: what viewers ask
            # is its evidence. The owner's clean run 845b7f4d lost "fix muddy
            # colours with one node" to this gate and kept a forced AI-vs-manual
            # comparison. Factual or unclassified concepts keep the gate.
            # Only a DECLARED archetype counts; a guessed one never lifts it.
            declared = str((entry.get("concept") or {}).get("archetype") or "")
            craft = (declared in playbook.ARCHETYPES
                     and not playbook.ARCHETYPES[declared]["factual"])
            if factual_available and not craft:
                tiers = calibration.partition(
                    list(qualification_block.get("gates") or []) + ["video_only_evidence"],
                    entry)
                qualification_block["gates"] = tiers["gates"]
                qualification_block["uncertainty"] = tiers["uncertainty"]
                qualification_block["repairable"] = tiers["repairable"]
            elif craft:
                qualification_block["deferred_reasons"] = list(
                    qualification_block.get("deferred_reasons") or []
                ) + ["craft_concept_cites_audience_evidence"]
            else:
                qualification_block["deferred_reasons"] = list(
                    qualification_block.get("deferred_reasons") or []
                ) + ["no_factual_source_retrieved"]
        entry["qualification"] = qualification_block
        out.append(entry)
    if versions:
        _record_rule_evaluations(versions, [e.get("title") for e in out])
    return out


def _record_rule_evaluations(versions: list[dict], subjects: list) -> None:
    """``platform_rules.evaluate`` for many candidates, in ONE statement."""
    rows = [
        {"rule_id": v["rule_id"], "rule_version": v["version"],
         "subject_id": subject,
         "detail": f"{v['slug']} v{v['version']} {v['enforcement_type']}"}
        for subject in subjects for v in versions
    ]
    if not rows:
        return
    _one_trip(
        "INSERT INTO platform_rule_evaluations "
        "(rule_id, rule_version, subject_type, subject_id, decision, detail) "
        "SELECT x.rule_id::uuid, x.rule_version, 'topic_candidate', x.subject_id, "
        "'applied', x.detail FROM jsonb_to_recordset(%s::jsonb) AS "
        "x(rule_id text, rule_version int, subject_id text, detail text)",
        (json.dumps(rows, default=str),),
    )


def split_qualified(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """(qualified, rejected). A candidate leads only when it is selectable.

    The bar is the three-tier calibration: no hard blocker (an unresolved
    fabricated claim, a duplicate, an impossible production, a misleading
    premise) and no unresolved repairable weakness. Uncertainty — unproven
    demand, an emerging format — is recorded on the candidate and does not
    block an original experiment. Every rejection keeps its codes and stage.
    """
    qualified, rejected = [], []
    for candidate in candidates:
        hard = calibration.hard_blockers(candidate)
        repairable = calibration.repairable_findings(candidate)
        classification = (candidate.get("qualification") or {}).get(
            "classification"
        )
        if hard["gates"] or hard["defects"]:
            rejected.append({
                "title": candidate.get("title"),
                "gates": hard["gates"],
                "creative_defects": hard["defects"],
                "classification": classification,
                "stage": "hard_gate",
            })
        elif repairable and not candidate.get("rescued"):
            # A rescued concept was already vetted (no hard blocker, no blocking
            # defect) and its repairable weaknesses are deferred to the creator,
            # not allowed to re-reject it after the model critique re-flags
            # them — that is what once left a run with one winner and zero ideas.
            rejected.append({
                "title": candidate.get("title"),
                "gates": [],
                "creative_defects": repairable,
                "classification": classification,
                "stage": "repairable",
            })
        else:
            qualified.append(candidate)
    return qualified, rejected


def improvement_plan(candidate: dict, records: list[dict] | None = None) -> list[str]:
    """The specific, field-level fixes for one candidate's repairable weaknesses.

    Built from the deterministic critic (``creative.triage``) plus the gate
    advice, so the refinement pass is told exactly what to repair rather than
    being asked to "make it better".
    """
    plan: list[str] = []
    for code in calibration.repairable_findings(candidate):
        text = REJECTION_ADVICE.get(code) or code.replace("_", " ").lower()
        if text not in plan:
            plan.append(text)
    # Mission 031.1: the viewer critic's own failures are the most specific fix
    # list a rewrite can get. They are deterministic, so they cost nothing.
    critic = ((candidate.get("qualification") or {}).get("creative_quality") or {}).get(
        "viewer_critic") or {}
    for weakness in (critic.get("weaknesses") or [])[:4]:
        text = str(weakness).strip()
        if text and text not in plan:
            plan.append(text)
    try:
        tri = creative.triage(candidate, records,
                              (candidate.get("qualification") or {}).get("gates") or [])
    except Exception:  # noqa: BLE001 - the plan is steer, never a blocker
        tri = {"fixes": []}
    for fix in tri.get("fixes") or []:
        if fix not in plan:
            plan.append(fix)
    return plan


def _avoid_titles_prompt(avoid_titles: list[str] | None) -> str:
    """Steer line naming the titles this run already turned down, bounded."""
    titles = []
    for title in avoid_titles or []:
        text = " ".join(str(title or "").split())[:120]
        if text and text not in titles:
            titles.append(text)
    if not titles:
        return ""
    return (
        "\n\nDo NOT resubmit or reword these titles — this run already turned "
        "them down. Repair the premise and give it a new headline:\n"
        + "\n".join(f"- {t}" for t in titles[-6:])
    )


REFINE_MAX_TOKENS = 6000
REFINE_SCHEMA = {
    "type": "object",
    "properties": {
        "concepts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"}, "hook": {"type": "string"},
                    "angle": {"type": "string"}, "promise": {"type": "string"},
                    # A repairable concept is often killed by a wording issue in
                    # its audience or its recency claim. The rewrite must be able
                    # to fix those two fields, or the pass promises what it
                    # cannot deliver (measured: refine could not touch them).
                    "audience": {"type": "string"}, "why_now": {"type": "string"},
                    "premise": {"type": "string"},
                    "demonstration": {"type": "string"},
                    "visible_result": {"type": "string"},
                    "humor_mechanism": {"type": "string"},
                    "unique_contribution": {"type": "string"},
                    "audience_problem": {"type": "string"},
                    "experiment_status": {"type": "string"},
                    "archetype": {"type": "string"},
                },
            },
        },
    },
}
REFINE_SYSTEM = (
    "You are a creative developer. You are given promising video concepts and the "
    "exact weaknesses that stopped them leading. Keep the underlying creative "
    "mechanism — the thing the viewer would watch happen.\n"
    "Rewrite each concept into an exceptional, recordable video:\n"
    "- Add a surprising constraint, a clear competition or challenge, a funny "
    "escalation, a visible result the viewer watches happen, and a satisfying "
    "conclusion.\n"
    "- Write every first-person line in the FUTURE tense ('I will…', 'We will…', "
    "'I am going to…'). Never write 'I did', 'I used', 'I made', 'I forced' or "
    "'I built': the creator has not run this yet, so a past-tense line is a "
    "fabricated experience.\n"
    "- Give the humor a concrete comic mechanism (a specific misunderstanding, a "
    "role reversal, a constraint that backfires), never a label such as "
    "'absurd_constraint'.\n"
    "- Keep the promise concrete: what the viewer can do or check at the end, not "
    "'learn' or 'understand'.\n"
    "- When a listed weakness names the audience or the why-now, rewrite that "
    "field. Drop an unsupported recency claim ('latest', 'this week', "
    "'recently') unless a cited source is from the last 7 days; the concept "
    "itself does not become urgent because the model wants it to be.\n"
    "- Keep the original title and hook unless a listed weakness names them; a "
    "rewrite must be at least as specific as the original. When a listed "
    "weakness names the title or the hook, you MUST rewrite that field so the "
    "weakness is gone (a title that only restates a source is not a video).\n"
    "Return JSON only."
)


def _refined_candidate(original: dict, raw: dict, plan: list[str]) -> dict:
    """Apply one model rewrite to the original candidate, keeping its evidence."""
    entry = dict(original)
    concept = dict(original.get("concept") or {})
    for field in ("title", "hook", "angle", "promise", "audience", "why_now"):
        value = (raw.get(field) or "").strip()
        if value:
            entry[field] = value
    for field in ("premise", "demonstration", "visible_result", "humor_mechanism",
                  "unique_contribution", "audience_problem", "experiment_status",
                  "archetype", "viewer_transformation", "why_keep_watching"):
        value = (raw.get(field) or "").strip()
        if value:
            concept[field] = value
    entry["concept"] = concept
    # Deterministic honesty repair: a rewrite that still says "I used…" on a
    # PROPOSED_EXPERIMENT is a fabricated experience. The same repair the script
    # gate applies, here on the concept fields, so one model pass is enough.
    if concept.get("experiment_status") == "PROPOSED_EXPERIMENT":
        for field in ("title", "hook", "angle", "promise"):
            if entry.get(field):
                entry[field] = scripts.future_tense_unrun_text(entry[field])
        for field in ("premise", "demonstration", "visible_result",
                      "unique_contribution", "audience_problem",
                      "why_keep_watching", "viewer_transformation"):
            if concept.get(field):
                concept[field] = scripts.future_tense_unrun_text(concept[field])
        entry["concept"] = concept
    # A citation the evidence does not support is worse than none: the concept is
    # a proposal, so drop it rather than leave a mismatch behind.
    if "EVIDENCE_MISMATCH" in calibration.repairable_findings(original):
        entry["sources"] = []
        entry["evidence_refs"] = []
    entry["refined"] = True
    entry["refinement_plan"] = plan
    entry["_source_title"] = original.get("title")
    return entry


def refine_candidates(user: dict, topic: dict, candidates: list[dict],
                      records: list[dict], *, creator: dict | None = None,
                      limit: int = 3, steer: dict | None = None,
                      existing_titles: list[str] | None = None,
                      avoid_titles: list[str] | None = None) -> dict:
    """One bounded creative pass over the strongest repairable concepts.

    Concepts with a fundamental problem (a hard blocker) are never sent here: a
    rewrite cannot repair a fabricated claim, a duplicate or an impossible
    production. The strongest repairable mechanisms are rewritten once, with the
    exact fixes the deterministic critic named, then reassessed. Nothing is
    regenerated in bulk and no concept is approved without a fresh assessment.

    ``avoid_titles`` are titles this run already turned down. Without them the
    rewrite kept the rejected headline and the next pass refused it as a
    near-duplicate of itself (run ffcc2a64: one premise, three rounds, zero
    ideas), so a repair may fix a premise but it may not resubmit its title.
    """
    # Only concepts that actually need the pass. A selectable concept is already
    # good enough to lead; spending one of the three rewrites on it wasted a slot
    # the repairable ones needed (measured: the refine pool included winners).
    pool = [c for c in candidates
            if not calibration.selectable(c)
            and not calibration.hard_blockers(c)["gates"]
            and not calibration.hard_blockers(c)["defects"]]
    pool.sort(key=_rank_key, reverse=True)
    chosen = pool[:max(1, int(limit))]
    stats = {"considered": len(candidates), "promising": len(pool),
             "refined": 0, "selectable": 0, "fallback": True}
    if not chosen:
        return {"candidates": [], "stats": stats}
    labelled = ideation_evidence(records, CREATIVE_EVIDENCE_LIMIT)
    briefs = []
    for candidate in chosen:
        concept = candidate.get("concept") or {}
        briefs.append({
            "title": candidate.get("title") or "",
            "hook": candidate.get("hook") or "",
            "promise": candidate.get("promise") or "",
            "mechanism": concept.get("mechanism") or candidate.get("mechanism") or "",
            "premise": concept.get("premise") or "",
            "demonstration": concept.get("demonstration") or "",
            "humor_mechanism": concept.get("humor_mechanism") or "",
            "weaknesses": improvement_plan(candidate, records),
        })
    prompt = (
        f"{creator_brief(creator, topic)}"
        f"Topic: {topic.get('name')}\n\n"
        + _EVIDENCE_PREAMBLE + "\n"
        + json.dumps(_ideation_shown(labelled), ensure_ascii=False)
        + "\n\nDevelop these concepts. For each, KEEP the underlying mechanism "
          "and repair every listed weakness. Add a surprising constraint, a clear "
          "competition or challenge, a funny escalation, a visible result and a "
          "satisfying conclusion. State the experiment as a proposal "
          "(experiment_status PROPOSED_EXPERIMENT); never claim a result.\n\n"
        + json.dumps(briefs, ensure_ascii=False)
        + "\n\nReturn the same number of concepts, in the same order."
        + _avoid_titles_prompt(avoid_titles)
    )
    model = settings.creative_model or settings.script_model or None
    result, fallback = run_ai(
        user, "topics", "concept_refine", REFINE_SYSTEM, prompt,
        REFINE_SCHEMA, model=model, durable=True,
        max_tokens=REFINE_MAX_TOKENS, think=False,
    )
    stats["fallback"] = bool(fallback)
    raw_concepts = (result or {}).get("concepts") or []
    if fallback or not raw_concepts:
        return {"candidates": [], "stats": stats}
    refined = []
    for original, raw in zip(chosen, raw_concepts):
        if not isinstance(raw, dict) or not (raw.get("title") or "").strip():
            continue
        plan = improvement_plan(original, records)
        refined.append(_refined_candidate(original, raw, plan))
    stats["refined"] = len(refined)
    assessed = assess_candidates(
        refined, records, [], creator,
        list(existing_titles or []) + list(avoid_titles or []),
        record_rules=False, topic=topic,
    )
    selectable = [c for c in assessed if calibration.selectable(c)]
    stats["selectable"] = len(selectable)
    return {"candidates": assessed, "stats": stats}


def _rank_key(candidate: dict):
    return (
        (candidate.get("editorial") or {}).get("score") or 0,
        ((candidate.get("signal") or {}).get("score") or 0)
        + (candidate.get("personalization") or {}).get("ranking_adjustment", 0),
    )


def _rescueable(candidate: dict) -> dict | None:
    """Promote a soft-gated concept so research never finishes empty.

    Integrity blockers stay rejected. Soft gates and polish defects move into
    ``deferred_reasons`` so the idea is visible and the creator can refine it.
    """
    title = (candidate.get("title") or "").strip()
    hook = (candidate.get("hook") or "").strip()
    angle = (candidate.get("angle") or "").strip()
    if not title or not hook or not angle:
        return None
    if not (candidate.get("evidence_refs") or candidate.get("sources")):
        # An original experiment asserts no fact a source must carry, so a
        # filmable declared experiment is still rescueable without a citation
        # (the same rule ``shape_candidates`` applies). Anything else needs a
        # source to be visible.
        if not calibration.is_declared_experiment(candidate):
            return None
    gates = list((candidate.get("qualification") or {}).get("gates") or [])
    defects = list(candidate.get("creative_defects") or [])
    if any(g in RESCUE_BLOCKERS for g in gates):
        return None
    if any(d in RESCUE_BLOCKING_DEFECTS for d in defects):
        return None
    # A rescue is for a real idea the gates mis-scored, not for a page a viewer
    # would close. The critic is deterministic, so this costs no model call.
    if not creative.viewer_critic(candidate).get("watchable", True):
        return None
    entry = dict(candidate)
    q = dict(entry.get("qualification") or {})
    deferred = list(q.get("deferred_reasons") or [])
    deferred.extend(f"rescued_gate:{g}" for g in gates)
    deferred.extend(f"rescued_defect:{d}" for d in defects)
    deferred.append("rescued_after_hard_gates")
    q["gates"] = []
    q["deferred_reasons"] = deferred
    q["rescued"] = True
    entry["qualification"] = q
    entry["creative_defects"] = []
    block = dict(entry.get("creative") or {})
    block["defects"] = defects
    block["rescued"] = True
    entry["creative"] = block
    entry["rescued"] = True
    return entry


def rescue_best_candidates(pool: list[dict], limit: int | None = None) -> list[dict]:
    """Best filmable proposals when every hard gate rejected the shortlist."""
    limit = TARGET_CANDIDATES if limit is None else max(1, int(limit))
    rescued: list[dict] = []
    seen: set[str] = set()
    for candidate in sorted(pool, key=_rank_key, reverse=True):
        title = (candidate.get("title") or "").strip().lower()
        if not title or title in seen:
            continue
        promoted = _rescueable(candidate)
        if not promoted:
            continue
        seen.add(title)
        rescued.append(promoted)
        if len(rescued) >= limit:
            break
    return rescued


def _with_broad_topic_steer(steer: dict | None, topic: dict | None) -> dict:
    """Copy ``steer`` and force a filmable angle when the topic name is packaging.

    ``build_steer`` already does this for the run path. Ideation applies it
    again so a caller that passes no steer (or an older checkpoint) still
    cannot ask for "tools explained" as if that were a video.
    """
    out = dict(steer or {})
    narrow = narrow_topic_steer((topic or {}).get("name") or "")
    if not narrow:
        return out
    out["broad_topic"] = True
    instructions = [str(item) for item in (out.get("live_instructions") or [])]
    if narrow not in instructions:
        instructions = [narrow, *instructions]
    out["live_instructions"] = instructions[:10]
    return out


def ideate(user: dict, topic: dict, records: list[dict], *,
           creator: dict | None = None, signals: list[dict] | None = None,
           prior: list[dict] | None = None, steer: dict | None = None,
           preferences: dict | None = None, evidence_limit: int | None = None,
           record_rules: bool = True, tournament: bool | None = None,
           remaining_seconds: float | None = None, compact: bool = False) -> dict:
    """Propose, filter, de-duplicate and gate concepts. At most three develop calls.

    When ``tournament`` is true, the opening round first compares 10–16 concise
    premises and develops the winners, strongest first. The research run turns
    this on only when the remaining budget covers the pass and a script.
    One reply holds ``TARGET_CANDIDATES`` concepts. When ``developed_limit``
    is higher and the first round already qualified something, one later pass
    asks for the rest. A pass that qualified nothing is a recovery: it is told
    exactly what was rejected and why. When those passes still leave nothing
    rescue can keep, one of them — never a call past ``MAX_IDEATION_ROUNDS`` —
    carries a stronger steer: refine the question and try an adjacent
    direction. When every gate still rejects but a proposal is filmable, the
    best soft-gated proposals are rescued. Invented padding is never used.

    Returns ``{"candidates", "rejected", "stats", "fallback"}``.
    """
    prior = enrich_qualification_prior(
        prior, user, (topic or {}).get("channel_id"), (topic or {}).get("id"))
    prior_titles = [p.get("title") or "" for p in prior]
    qualified: list[dict] = []
    rejected: list[dict] = []
    # Titles refused for coverage (already made, or a repeat of one made this
    # run). These are the ones a later pass must not resubmit: a soft-gated
    # concept is different — it is exactly what refinement is for.
    avoided: list[str] = []
    assessed_pool: list[dict] = []
    limit = developed_limit(remaining_seconds)
    # Reference videos are read once and offered to every develop call: the
    # audience's own questions and the coverage that already exists are inputs
    # to the premise, not just a score afterwards.
    videos = _topic_videos((topic or {}).get("id"))
    stats = {"generated": 0, "rounds": 0, "rejected_generic": 0,
             "rejected_duplicate": 0, "rejected_already_covered": 0,
             "rejected_gates": 0, "rescued": 0, "recovery_rounds": 0,
             "tournament_premises": 0, "tournament_winners": 0,
             "developed_limit": limit}
    fallback = False
    recovery_calls = 0
    recovery_steer_sent = False
    tournament_winners: list[dict] = []
    # The channel's creative territory, computed once: generation and every
    # retry read the same compact map instead of a wall of old titles. A
    # saturated channel fails by re-proposing a spent execution, so the model is
    # told which mechanisms/archetypes are used and which are untouched.
    coverage = creative.coverage_brief(prior, (topic or {}).get("name"))
    history_mechanisms = sorted({
        m for m in (
            playbook.mechanism_id((p.get("concept") or {}).get("mechanism")
                                 or p.get("mechanism"))
            for p in prior or [] if isinstance(p, dict)
        ) if m
    })
    # No evidence: one generation, no recovery passes. A retry without
    # anything to judge against just rewords the same premise (measured:
    # three rounds, one candidate, 11 calls). Weak evidence (no
    # official/authoritative record) keeps fewer ideation rounds and still
    # runs the premise tournament when the budget allows; almost all web, feed
    # and community evidence is "weak", and with zero recovery passes an empty
    # or all-rejected first reply ended the run with nothing although one
    # stronger steer usually recovers it. Only authoritative evidence earns
    # the full round cap.
    weak = not any((r.get("authority") or "") in ("official", "authoritative")
                   for r in records)
    if not records:
        max_rounds = 1
    elif weak:
        max_rounds = min(2, MAX_IDEATION_ROUNDS)
    else:
        max_rounds = MAX_IDEATION_ROUNDS
    for round_no in range(1, max_rounds + 1):
        if round_no > 1:
            if compact:
                # Quick is one call. What it wrote is already stored and is
                # delivered as exploratory ideas when nothing qualified.
                break
            if recovery_calls >= MAX_RECOVERY_ROUNDS:
                break
            recovery_calls += 1
        round_steer = _with_broad_topic_steer(steer, topic)
        if coverage:
            round_steer["coverage"] = coverage
        need = max(0, limit - len(qualified))
        # The reply schema requires at least two candidates. Asking for the
        # one remaining slot still accepts two and the slice below keeps
        # ``limit``.
        # Ask for the remaining develop slots (usually one winner). Schema
        # minItems is 1 so a single strong concept is a valid reply.
        round_steer["wanted"] = max(1, min(DEVELOPED_CEILING, need or 1))
        if round_no > 1:
            round_steer["retry"] = [
                {"title": r.get("title"),
                 # The premise, not just the title: "do not reword this" is only
                 # actionable at the level of the question being asked.
                 "premise": _premise_of(r),
                 # The device it used, so a retry does not reach for the same
                 # mechanism again across rounds.
                 "mechanism": ((r.get("concept") or {}).get("mechanism")
                               or r.get("mechanism")),
                 "reasons": [REJECTION_ADVICE.get(g, str(g).replace("_", " ").lower())
                             for g in (r.get("gates") or [])
                             + (r.get("creative_defects") or [])],
                 # The raw codes. Testing the advice strings for "near_duplicate"
                 # never matched (measured 2026-12-05): the advice says "it
                 # repeats another concept", so the different-question steer
                 # below stayed silent while one question came back ten times.
                 "codes": list((r.get("gates") or [])
                               + (r.get("creative_defects") or [])),
                 # The territory the rejected candidate occupied, so a retry
                 # changes the mechanism AND the subject, not just the title.
                 "territory": creative.territory_of(r)}
                for r in rejected if r.get("title")
            ][-8:]
            round_steer["accepted"] = [c.get("title") for c in qualified]
            # The devices already spent this run, from accepted and rejected
            # candidates alike. A run that keeps one mechanism is not exploring.
            round_steer["used_mechanisms"] = sorted(
                set(history_mechanisms) | {
                    m for m in (
                        [playbook.mechanism_id((c.get("concept") or {}).get("mechanism")
                                               or c.get("mechanism"))
                         for c in qualified]
                        + [playbook.mechanism_id(r.get("mechanism")) for r in rejected]
                    ) if m
                })
            # One stronger steer. It fires when rescue would return nothing, or
            # when every rejection is a duplicate: that is exactly the
            # "one question, ten wordings" lock, and a filmable soft-gated pool
            # still gets the ordinary retry so a later pass can clear the gate.
            duplicate_lock = bool(rejected) and all(
                "near_duplicate" in ((r.get("gates") or [])
                                     + (r.get("creative_defects") or []))
                for r in rejected)
            if (not recovery_steer_sent and not qualified
                    and (not rescue_best_candidates(assessed_pool) or duplicate_lock)):
                round_steer["failure_recovery"] = creative.failure_recovery_prompt(
                    (topic or {}).get("name") or "")
                recovery_steer_sent = True
                stats["recovery_rounds"] = 1
        # Opening round: rank ~10 compact premises, then develop the winner
        # (Clipdesk 3.0). Skip only when there is no evidence, the budget
        # cannot cover it, the creator already chose an opportunity, or the
        # tournament call fails — full generate still runs. Weak evidence
        # still ranks private premises: most web/feed evidence is "weak", and
        # skipping left every standard mission with one unranked develop call.
        run_tournament = bool(tournament) and bool(records)
        if (run_tournament and round_no == 1 and not tournament_winners
                and not (round_steer.get("opportunity") or (steer or {}).get("opportunity"))):
            try:
                winners, t_fallback, n_premises = run_premise_tournament(
                    user, topic, records, creator, prior=prior,
                    evidence_limit=evidence_limit, steer=round_steer,
                    signals=signals, videos=videos,
                )
            except Exception:  # noqa: BLE001 - a failed comparison is not an empty run
                winners, t_fallback, n_premises = [], True, 0
            stats["tournament_premises"] = n_premises
            if not t_fallback and winners:
                tournament_winners = winners
                stats["tournament_winners"] = len(winners)
                # Top-N: keep every ranked premise the run can still develop,
                # not only the single winner. The script budget stays one.
                limit = max(limit, min(PREMISE_DEVELOP_TARGET, len(winners)))
                stats["developed_limit"] = limit
        if tournament_winners:
            round_steer["tournament_winners"] = [
                {
                    "title": w.get("title"),
                    "premise": (w.get("concept") or {}).get("premise")
                    or w.get("premise"),
                    "archetype": (w.get("concept") or {}).get("archetype")
                    or w.get("archetype"),
                    "mechanism": (w.get("concept") or {}).get("mechanism")
                               or w.get("mechanism"),
                    "effort": (w.get("concept") or {}).get("effort")
                    or w.get("effort"),
                }
                for w in tournament_winners
            ]
            # Develop the ranked premises, strongest first, across replies.
            round_steer["wanted"] = max(1, min(
                PREMISE_DEVELOP_TARGET, limit - len(qualified)))
        generated, round_fallback = generate_with_user(
            user, topic, records, creator, evidence_limit=evidence_limit,
            steer=round_steer, signals=signals, videos=videos,
            **({"compact": True} if compact else {}),
        )
        stats["rounds"] = round_no
        if round_fallback:
            fallback = fallback or round_no == 1
            break
        if not generated:
            # An empty reply cannot be rescued. Spend the one stronger steer
            # when a recovery slot remains; do not keep calling after it.
            # A fill round that adds nothing keeps the concepts already kept.
            if qualified or recovery_steer_sent or recovery_calls >= MAX_RECOVERY_ROUNDS:
                break
            continue
        stats["generated"] += len(generated)
        kept, generic = explain_quality(generated)
        stats["rejected_generic"] += len(generic)
        survivors, covered = drop_covered(kept, prior_titles)
        covered_rows = [
            {"title": c.get("title"), "gates": ["already_covered"], "stage": "dedupe"}
            for c in kept if c not in survivors
        ]
        survivors, repeats = dedupe_concepts(survivors, prior, qualified, rejected)
        avoided.extend(
            r["title"] for r in covered_rows + repeats if r.get("title"))
        stats["rejected_already_covered"] += covered + sum(
            1 for r in repeats if r["gates"] == ["already_covered"])
        stats["rejected_duplicate"] += sum(
            1 for r in repeats if r["gates"] == ["near_duplicate"])
        assessed = assess_candidates(
            survivors, records, signals or [], creator, prior, preferences,
            record_rules, topic=topic,
            channel_id=(topic or {}).get("channel_id"), steer=steer,
        )
        assessed_pool.extend(assessed)
        passed, gated = split_qualified(assessed)
        stats["rejected_gates"] += len(gated)
        for row in generic + covered_rows + repeats + gated:
            row["round"] = round_no
        rejected += generic + covered_rows + repeats + gated
        qualified += passed
        if len(qualified) >= limit:
            break
        if qualified and (round_no >= 2 or limit <= TARGET_CANDIDATES):
            # One qualifying round is enough when four is the whole target.
            # A clock that bought a fifth spends one more develop call, and
            # only one: the schema still cannot hold five in a single reply.
            break
    # One bounded creative pass over the strongest repairable concepts. This is
    # improvement, not another regeneration: the mechanism is kept, the exact
    # weaknesses are repaired, and the result is reassessed before it can lead.
    if len(qualified) < limit and assessed_pool:
        try:
            refined = refine_candidates(
                user, topic, assessed_pool, records, creator=creator, limit=3,
                steer=steer, existing_titles=prior_titles,
                avoid_titles=list(avoided))
        except (RemotePending, RunBudgetSpent, RunCancelled):
            raise
        except Exception:  # noqa: BLE001 - a failed refinement is not a failed run
            refined = {"candidates": [], "stats": {}}
        if refined.get("candidates"):
            passed, _late = split_qualified(refined["candidates"])
            qualified += passed
            stats["refined"] = int(refined["stats"].get("refined") or 0)
    if assessed_pool and len(qualified) < VISIBLE_CONCEPT_TARGET:
        # A partial success is not a reason to discard the other filmable
        # angles. When one concept cleared the gates, the old code rescued
        # nothing; when none did, it rescued exactly one. Rescue the best
        # soft-gated ones up to the visible target, keeping their deferred
        # reasons and the ``rescued`` label so the Ideas tab stays honest.
        have = {str(c.get("title") or "").strip().lower() for c in qualified}
        room = max(0, VISIBLE_CONCEPT_TARGET - len(qualified))
        rescued = rescue_best_candidates(
            [c for c in assessed_pool
             if not calibration.selectable(c)
             and str(c.get("title") or "").strip().lower() not in have],
            limit=room)
        if rescued:
            stats["rescued"] = int(stats.get("rescued") or 0) + len(rescued)
            qualified += rescued
    # Tournament order, not the editorial composite: the strongest complete
    # premise is what the script stage writes first. Fall back to the
    # composite only when ranking itself fails.
    ordered = _order_strongest(
        qualified, records, prior, (topic or {}).get("name"), creator)
    if ordered and len(ordered) == len(qualified) and (
            len(qualified) < 2 or any(c.get("premise_rank") for c in ordered)):
        qualified = ordered
    else:
        qualified.sort(key=_rank_key, reverse=True)
    return {
        # Keep what rescue added: the visible target, not the pre-rescue
        # develop limit, is what the creator sees.
        "candidates": qualified[:max(limit, VISIBLE_CONCEPT_TARGET)],
        "rejected": rejected, "stats": stats, "fallback": fallback,
    }


def next_action(script: dict | None, claims: list[dict] | None,
                error: str | None = None) -> str:
    """What the creator should do next with this idea. From its real state."""
    if error or not script:
        return "The script could not be written. Regenerate it to try again."
    flagged = len(scripts.unsupported_claims(claims))
    if flagged:
        return (f"Fact-check {flagged} flagged claim(s): correct, re-source or "
                "remove each one before approval.")
    if not claims:
        return ("No sourced claim was found. Confirm this is a claim-free format, "
                "or add a sourced claim, before approval.")
    return "Review the script, then approve it for production."


def _must_verify(facts: list[dict]) -> list[dict]:
    return [
        f for f in facts
        if f.get("certainty") in ("UNCERTAIN", "DISPUTED")
        or f.get("status") in ("PARTIALLY_SUPPORTED", "UNSUPPORTED", "DISPUTED")
    ]


def script_plan(user: dict, topic: dict, candidate: dict, records: list[dict],
                creator: dict | None = None) -> tuple[dict, bool]:
    """Return (plan, fallback): the validated facts a script may use.

    ``settings.script_plan_mode == "verbatim_first"`` (default):

    1. Sentences the concept's cited (then other) primary, authoritative and
       news sources state verbatim (``scripts.verbatim_plan``). No model call.
       Used when it holds ``PLAN_MIN_FACTS`` supported facts, or when the
       evidence has no source a fact may come from (the model plan then wrote
       only facts it had to drop or that failed validation).
    2. Otherwise the model plan (``claims.plan_evidence``, unchanged) reads
       ONLY those usable sources instead of the whole pack: in the measured
       runs 13 of 14 items were videos it may never cite, so the call spent
       ~1,800 prompt tokens and 500-1,000 completion tokens on facts it then
       dropped (run e8fe7bf2: 44 s). Its ids are mapped back to the run's
       positional ids and every fact is validated against the full evidence,
       merged after the verbatim ones.

    ``"model"`` restores the single model call over the whole pack."""
    if settings.script_plan_mode == "model":
        return claim_plan.plan_evidence(user, topic, candidate, records, creator)
    limit = settings.research_evidence_limit
    verbatim = scripts.verbatim_plan(candidate, records, limit)
    if scripts.verbatim_plan_is_enough(verbatim):
        return verbatim, False
    labelled, usable = scripts.fact_sources(candidate, records, limit)
    position = {item["id"]: int(item["id"][1:]) - 1 for item in labelled}
    focused = [records[position[item["id"]]] for item in usable]
    model_plan, fallback = claim_plan.plan_evidence(user, topic, candidate, focused, creator)
    remap = {f"e{k + 1}": item["id"] for k, item in enumerate(usable)}
    model_facts = []
    for fact in (model_plan or {}).get("facts") or []:
        ids = [remap[i] for i in fact.get("source_ids") or [] if i in remap]
        if ids:
            model_facts.append({**fact, "source_ids": ids})
    kept = [f for f in verbatim["facts"] if f.get("status") == "SUPPORTED"]
    quoted = len(kept)
    seen = [scripts._tokens(f["text"]) for f in kept]
    for fact in scripts.validate_claims(model_facts, labelled):
        tokens = scripts._tokens(fact.get("text") or "")
        if tokens and any(len(tokens & other) / len(tokens) >= 0.7 for other in seen):
            continue
        seen.append(tokens)
        kept.append(fact)
    facts = kept[:scripts.PLAN_FACT_LIMIT]
    if fallback and not facts:
        return {"facts": [], "must_verify": []}, True
    return {
        "facts": facts, "must_verify": _must_verify(facts),
        "dropped_non_authoritative": (model_plan or {}).get("dropped_non_authoritative", 0),
        "fallback": False,
        "plan_source": "verbatim+model" if quoted else "model",
        "usable_sources": len(usable),
    }, False


def write_script(user: dict, topic: dict, candidate: dict, records: list[dict],
                 creator: dict | None = None, plan: dict | None = None,
                 instructions: list[str] | None = None,
                 progress: dict | None = None,
                 resume: dict | None = None,
                 on_progress=None) -> dict:
    """Evidence plan -> complete script -> production package -> claim review.

    Returns ``{"script", "claims", "plan", "plan_fallback", "error", "words",
    "flagged"}``. ``error`` is the real reason when no complete script exists;
    unsupported claims are *not* an error: they are flagged on the claims and
    block approval, never the saving of the idea. ``progress``/``resume`` are
    passed to ``scripts.generate_full_script`` (continuation, targeted repair).
    """
    plan_fallback = False
    if plan is None:
        plan, plan_fallback = script_plan(
            user, topic, candidate, records, creator
        )
    if progress is not None:
        progress["plan"] = plan
    script, error = scripts.generate_full_script(
        user, topic, candidate, records, creator, plan, instructions,
        progress=progress, resume=resume, defer_package=True,
        on_progress=on_progress,
    )
    if error or not script:
        # The full-length contract is not the only recordable format. A simple
        # visual experiment fails it regularly on a small local model (a long
        # runtime demanding hundreds of spoken words). Try the concise
        # recording package before reporting a failure; it is labelled, never
        # presented as a long-form script.
        concise, concise_error = scripts.generate_concise_script(
            user, topic, candidate, records, creator, plan)
        if concise:
            script, error = concise, None
        elif concise_error:
            error = error or concise_error
    if error or not script:
        return {"script": None, "claims": [], "plan": plan,
                "plan_fallback": plan_fallback,
                "error": error or "the model produced no valid script",
                "words": 0, "flagged": 0}
    # Repair the unrun narration BEFORE the claims are derived, so a claim's
    # sentence is the sentence the script actually stores. Deriving first left
    # claims pointing at pre-repair wording that no longer existed, and those
    # stale claims then blocked approval.
    script = scripts.repair_unrun_narration(script)
    # One row per factual sentence of the script as written (claims.py,
    # "claim-level review"); questions, opinions, promises and planned tests
    # are not claims, an invented test result is.
    review = claim_plan.review_script(
        script, scripts._labelled(records), topic_name=topic.get("name") or "",
        concept=candidate.get("concept") or {}, plan=plan)
    claim_list = review["claims"]
    script["claim_review"] = {"version": review["version"],
                              "excluded": review["excluded"]}
    if settings.claim_llm_verification:
        claim_list = claim_plan.verify_claims_batch(user, claim_list, records)
    script["next_action"] = next_action(script, claim_list)
    return {
        "script": script, "claims": claim_list, "plan": plan,
        "plan_fallback": plan_fallback, "error": None,
        "words": scripts.word_count(script),
        "flagged": len(scripts.unsupported_claims(claim_list)),
    }


# --- script budget reservation and continuation -----------------------------
#
# Failed scripts, 2026-12-02/03 (managed database): 11 of 15 failed on the
# run's deadline, never on the model: "only 10s of the 600s budget remained"
# (a script started with no time to finish), "ran out while the device was
# still generating" (stopped mid-call), "exhausted at the 'gate' checkpoint"
# (never started). A script is ~180-260 s on the 14B (outline, two parts,
# package fill), so a 600 s run that spends ~300 s on retrieval and ideation
# can finish one script at most. Two rules now:
#
# * Reserve at the decision to start: a script starts inside the run only
#   when SCRIPT_RESERVE_SECONDS (or the slowest script this run already took)
#   remains. Otherwise it is not started and not failed.
# * Every script the run could not finish (not started, or stopped mid-call
#   with its outline and narrated beats kept) is handed to ONE bounded
#   background continuation that writes them one at a time, each under its
#   own SCRIPT_DEADLINE_SECONDS, resuming from what was already written.
import os as _os  # noqa: E402 - local to the script-stage section

SCRIPT_RESERVE_SECONDS = int(_os.environ.get("SCRIPT_RESERVE_SECONDS", "210"))


def script_reserve_seconds(counters: dict | None = None) -> float:
    """Seconds a script needs to finish: the default reserve, or the slowest
    script this run already wrote (plus 10 %), whichever is larger."""
    taken = [float(v) for k, v in ((counters or {}).get("stage_seconds") or {}).items()
             if str(k).startswith("script:") and isinstance(v, (int, float))]
    return max(float(SCRIPT_RESERVE_SECONDS), max(taken, default=0.0) * 1.1)


def script_can_start(deadline_epoch: float, counters: dict | None = None) -> tuple[bool, float]:
    """(start now, seconds remaining) under the reservation rule."""
    remaining = _effective(deadline_epoch) - time.time()
    return remaining >= script_reserve_seconds(counters), remaining


def continue_scripts(user: dict, topic: dict, items: list[dict], records: list[dict],
                     *, creator: dict | None = None, instructions: list[str] | None = None,
                     run_id: str | None = None, deadline_seconds: int | None = None,
                     background: bool = True) -> list[str]:
    """Write the scripts a run could not finish, as their own bounded job.

    ``items``: ``{"idea_id", "candidate", "plan", "partial", "index"}``. The
    ideas stay "generating"; each is written under its own deadline, resumes
    from ``partial`` (or the stored ``script_progress``), and ends ready or
    failed with the real reason. Returns the idea ids handed over."""
    items = [i for i in items if i.get("idea_id")]
    if not items:
        return []
    ids = [str(i["idea_id"]) for i in items]
    ideas.mark_continuing(ids)
    with db.session() as conn:
        with conn.cursor() as cur:
            for item in items:
                ideas.restamp_generating(cur, item["idea_id"])
                if item.get("partial"):
                    ideas.save_script_progress(cur, item["idea_id"], {
                        k: item["partial"].get(k) for k in ("outline", "beats")})
    if run_id:
        try:
            from . import research_events

            research_events.emit(
                str(run_id), "script_continuation_started",
                f"{len(items)} script(s) continue as a bounded background job "
                f"({deadline_seconds or ideas.SCRIPT_DEADLINE_SECONDS}s each)",
                stage="script")
        except Exception:  # noqa: BLE001
            pass

    def work() -> None:
        from .ai import reset_queue_credit, set_research_deadline

        reset_queue_credit(0)  # each continued script has exactly its own deadline
        token = scripts.set_package_deferred(False)
        try:
            for item in items:
                _continue_one(user, topic, item, records, creator, instructions,
                              run_id, deadline_seconds or ideas.SCRIPT_DEADLINE_SECONDS)
        finally:
            set_research_deadline(None)
            scripts.reset_package_deferred(token)
            ideas.mark_continuing(ids, on=False)

    if background:
        threading.Thread(target=work, name=f"script-continue-{(run_id or ids[0])[:8]}",
                         daemon=True).start()
    else:
        work()
    return ids


def _handoff_pending_scripts(run_id: str, user: dict, topic: dict, cache: dict,
                             records: list[dict], creator: dict | None) -> list[str]:
    """Continue every saved concept of this run still waiting for its script
    (the run stopped on its deadline before reaching it)."""
    if not records:
        return []
    continuing = set(ideas.continuing_ids())
    candidates = list(cache.get("candidates") or [])
    plans = dict(cache.get("plans") or {})
    items = []
    for key, row in (cache.get("idea_rows") or {}).items():
        try:
            index = int(key)
        except (TypeError, ValueError):
            continue
        if (row or {}).get("script_state") != "generating" or index >= len(candidates):
            continue
        if not row.get("idea_id") or str(row["idea_id"]) in continuing:
            continue
        candidate = candidates[index]
        fp = scripts.idea_fingerprint(topic.get("id") or cache.get("topic_id"),
                                      candidate.get("title", ""), candidate.get("angle", ""))
        items.append({"index": index, "idea_id": row["idea_id"], "candidate": candidate,
                      "plan": plans.get(fp), "partial": None})
    return continue_scripts(user, topic, items, records, creator=creator, run_id=run_id)


def _continue_one(user: dict, topic: dict, item: dict, records: list[dict],
                  creator: dict | None, instructions: list[str] | None,
                  run_id: str | None, deadline_seconds: int) -> dict:
    """One continued script under its own deadline. Never raises."""
    from .ai import set_research_deadline

    idea_id = str(item["idea_id"])
    started = time.monotonic()
    resume = item.get("partial") or ideas.load_script_progress(idea_id) or None
    progress: dict = {}
    set_research_deadline(time.time() + deadline_seconds)
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                ideas.restamp_generating(cur, idea_id)
        written = write_script(user, topic, item["candidate"], records, creator,
                               item.get("plan"), instructions, progress=progress,
                               resume=resume,
                               on_progress=lambda p: ideas._persist_script_progress(
                                   idea_id, p))
    except (RemotePending, RunBudgetSpent, BudgetExhausted) as exc:
        written = {"error": (
            "the background continuation ran out of its "
            f"{deadline_seconds}s or the device was unavailable "
            f"({getattr(exc, 'message', None) or type(exc).__name__}); "
            "Regenerate resumes from the parts already written")}
    except Exception as exc:  # noqa: BLE001 - recorded on the idea
        written = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    finally:
        set_research_deadline(None)
    outcome = "failed"
    with db.session() as conn:
        with conn.cursor() as cur:
            if written.get("error"):
                if progress.get("outline"):
                    ideas.save_script_progress(cur, idea_id, {
                        "outline": progress.get("outline"),
                        "beats": progress.get("beats")})
                ideas.fail_script(cur, idea_id, written["error"])
            else:
                attached = ideas.attach_script(cur, idea_id, written["script"],
                                               written["claims"], creator)
                outcome = "ready" if attached else "kept"
    if outcome == "ready" and (written.get("script") or {}).get("package_pending"):
        # The inline path packages right after the save; this path did not, so a
        # run that timed out left its saved script package_pending forever (no
        # thumbnail, titles or description). One bounded call; a worker that is
        # away leaves the fields pending with the reason, never failing the
        # script that is already saved.
        fill_saved_package(user, topic, item["candidate"], idea_id, written["script"])
    if outcome == "ready":
        # The treatment is part of the package, so it is generated here too: a
        # creator must not have to open another page to get title options,
        # humor or the scene-by-scene plan. Idempotent and bounded.
        fill_treatment(user, topic, item["candidate"], idea_id, written["script"],
                       records, creator)
    if run_id:
        try:
            from . import research_events

            research_events.emit(
                str(run_id), "script_continuation_finished",
                f"Continued script {outcome}: {str(item['candidate'].get('title') or '')[:80]}"
                + (f" ({written.get('words')} words)" if outcome == "ready" else
                   f" ({str(written.get('error') or '')[:160]})"),
                stage="script", severity="info" if outcome == "ready" else "warn",
                duration_ms=int((time.monotonic() - started) * 1000))
        except Exception:  # noqa: BLE001
            pass
    return {"idea_id": idea_id, "state": outcome, "error": written.get("error"),
            "seconds": round(time.monotonic() - started, 2),
            "calls": progress.get("calls")}


_PATCH_SCRIPT_SQL = (
    "WITH u AS ("
    " UPDATE video_ideas SET script = script || %(patch)s::jsonb,"
    "  claims = COALESCE((SELECT jsonb_agg(c || jsonb_build_object("
    "   'script_fingerprint', %(fp)s::text)) FROM jsonb_array_elements(claims) c),"
    "   claims),"
    "  thumbnail_concept = COALESCE(%(thumb)s::text, thumbnail_concept),"
    "  alternative_titles = COALESCE(%(titles)s::jsonb, alternative_titles),"
    "  production_effort = COALESCE(%(effort)s::text, production_effort),"
    "  updated_at = now()"
    " WHERE id = %(id)s AND current_version >= 1 AND approved_version IS NULL"
    "  AND NOT (COALESCE(edited_fields, '{}'::text[]) && "
    "   ARRAY['thumbnail_concept', 'alternative_titles', 'production_effort']::text[])"
    " RETURNING id, claims, current_version),"
    " v AS (UPDATE video_idea_versions w SET script = w.script || %(patch)s::jsonb,"
    "  claims = u.claims FROM u WHERE w.idea_id = u.id AND w.version = u.current_version RETURNING 1)"
    " SELECT (SELECT count(*) FROM u)"
)


def patch_saved_script(idea_id: str, script: dict, patch: dict) -> bool:
    """Merge ``patch`` into a script the run already saved, in ONE statement.

    Only while it is still an unapproved generated version and the creator has
    not edited the packaging fields: a creator's edit always wins. A
    regeneration (version 2+) is still the generated script, so its package
    fills land too — the old `current_version = 1` gate left every regenerated
    script package-pending forever. The idea row, its current version snapshot
    and the claims' script fingerprint move together. Returns whether it applied."""
    merged = {**script, **patch}
    row = _one_trip(_PATCH_SCRIPT_SQL, {
        "patch": json.dumps(patch, default=str),
        "fp": ideas.script_fingerprint(merged),
        "thumb": patch.get("thumbnail_concept"),
        "titles": (json.dumps(patch["alternative_titles"])
                   if patch.get("alternative_titles") else None),
        "effort": patch.get("production_effort"),
        "id": idea_id,
    }, fetch="one")
    applied = bool(row and row[0])
    if applied:
        script.update(patch)
    return applied


def _apply_package_fill(user: dict, topic: dict, candidate: dict,
                        idea_id: str | None, script: dict) -> dict:
    """ONE packaging call, merged into the saved script.

    Returns the state (``ready`` | ``kept`` | ``pending``) and the reason. A
    device that is busy raises ``RemotePending``/``RunBudgetSpent`` so the
    durable job can park and resume; the inline path catches them instead."""
    if not idea_id or not script.get("package_pending"):
        return {"state": "ready" if script else "none", "error": None}
    fields, error = scripts.fill_package(user, topic, candidate, script)
    patch = scripts.package_patch(script, fields) if fields else {"package_error": error}
    try:
        applied = patch_saved_script(idea_id, script, patch)
    except Exception as exc:  # noqa: BLE001 - the saved script is still complete
        return {"state": "pending", "error": f"could not save the package: {str(exc)[:200]}"}
    if fields and applied:
        return {"state": "ready", "error": None}
    if fields:
        return {"state": "kept", "error": "the creator edited or replaced this script first"}
    return {"state": "pending", "error": error}


def fill_saved_package(user: dict, topic: dict, candidate: dict,
                       idea_id: str | None, script: dict, *,
                       enqueue: bool = True) -> dict:
    """The progressive half of the production package, after the save.

    ONE bounded model call (``scripts.fill_package``) for thumbnail, titles,
    description and effort, merged into the saved script. A packaging call
    never parks or fails a run whose script is saved: a worker that is away
    or a run out of time leaves the fields pending with the reason, written on
    the script, and a durable ``script_package`` job is queued so the fill
    resumes when the device is free instead of being swallowed. A cancel still
    stops the run."""
    try:
        out = _apply_package_fill(user, topic, candidate, idea_id, script)
    except (RemotePending, RunBudgetSpent) as exc:
        # The inline call cannot run right now; the durable job queued below
        # resumes it when a device is free. Never park the research run itself.
        error = ("the packaging call could not run before the run's deadline "
                 f"({getattr(exc, 'message', None) or 'worker not available'}); "
                 "thumbnail, titles and description are still pending")
        out = {"state": "pending", "error": error}
        try:
            patch_saved_script(idea_id, script, {"package_error": error})
        except Exception:  # noqa: BLE001 - the reason is already in the return
            pass
    if enqueue and out["state"] == "pending" and user.get("id"):
        try:
            from . import ideas

            with db.session() as conn:
                with conn.cursor() as cur:
                    ideas.enqueue_package_job(cur, idea_id, user.get("id") or "")
        except Exception:  # noqa: BLE001 - the inline attempt already recorded it
            pass
    return out


# The treatment is a large structured reply; measured on the 35B creative model
# it needs ~300 s, more than a script's remaining deadline. It gets its own
# bounded window so a saved script is never failed by a slow treatment.
TREATMENT_FILL_SECONDS = 360


def fill_treatment(user: dict, topic: dict, candidate: dict, idea_id: str | None,
                   script: dict, records: list[dict] | None = None,
                   creator: dict | None = None) -> dict:
    """The story treatment, generated inside the job, never on a manual page.

    Idempotent: an existing version is left alone, so a resumed run never
    regenerates completed work. A model failure is stored as an explicit
    fallback version (the book marks it as such), and a device that is away
    leaves the treatment absent with the reason — it never fails a saved
    script. The book's derived outline is the honest interim state.
    """
    from . import storytelling

    if not idea_id:
        return {"state": "none", "error": None}
    try:
        existing = storytelling.treatment_version(idea_id)
    except Exception:  # noqa: BLE001 - a treatment is never a blocker
        existing = None
    if existing:
        return {"state": "ready", "version": existing.get("version"),
                "fallback": existing.get("fallback"), "error": None}
    idea = {
        "id": idea_id,
        "title": candidate.get("title"),
        "concept": candidate.get("concept") or {},
        "script": script or {},
        "promise": candidate.get("promise"),
        "hook": (script or {}).get("hook") or candidate.get("hook"),
        "platform": candidate.get("platform") or "youtube_long",
        "audience": candidate.get("audience"),
        "angle": candidate.get("angle"),
        "claims": (script or {}).get("claims") or [],
    }
    try:
        # The treatment is a large structured reply (4-12 scenes, 3 title
        # directions). Measured on the 35B creative model it needs more than the
        # script's remaining deadline, so it gets its own bounded window: the
        # script is already saved, and a treatment that cannot run is pending,
        # never a failed script.
        from .ai import current_research_deadline, set_research_deadline

        previous = current_research_deadline()
        if previous is None or previous - time.time() < TREATMENT_FILL_SECONDS:
            set_research_deadline(time.time() + TREATMENT_FILL_SECONDS)
        try:
            treatment, meta = storytelling.generate_treatment(
                user, idea, records or [], creator)
        finally:
            set_research_deadline(previous)
    except (RemotePending, RunBudgetSpent, RunCancelled) as exc:
        return {"state": "pending", "error": (
            "the treatment call could not run before the run's deadline "
            f"({getattr(exc, 'message', None) or type(exc).__name__}); the "
            "production book uses the derived structure until it is generated")}
    except Exception as exc:  # noqa: BLE001 - recorded, never fatal
        return {"state": "pending",
                "error": f"the treatment call failed: {str(exc)[:200]}"}
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                saved = storytelling.save_treatment(
                    cur, idea_id, treatment, fallback=meta["fallback"],
                    source=meta["source"], model_error=meta["model_error"],
                    user_id=str(user.get("id") or ""))
    except Exception as exc:  # noqa: BLE001 - the book falls back to derived
        return {"state": "pending",
                "error": f"could not save the treatment: {str(exc)[:200]}"}
    return {"state": "ready", "version": saved.get("version"),
            "fallback": meta["fallback"], "error": None}


def _warm_model() -> None:
    """One tiny call so the first script does not pay cold-load latency.

    Best-effort: a warm-up failure never blocks research.
    """
    try:
        from .execution import is_remote

        if is_remote():
            return  # warming would enqueue a real job; the first stage pays it
        from .llm import get_llm

        get_llm().complete_json(
            "Warm-up.", "Reply with JSON.",
            {"type": "object", "properties": {"ok": {"type": "boolean"}},
             "required": ["ok"]},
            kind="warmup",
        )
    except Exception:
        pass


def _prewarm_ideation(user: dict, topic: dict, run_id: str, creator_future=None) -> str | None:
    """Ask the paired device to load the ideation model while retrieval runs.

    The run spends 20-45 s before its first model call; the 27B ideation
    model paid 6.9-10 s of load in front of the first idea because the 14B
    script model had evicted it (they do not fit together: measured,
    docs/model-benchmark-2026-12-03.md). Load only: the 27B MLX runner did
    not reuse a warmed prompt head (measured, same document), so sending the
    creator lines ahead would cost device time for nothing. Remote mode only;
    never an error. ``creator_future`` is accepted for callers that start it
    alongside; it is not waited on."""
    try:
        from .execution import is_remote

        if not settings.prewarm_models or not is_remote():
            return None
        from . import remote_inference

        return remote_inference.prewarm(
            user["id"], "topic_candidates",
            settings.creative_model or settings.script_model or None, run_id)
    except Exception:  # noqa: BLE001 - an optimisation only
        return None


def _start_run(topic_id: str, channel_id: str | None = None,
               mode: str = "daily") -> str:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO research_runs (topic_id, channel_id, mode, status, stage, detail) "
                "VALUES (%s, %s, %s, 'running', 'queued', 'Waiting for a worker…') RETURNING id",
                (topic_id, channel_id, mode),
            )
            return str(cur.fetchone()[0])


def _enqueue(run_id: str, topic_id: str, user_id: str | None,
             resume: bool = False, mode: str = "daily") -> str:
    """Use the existing Postgres job queue; no second queue system."""
    import uuid

    payload = {
        "run_id": run_id, "topic_id": topic_id,
        "user_id": user_id, "resume": resume, "mode": mode,
    }
    with db.session() as conn:
        with conn.cursor() as cur:
            # Versioned kind + deployment stamp: an older runner attached to
            # the same database can neither claim nor reap this job.
            from . import research_worker

            job_id = research_worker.enqueue(
                cur, research_worker.KIND_TOPIC, payload,
                f"research:{run_id}",
            )
            cur.execute(
                "UPDATE research_runs SET job_id = %s WHERE id = %s", (job_id, run_id)
            )
    return job_id


# --- skills: freshness-check and curiosity-check ---------------------------
# Deterministic gates, documented as versioned skills under skills/. Neither
# makes a second model call; both run on what the pipeline already has.

_VERSION_RE = re.compile(r"\bv(?:ersion)?\.?\s?(\d{1,3}(?:\.\d{1,3}){0,2})\b", re.IGNORECASE)


def _versions_in(text: str) -> list[tuple[int, ...]]:
    out = []
    for m in _VERSION_RE.finditer(text or ""):
        try:
            out.append(tuple(int(p) for p in m.group(1).split(".")))
        except ValueError:
            continue
    return out


def classify_freshness(records: list[dict]) -> dict:
    """skills/freshness-check: a version-drift signal, not a quality verdict.

    An old publish date proves nothing by itself — the mandate this follows
    says so explicitly. This only compares the software/tool version each
    record's own title+summary names against the newest version named
    anywhere else in this run's own pulled evidence. A record naming an
    older version than ones already seen in the same evidence set is tagged
    ``OUTDATED_IN_PART`` on the record itself (``record["freshness"]``) and
    counted, so the ideation prompt can be told "evidence N covers an older
    version than evidence M" instead of guessing from upload dates.
    """
    per_record: list[tuple[dict, list[tuple[int, ...]]]] = []
    all_versions: list[tuple[int, ...]] = []
    for r in records:
        text = f"{r.get('title', '')} {r.get('summary', '')}"
        vs = _versions_in(text)
        per_record.append((r, vs))
        all_versions.extend(vs)
    if len(all_versions) < 2:
        return {"label": "INSUFFICIENT_EVIDENCE", "current_version": None,
                "outdated_records": 0, "versioned_records": len(all_versions)}
    newest = max(all_versions)
    outdated = 0
    for r, vs in per_record:
        if vs and max(vs) < newest:
            r["freshness"] = "OUTDATED_IN_PART"
            outdated += 1
        elif vs:
            r["freshness"] = "STILL_VALID"
    versioned = sum(1 for _, vs in per_record if vs)
    if versioned == 0:
        label = "INSUFFICIENT_EVIDENCE"
    elif outdated >= max(1, versioned // 2):
        label = "OUTDATED_IN_CRITICAL_SECTIONS"
    elif outdated:
        label = "OUTDATED_IN_PART"
    else:
        label = "STILL_VALID"
    return {
        "label": label, "current_version": ".".join(str(p) for p in newest),
        "outdated_records": outdated, "versioned_records": versioned,
    }


def freshness_note(freshness: dict) -> str | None:
    """A short, honest line for the ideation prompt. None when there is
    nothing to say — never invents a freshness claim from thin evidence."""
    if not freshness or freshness.get("label") in (None, "INSUFFICIENT_EVIDENCE"):
        return None
    if freshness["label"] == "STILL_VALID":
        return None  # nothing distinctive to flag; stay silent rather than pad the prompt
    return (
        f"Evidence freshness ({freshness['label']}): {freshness['outdated_records']} of "
        f"{freshness['versioned_records']} versioned source(s) name an older version than "
        f"the newest one seen ({freshness['current_version']}). If a real, meaningful gap "
        f"exists between what they show and the current version, that is a legitimate "
        f"angle — but only when the evidence actually supports it."
    )


_SENSATIONAL_ONLY = re.compile(
    r"^\s*(?:i tried|you won.?t believe|nobody tells you|this changes everything|"
    r"the truth about|what (?:they|nobody) (?:don.?t|won.?t) tell you)\b",
    re.IGNORECASE,
)


_PERSONAL_OPENER = re.compile(r"^\s*i tried\b", re.IGNORECASE)


def _order_strongest(candidates: list[dict], records: list[dict],
                     prior: list | None, topic_name: str | None,
                     creator: dict | None = None) -> list[dict]:
    """``candidates`` in premise-tournament order, best first.

    Scores audience relevance, curiosity, originality, feasibility and
    evidence. On any error, or when fewer than two can be compared, the
    list is returned unchanged and unannotated.
    """
    if len(candidates) < 2:
        return list(candidates)
    try:
        order = creative.rank_premises(
            candidates, ideation_evidence(records), prior or [], topic_name,
            creator=creator)
    except Exception:  # noqa: BLE001 - ranking only reorders; gates already ran
        return list(candidates)
    if len(order) != len(candidates):
        return list(candidates)
    ranked = []
    for entry in order:
        candidate = candidates[entry["index"]]
        candidate["premise_rank"] = {
            "rank": entry["rank"], "score": entry["score"],
            "verdict": entry["verdict"], "duplicate_of": entry["duplicate_of"],
            "reasons": {k: v.get("reasons", [])[:2] for k, v in entry["scores"].items()},
        }
        ranked.append(candidate)
    return ranked


def _rank_qualified(qualified: list[dict], records: list[dict], prior: list | None,
                    topic_name: str | None, lead: bool,
                    creator: dict | None = None) -> list[dict]:
    """Qualified concepts, strongest premise first, so the script stage writes
    that complete idea before any other.

    ``lead`` keeps an idea already on screen in the list. It does not pin a
    weaker premise ahead of the tournament winner. Never drops a concept; on
    any error the order is unchanged.
    """
    ordered = _order_strongest(qualified, records, prior, topic_name, creator)
    if lead and qualified and ordered and all(c not in ordered for c in qualified[:1]):
        ordered = [qualified[0], *ordered]
    return ordered if len(ordered) == len(qualified) else list(qualified)


def _early_first(qualified: list[dict], early: dict | None) -> list[dict]:
    """``qualified`` with the early-published idea first (added if the finished
    reply did not contain it, e.g. a later part failed validation)."""
    if not early or not early.get("candidate"):
        return qualified
    fp = early.get("fingerprint")

    def key(c: dict) -> str:
        return scripts.idea_fingerprint(early.get("topic_id"), c.get("title", ""),
                                        c.get("angle", ""))
    same = [c for c in qualified if key(c) == fp]
    rest = [c for c in qualified if key(c) != fp]
    return (same[:1] or [early["candidate"]]) + rest


def kickoff_early_script(user: dict, topic: dict, early: dict, records: list[dict],
                         *, creator: dict | None, run_id: str,
                         counters: dict) -> bool:
    """Start the first qualified idea's script as soon as ideation returns.

    Ideation and scripting share one local GPU, so this never runs *during*
    the streaming generate call. It starts immediately after that call so the
    first script overlaps gate/critique bookkeeping and later round trips.
    Returns True when a background continuation was started.
    """
    if not early or not early.get("idea_id") or not early.get("candidate"):
        return False
    if settings.creative_critique:
        return False  # critique is part of gating for the early concept
    if early.get("candidate", {}).get("rescued"):
        return False
    idea_id = str(early["idea_id"])
    if idea_id in set(ideas.continuing_ids()):
        return False
    row = ideas.get_idea(idea_id) or {}
    if row.get("script_state") in ("ready", "failed"):
        return False
    continue_scripts(
        user, topic,
        [{"index": 0, "idea_id": idea_id, "candidate": early["candidate"],
          "plan": None, "partial": None}],
        records, creator=creator, run_id=run_id, background=True,
    )
    counters["early_script_started"] = True
    counters["early_script_idea_id"] = idea_id
    return True


def await_early_script(idea_id: str, *, timeout: float = 420.0,
                       poll: float = 1.0) -> str | None:
    """Block until the early script leaves ``generating``, or timeout.

    Returns the final ``script_state`` (``ready`` / ``failed`` / ``generating``).
    """
    deadline = time.monotonic() + max(1.0, float(timeout))
    state = "generating"
    while time.monotonic() < deadline:
        row = ideas.get_idea(idea_id) or {}
        state = row.get("script_state") or "generating"
        if state in ("ready", "failed", "none"):
            return state
        time.sleep(max(0.2, float(poll)))
    return state


def _visible_indexes(qualified: list[dict], develop_ids: set, script_budget: int) -> list[int]:
    """Which ranked concepts become creator-facing rows.

    Top-N: every qualified concept is offered (up to ``VISIBLE_CONCEPT_TARGET``),
    so the creator chooses between genuinely differentiated directions instead of
    receiving one. The script budget is assigned separately to the strongest
    developable concept; the others stay visible without a script. Quick stays
    concept-level at ``TARGET_CANDIDATES``.
    """
    if script_budget > 0:
        return list(range(min(VISIBLE_CONCEPT_TARGET, len(qualified))))
    return list(range(min(TARGET_CANDIDATES, len(qualified))))


def _early_idea_reader(run_id, topic_id, user, channel_id, topic, records, signals,
                       creator, prior, preferences, evidence_limit, mode, cache,
                       counters, signal_ids, gap_trace, started, progress,
                       saved_ids: list):
    """A partial-output reader for the ideation call: the first concept that
    passes every gate is saved and shown while the model is still writing the
    others (measured 2026-12-03: the first of three concepts is complete ~15 s
    into a ~50 s reply on the 27B). Once per run; skipped when the optional
    model critique is on (it is part of the gating) or on a resumed run that
    already published one. The finished reply is gated as before."""
    state = {"seen": 0, "done": bool(cache.get("early_idea"))}
    if settings.creative_critique:
        state["done"] = True
    item_schema = CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]["items"]
    script_budget = min(mode_script_limit(mode, settings.script_limit), MAX_SCRIPTS_PER_RUN)

    def read(kind: str, text: str) -> None:
        if state["done"] or kind != "topic_candidates":
            return
        objects = partial_candidates(text)
        if len(objects) <= state["seen"]:
            return
        state["seen"] = len(objects)
        import jsonschema

        valid = []
        for obj in objects:
            try:
                jsonschema.validate(obj, item_schema)
            except jsonschema.ValidationError:
                break  # the gates read a prefix of the reply
            valid.append(obj)
        labelled = ideation_evidence(records, min(evidence_limit, CREATIVE_EVIDENCE_LIMIT))
        chosen = early_qualified(shape_candidates(valid, labelled), records, signals,
                                 creator, prior, preferences, topic)
        if chosen is None:
            return
        state["done"] = True
        script_state = "generating" if script_budget > 0 else "none"
        with db.session() as conn:
            with conn.cursor() as cur:
                idea_id, created = ideas.save_concept(
                    cur, topic_id=topic_id, run_id=run_id, candidate=chosen,
                    editorial=chosen.get("editorial") or {},
                    rules_applied=chosen.get("rules_applied") or [],
                    creator=creator, owner_id=user["id"], channel_id=channel_id,
                    demand_signal_ids=signal_ids, gaps=gap_trace,
                    script_state=script_state,
                )
                if idea_id and not created:
                    owner = ideas.concept_run_id(cur, idea_id)
                    if owner and str(owner) != str(run_id):
                        counters["ideas_reused"] = int(counters.get("ideas_reused") or 0) + 1
                        idea_id = None
        if not idea_id:
            return
        fingerprint = scripts.idea_fingerprint(
            topic_id, chosen.get("title", ""), chosen.get("angle", ""))
        cache["early_idea"] = {"idea_id": idea_id, "fingerprint": fingerprint,
                               "topic_id": topic_id, "candidate": chosen}
        rows = {"0": {"idea_id": idea_id, "title": chosen.get("title"),
                      "script_state": script_state, "words": 0, "error": None}}
        cache["idea_rows"] = rows
        if idea_id not in saved_ids:
            saved_ids.append(idea_id)
        cache["idea_ids"] = saved_ids
        counters["first_idea_seconds"] = round(time.monotonic() - started, 2)
        counters["first_idea_early"] = True
        _publish_ideas(run_id, counters, rows, persist=False)
        counters["first_visible_idea_seconds"] = round(
            time.monotonic() - started, 2)
        progress("ideate", f"First idea ready while the others are written: "
                           f"{(chosen.get('title') or '')[:80]}",
                 counters=counters, result=cache, ideas_count=1)
    return read


def curiosity_gate(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """skills/curiosity-check: reject curiosity manufactured by phrasing alone.

    - An "I tried…" opener on an experiment nobody has run is an invented
      personal experience: rejected unless the concept says the creator
      supplied or verified it.
    - Any other sensational opener survives only if what follows still names
      a concrete subject (a tool, feature, document, institution).

    A number or a question mark is never accepted as substance. Keeps
    everything else untouched; never rewrites a title. Returns (kept,
    rejected) with a ``rejection_reason`` on each rejected item.
    """
    kept, rejected = [], []
    for c in candidates:
        title = (c.get("title") or "").strip()
        angle = (c.get("angle") or "").strip()
        opener = _SENSATIONAL_ONLY.match(title) or _SENSATIONAL_ONLY.match(angle)
        reason = None
        if opener:
            concept = c.get("concept") if isinstance(c.get("concept"), dict) else {}
            status = concept.get("experiment_status") or c.get("experiment_status")
            remainder = _SENSATIONAL_ONLY.sub("", title).strip()
            if (_PERSONAL_OPENER.match(title)
                    and status not in creative.OUTCOME_SUPPORTED):
                reason = "invented_personal_experience"
            elif not creative.names_subject(remainder):
                reason = "sensational_without_substance"
        if reason:
            c = dict(c)
            c["rejection_reason"] = reason
            rejected.append(c)
        else:
            kept.append(c)
    return kept, rejected


def execute_topic_run(run_id: str, topic_id: str, user: dict,
                      resume: bool = False, job_id: str | None = None,
                      mode: str | None = None) -> dict:
    """Bounded, checkpointed research execution. Safe to interrupt and resume.

    Completed stages are skipped on resume, evidence is reused from storage
    rather than fetched again, and each finished script is persisted before the
    next one starts. Counters report completed operations only.
    """
    topic = get_topic(topic_id)
    if topic is None:
        raise ValueError("topic not found")
    run = _run_row(run_id)
    if run is None:
        raise ValueError("run not found")
    # An interrupted/cancelled run must never be silently re-executed by an
    # orphaned queued job. A deliberate resume flips the status back to running
    # first, so it is unaffected.
    if run.get("status") in ("interrupted", "cancelled"):
        raise ValueError(
            f"this run is {run['status']} and will not run again; "
            "resume it deliberately or start a new one"
        )
    if run.get("status") == "waiting":
        # A parked run picked up again by its re-queued job is running again.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = 'running', "
                    "delivered_at = NULL WHERE id = %s AND status = 'waiting'", (run_id,),
                )
    # Record the execution mode actually used for this run; it explains whether
    # a fallback was a model failure or a worker being offline.
    from .execution import is_remote
    from .execution import mode as execution_mode

    audit(user["id"], "research.execution_mode", "research_run", run_id,
          {"mode": execution_mode(), "remote": is_remote()})
    admitted_at = time.time()  # wall clock: comparable to created_at across processes
    counters = dict(run.get("counters") or {})
    cache = dict(run.get("result") or {})
    checkpoints = list(run.get("checkpoints") or [])
    mode = mode or run.get("mode") or "daily"
    # Time accounting across segments (Agent A, scheduler). A run may park
    # (its model call waits for a busy or absent computer) and resume many
    # times. Active time accumulates: `started` is offset by the earlier
    # segments' active seconds, so every `time.monotonic() - started` below is
    # the run's total active time. Queued time (admission wait plus parked
    # time) is reported separately and never counted against the budget.
    prior_active = max(0.0, float(counters.get("active_seconds") or 0.0))
    started = time.monotonic() - prior_active
    created_epoch = run["created_at"].timestamp() if run.get("created_at") else None
    # The bounded mission lifetime is measured from the run's own creation and
    # persisted, so a restart or an automatic resume cannot extend it.
    counters.setdefault("started_epoch", created_epoch or admitted_at)
    parked_at = counters.pop("parked_at", None)
    parked_for = max(0.0, admitted_at - float(parked_at)) if parked_at else 0.0
    if parked_for:
        counters["parked_seconds"] = round(
            float(counters.get("parked_seconds") or 0.0) + parked_for, 2)
        counters["parks"] = int(counters.get("parks") or 0) + 1
    if created_epoch is not None and not prior_active and "admission_seconds" not in counters:
        counters["admission_seconds"] = round(max(0.0, admitted_at - created_epoch), 2)
    # The parent deadline is fixed at admission and never reset by an automatic
    # retry: it is persisted on the run, so a requeued job resumes with the time
    # it had left, not a fresh ceiling. A deliberate user resume clears it (see
    # resume_topic_run). The base deadline and the queue credit are persisted
    # apart, so the credit cap (ai.QUEUE_CREDIT_CAP_SECONDS) holds across parks
    # and parked time is credited exactly once.
    budget_seconds = run_budget_for_mode(mode)
    if counters.get("deadline_base_epoch"):
        deadline_epoch = float(counters["deadline_base_epoch"])
        prior_credit = max(0.0, float(counters.get("queue_credit_seconds") or 0.0))
    else:
        # Runs admitted before the base was persisted: their stored deadline
        # already includes the earlier credit.
        deadline_epoch = counters.get("deadline_epoch") or (admitted_at + budget_seconds)
        prior_credit = 0.0
        counters.pop("queue_credit_seconds", None)
    from .ai import QUEUE_CREDIT_CAP_SECONDS

    start_credit = min(QUEUE_CREDIT_CAP_SECONDS, prior_credit + parked_for)
    counters["budget_seconds"] = budget_seconds
    counters["deadline_base_epoch"] = deadline_epoch
    counters["deadline_epoch"] = deadline_epoch + start_credit
    if start_credit:
        counters["queue_credit_seconds"] = round(start_credit, 1)
    queued_seconds = (max(0.0, admitted_at - created_epoch - prior_active)
                      if created_epoch is not None else None)
    ai_fallback = bool(cache.get("ai_fallback"))
    failures: list = list(cache.get("script_failures") or [])
    saved_ids: list = list(cache.get("idea_ids") or [])
    clusters: list = []
    lifecycle: dict = {}

    def progress(stage, detail, **kw):
        # The live countdown shows the credited deadline; persisting it also
        # carries the credit across an automatic park/resume.
        credit = queue_credit()
        if credit:
            counters["queue_credit_seconds"] = round(credit, 1)
            counters["deadline_epoch"] = deadline_epoch + credit
        # Where the wall clock went, in the brief's categories. Honest
        # accounting: a busy computer shows up as queue + parked, never as a
        # spent generation budget.
        stages = counters.get("stage_seconds") or {}
        counters["time_breakdown"] = {
            "admission": counters.get("admission_seconds"),
            "queue": round(credit, 1),
            "parked": counters.get("parked_seconds"),
            "retrieval": round(sum(
                float(stages.get(k) or 0.0)
                for k in ("retrieve", "demand", "gap", "cluster")), 1),
            "inference": round(sum(
                float(stages.get(k) or 0.0)
                for k in ("plan", "qualify", "ideate", "angle", "gate",
                          "script", "validate")), 1),
        }
        _persist_credit(run_id)
        _progress(run_id, stage=stage, detail=detail, job_id=job_id, **kw)

    def timed(name: str, since: float) -> None:
        # Every stage reports its own wall time (seconds, this process).
        counters.setdefault("stage_seconds", {})[name] = round(
            time.monotonic() - since, 2)

    creator_memo: dict = {}

    def creator_ctx() -> dict | None:
        # Read once per run (it was re-read at ideation, critique, the gate
        # and before every script: ~10 round trips each time).
        if "value" not in creator_memo:
            creator_memo["value"] = _creator_context(user, run.get("channel_id"))
        return creator_memo["value"]

    # A remote inference wait can outlast the research lease; heartbeat it.
    from .ai import (queue_credit, reset_queue_credit, set_research_deadline,
                     set_research_run_id, set_wait_callback)

    reset_queue_credit(start_credit)
    # The call this run parked on is answered from its job when asked again.
    from .remote_inference import set_resume_job

    set_resume_job(counters.pop("parked_job_id", None))
    set_wait_callback(_wait_heartbeat(job_id, str(run_id)))
    # Scripts are saved before their package fill call (see fill_saved_package).
    package_token = scripts.set_package_deferred(True)
    set_research_run_id(str(run_id))
    # Every inference call in this run is bounded by the remaining wall clock.
    set_research_deadline(deadline_epoch)
    # Work that needs nothing from retrieval starts with it instead of after
    # it (measured 2026-12-03, run e8fe7bf2: demand searches 5.5 s and the
    # ideation context reads 2.9 s ran after a 16 s retrieval, and the
    # device loaded the ideation model for 7.7 s inside the ideation call).
    prestart_pool = ThreadPoolExecutor(max_workers=7, thread_name_prefix="run-prestart")
    prestart: dict = {}

    try:
        # A run cancelled or paused while it was parked must stop before doing
        # more work — checked once per stage boundary from here on, not just
        # here and inside the script loop as before.
        _check_control(run_id, deadline_epoch)
        if "plan" not in checkpoints:
            stage_started = time.monotonic()
            progress("plan", f"Planning research for {topic['name']}…",
                     counters=counters, checkpoint="plan")
            timed("plan", stage_started)
            checkpoints.append("plan")
            _check_control(run_id, deadline_epoch)

        if "retrieve" in checkpoints:
            records = restore_pack(topic, _stored_records(topic_id),
                                   cache.get("evidence_fps"))
            counters.update(_counts(records))
            progress("retrieve",
                     f"Resuming from checkpoint: {len(records)} stored record(s)",
                     counters=counters)
        else:
            progress("retrieve", "Fetching permitted sources…", counters=counters)
            stage_started = time.monotonic()
            topic = {
                **topic,
                "channel_id": run.get("channel_id") or topic.get("channel_id"),
                "_run_id": str(run_id),
            }
            if "demand" not in checkpoints:
                # Audience questions need only the topic name. The result is
                # discarded below when retrieval shows YouTube failing.
                prestart["demand"] = prestart_pool.submit(_demand_signals, topic)
        if "ideate" not in checkpoints:
            channel_now = run.get("channel_id")
            prestart["prior"] = prestart_pool.submit(_existing_concepts, user, channel_now)
            prestart["creator"] = prestart_pool.submit(creator_ctx)
            prestart["prefs"] = prestart_pool.submit(_creator_preferences, user["id"])
            if not isinstance(cache.get("steer_ctx"), dict):
                prestart["rejected"] = prestart_pool.submit(_rejected_ideas, user, channel_now)
                prestart["extras"] = prestart_pool.submit(_run_extras, run_id)
            if not job_id or not _resources_blocked("ideate", _stage_model("ideate")):
                # Loading the ideation model is the run's first expensive act;
                # on a loaded or battery-powered machine a durable run waits for
                # the stage gate below instead of pre-loading anyway. An
                # interactive call has a person waiting, so it pre-warms.
                prestart["warm"] = prestart_pool.submit(
                    _prewarm_ideation, user, topic, str(run_id), prestart["creator"])
        if "retrieve" not in checkpoints:
            _check_stage("retrieve", deadline_epoch, budget_seconds, counters)
            plan = source_plan(
                topic, _channel_persona(user, run.get("channel_id")),
                _channel_references(run.get("channel_id")),
            )
            records, fetched = collect_evidence(
                topic, plan, deadline=max(0.0, deadline_epoch - time.time()),
                user_id=user["id"],
            )
            # Merged, not replaced: the persisted deadline and budget must
            # survive retrieval, or a resumed run would get a fresh ceiling.
            counters.update(fetched)
            # Surface SocialCrawl credit spend in run counters for the live timeline.
            try:
                used, n = _one_trip(
                    "SELECT COALESCE(SUM(credits_used),0)::int, COUNT(*)::int "
                    "FROM socialcrawl_requests WHERE research_run_id=%s AND status='ok'",
                    (str(run_id),), fetch="one",
                )
                if n:
                    counters["socialcrawl_credits_used"] = used
                    counters["socialcrawl_requests"] = n
            except Exception:
                pass
            _store_run_plan(run_id, plan["sources"])
            record_usage(counters)
            if not records:
                # Live sources gave nothing (a used-up quota, a rate limit, an
                # outage). Recent public evidence already gathered for this
                # subject still supports ideas; it is labelled as reused.
                reason = no_evidence_reason(plan, counters)
                # (Agent C) topic= so reuse keeps only records relevant to the
                # topic's name AND keywords; each is marked reused and dated.
                reused = recent_evidence(topic_id, topic["name"], user["id"], topic=topic)
                if not reused:
                    # Nothing to write from. Stop now with the real cause per
                    # source instead of running eight empty stages for ~100 s
                    # and reporting "partially completed, 0 ideas".
                    raise NoEvidence(reason)
                records = restore_pack(topic, reused, None)
                counters.update(_counts(records))
                counters["evidence_reused"] = len(records)
                counters["evidence_reused_days"] = EVIDENCE_REUSE_DAYS
                progress("retrieve",
                         f"Live sources returned nothing today; using {len(records)} "
                         f"record(s) gathered in the last {EVIDENCE_REUSE_DAYS} days",
                         counters=counters)
            with db.session() as conn:
                with conn.cursor() as cur:
                    counters["stored"] = store_evidence(cur, topic_id, records)
                    _persist_discovered(cur, topic_id, records,
                                       run.get("channel_id"), counters, topic)
            timed("retrieve", stage_started)
            progress(
                "verify",
                f"{counters['evidence']} record(s) from "
                f"{len(counters['providers'])} provider(s); "
                f"{counters['duplicates_removed']} duplicate(s) removed",
                counters=counters, checkpoint="retrieve",
            )
            checkpoints.append("retrieve")
            _check_control(run_id, deadline_epoch)

        if "demand" not in checkpoints:
            progress("demand", "Looking for audience questions and problems…",
                     counters=counters)
            stage_started = time.monotonic()
            # The questions come from YouTube search. When YouTube already
            # failed this run (a spent quota answers 403 in milliseconds, a
            # timeout takes 10 s each), or the run is on reused evidence,
            # asking again only spends the run's time.
            demand_skip = followup_skip_reason(counters, ["youtube"])
            counters["demand_search_skipped"] = demand_skip
            early = prestart.pop("demand", None)
            if demand_skip:
                searched = []
                if early is not None:
                    early.cancel()  # YouTube failed this run: its answer is not used
            elif early is not None:
                try:
                    searched = early.result(timeout=DEMAND_BUDGET_SECONDS + 2) or []
                except Exception:  # noqa: BLE001 - late or failed: no signals from it
                    searched = []
            else:
                searched = _demand_signals(topic)
            # Every permitted audience lane (retrieved titles, YouTube comment
            # questions, Reddit/Quora when configured, GitHub issues for
            # software topics), bounded so it cannot hold the critical path.
            try:
                found = demand.discover(topic, records, budget_seconds=DISCOVER_BUDGET_SECONDS,
                                        allow_youtube=not demand_skip)
            except Exception:  # noqa: BLE001 - discovery is additive, never fatal
                found = {"signals": demand.extract(records), "sources": []}
            counters["demand_sources"] = found.get("sources") or []
            signals = list(searched) + [
                s for s in (found.get("signals") or [])
                if s.get("classification") != "INSUFFICIENT_EVIDENCE"
            ]
            # Deduplicate across the topic scan and the question-shaped queries.
            unique = {}
            for signal in signals:
                unique.setdefault(signal["fingerprint"], signal)
            signals = list(unique.values())
            signal_ids = _store_signals(topic_id, run.get("channel_id"), signals)
            try:
                # What competitors already cover vs the audience questions no
                # retrieved title answers (title-level check, labelled as such).
                counters["coverage"] = gaps.coverage_gaps(topic, records, signals)
            except Exception:  # noqa: BLE001
                pass
            timed("demand", stage_started)
            counters["demand_observed"] = sum(
                1 for s in signals if s["classification"] == "OBSERVED_DEMAND"
            )
            counters["demand_indirect"] = sum(
                1 for s in signals
                if s["classification"] == "INDIRECT_DEMAND_SIGNAL"
            )
            cache["signal_ids"] = signal_ids
            progress(
                "demand",
                f"{counters['demand_observed']} observed demand signal(s), "
                f"{counters['demand_indirect']} indirect",
                counters=counters, checkpoint="demand", result=cache,
            )
            checkpoints.append("demand")
            _check_control(run_id, deadline_epoch)
        else:
            signal_ids = cache.get("signal_ids") or []

        if "cluster" not in checkpoints:
            progress("cluster", "Finding related subjects…", counters=counters)
            stage_started = time.monotonic()
            clusters = cluster_records(records)
            counters.setdefault("stage_seconds", {})["cluster"] = round(
                time.monotonic() - stage_started, 2
            )
            counters["clusters"] = len(clusters)
            cache["clusters"] = clusters
            progress("cluster", f"{len(clusters)} related subject cluster(s)",
                     counters=counters, checkpoint="cluster", result=cache)
            checkpoints.append("cluster")
            _check_control(run_id, deadline_epoch)
        else:
            clusters = cache.get("clusters") or []

        if "gap" not in checkpoints:
            if not stage_fits("gap", deadline_epoch, budget_seconds):
                cache["gap_trace"] = [{"skipped": "stage ceiling: not enough "
                                      "time left for follow-ups before ideation"}]
                progress("gap", "Skipped follow-ups to protect the ten-minute ceiling",
                         counters=counters, checkpoint="gap", result=cache)
                checkpoints.append("gap")
                gap_trace = cache["gap_trace"]
            else:
                progress("gap", "Asking targeted follow-up questions…",
                         counters=counters)
                stage_started = time.monotonic()
                records, gap_trace = _bounded_gap(
                    topic, records, clusters, run_id, user, run.get("channel_id"),
                    counters,
                )
                counters["gap_skipped"] = next(
                    (r["skipped"] for r in gap_trace if r.get("skipped")), None)
                counters["gap_rounds"] = sum(
                    1 for r in gap_trace if not r.get("skipped"))
                counters["gap_added"] = sum(r.get("added", 0) for r in gap_trace)
                cache["gap_trace"] = gap_trace
                if counters["gap_added"]:
                    with db.session() as conn:
                        with conn.cursor() as cur:
                            store_evidence(cur, topic_id, records)
                records = rank_evidence(topic, records)
                cache["evidence_fps"] = [r["fingerprint"] for r in records[:PACK_SIZE]]
                counters.update(_counts(records))
                counters["coverage"] = connectors.coverage(records)
                freshness = classify_freshness(records)
                counters["freshness"] = freshness
                cache["freshness"] = freshness
                timed("gap", stage_started)
                progress(
                    "gap",
                    (f"Follow-up searches skipped: {counters['gap_skipped']}"
                     if counters["gap_skipped"] else
                     f"{counters['gap_rounds']} follow-up round(s), "
                     f"{counters['gap_added']} new record(s)"),
                    counters=counters, checkpoint="gap", result=cache,
                )
                checkpoints.append("gap")
                _check_control(run_id, deadline_epoch)
        else:
            gap_trace = cache.get("gap_trace") or []

        if "qualify" not in checkpoints:
            progress("qualify", "Qualifying opportunities…", counters=counters)
            stage_started = time.monotonic()
            lifecycle = qualify(topic_id)
            timed("qualify", stage_started)
            cache["lifecycle"] = lifecycle
            progress("qualify", f"Lifecycle: {lifecycle.get('lifecycle')}",
                     counters=counters, checkpoint="qualify", result=cache)
            checkpoints.append("qualify")
            _check_control(run_id, deadline_epoch)
        else:
            lifecycle = cache.get("lifecycle") or {}

        candidates = list(cache.get("candidates") or [])
        if "ideate" not in checkpoints:
            _check_resources("ideate", job_id)
            _check_stage("ideate", deadline_epoch, budget_seconds, counters)
            progress("ideate", "Asking the model for original angles…", counters=counters)
            stage_started = time.monotonic()
            # Explicit avoid/steer context: what the channel already has, what
            # the creator rejected and why, and any "research more" feedback.
            # These reads are independent: they run side by side (each is a
            # few round trips to the managed database; in a row they were
            # ~25 round trips before the model was even asked).
            channel = run.get("channel_id")
            steer = cache.get("steer_ctx")
            # Started with retrieval (``prestart``) when this process ran it;
            # the demand signals are read now, after they were stored.
            with ThreadPoolExecutor(max_workers=6) as pool:
                f_prior = prestart.get("prior") or pool.submit(_existing_concepts, user, channel)
                f_creator = prestart.get("creator") or pool.submit(creator_ctx)
                f_signals = pool.submit(_signals_for, topic_id, channel)
                f_prefs = prestart.get("prefs") or pool.submit(_creator_preferences, user["id"])
                f_rejected = f_extras = None
                if not isinstance(steer, dict):
                    f_rejected = prestart.get("rejected") or pool.submit(
                        _rejected_ideas, user, channel)
                    f_extras = prestart.get("extras") or pool.submit(_run_extras, run_id)
                prior = f_prior.result()
                creator_now = f_creator.result()
                run_signals = f_signals.result()
                preferences = f_prefs.result()
                rejected_now = f_rejected.result() if f_rejected else None
                extras = f_extras.result() if f_extras else None
            existing_titles = [p["title"] for p in prior]
            # Built once and checkpointed: a run that parks for a local worker
            # must resume with the identical prompt so the same inference job
            # is reused, even if another run saved ideas in the meantime.
            if not isinstance(steer, dict):
                live = _take_instructions(run_id, cache)
                if channel:
                    try:
                        from . import creative_memory
                        block = creative_memory.memory_prompt_block(
                            channel, purpose="ideation",
                            topic=str(topic_id), limit=5)
                        if block:
                            live = [block, *live][:10]
                    except Exception:  # noqa: BLE001 - steer still works
                        pass
                steer = build_steer(
                    existing_titles,
                    rejected_now or [],
                    (extras or {}).get("feedback"),
                    freshness_note=freshness_note(cache.get("freshness") or {}),
                    live_instructions=live,
                    topic_name=topic.get("name"),
                )
                if prior:
                    # A new run on a channel with ideas must take a different
                    # direction, not reword one: avoid earlier premises and
                    # demonstrations, use evidence and lenses not used yet.
                    try:
                        steer["research_again"] = creative.research_again_steer(
                            prior, rejected_now or [], ideation_evidence(records),
                            topic["name"])
                    except Exception:  # noqa: BLE001 - the plain steer still applies
                        pass
                cache["steer_ctx"] = steer
                cache["prior_ctx"] = prior[:100]
                progress("ideate", "Asking the model for original angles…",
                         counters=counters, result=cache)
            prior = cache.get("prior_ctx") or prior
            counters.setdefault("stage_seconds", {})["ideate_context"] = round(
                time.monotonic() - stage_started, 2)
            evidence_limit = _mode_evidence_limit(mode, settings.research_evidence_limit)
            early_reader = _early_idea_reader(
                run_id, topic_id, user, run.get("channel_id"), topic, records,
                run_signals, creator_now, prior, preferences, evidence_limit,
                mode, cache, counters, signal_ids, gap_trace, started, progress,
                saved_ids)
            from .ai import reset_partial_callback, set_partial_callback

            partial_token = set_partial_callback(early_reader)
            try:
                remaining = _effective(deadline_epoch) - time.time()
                outcome = ideate(
                    user, topic, records, creator=creator_now,
                    signals=run_signals,
                    prior=prior, steer=steer,
                    preferences=preferences,
                    evidence_limit=evidence_limit,
                    remaining_seconds=remaining,
                    tournament=premise_tournament_allowed(mode, remaining),
                    compact=(normalise_mode(mode) == "quick"
                             or _research_worker().in_background()),
                )
            finally:
                reset_partial_callback(partial_token)
            # First script starts as soon as ideation returns — not after every
            # remaining concept is gated. Overlaps with critique/gate DB work;
            # never overlaps the ideation GPU call (shared local device).
            if kickoff_early_script(
                    user, topic, cache.get("early_idea") or {}, records,
                    creator=creator_now, run_id=run_id, counters=counters):
                progress(
                    "script",
                    "First script started while remaining concepts are gated",
                    counters=counters, result=cache)
            ai_fallback = ai_fallback or outcome["fallback"]
            # skills/curiosity-check: reject curiosity manufactured only by
            # sensational phrasing, before these candidates consume any more
            # of the run's script budget.
            candidates, sensational = curiosity_gate(outcome["candidates"])
            stats = outcome["stats"]
            counters["generated"] = stats["generated"]
            counters["ideation_rounds"] = stats["rounds"]
            counters["rejected_generic"] = stats["rejected_generic"]
            counters["rejected_duplicate"] = stats["rejected_duplicate"]
            counters["rejected_already_covered"] = stats["rejected_already_covered"]
            counters["rejected_gates"] = stats["rejected_gates"]
            counters["rejected_sensational"] = len(sensational)
            counters["rescued"] = stats.get("rescued") or 0
            counters["recovery_rounds"] = stats.get("recovery_rounds") or 0
            counters["tournament_premises"] = stats.get("tournament_premises") or 0
            counters["tournament_winners"] = stats.get("tournament_winners") or 0
            counters["candidates"] = len(candidates)
            counters.setdefault("stage_seconds", {})["ideate"] = round(
                time.monotonic() - stage_started, 2
            )
            cache["steer"] = {
                "prior_titles": len(steer["existing_titles"]),
                "rejected_concepts": len(steer["rejected"]),
                "feedback": steer["feedback"], "note": steer["note"],
                "more": steer["more"],
            }
            cache["candidates"] = candidates
            cache["rejected"] = outcome["rejected"] + sensational
            cache["ai_fallback"] = ai_fallback
            rescued_n = counters.get("rescued") or 0
            progress(
                "ideate",
                (
                    f"{len(candidates)} concept(s) rescued after gates "
                    f"({len(outcome['rejected']) + len(sensational)} soft-gated)"
                    if rescued_n
                    else f"{len(candidates)} concept(s) passed every gate, "
                    f"{len(outcome['rejected']) + len(sensational)} rejected"
                ),
                counters=counters, checkpoint="ideate", result=cache,
            )
            checkpoints.append("ideate")
            _check_control(run_id, deadline_epoch)

        # Optional model critique: one bounded pass over the shortlist. A model
        # criticism never overrides the deterministic gate; it only adds a
        # reason to reject. The deterministic critic already ran in ``ideate``.
        if "critique" not in checkpoints:
            critique_fallback = True
            stage_started = time.monotonic()
            if settings.creative_critique and candidates and records:
                progress("critique", "Checking each concept is filmable…",
                         counters=counters)
                criticisms, critique_fallback = creative.critique(
                    user, candidates, records, creator_ctx(),
                )
                by_index: dict[int, list[str]] = {}
                for item in criticisms:
                    by_index.setdefault(item["index"], []).append(item["defect"])
                for index, candidate in enumerate(candidates):
                    candidate["creative_defects"] = creative.merge_defects(
                        candidate, by_index.get(index, []), records
                    )
                    block = dict(candidate.get("creative") or {})
                    block.update({
                        "defects": candidate["creative_defects"],
                        "critique_fallback": critique_fallback,
                        "critique_source": "model" if criticisms else "deterministic",
                    })
                    candidate["creative"] = block
                    (candidate.setdefault("qualification", {}))["creative"] = block
            timed("critique", stage_started)
            counters["critique_fallback"] = critique_fallback
            cache["candidates"] = candidates
            progress("critique", "Concepts checked", counters=counters,
                     checkpoint="critique", result=cache)
            checkpoints.append("critique")
            _check_control(run_id, deadline_epoch)

        # Hard gates, then progressive delivery: each qualified concept is saved
        # now, before its script exists, so the creator sees it immediately.
        script_budget = min(mode_script_limit(mode, settings.script_limit),
                            MAX_SCRIPTS_PER_RUN)
        idea_rows: dict = dict(cache.get("idea_rows") or {})
        if "gate" not in checkpoints:
            stage_started = time.monotonic()
            qualified, late = split_qualified(candidates)
            # Keep the idea already on screen, then script the tournament
            # winner first even when it was not the first object written.
            qualified = _early_first(qualified, cache.get("early_idea"))
            creator = creator_ctx()
            qualified = _rank_qualified(
                qualified, records, cache.get("prior_ctx"), topic.get("name"),
                lead=bool((cache.get("early_idea") or {}).get("candidate")),
                creator=creator)
            rejected = list(cache.get("rejected") or []) + late
            counters["rejected_gates"] = counters.get("rejected_gates", 0) + len(late)
            counters["qualified"] = len(qualified)
            counters["rejected"] = len(rejected)
            # Every qualified concept is saved in ONE transaction (it was one
            # session per concept: BEGIN, INSERT, state UPDATE, COMMIT each).
            # Cream of the crop: only concepts that clear the development
            # threshold auto-proceed to script writing. Passing the score
            # cannot override hard gates (those already removed them).
            threshold = int(getattr(settings, "development_score_threshold", 85) or 85)
            # A rescued concept has already been vetted (no hard blocker, no
            # blocking defect) and is ranked with the rest; excluding it meant
            # a run whose only qualified concept was rescued saved nothing
            # (measured 2026-12-07: one winner, zero ideas).
            developable = [
                c for c in qualified
                if float((c.get("editorial") or {}).get("score") or 0) >= threshold
            ]
            if not developable and script_budget > 0 and qualified:
                # Honest fallback: one flagship only when something is at least
                # PROMISING (70), never a weak fill to hit a quota.
                top = qualified[0]
                if float((top.get("editorial") or {}).get("score") or 0) >= 70:
                    developable = [top]
                    counters["development_threshold_relaxed"] = True
            develop_ids = {id(c) for c in developable[:script_budget]}
            counters["development_threshold"] = threshold
            counters["developable"] = len(develop_ids)
            # Script-first: only the winner (script budget) becomes a
            # creator-facing video_idea with a script. Quick (budget 0) still
            # surfaces at most one concept-level idea so the creator can ask
            # for a script — never the whole private pool. Everything else
            # stays in creative_candidates.
            visible_indexes = _visible_indexes(qualified, develop_ids, script_budget)
            visible_ids = {id(qualified[i]) for i in visible_indexes}
            counters["private_concepts"] = max(0, len(qualified) - len(visible_indexes))
            with db.session() as conn:
                with conn.cursor() as cur:
                    for index in visible_indexes:
                        candidate = qualified[index]
                        state = "generating" if id(candidate) in develop_ids else "none"
                        idea_id, created = ideas.save_concept(
                            cur, topic_id=topic_id, run_id=run_id,
                            candidate=candidate,
                            editorial=candidate.get("editorial") or {},
                            rules_applied=candidate.get("rules_applied") or [],
                            creator=creator, owner_id=user["id"],
                            channel_id=run.get("channel_id"),
                            demand_signal_ids=signal_ids, gaps=gap_trace,
                            script_state=state,
                        )
                        if idea_id and not created:
                            owner = ideas.concept_run_id(cur, idea_id)
                            if owner and str(owner) != str(run_id):
                                # An earlier idea, including one the creator
                                # archived. Not a result of this run.
                                counters["ideas_reused"] = int(
                                    counters.get("ideas_reused") or 0) + 1
                                rejected.append({
                                    "title": candidate.get("title"),
                                    "gates": ["already_covered"],
                                    "stage": "dedupe",
                                })
                                idea_id = None
                        if idea_id:
                            idea_rows[str(index)] = {
                                "idea_id": idea_id, "title": candidate.get("title"),
                                "script_state": state, "words": 0, "error": None,
                            }
                            if idea_id not in saved_ids:
                                saved_ids.append(idea_id)
                    # Persist non-visible qualified concepts as internal
                    # candidates so recovery / admin can still inspect them.
                    private = [
                        c for c in qualified
                        if id(c) not in visible_ids or c.get("rescued")
                    ]
                    if private:
                        try:
                            persist_creative(topic_id, "concept", private,
                                             run_id=run_id)
                        except Exception:  # noqa: BLE001 - never fail the gate
                            pass
            cache["rejected"] = rejected
            cache["candidates"] = qualified
            cache["idea_rows"] = idea_rows
            cache["idea_ids"] = saved_ids
            _publish_ideas(run_id, counters, idea_rows, persist=False)
            timed("gate", stage_started)
            if qualified and "first_idea_seconds" not in counters:
                counters["first_idea_seconds"] = round(time.monotonic() - started, 2)
            # Visibility is the publish, not the save: the poll reads this row.
            if qualified and "first_visible_idea_seconds" not in counters:
                counters["first_visible_idea_seconds"] = round(
                    time.monotonic() - started, 2)
            if qualified and "batch_complete_seconds" not in counters:
                counters["batch_complete_seconds"] = round(
                    time.monotonic() - started, 2)
            progress(
                "gate",
                f"{len(qualified)} qualified and saved, {len(rejected)} rejected",
                counters=counters, checkpoint="gate", result=cache,
                ideas_count=len(idea_rows),
            )
            checkpoints.append("gate")
            _check_control(run_id, deadline_epoch)
        candidates = list(cache.get("candidates") or [])

        # Competing angles, only for concepts that qualified. Quick discovery
        # skips them: it is a concept-level pass. They are also skipped when the
        # remaining budget is needed for the first complete script.
        # Competing angles used to run here, for every concept, before the first
        # script: ~40 s each on the local model, so the first complete script
        # waited ~160 s and later scripts ran out of budget. Scripts do not read
        # them (they use the chosen angle and concept), so they now run after
        # the scripts, with whatever time is left — see the "angle" stage below.

        # Only cream-of-crop concepts marked generating at the gate get scripts.
        generating_indexes = [
            i for i in range(len(candidates))
            if (idea_rows.get(str(i)) or {}).get("script_state") == "generating"
        ]
        total = len(generating_indexes)
        if total:
            _check_resources("script", job_id)
        if settings.warm_model:
            _warm_model()
        plans = dict(cache.get("plans") or {})
        # Creator guidance added after ideation applies to the script stage.
        script_instructions = _take_instructions(run_id, cache)
        # Scripts this run will not finish itself; see continue_scripts.
        handoff: list[dict] = []

        def hand_off_from(first: int, partial: dict | None = None,
                          plan_now: dict | None = None) -> None:
            for later in generating_indexes:
                if later < first or f"script:{later}" in checkpoints:
                    continue
                later_candidate = candidates[later]
                later_row = idea_rows.get(str(later)) or {}
                if not later_row.get("idea_id"):
                    continue
                later_fp = scripts.idea_fingerprint(
                    topic_id, later_candidate.get("title", ""),
                    later_candidate.get("angle", ""))
                handoff.append({
                    "index": later, "idea_id": later_row["idea_id"],
                    "candidate": later_candidate,
                    "plan": plan_now if later == first and plan_now else plans.get(later_fp),
                    "partial": partial if later == first else None,
                })

        for slot, index in enumerate(generating_indexes, start=1):
            candidate = candidates[index]
            key = f"script:{index}"
            if key in checkpoints:
                continue
            # Cancel and pause stop here; the deadline is not a reason to
            # fail a script any more: it decides where the script is written.
            _check_control(run_id)
            row = idea_rows.get(str(index)) or {}
            if not row.get("idea_id"):
                progress(
                    "script",
                    f"Script {slot}/{total} skipped: the concept repeats "
                    "an idea this channel already has",
                    counters=counters, checkpoint=key, result=cache,
                    ideas_count=len(idea_rows),
                )
                checkpoints.append(key)
                continue
            if candidate.get("rescued"):
                # Soft-gated rescue: the idea is on the Ideas tab; script on demand.
                progress(
                    "script",
                    f"Saved concept {slot}/{total} without a script "
                    f"(open Complete script when ready): "
                    f"{candidate.get('title', '')[:80]}",
                    counters=counters, checkpoint=key, result=cache,
                    ideas_count=len(idea_rows),
                )
                checkpoints.append(key)
                continue
            fingerprint = scripts.idea_fingerprint(
                topic_id, candidate.get("title", ""), candidate.get("angle", "")
            )
            idea_id = row.get("idea_id")
            early_id = str(counters.get("early_script_idea_id") or "")
            if (counters.get("early_script_started") and idea_id
                    and str(idea_id) == early_id):
                # Already kicked off after ideation; wait instead of rewriting.
                progress("script",
                         f"Waiting on early script {slot}/{total}: "
                         f"{candidate.get('title', '')[:80]}",
                         counters=counters)
                stage_started = time.monotonic()
                remaining = max(30.0, _effective(deadline_epoch) - time.time())
                state = await_early_script(
                    str(idea_id), timeout=min(remaining, 480.0))
                counters.setdefault("stage_seconds", {})[key] = round(
                    time.monotonic() - stage_started, 2)
                live = ideas.get_idea(str(idea_id)) or {}
                if state == "ready":
                    words = scripts.word_count(live.get("script") or {})
                    row.update(script_state="ready", words=words, error=None,
                               package="ready")
                    detail = (f"Script {slot}/{total} ready from early "
                              f"kickoff ({words} words)")
                    if "first_script_seconds" not in counters:
                        counters["first_script_seconds"] = round(
                            time.monotonic() - started, 2)
                elif state == "failed":
                    err = live.get("script_error") or "early script failed"
                    failures.append({
                        "index": index, "title": candidate.get("title"),
                        "idea_id": idea_id, "reason": err,
                    })
                    cache["script_failures"] = failures
                    row.update(script_state="failed", error=err)
                    detail = f"Script {slot}/{total} failed: {err}"
                    ai_fallback = True
                else:
                    hand_off_from(index)
                    break
                idea_rows[str(index)] = row
                cache["idea_rows"] = idea_rows
                cache["idea_ids"] = saved_ids
                _publish_ideas(run_id, counters, idea_rows, persist=False)
                progress("script", detail, counters=counters, checkpoint=key,
                         result=cache, ideas_count=len(idea_rows))
                checkpoints.append(key)
                continue
            can_start, remaining = script_can_start(deadline_epoch, counters)
            if not can_start:
                # Reserve at the decision to start: with less than a script's
                # measured duration left, it is not started (it used to start
                # with 10 s left and be failed) but continued after the run.
                counters["script_reserve_seconds"] = round(script_reserve_seconds(counters))
                counters["script_remaining_at_handoff"] = round(remaining)
                hand_off_from(index)
                break
            progress("script",
                     f"Writing script {slot}/{total}: "
                     f"{candidate.get('title', '')[:80]}",
                     counters=counters)
            stage_started = time.monotonic()
            creator = creator_ctx()
            plan = plans.get(fingerprint)
            script_progress: dict = {}
            try:
                if plan is None:
                    plan, plan_fallback = script_plan(
                        user, topic, candidate, records, creator
                    )
                    if not plan_fallback:
                        plans[fingerprint] = plan
                        cache["plans"] = plans
                sink = scripts.set_progress_sink(script_progress)
                try:
                    written = write_script(user, topic, candidate, records, creator,
                                          plan, script_instructions,
                                          on_progress=lambda p: ideas._persist_script_progress(
                                              idea_id, p))
                finally:
                    scripts.reset_progress_sink(sink)
            except (BudgetExhausted, RunBudgetSpent):
                # The run's time ran out mid-script: what is written (outline,
                # narrated beats) goes to the continuation, nothing is redone.
                counters["script_interrupted"] = index
                hand_off_from(index, partial=script_progress, plan_now=plan)
                break
            counters.setdefault("stage_seconds", {})[key] = round(
                time.monotonic() - stage_started, 2
            )
            attached = False
            if written["error"]:
                ai_fallback = True
                failures.append({
                    "index": index, "title": candidate.get("title"),
                    "idea_id": idea_id, "reason": written["error"],
                })
                cache["script_failures"] = failures
                if idea_id:
                    with db.session() as conn:
                        with conn.cursor() as cur:
                            ideas.fail_script(cur, idea_id, written["error"])
                row.update(script_state="failed", error=written["error"])
                detail = f"Script {slot}/{total} failed: {written['error']}"
            else:
                if idea_id:
                    with db.session() as conn:
                        with conn.cursor() as cur:
                            attached = ideas.attach_script(
                                cur, idea_id, written["script"], written["claims"],
                                creator)
                pending = list((written["script"] or {}).get("package_pending") or [])
                row.update(script_state="ready", words=written["words"],
                           flagged_claims=written["flagged"], error=None,
                           package="pending" if pending else "ready")
                detail = (f"Script {slot}/{total} written "
                          f"({written['words']} words)"
                          + ("; packaging next" if pending else ""))
                if "first_script_seconds" not in counters:
                    # Active time to the first complete, saved spoken script:
                    # what the creator is waiting for.
                    counters["first_script_seconds"] = round(
                        time.monotonic() - started, 2)
            idea_rows[str(index)] = row
            cache["idea_rows"] = idea_rows
            cache["idea_ids"] = saved_ids
            _publish_ideas(run_id, counters, idea_rows, persist=False)
            progress("script", detail, counters=counters, checkpoint=key,
                     result=cache, ideas_count=len(idea_rows))
            checkpoints.append(key)
            if attached and row.get("package") == "pending":
                # Progressive packaging: the script is saved and checkpointed;
                # a packaging call can neither delay it nor make it rewritten
                # on resume.
                fill_started = time.monotonic()
                filled = fill_saved_package(user, topic, candidate, idea_id,
                                            written["script"])
                timed(f"package:{index}", fill_started)
                row.update(package=filled["state"], package_error=filled["error"])
                idea_rows[str(index)] = row
                cache["idea_rows"] = idea_rows
                _publish_ideas(run_id, counters, idea_rows, persist=False)
                progress("script",
                         f"Script {slot}/{total}: production package "
                         + ("ready" if filled["state"] == "ready" else
                            f"still pending ({filled['error']})"),
                         counters=counters, result=cache)
            if idea_id and not written["error"]:
                # The treatment belongs to the same job: title options, humor,
                # stakes and the scene plan are part of a recording-ready
                # package, not a second manual step. Idempotent, so a resumed
                # run does not regenerate it.
                treatment_started = time.monotonic()
                treatment = fill_treatment(user, topic, candidate, idea_id,
                                           written["script"], records, creator)
                timed(f"treatment:{index}", treatment_started)
                row.update(treatment=treatment["state"],
                           treatment_error=treatment["error"])
                idea_rows[str(index)] = row
                cache["idea_rows"] = idea_rows
                _publish_ideas(run_id, counters, idea_rows, persist=False)

        # Narration and packaging, measured separately from the batch: the
        # creator watches the first script land, not the whole concept set.
        if idea_rows and "scripts_complete_seconds" not in counters and not any(
                r.get("script_state") == "generating" for r in idea_rows.values()):
            counters["scripts_complete_seconds"] = round(
                time.monotonic() - started, 2)
        ready_rows = [r for r in idea_rows.values()
                      if r.get("script_state") == "ready"]
        if ready_rows and "package_complete_seconds" not in counters and not any(
                r.get("package") == "pending" for r in ready_rows):
            counters["package_complete_seconds"] = round(
                time.monotonic() - started, 2)

        if handoff:
            continued = continue_scripts(
                user, topic, handoff, records, creator=creator_ctx(),
                instructions=script_instructions, run_id=run_id)
            counters["scripts_continued"] = len(continued)
            for item in handoff:
                key = f"script:{item['index']}"
                row = idea_rows.get(str(item["index"])) or {}
                row.update(script_state="generating", continuing=True, error=None)
                idea_rows[str(item["index"])] = row
                cache["idea_rows"] = idea_rows
                # Checkpointed so a resumed run does not write it a second time.
                progress("script",
                         f"Script {item['index'] + 1}/{total} continues in the "
                         "background after this run, under its own deadline",
                         counters=counters, result=cache,
                         ideas_count=len(idea_rows), checkpoint=key)
                checkpoints.append(key)
            _publish_ideas(run_id, counters, idea_rows, persist=False)

        # Competing angles: optional enrichment shown beside each idea, so they
        # come after the scripts and only with time to spare. A call is started
        # only when ANGLE_CALL_RESERVE seconds remain; running short (or a slow
        # device) falls back to deterministic angles. This stage never turns a
        # run whose scripts are done into a budget failure.
        if "angle" not in checkpoints:
            if candidates and mode != "quick":
                progress("angle", "Attaching competing original angles…",
                         counters=counters)
                stage_started = time.monotonic()
                modelled = 0
                # Model angles cost ~25 s per concept on the 14B (measured
                # 2026-12-03) and no script reads them, so a research run
                # attaches deterministic angles unless the owner turned the
                # model pass on (settings.research_model_angles).
                use_model = bool(getattr(settings, "research_model_angles", False))
                creator_now = creator_ctx() if use_model else None
                updates: list[tuple[str, list]] = []
                for index, candidate in enumerate(candidates):
                    if candidate.get("angles"):
                        continue
                    angles = None
                    if use_model and \
                            _effective(deadline_epoch) - time.time() > ANGLE_CALL_RESERVE:
                        try:
                            angles = generate_angles(
                                user, topic, candidate, records, creator_now)
                            modelled += 1
                        except (RemotePending, RunBudgetSpent):
                            angles = None
                    if angles is None:
                        if use_model:
                            counters["angles_skipped_budget"] = True
                        angles = deterministic_angles(candidate)
                    candidate["angles"] = angles
                    row = idea_rows.get(str(index))
                    if row:
                        updates.append((row["idea_id"], angles))
                if updates:
                    with db.session() as conn:
                        with conn.cursor() as cur:
                            for idea_id, angles in updates:
                                ideas.set_idea_angles(cur, idea_id, angles)
                counters["angles_modelled"] = modelled
                counters["angles_source"] = "model" if modelled else "deterministic"
                timed("angle", stage_started)
            counters["angles"] = sum(len(c.get("angles") or []) for c in candidates)
            cache["candidates"] = candidates
            progress("angle", f"{counters['angles']} competing angle(s)",
                     counters=counters, checkpoint="angle", result=cache)
            checkpoints.append("angle")
            # Owner controls still apply; the budget does not (see above).
            _check_control(run_id)

        if "validate" not in checkpoints:
            stage_started = time.monotonic()
            flagged = 0
            # Every saved idea's claims in ONE read (it was a session per idea).
            rows = _one_trip(
                "SELECT claims FROM video_ideas WHERE id = ANY(%s::uuid[])",
                ([str(i) for i in saved_ids],), fetch="all",
            ) if saved_ids else []
            for row in rows or []:
                if row and row[0]:
                    flagged += sum(
                        1 for c in row[0]
                        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
                    )
            counters["flagged_claims"] = flagged
            timed("validate", stage_started)
            progress("validate", f"{flagged} unsupported or disputed claim(s) flagged",
                     counters=counters, checkpoint="validate")
            checkpoints.append("validate")
            _check_control(run_id, deadline_epoch)

        save_started = time.monotonic()
        ideas_count = ideas.count_for_run(run_id)
        # Candidates the model repeated are not a completed discovery. Only
        # rows saved for this run count.
        status = discovery_run_status(ideas_count=ideas_count, failures=bool(failures))
        counters["ideas"] = ideas_count
        # Report the three times separately: queued (waiting for a worker),
        # active (really executing) and wall (user-visible end to end).
        active_seconds = round(time.monotonic() - started, 2)
        counters["active_seconds"] = active_seconds
        counters["budget_seconds"] = budget_seconds
        # The generation ceiling is the budget; queue credit protects a queued
        # call but must never make the remaining budget look larger than the
        # budget (the owner saw "remaining" exceed the initial budget). What a
        # creator must see is the generation time left, not the wall clock:
        # waiting for an unavailable computer does not spend it.
        counters["budget_remaining_seconds"] = round(
            _remaining_active(counters, budget_seconds), 2
        )
        if run.get("created_at"):
            # queued = total - active: admission wait plus every park.
            counters["wall_seconds"] = round(
                time.time() - run["created_at"].timestamp(), 2
            )
            counters["queued_seconds"] = round(
                max(0.0, counters["wall_seconds"] - active_seconds), 2
            )
        result = {
            "topic_id": topic_id,
            "topic_name": topic["name"],
            "counters": counters,
            "lifecycle": lifecycle,
            "clusters": clusters,
            "candidates": candidates,
            "demand_signals": signal_ids,
            "demand_counts": demand.counts(topic_id),
            "gap_trace": gap_trace,
            "rejected": cache.get("rejected") or [],
            "idea_ids": saved_ids,
            "source_fallback": False,
            "ai_fallback": ai_fallback,
            "algorithm_version": ALGORITHM_VERSION,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "budget_seconds": budget_seconds,
            "budget_exhausted": False,
            "active_seconds": active_seconds,
            "queued_seconds": counters.get("queued_seconds"),
            "wall_seconds": counters.get("wall_seconds"),
            "source_plan": counters.get("source_plan") or [],
            "sources_skipped": counters.get("sources_skipped") or [],
            "steer": cache.get("steer") or {},
        }
        # Say plainly when the run found nothing new. No padding, no reuse of
        # an earlier idea to make the run look productive. A non-empty
        # candidate list is not enough: those rows may already belong to an
        # older run.
        if ideas_count <= 0:
            # Progressive delivery: concepts this run stored but never saved
            # reach the creator as exploratory ideas instead of being orphaned.
            from . import candidate_recovery

            delivered = candidate_recovery.deliver_for_run(run_id, mode=mode) or {}
            counters["concepts_pending"] = candidate_recovery.pending_for_run(run_id)
            if delivered.get("created"):
                ideas_count = int(delivered["created"])
                counters["rescued"] = int(counters.get("rescued") or 0) + ideas_count
                counters["ideas"] = ideas_count
                # No concept qualified, so the gate never timed a first idea.
                # The rescued batch is still the delivery: measure it.
                landed = round(time.monotonic() - started, 2)
                counters.setdefault("first_idea_seconds", landed)
                counters.setdefault("first_visible_idea_seconds", landed)
                counters["batch_complete_seconds"] = landed
        # Concepts the run stored but did not deliver stay held for the creator.
        # Say so on the run: "finished" must not hide work still waiting.
        try:
            from . import candidate_recovery as _cr

            pending_recovery = _cr.pending_for_run(run_id)
        except Exception:  # noqa: BLE001 - the count never blocks the save
            pending_recovery = 0
        result["recovery_pending"] = pending_recovery
        counters["recovery_pending"] = pending_recovery
        reason = no_new_reason_for(
            ideas_count=ideas_count,
            records=len(records) if records is not None else int(counters.get("evidence") or 0),
            ai_fallback=ai_fallback,
            generated=int(counters.get("generated") or 0),
            ideas_reused=int(counters.get("ideas_reused") or 0),
            rejected_already_covered=int(counters.get("rejected_already_covered") or 0),
        )
        result["no_new_opportunities"] = reason is not None
        if reason:
            result["no_new_reason"] = reason
        ready_scripts = int(counters.get("scripts") or 0)
        result["outcome"] = classify_run_outcome(
            status=status,
            ideas_count=ideas_count,
            ready_scripts=ready_scripts,
            ai_fallback=ai_fallback,
            generated=int(counters.get("generated") or 0),
            no_new_reason=result.get("no_new_reason"),
            rescued=int(counters.get("rescued") or 0),
            records=len(records) if records is not None else int(counters.get("evidence") or 0),
        )
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = %s, stage = 'save', "
                    "source_counts = %s, ideas_count = %s, fallback = %s, "
                    "source_fallback = %s, ai_fallback = %s, counters = %s, "
                    "result = %s, error = NULL, finished_at = now(), "
                    "delivered_at = now() WHERE id = %s",
                    (
                        status, json.dumps(counters.get("providers", {})),
                        ideas_count, ai_fallback, False, ai_fallback,
                        json.dumps(counters), json.dumps(result), run_id,
                    ),
                )
        ready = counters.get("scripts", 0)
        timed("save", save_started)
        progress(
            "save",
            f"Saved {ideas_count} idea(s), {ready} with a complete script"
            + (f", {len(failures)} script(s) failed" if failures else ""),
            counters=counters, checkpoint="save",
        )
        try:
            from . import research_events

            research_events.emit(
                str(run_id),
                "pipeline_completed" if status == "done" else "pipeline_failed",
                f"Pipeline {status}: {ideas_count} idea(s), {ready} script(s)",
                stage="save",
                severity="info" if status == "done" else "warn",
                counters=counters if isinstance(counters, dict) else None,
            )
            research_events.emit(
                str(run_id), "lease_released",
                "Execution lease released after pipeline finish",
                stage="save",
            )
        except Exception:
            pass
        audit(user["id"], "research.topic", "topic", topic_id,
              {"ideas": ideas_count, "providers": counters.get("providers")})
        return result
    except (BudgetExhausted, RunBudgetSpent) as exc:
        # The ceiling was reached at a safe checkpoint, or mid-call (the device
        # also stops at the same deadline). Everything already
        # persisted stays visible; the unfinished scripts are failed with the
        # real reason and the run is resumable from its last checkpoint.
        at = checkpoints[-1] if checkpoints else "plan"
        default, device_busy = budget_stop_reason(counters, budget_seconds, at)
        if device_busy:
            counters["device_busy_exhausted"] = True
        reason = (getattr(exc, "message", None) or default)[:300]
        try:
            # (Agent F) Saved concepts whose scripts never started (the budget
            # ran out at 'gate' or 'critique') are continued, not failed.
            counters["scripts_continued"] = counters.get("scripts_continued", 0) + len(
                _handoff_pending_scripts(run_id, user, topic, cache, records,
                                         creator_ctx()))
        except Exception:  # noqa: BLE001 - no records yet, or nothing pending
            pass
        ideas.fail_pending_scripts(run_id, reason)
        counters["budget_exhausted"] = True
        counters["active_seconds"] = round(time.monotonic() - started, 2)
        cache["budget_exhausted"] = True
        result = {
            "topic_id": topic_id, "topic_name": topic["name"],
            "counters": counters, "lifecycle": lifecycle, "clusters": clusters,
            "candidates": list(cache.get("candidates") or []),
            "demand_signals": cache.get("signal_ids") or [],
            "gap_trace": cache.get("gap_trace") or [],
            "rejected": cache.get("rejected") or [],
            "idea_ids": saved_ids,
            "budget_exhausted": True, "budget_seconds": budget_seconds,
            "active_seconds": counters["active_seconds"],
            "queued_seconds": queued_seconds,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "algorithm_version": ALGORITHM_VERSION,
            "source_plan": counters.get("source_plan") or [],
            "sources_skipped": counters.get("sources_skipped") or [],
            "steer": cache.get("steer") or {},
            "outcome": OUTCOME_BUDGET_EXHAUSTED,
            "no_new_opportunities": not saved_ids,
        }
        # Deliver what the model already wrote BEFORE the run is marked
        # terminal. The daily pipeline treats a terminal run as final, so a
        # status written first let it select before these ideas existed
        # (Mission 031.3: a real edition closed with 0 candidates).
        delivered_created, pending_recovery = 0, 0
        if not saved_ids:
            # Out of time is not a reason to lose what the model already wrote.
            from . import candidate_recovery

            delivered = candidate_recovery.deliver_for_run(run_id, mode=mode) or {}
            pending_recovery = int(delivered.get("pending") or 0)
            delivered_created = int(delivered.get("created") or 0)
            result["recovery_pending"] = pending_recovery
            counters["concepts_pending"] = pending_recovery
            if delivered_created:
                counters["rescued"] = int(counters.get("rescued") or 0) + delivered_created
                counters["ideas"] = delivered_created
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = 'budget_exhausted', "
                    "stage = %s, detail = %s, error = NULL, finished_at = now(), "
                    "ideas_count = coalesce(ideas_count, 0) + %s, "
                    "counters = counters || %s::jsonb, result = %s, "
                    "delivered_at = now() WHERE id = %s",
                    (at, reason, delivered_created,
                     json.dumps({"rescued": delivered_created,
                                 "ideas": delivered_created,
                                 "recovery_pending": pending_recovery}),
                     json.dumps(result), run_id),
                )
        try:
            from . import research_events

            research_events.emit(
                str(run_id), "pipeline_budget_exhausted", reason,
                stage=at, severity="warn", counters=counters,
            )
            research_events.emit(
                str(run_id), "lease_released",
                "Execution lease released after the budget was exhausted",
                stage="save",
            )
        except Exception:
            pass
        audit(user["id"], "research.budget", "research_run", run_id,
              {"budget_seconds": budget_seconds, "checkpoint": at})
        return {
            "topic_id": topic_id, "status": "budget_exhausted", "detail": reason,
            "counters": counters, "idea_ids": saved_ids,
            "budget_seconds": budget_seconds,
            "active_seconds": counters["active_seconds"],
            "queued_seconds": queued_seconds,
        }
    except RemotePending as exc:
        # A local worker is offline or slow. Park the run at its last valid
        # checkpoint with the pending job id; nothing is fabricated, and the
        # same inference job is reused when the run resumes. The research slot
        # is released when this re-raises (Agent A, scheduler): the time from
        # here to the resume is queued time, credited back (capped).
        reason = getattr(exc, "reason", None)
        counters["active_seconds"] = round(time.monotonic() - started, 2)
        counters["parked_at"] = round(time.time(), 3)
        counters["park_reason"] = reason or "wait_budget"
        counters["parked_job_id"] = str(exc.job_id)
        if reason == "device_busy":
            # Not "waiting for a worker": a computer is online and working
            # through other jobs. Stays `running` (queued) so the wait limit
            # for absent computers does not stop it; its budget still bounds it.
            status = "running"
            detail = ("Queued: your computer is busy with other work. This run "
                      "freed its slot and resumes when the computer takes its next step")
        else:
            status = "waiting"
            detail = "Waiting for an authorized local worker"
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = %s, stage = 'queued', "
                    "detail = %s, "
                    "error = NULL, counters = %s, result = %s WHERE id = %s",
                    (status, detail, json.dumps(counters), json.dumps(cache), run_id),
                )
        try:
            from . import research_events

            research_events.emit(
                str(run_id), "pipeline_waiting", detail,
                stage="queued",
            )
            research_events.emit(
                str(run_id), "lease_released",
                "Research slot released while the run waits for the computer",
                stage="queued",
            )
        except Exception:
            pass
        audit(user["id"], "research.waiting", "research_run", run_id,
              {"job_id": exc.job_id, "reason": reason})
        # Re-raise so the research worker parks this run's job (re-queued every
        # 20 s, and at once when a device reconnects). Returning here used to
        # let the worker mark the job done, which orphaned every parked run:
        # nothing was ever left to resume it.
        raise
    except NoEvidence as exc:
        counters["active_seconds"] = round(time.monotonic() - started, 2)
        reason = str(exc)[:500]
        # Rescue is not instant (the model path may wait for a device), so this
        # is deliberately NOT a terminal write: `finished_at` stays NULL and the
        # run reads as still working. The previous code wrote a finished
        # `failed` row here, which every dashboard showed as a dead run for the
        # whole rescue — and as a permanent failure when the rescue was slow.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = 'running', stage = 'retrieve', "
                    "detail = %s, error = NULL, finished_at = NULL, counters = %s, "
                    "result = %s WHERE id = %s",
                    (reason, json.dumps(counters),
                     json.dumps({**cache, "no_new_reason": "no_evidence_rescuing",
                                 "topic_name": topic["name"],
                                 "source_plan": counters.get("source_plan") or [],
                                 "sources_skipped": counters.get("sources_skipped") or []}),
                     run_id),
                )
        # No source answered. Write ideas from the creator's own context:
        # uncited, so they are delivered only as exploratory and labelled not
        # evidence-backed. The model's inventions are preferred when a computer
        # is online; deterministic experiment starters are the guaranteed
        # emergency outcome when it is not, or when the model cannot answer.
        # Never for a cancel.
        made, rescue_kind = 0, None
        if not _cancelled(run_id):
            from . import candidate_recovery

            # Retrieval can fail before the creator context is built; the
            # fallbacks must not depend on it being bound.
            ctx = creator if "creator" in locals() else None
            # Model first when a paired computer is actually online (it can
            # invent from channel context), deterministic otherwise or when the
            # model yields nothing — the emergency starters are never removed.
            online = False
            try:
                from .channel_research import _worker_online

                online = bool(_worker_online(user.get("id")))
            except Exception:  # noqa: BLE001 - absence of a device is normal
                online = False
            made, rescue_kind = 0, None
            if online:
                made = context_only_ideas(user, topic, ctx, run_id=str(run_id))
                rescue_kind = "model"
            if not made:
                made = deterministic_context_ideas(user, topic, ctx,
                                                   run_id=str(run_id))
                rescue_kind = "deterministic"
            if made:
                # Total outage rescue is exploratory by definition: force the
                # Quick delivery path so context-only concepts become ideas even
                # on a standard/complete mission (script-first still blocks the
                # normal end-of-run mint elsewhere).
                delivered = candidate_recovery.deliver_for_run(
                    run_id, mode="quick") or {}
                counters["concepts_pending"] = candidate_recovery.pending_for_run(run_id)
                made = int(delivered.get("created") or made)
                # The exploratory path is a delivery too: measure it, so the
                # first idea is not inferred from the run's total wall time.
                landed = round(time.monotonic() - started, 2)
                counters.setdefault("first_idea_seconds", landed)
                counters.setdefault("first_visible_idea_seconds", landed)
                counters["batch_complete_seconds"] = landed
                if run.get("created_at"):
                    counters["wall_seconds"] = round(
                        time.time() - run["created_at"].timestamp(), 2)
        status = "partially_completed" if made else "failed"
        try:
            from . import candidate_recovery as _cr

            pending_recovery = _cr.pending_for_run(run_id)
        except Exception:  # noqa: BLE001
            pending_recovery = 0
        detail = (
            f"No source could be reached. {made} exploratory idea(s) from your "
            f"channel context ({rescue_kind}); none is evidence-backed."
            if made else reason
        )
        db.write_one(
            "UPDATE research_runs SET status = %s, stage = 'save', "
            "ideas_count = %s, detail = %s, error = %s, finished_at = now(), "
            "counters = counters || %s::jsonb, result = result || %s::jsonb, "
            "delivered_at = now() WHERE id = %s",
            (status, made, detail,
             None if made else "no evidence: every source failed or returned nothing",
             json.dumps({"ideas": made, "rescued": made, "context_only": bool(made),
                         "fallback_mode": rescue_kind,
                         "recovery_pending": pending_recovery}),
             json.dumps({"no_new_reason": ("no_evidence_context_only" if made
                                           else "no_evidence"),
                         "outcome": OUTCOME_EXPLORATORY if made else None,
                         "fallback_mode": rescue_kind,
                         "recovery_pending": pending_recovery}),
             run_id))
        ideas.fail_pending_scripts(run_id, reason)
        try:
            from . import research_events

            research_events.emit(
                str(run_id),
                "pipeline_delivered_exploratory" if made else "pipeline_failed",
                detail, stage="retrieve", severity="info" if made else "warn",
                counters=counters)
        except Exception:  # noqa: BLE001
            pass
        audit(user["id"], "research.no_evidence", "research_run", run_id,
              {"rescued": made, "mode": rescue_kind,
                "failures": list((counters.get("failures") or {}).keys())})
        return {"topic_id": topic_id, "status": status, "detail": detail,
                "counters": counters, "idea_ids": saved_ids}
    except (ResearchCancelled, RunCancelled):
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = 'cancelled', "
                    "error = 'cancelled by owner', finished_at = now(), "
                    "counters = %s, result = %s, "
                    "delivered_at = coalesce(delivered_at, now()) WHERE id = %s",
                    (json.dumps(counters), json.dumps(cache), run_id),
                )
        ideas.fail_pending_scripts(run_id, "the research run was cancelled")
        audit(user["id"], "research.cancel", "research_run", run_id, {})
        return {
            "topic_id": topic_id, "status": "cancelled",
            "counters": counters, "idea_ids": saved_ids,
        }
    except ResearchPaused:
        # Unlike cancel, nothing pending is failed: every idea already saved
        # at "generating" stays exactly as it is, resumable from the same
        # checkpoint resume already uses for a failed/interrupted run.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = 'paused', "
                    "detail = 'Paused at a safe checkpoint', error = NULL, "
                    "counters = %s, result = %s, "
                    "delivered_at = coalesce(delivered_at, now()) WHERE id = %s",
                    (json.dumps(counters), json.dumps(cache), run_id),
                )
        try:
            from . import research_events

            research_events.emit(
                str(run_id), "pipeline_waiting", "Paused at a safe checkpoint",
            )
        except Exception:
            pass
        audit(user["id"], "research.pause", "research_run", run_id, {})
        return {
            "topic_id": topic_id, "status": "paused",
            "counters": counters, "idea_ids": saved_ids,
        }
    except Exception as exc:
        # A crash must not leave the run looking final while its stored
        # candidates are undelivered: deliver them, then mark the run delivered.
        finalize_run(run_id)
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = 'failed', error = %s, "
                    "finished_at = now(), counters = %s, result = %s, "
                    "delivered_at = coalesce(delivered_at, now()) WHERE id = %s",
                    (str(exc)[-2000:], json.dumps(counters), json.dumps(cache), run_id),
                )
        ideas.fail_pending_scripts(
            run_id, f"the research run failed: {str(exc)[-300:]}")
        raise
    finally:
        # Queue credit accrues in this request's contextvar while a model call
        # waits behind other work, and only `progress()` copies it into
        # `counters` at a stage boundary. Every other exit (park, budget stop,
        # failure) persisted the raw dict, so the accrued credit was dropped and
        # the resumed run found its deadline already spent. Measured 2026-12-07:
        # one run parked 1809 s with 362 s credited, another 805 s with 20 s.
        _persist_credit(run_id)
        prestart_pool.shutdown(wait=False, cancel_futures=True)
        scripts.reset_package_deferred(package_token)
        set_research_run_id(None)
        set_research_deadline(None)


RESEARCH_MODES = ("quick", "standard", "complete", "deep", "autonomous")


def mode_script_limit(mode: str, default: int) -> int:
    """How many ranked qualified concepts auto-proceed to script writing.

    Quick stays ideas-only (a fast glance). Every other creative mission finishes
    one video: the ranked winner becomes the only creator-facing script.
    Complete/deep may still request more via ``default``, but the hard per-run
    ceiling ``MAX_SCRIPTS_PER_RUN`` keeps the desk from flooding. Passing a
    score threshold still cannot override the hard rejection gates.
    """
    mode = normalise_mode(mode)
    if mode == "quick":
        return 0
    if mode in ("standard", "autonomous"):
        return 1
    return min(MAX_SCRIPTS_PER_RUN, max(0, int(default or 0)))


def _mode_evidence_limit(mode: str, base: int) -> int:
    # Deep research widens the evidence context; quick/daily stay bounded.
    return base * 2 if mode == "deep" else base


def should_dedupe(status: str) -> bool:
    """A brief is one-per-day while running or delivered; failures may retry."""
    return status in (
        "running", "waiting", "done", "partially_completed", "budget_exhausted",
    )


def deepen_idea(idea_id: str, user: dict) -> dict:
    """Deepen one opportunity: targeted new evidence, then a versioned revision.

    The original recommendation is preserved; the new version records what was
    added and why. If the extra research finds nothing useful, that is reported
    honestly instead of producing a cosmetic rewrite.
    """
    idea = ideas.get_idea(idea_id)
    if idea is None:
        raise ValueError("idea not found")
    if not idea.get("topic_id"):
        raise ValueError("this idea has no stored evidence to deepen")
    topic = get_topic(idea["topic_id"])
    if topic is None:
        raise ValueError("topic no longer exists")
    channel_id = idea.get("channel_id")
    creator = _creator_context(user, channel_id)
    records = _stored_records(topic["id"])
    known = {r["source_url"] for r in records}

    subject = idea.get("title") or topic["name"]
    planned = gaps.plan_followups([{"key": "deep", "title": subject}], [], limit=2)
    added: list[dict] = []
    for gap in planned:
        for record in gaps._search(gap["query"], 8):
            if record["source_url"] in known:
                continue
            known.add(record["source_url"])
            records.append(record)
            added.append(record)
    if added:
        with db.session() as conn:
            with conn.cursor() as cur:
                store_evidence(cur, topic["id"], added)
    else:
        # No new permitted evidence: say so instead of a cosmetic rewrite.
        result.update({
            "revised": False,
            "reason": "no new permitted evidence was found for this opportunity; "
                      "the recommendation is unchanged",
        })
        audit(user["id"], "research.deepen", "video_idea", idea_id,
              {"added": 0, "revised": False})
        return result

    candidate = {
        "title": idea.get("title"), "angle": idea.get("angle"),
        "audience": idea.get("audience"), "why_now": idea.get("why_now"),
        "hook": idea.get("hook"), "promise": idea.get("promise"),
        "platform": idea.get("platform"), "sources": idea.get("sources") or [],
    }
    plan, plan_fallback = script_plan(
        user, topic, candidate, records, creator
    )
    script, script_fallback = scripts.generate_script(
        user, topic, candidate, records, creator, plan
    )
    result = {
        "idea_id": idea_id,
        "added": len(added),
        "sources": [r["source_url"] for r in added[:12]],
        "gaps": [{"query": g["query"], "purpose": g["purpose"]} for g in planned],
    }
    if script_fallback or not script:
        result.update({
            "revised": False,
            "reason": "the local AI produced no valid revision from the new evidence",
        })
        return result
    with db.session() as conn:
        with conn.cursor() as cur:
            version = ideas._store_version(
                cur, idea, script, user["id"],
                f"deep research: {len(added)} new source(s)",
            )
    fresh = ideas.get_idea(idea_id)
    signals = _signals_for(topic["id"], channel_id)
    editorial, qualification_block = qualification.score(
        fresh, records, signals, creator, _existing_titles(user, channel_id)
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET editorial = %s, qualification = %s, "
                "updated_at = now() WHERE id = %s",
                (json.dumps(editorial), json.dumps(qualification_block), idea_id),
            )
    result.update({
        "revised": True,
        "version": version,
        "idea": fresh,
        "editorial": editorial,
    })
    audit(user["id"], "research.deepen", "video_idea", idea_id,
          {"added": len(added), "version": version})
    return result


def _deepen_run(run_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, idea_id, job_id, status, stage, detail, added, revised, "
                "version, sources, result, error, cancel_requested, created_at, "
                "finished_at FROM deep_research_runs WHERE id = %s",
                (run_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return {
        "id": str(row[0]), "idea_id": str(row[1]),
        "job_id": str(row[2]) if row[2] else None, "status": row[3],
        "stage": row[4], "detail": row[5], "added": row[6],
        "revised": row[7], "version": row[8], "sources": row[9] or [],
        "result": row[10] or {}, "error": row[11],
        "cancel_requested": bool(row[12]),
        "created_at": row[13].isoformat() if row[13] else None,
        "finished_at": row[14].isoformat() if row[14] else None,
    }


def latest_deepen(idea_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM deep_research_runs WHERE idea_id = %s "
                "ORDER BY created_at DESC LIMIT 1",
                (idea_id,),
            )
            row = cur.fetchone()
    return _deepen_run(str(row[0])) if row else None


def _deepen_progress(run_id: str, *, stage=None, detail=None, result=None,
                     status=None, added=None, revised=None, version=None,
                     sources=None, error=None) -> None:
    sets, params = [], []
    for column, value in (
        ("stage", stage), ("detail", detail), ("result", result),
        ("status", status), ("added", added), ("revised", revised),
        ("version", version), ("sources", sources), ("error", error),
    ):
        if value is None:
            continue
        sets.append(f"{column} = %s")
        params.append(json.dumps(value) if isinstance(value, (dict, list)) else value)
    if status in ("done", "failed", "cancelled"):
        sets.append("finished_at = now()")
    if not sets:
        return
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE deep_research_runs SET {', '.join(sets)} WHERE id = %s",
                params + [run_id],
            )


def _deepen_cancelled(run_id: str) -> bool:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cancel_requested FROM deep_research_runs WHERE id = %s",
                (run_id,),
            )
            row = cur.fetchone()
    return bool(row and row[0])


def start_deepen(idea_id: str, user: dict) -> dict:
    """Create one durable deepen run and enqueue it. Idempotent while active."""
    idea = ideas.get_idea(idea_id)
    if idea is None:
        raise ValueError("idea not found")
    if not idea.get("topic_id"):
        raise ValueError("this idea has no stored evidence to deepen")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, job_id FROM deep_research_runs "
                "WHERE idea_id = %s AND status IN ('queued','running') "
                "ORDER BY created_at DESC LIMIT 1",
                (idea_id,),
            )
            row = cur.fetchone()
            if row:
                run = _deepen_run(str(row[0]))
                return {**run, "reused": True}
            cur.execute(
                "INSERT INTO deep_research_runs (idea_id, status, stage, detail) "
                "VALUES (%s, 'queued', 'queued', 'Waiting for a worker…') RETURNING id",
                (idea_id,),
            )
            run_id = str(cur.fetchone()[0])
            from . import research_worker

            job_id = research_worker.enqueue(
                cur, research_worker.KIND_DEEPEN,
                {"run_id": run_id, "idea_id": idea_id, "user_id": user["id"]},
                f"deepen:{run_id}",
            )
            cur.execute(
                "UPDATE deep_research_runs SET job_id = %s WHERE id = %s",
                (job_id, run_id),
            )
    run = _deepen_run(run_id)
    audit(user["id"], "research.deepen", "video_idea", idea_id,
          {"run_id": run_id, "job_id": job_id})
    return {**run, "reused": False}


def deepen_idea_job(run_id: str, idea_id: str, user: dict,
                    job_id: str | None = None) -> dict:
    """Durable deepen: targeted evidence, then an immutable script revision.

    The original recommendation is preserved. If no new permitted evidence is
    found, the run ends with `revised: false` and an explicit reason instead of
    a cosmetic rewrite.
    """
    idea = ideas.get_idea(idea_id)
    if idea is None:
        raise ValueError("idea not found")
    topic = get_topic(idea["topic_id"])
    if topic is None:
        raise ValueError("topic no longer exists")
    channel_id = idea.get("channel_id")
    creator = _creator_context(user, channel_id)
    records = _stored_records(topic["id"])
    known = {r["source_url"] for r in records}
    _deepen_progress(run_id, status="running", stage="plan",
                     detail="Planning targeted follow-ups…")
    from .ai import set_research_run_id, set_wait_callback

    set_wait_callback(lambda elapsed: _deepen_progress(
        run_id, stage="inference", detail="Waiting for an authorized local worker…"
    ))
    set_research_run_id(str(run_id))

    subject = idea.get("title") or topic["name"]
    planned = gaps.plan_followups([{"key": "deep", "title": subject}], [], limit=2)
    _deepen_progress(run_id, stage="retrieve",
                     detail=f"Searching {len(planned)} targeted question(s)…")
    added: list[dict] = []
    for gap in planned:
        if _deepen_cancelled(run_id):
            _deepen_progress(run_id, status="cancelled", stage="retrieve",
                             detail="cancelled by owner")
            return {"revised": False, "reason": "cancelled by owner"}
        for record in gaps._search(gap["query"], 8):
            if record["source_url"] in known:
                continue
            known.add(record["source_url"])
            records.append(record)
            added.append(record)
    _deepen_progress(run_id, added=len(added), sources=[
        r["source_url"] for r in added[:12]
    ], stage="retrieve",
        detail=f"{len(added)} new permitted source(s)")
    if added:
        with db.session() as conn:
            with conn.cursor() as cur:
                store_evidence(cur, topic["id"], added)
    if not added:
        _deepen_progress(
            run_id, status="done", revised=False, stage="done",
            detail="no new permitted evidence",
            result={"revised": False, "added": 0,
                    "reason": "no new permitted evidence was found for this "
                              "opportunity; the recommendation is unchanged"},
        )
        audit(user["id"], "research.deepen", "video_idea", idea_id,
              {"added": 0, "revised": False})
        return {"revised": False, "added": 0}

    if _deepen_cancelled(run_id):
        _deepen_progress(run_id, status="cancelled", stage="script",
                         detail="cancelled by owner")
        return {"revised": False, "reason": "cancelled by owner"}
    _deepen_progress(run_id, stage="script", detail="Writing a revised script…")
    candidate = {
        "title": idea.get("title"), "angle": idea.get("angle"),
        "audience": idea.get("audience"), "why_now": idea.get("why_now"),
        "hook": idea.get("hook"), "promise": idea.get("promise"),
        "platform": idea.get("platform"), "sources": idea.get("sources") or [],
        "concept": idea.get("concept") or {},
    }
    plan, plan_fallback = script_plan(
        user, topic, candidate, records, creator
    )
    script, script_fallback = scripts.generate_script(
        user, topic, candidate, records, creator, plan
    )
    if script_fallback or not script:
        _deepen_progress(
            run_id, status="done", revised=False, stage="done",
            detail="the local AI produced no valid revision",
            result={"revised": False, "added": len(added),
                    "reason": "the local AI produced no valid revision from the "
                              "new evidence"},
        )
        return {"revised": False, "added": len(added)}
    with db.session() as conn:
        with conn.cursor() as cur:
            version = ideas._store_version(
                cur, idea, script, user["id"],
                f"deep research: {len(added)} new source(s)",
            )
    fresh = ideas.get_idea(idea_id)
    signals = _signals_for(topic["id"], channel_id)
    editorial, qualification_block = qualification.score(
        fresh, records, signals, creator, _existing_titles(user, channel_id)
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET editorial = %s, qualification = %s, "
                "updated_at = now() WHERE id = %s",
                (json.dumps(editorial), json.dumps(qualification_block), idea_id),
            )
    result = {
        "revised": True, "version": version, "added": len(added),
        "sources": [r["source_url"] for r in added[:12]],
        "gaps": [{"query": g["query"], "purpose": g["purpose"]} for g in planned],
        "idea": fresh, "editorial": editorial,
    }
    _deepen_progress(
        run_id, status="done", revised=True, version=version, stage="done",
        detail=f"new script version {version} from {len(added)} source(s)",
        result=result,
    )
    audit(user["id"], "research.deepen", "video_idea", idea_id,
          {"added": len(added), "version": version})
    return result


def _channel_owned(channel_id: str | None, user_id: str) -> bool:
    if not channel_id:
        return True
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM creator_channels c "
                "JOIN creator_profiles p ON p.id = c.profile_id "
                "WHERE c.id = %s AND p.user_id = %s",
                (channel_id, user_id),
            )
            return cur.fetchone() is not None


def _annotate_run(run_id: str, interest_id: str | None,
                  feedback: dict | None) -> bool:
    """Record the interest and "research more" feedback on the run (0056)."""
    if not interest_id and not feedback:
        return True
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET interest_id = %s, feedback = %s "
                    "WHERE id = %s",
                    (interest_id, json.dumps(feedback) if feedback else None, run_id),
                )
        return True
    except Exception:
        return False


def start_topic_run(topic_id: str, user: dict,
                    channel_id: str | None = None,
                    mode: str = "standard", force: bool = False,
                    interest_id: str | None = None,
                    feedback: dict | None = None,
                    queue: bool = False) -> dict:
    if get_topic(topic_id) is None:
        raise ValueError("topic not found")
    mode = normalise_mode(mode)
    if mode not in RESEARCH_MODES:
        raise ValueError("unknown research mode")
    if not _channel_owned(channel_id, user["id"]):
        raise ValueError("channel not found")
    # Idempotency: an active pipeline is always reused (any day). A delivered
    # brief is one-per-topic-per-channel-per-day. `force` (Research more) skips both.
    #
    # D2 (Agent A): the checks and the inserts are ONE transaction under a
    # transaction-scoped advisory lock on the channel (or, without a channel,
    # the topic). Before, `SELECT ... FOR UPDATE` locked nothing when no run
    # existed yet and the run was inserted in a later transaction: 12
    # concurrent requests created 10 runs. Now concurrent admissions for one
    # channel serialise for a few milliseconds and every later one sees the
    # first one's run. The research job is inserted in the same transaction,
    # so no run can exist without its job (or a job without its run).
    from . import research_worker
    import uuid as _uuid

    lock_scope = f"channel:{channel_id}" if channel_id else f"topic:{topic_id}"
    duplicate = None
    run_id = job_id = None
    annotated = True
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (f"research-admission:{lock_scope}",))
            if channel_id:
                cur.execute(
                    "SELECT id, status, stage FROM research_runs "
                    "WHERE topic_id = %s AND channel_id = %s "
                    "AND status IN ('running', 'waiting') "
                    "ORDER BY created_at DESC LIMIT 1",
                    (topic_id, channel_id),
                )
            else:
                cur.execute(
                    "SELECT id, status, stage FROM research_runs "
                    "WHERE topic_id = %s AND channel_id IS NULL "
                    "AND status IN ('running', 'waiting') "
                    "ORDER BY created_at DESC LIMIT 1",
                    (topic_id,),
                )
            active = cur.fetchone()
            if active and not force:
                duplicate = {
                    "run_id": str(active[0]),
                    "status": active[1],
                    "stage": active[2],
                    "duplicate": True,
                }
            if duplicate is None and not force:
                if channel_id:
                    cur.execute(
                        "SELECT id, status, stage FROM research_runs "
                        "WHERE topic_id = %s AND channel_id = %s "
                        "AND created_at::date = current_date "
                        "ORDER BY created_at DESC LIMIT 1",
                        (topic_id, channel_id),
                    )
                else:
                    cur.execute(
                        "SELECT id, status, stage FROM research_runs "
                        "WHERE topic_id = %s AND channel_id IS NULL "
                        "AND created_at::date = current_date "
                        "ORDER BY created_at DESC LIMIT 1",
                        (topic_id,),
                    )
                existing = cur.fetchone()
                if existing and should_dedupe(existing[1]):
                    duplicate = {
                        "run_id": str(existing[0]),
                        "status": existing[1],
                        "stage": existing[2],
                        "duplicate": True,
                    }
            # One active run per channel: the daily scheduler and the UI must
            # never stack a queue of research behind a single worker. A
            # deliberate "research more" (force) still creates its own run.
            # `queue` is the batch path ("Research all"/"Research selected"):
            # every selected topic gets its own durable run and the research
            # pool bounds how many actually execute at once, so a 13-topic
            # batch is not silently truncated to the first topic.
            if duplicate is None and not force and channel_id and not queue:
                cur.execute(
                    "SELECT id, stage FROM research_runs WHERE channel_id = %s "
                    "AND status IN ('running', 'waiting') AND topic_id <> %s "
                    "ORDER BY created_at DESC LIMIT 1",
                    (channel_id, topic_id),
                )
                busy = cur.fetchone()
                if busy:
                    duplicate = {
                        "run_id": str(busy[0]), "status": "running", "stage": busy[1],
                        "duplicate": True,
                        "reason": "another research is already running for this channel",
                    }
            if duplicate is None:
                cur.execute(
                    "INSERT INTO research_runs (topic_id, channel_id, mode, status, "
                    "stage, detail) VALUES (%s, %s, %s, 'running', 'queued', "
                    "'Waiting for a worker…') RETURNING id",
                    (topic_id, channel_id, mode),
                )
                run_id = str(cur.fetchone()[0])
                # Annotate before the job exists so the worker always sees the
                # feedback (a savepoint: an older schema without the 0056
                # columns must not abort the admission).
                if interest_id or feedback:
                    try:
                        with conn.transaction():
                            cur.execute(
                                "UPDATE research_runs SET interest_id = %s, feedback = %s "
                                "WHERE id = %s",
                                (interest_id, json.dumps(feedback) if feedback else None,
                                 run_id),
                            )
                    except Exception:  # noqa: BLE001
                        annotated = False
                job_id = research_worker.enqueue(
                    cur, research_worker.KIND_TOPIC,
                    {"run_id": run_id, "topic_id": topic_id, "user_id": user["id"],
                     "resume": False, "mode": mode},
                    f"research:{run_id}:{_uuid.uuid4().hex}",
                )
                cur.execute(
                    "UPDATE research_runs SET job_id = %s WHERE id = %s", (job_id, run_id)
                )
    if duplicate is not None:
        return duplicate
    try:
        from . import research_events

        research_events.emit(
            run_id, "pipeline_created",
            f"Research pipeline queued ({mode})",
            stage="queued",
        )
    except Exception:
        pass
    return {
        "run_id": run_id, "job_id": job_id,
        "status": "running", "stage": "queued",
        "channel_id": channel_id, "mode": mode,
        "annotated": annotated,
    }


# A deliberate resume starts a fresh wall-clock deadline, but it must never
# clear the run's own history: the mission lifetime (`started_epoch`) and the
# generation time already spent (`active_seconds`) are what stop a run being
# recovered over and over with a replenished budget.
RESUME_CLEARS = ("deadline_epoch", "deadline_base_epoch",
                 "queue_credit_seconds", "parked_at")
RESUME_PRESERVES = ("started_epoch", "active_seconds", "queued_seconds",
                    "wall_seconds")


def _resume_counters_sql() -> str:
    return "counters = counters - " + " - ".join(f"'{key}'" for key in RESUME_CLEARS)


def resume_topic_run(run_id: str, user: dict) -> dict:
    """Re-queue an interrupted/failed run from its last valid checkpoint."""
    run = _run_row(run_id)
    if run is None:
        raise ValueError("run not found")
    if run["status"] in ("running", "done", "partially_completed"):
        raise ValueError("this run cannot be resumed")
    # A run stopped before its first checkpoint (interrupted while queued)
    # simply starts from the beginning: there is nothing to repeat.
    #
    # One transaction (Agent A): the status flip, the active-job check and the
    # new research job commit together under a lock on the run row, so two
    # concurrent Resume clicks cannot queue two jobs for one run, and the run
    # can never be left `running` without a job (D6).
    from . import research_worker

    job_id = None
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM research_runs WHERE id = %s FOR UPDATE",
                        (run_id,))
            locked = cur.fetchone()
            if locked is None:
                raise ValueError("run not found")
            if locked[0] in ("running", "done", "partially_completed"):
                raise ValueError("this run cannot be resumed")
            # Never run two jobs for one run at once: the second would repeat
            # work the first already checkpointed. Only the run's RESEARCH job
            # counts: its model-call jobs (TEXT/CREATIVE_INFERENCE) carry the
            # same run_id, and matching a leftover queued one used to return
            # "duplicate" without queuing research, leaving the run "running"
            # forever.
            cur.execute(
                "SELECT id, state FROM jobs WHERE payload->>'run_id' = %s "
                "AND kind LIKE 'research_topic.%%' "
                "AND state IN ('queued', 'running') ORDER BY created_at LIMIT 1",
                (run_id,),
            )
            active = cur.fetchone()
            # A deliberate resume gets a fresh budget: the deadline, its queue
            # credit and any park bookkeeping start again.
            cur.execute(
                "UPDATE research_runs SET cancel_requested = false, "
                "pause_requested = false, error = NULL, finished_at = NULL, "
                "status = 'running', stage = 'queued', "
                + _resume_counters_sql() + " WHERE id = %s", (run_id,),
            )
            if not active:
                # attempt_generation: a deliberate resume is a new bounded
                # attempt, so its job key must not collide with the previous
                # attempt's; the run row is locked above, so the count is stable.
                cur.execute(
                    "SELECT count(*) FROM jobs WHERE payload->>'run_id' = %s "
                    "AND kind LIKE 'research_topic.%%'", (run_id,))
                generation = int(cur.fetchone()[0])
                job_id = research_worker.enqueue(
                    cur, research_worker.KIND_TOPIC,
                    {"run_id": run_id, "topic_id": run["topic_id"],
                     "user_id": user["id"], "resume": True,
                     "mode": run.get("mode") or "daily"},
                    f"research:{run_id}:resume:{generation}",
                )
                cur.execute("UPDATE research_runs SET job_id = %s WHERE id = %s",
                            (job_id, run_id))
    if active:
        return {
            "run_id": run_id, "job_id": str(active[0]), "status": active[1],
            "stage": run["stage"] or "queued", "duplicate": True,
        }
    resumed_from = run["checkpoints"][-1] if run["checkpoints"] else None
    audit(user["id"], "research.resume", "research_run", run_id,
          {"from": resumed_from})
    return {
        "run_id": run_id, "job_id": job_id, "status": "running",
        "stage": run["stage"] or "queued", "resumed_from": resumed_from,
    }


def cancel_topic_run(run_id: str, user: dict) -> dict:
    run = _run_row(run_id)
    if run is None:
        raise ValueError("run not found")
    # A run parked for a local worker is still live: it is re-queued every 20 s
    # and stops at its next pickup once the flag is set.
    if run["status"] not in ("running", "waiting"):
        raise ValueError("only a running run can be cancelled")
    finalized = _stop_now(run_id)
    audit(user["id"], "research.cancel", "research_run", run_id,
          {"finalized": finalized})
    return {"run_id": run_id, "cancel_requested": True, "stopped": finalized}


CANCEL_ERROR = "cancelled by owner"


def _stop_now(run_id: str) -> bool:
    """Cancel immediately. Returns True when the run is already final.

    1. The flag is set, so a live executor stops at its next check.
    2. Every queued or running inference job of the run is failed: the device
       aborts a generation in progress at its next live-output post (it gets
       409), and the executor's wait on that job ends within one poll.
    3. Queued research jobs of the run are failed, so nothing restarts it.
    4. When no executor holds a live lease on the run (it was queued, parked
       or orphaned), the run is finalized here; there is nobody else to do it.
    """
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE research_runs SET cancel_requested = true WHERE id = %s",
                (run_id,),
            )
            cur.execute(
                "UPDATE jobs SET state = 'failed', error = %s, "
                "lease_expires_at = NULL, updated_at = now() "
                "WHERE state IN ('queued', 'running') "
                "AND kind IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE') "
                "AND payload->>'run_id' = %s",
                (CANCEL_ERROR, str(run_id)),
            )
            cur.execute(
                "UPDATE jobs SET state = 'failed', error = %s, updated_at = now() "
                "WHERE state = 'queued' AND kind = ANY(%s) "
                "AND payload->>'run_id' = %s",
                (CANCEL_ERROR, _current_research_kinds(), str(run_id)),
            )
            cur.execute(
                "SELECT 1 FROM jobs WHERE state = 'running' AND kind = ANY(%s) "
                "AND payload->>'run_id' = %s "
                "AND coalesce(heartbeat_at, updated_at) > now() - interval '90 seconds' "
                "LIMIT 1",
                (_current_research_kinds(), str(run_id)),
            )
            live = cur.fetchone() is not None
            if live:
                return False
            cur.execute(
                "UPDATE research_runs SET status = 'cancelled', error = %s, "
                "detail = 'Cancelled. Everything finished before the cancel is kept.', "
                "finished_at = now(), delivered_at = coalesce(delivered_at, now()) "
                "WHERE id = %s AND status IN ('running', 'waiting', 'paused')",
                (CANCEL_ERROR, run_id),
            )
            done = cur.rowcount > 0
    if done:
        finalize_run(run_id)
        ideas.fail_pending_scripts(run_id, "the research run was cancelled")
        try:
            from . import research_events

            research_events.emit(str(run_id), "pipeline_failed", "Cancelled by you",
                                 severity="warn")
        except Exception:  # noqa: BLE001
            pass
    return True


def pause_topic_run(run_id: str, user: dict) -> dict:
    """Request a safe-checkpoint pause. Symmetric to ``cancel_topic_run``,
    except nothing in progress is failed: ``resume_topic_run`` continues the
    exact same run from its last checkpoint, no different from resuming a
    failed one."""
    run = _run_row(run_id)
    if run is None:
        raise ValueError("run not found")
    if run["status"] not in ("running", "waiting"):
        raise ValueError("only a running run can be paused")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE research_runs SET pause_requested = true WHERE id = %s",
                (run_id,),
            )
    audit(user["id"], "research.pause_request", "research_run", run_id, {})
    return {"run_id": run_id, "pause_requested": True}


MAX_SCHEDULED_ATTEMPTS_PER_DAY = 2


def scheduled_attempts_since(topic_id: str, channel_id: str,
                             since: datetime.datetime) -> int:
    """Runs of this topic for this channel created since ``since`` (any status)."""
    rows = db.read(
        "SELECT count(*) FROM research_runs WHERE topic_id = %s AND channel_id = %s "
        "AND created_at >= %s", (topic_id, channel_id, since))
    return int(rows[0][0]) if rows else 0


def daily_topic_research() -> list[str]:
    """Daily scheduling for creator topics bound to a channel.

    Channel-less topics are skipped: they produced duplicate parent pipelines
    with no dashboard channel and no authorized worker ownership. A run missed
    while the machine was off is caught up once the local preferred hour has
    passed. Honest limit: a powered-off machine cannot run anything, and no
    cloud worker is assumed.
    """
    import zoneinfo

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, research_timezone, research_hour "
                "FROM creator_profiles WHERE daily_research_enabled = true"
            )
            profiles = cur.fetchall()
            # Only topics that belong to a channel owned by the profile user.
            cur.execute(
                "SELECT t.id::text, t.channel_id::text, p.user_id::text "
                "FROM topics t "
                "JOIN creator_channels c ON c.id = t.channel_id "
                "JOIN creator_profiles p ON p.id = c.profile_id "
                "WHERE t.enabled = true AND t.channel_id IS NOT NULL "
                "ORDER BY t.name"
            )
            bound = cur.fetchall()
    ran: list[str] = []
    by_user: dict[str, list[tuple[str, str]]] = {}
    for topic_id, channel_id, owner_id in bound:
        by_user.setdefault(owner_id, []).append((topic_id, channel_id))
    for user_id, tz_name, hour in profiles:
        try:
            now = datetime.datetime.now(zoneinfo.ZoneInfo(tz_name))
        except Exception:
            now = datetime.datetime.now(datetime.timezone.utc)
        # ``0`` is midnight ("always due"), not a missing value: `hour or 9`
        # silently turned it into 09:00 and made the schedule time-of-day
        # dependent (a topic due at 00:00 waited until 09:00).
        if now.hour < (9 if hour is None else int(hour)):
            continue
        local_midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for topic_id, channel_id in by_user.get(str(user_id), []):
            # A run that failed is not a reason to start another one every
            # scheduler tick for the rest of the day: at most
            # MAX_SCHEDULED_ATTEMPTS_PER_DAY starts per topic and channel since
            # the creator's own local midnight (one run, one retry).
            try:
                if scheduled_attempts_since(topic_id, channel_id, local_midnight) \
                        >= MAX_SCHEDULED_ATTEMPTS_PER_DAY:
                    continue
            except Exception:  # noqa: BLE001 - unknown count: do not stack runs
                continue
            try:
                result = start_topic_run(
                    topic_id, {"id": str(user_id)}, channel_id=channel_id,
                )
            except Exception:
                continue
            if not result.get("duplicate"):
                ran.append(topic_id)
    return ran


def _current_research_kinds() -> list:
    from . import research_worker

    return list(research_worker.KINDS)


def waiting_limit_seconds() -> int:
    """Waiting for a worker past this bound is not "still starting": it is
    stuck. Configurable (`research_wait_limit_seconds`), never unbounded."""
    return max(60, int(getattr(settings, "research_wait_limit_seconds", 900) or 900))
# A parked run whose own job is no longer queued or running has nothing left to
# resume it. Past this grace period (a park and its re-queue are two separate
# commits) it is reported as interrupted, not left "waiting" indefinitely.
ORPHAN_GRACE_MINUTES = 5


def reconcile_orphaned_waiting() -> int:
    """Interrupt `waiting` runs that nothing will ever resume. Runs on the
    scheduler tick, not only at API boot.

    Before parked runs were re-raised to the research worker, every parked run's
    job was marked done, so these runs sat "Waiting for an authorized local
    worker" forever, even with the worker online. Interrupted is truthful and
    resumable: Resume continues from the last checkpoint. Never raises.
    """
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs r SET status = 'interrupted', "
                    "finished_at = now(), "
                    "error = 'parked with nothing left to resume it', "
                    "detail = 'This run was parked, but no queued or running job "
                    "remained to resume it. Resume continues from the last "
                    "checkpoint.' "
                    "WHERE r.status = 'waiting' "
                    "AND r.created_at < now() - make_interval(mins => %s) "
                    "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = r.job_id "
                    "                AND j.state IN ('queued', 'running')) "
                    "RETURNING r.id::text",
                    (ORPHAN_GRACE_MINUTES,),
                )
                ids = [row[0] for row in cur.fetchall()]
    except Exception:  # noqa: BLE001 - a sweep is best effort
        return 0
    for run_id in ids:
        ideas.fail_pending_scripts(
            run_id, "the research run was interrupted before this script was "
            "written; Resume the run or Regenerate the script")
        try:
            from . import research_events

            research_events.emit(
                run_id, "pipeline_failed",
                "Interrupted: parked with nothing left to resume it",
                stage="queued", severity="warn",
            )
        except Exception:  # noqa: BLE001
            pass
    return len(ids)


_WAIT_LIMIT_DETAIL = (
    "Your computer did not pick this run up within {minutes} minutes. Everything "
    "finished so far is saved. Open ClipDesk on your computer, then Resume."
)
_ADMISSION_LIMIT_DETAIL = (
    "The research queue did not start this run within {minutes} minutes. Nothing "
    "was lost; Resume starts it."
)


def _interrupt_stale_waiting(cur) -> list[str]:
    """Stop `waiting` runs older than the wait limit, in the caller's
    transaction. Their queued inference and research jobs are failed so nothing
    resumes them behind the owner's back; Resume continues from the checkpoint.
    """
    limit = waiting_limit_seconds()
    cur.execute(
        "UPDATE research_runs r SET status = 'interrupted', "
        "error = 'waiting for worker timed out', detail = %s, "
        "finished_at = now() "
        "WHERE r.status = 'waiting' "
        "AND r.created_at < now() - make_interval(secs => %s) "
        "RETURNING id::text",
        (_WAIT_LIMIT_DETAIL.format(minutes=max(1, limit // 60)), limit),
    )
    stale_ids = [row[0] for row in cur.fetchall()]
    # Admission deadline (Agent A, scheduler): a run the research queue never
    # started (no checkpoint, its research job still queued) is stopped after
    # the same limit instead of showing "queued" forever. Resume starts it.
    cur.execute(
        "UPDATE research_runs r SET status = 'interrupted', "
        "error = 'not started in time', detail = %s, finished_at = now() "
        "WHERE r.status = 'running' AND r.stage = 'queued' "
        "AND COALESCE(jsonb_array_length(r.checkpoints), 0) = 0 "
        "AND r.created_at < now() - make_interval(secs => %s) "
        "AND EXISTS (SELECT 1 FROM jobs j WHERE j.id = r.job_id AND j.state = 'queued') "
        "RETURNING id::text",
        (_ADMISSION_LIMIT_DETAIL.format(minutes=max(1, limit // 60)), limit),
    )
    stale_ids += [row[0] for row in cur.fetchall()]
    if stale_ids:
        cur.execute(
            "UPDATE jobs j SET state = 'failed', "
            "error = 'parent research waiting timed out', "
            "updated_at = now() "
            "WHERE j.state = 'queued' "
            "AND j.kind IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE') "
            "AND j.payload->>'run_id' = ANY(%s)",
            (stale_ids,),
        )
        cur.execute(
            "UPDATE jobs j SET state = 'failed', "
            "error = 'the parent research run waited too long for a worker', "
            "updated_at = now() "
            "WHERE j.state = 'queued' AND j.kind = ANY(%s) "
            "AND j.payload->>'run_id' = ANY(%s)",
            (_current_research_kinds(), stale_ids),
        )
    return stale_ids


def expire_stale_waiting() -> int:
    """Scheduler sweep: enforce the wait limit while the API is up, not only
    at boot. Never raises."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                ids = _interrupt_stale_waiting(cur)
    except Exception:  # noqa: BLE001 - a sweep is best effort
        return 0
    for run_id in ids:
        ideas.fail_pending_scripts(
            run_id, "the research run waited too long for your computer before "
            "this script was written; Resume the run or Write script again")
        try:
            from . import research_events

            research_events.emit(
                run_id, "pipeline_failed",
                "Stopped: waited too long for your computer",
                stage="queued", severity="warn",
            )
        except Exception:  # noqa: BLE001
            pass
    return len(ids)


# A run stopped only because the computer was busy, or because the research
# queue had not reached it, is not a failed generation: nothing was wrong with
# the topic, and its own stop reason already says "resume when the computer is
# free". Resuming it by hand is the difference between a pipeline that finishes
# overnight and one that waits for the owner to notice, so the sweeper does it.
# Bounded per run, so a topic that genuinely cannot run is still reported
# rather than retried forever. Measured 2026-12-05: a run on the shared device
# exhausts its fresh 600 s budget every ~10-15 min of queueing, so a cap of 3
# stopped 8 of 31 runs mid-progress. 12 attempts is ~2 h of retries — enough
# for a 20-topic batch on one computer, still a real bound.
AUTO_RESUME_MAX = 12
# Stops a run can be recovered from. `failed` is deliberately absent: that is
# the honest "every source failed" answer, and retrying it until a provider
# comes back would burn device time for nothing.
AUTO_RESUME_STATUSES = ("budget_exhausted", "interrupted")
# A run that has been resumed this many times with no new checkpoint and no new
# idea is not recovering; it needs a human. Terminal, resumable by hand.
ATTENTION_STATUS = "attention_required"
STALL_LIMIT = 2
# A resumed run gets at least this long before it can be resumed again, so a
# run that stops immediately is not hot-looped by the per-minute sweeper.
AUTO_RESUME_COOLDOWN = 600.0


def _mark_attention_required(run_id: str, used: int, stalled: int) -> None:
    """Stop auto-resuming a run that is not making progress. Nothing is lost:
    checkpoints, stored concepts and ideas stay, and a creator can still Resume.
    """
    detail = (f"needs attention: {used} automatic resume(s) and no new progress "
              f"in {stalled} consecutive attempt(s). Completed stages and ideas "
              f"are kept; Resume continues from the last checkpoint.")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE research_runs SET status = %s, error = %s, "
                "detail = %s, finished_at = coalesce(finished_at, now()), "
                "counters = counters || jsonb_build_object("
                "'attention_required', true) WHERE id = %s",
                (ATTENTION_STATUS,
                 f"no progress after {used} automatic resumes", detail, run_id),
            )
    try:
        from . import research_events

        research_events.emit(run_id, "pipeline_attention_required", detail,
                             stage="queued", severity="warn")
    except Exception:  # noqa: BLE001
        pass


def reap_stale_device_leases() -> int:
    """Release leases whose device stopped responding, whichever device it was.

    Reaping used to run only inside a claiming device, so a worker that died
    left its jobs `running` forever and blocked that pool: measured 2026-12-07,
    two `lab_invent.v1` leases held by one device with heartbeats 16 and 31
    minutes old. A lease that has passed `lease_expires_at` is safe to requeue
    (bounded by attempts); the device's own running job is never touched.
    """
    try:
        from .worker_protocol import _reap_expired_leases

        return int(_reap_expired_leases(None) or 0)
    except Exception:  # noqa: BLE001 - a sweep must never block a claim
        return 0


def auto_resume_device_stops() -> int:
    """Re-queue runs stopped by their budget or by a wait, from their checkpoint.

    A run that ended `budget_exhausted` or `interrupted` is not a failed
    generation: its completed stages are checkpointed, so resuming continues
    from the last one instead of repeating work. A cancelled or paused run is
    never touched.

    Recovery is bounded and evidence-based rather than a plain retry counter:
    a cooldown keeps the sweeper from hot-looping, and a run that resumes
    without adding a checkpoint or an idea twice in a row becomes
    `attention_required` instead of being resumed forever.
    """
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id::text, r.counters, r.error, r.ideas_count, "
                "jsonb_array_length(coalesce(r.checkpoints, '[]'::jsonb)), "
                "(SELECT j.payload->>'user_id' FROM jobs j "
                " WHERE j.payload->>'run_id' = r.id::text "
                " AND j.kind = ANY(%s) "
                " ORDER BY j.created_at DESC LIMIT 1) "
                "FROM research_runs r "
                "WHERE r.status = ANY(%s) "
                "AND r.cancel_requested = false AND r.pause_requested = false",
                (_current_research_kinds(), list(AUTO_RESUME_STATUSES)),
            )
            rows = cur.fetchall()
    now = time.time()
    resumed = 0
    # A run blocked only by the machine's resources is not stuck: it resumes
    # when they return. Resuming it now would burn a progress stall and could
    # mark it attention_required while the deferral is still in force
    # (Mission 030.1: a battery deferral must not become a permanent stop).
    try:
        from . import golden_time

        if golden_time.resource_limit_blockers():
            return resumed
    except Exception:  # noqa: BLE001 - recovery must never raise
        pass
    for run_id, counters, error, ideas, checkpoints, user_id in rows:
        if not user_id:
            continue
        c = counters or {}
        used = int(c.get("auto_resumes") or 0)
        if used >= AUTO_RESUME_MAX:
            _mark_attention_required(run_id, used, int(c.get("stalled_resumes") or 0))
            continue
        if now < float(c.get("resume_after_epoch") or 0.0):
            continue
        progress = int(ideas or 0) + int(checkpoints or 0)
        last = c.get("progress_at_resume")
        stalled = int(c.get("stalled_resumes") or 0)
        if c.get("park_reason") == "resources":
            # A resource deferral is not a stall: the run stopped because the
            # machine could not carry the model call, not because it is stuck.
            stalled = 0
        elif last is not None and progress <= float(last):
            stalled += 1
        else:
            stalled = 0
        if stalled >= STALL_LIMIT:
            _mark_attention_required(run_id, used, stalled)
            continue
        try:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE research_runs SET counters = counters || %s::jsonb "
                        "WHERE id = %s",
                        (json.dumps({
                            "auto_resumes": used + 1,
                            "stalled_resumes": stalled,
                            "progress_at_resume": progress,
                            "resume_after_epoch": now + AUTO_RESUME_COOLDOWN,
                        }), run_id),
                    )
            resume_topic_run(run_id, {"id": user_id})
        except ValueError:
            continue
        resumed += 1
        try:
            from . import research_events

            research_events.emit(
                run_id, "pipeline_resumed",
                f"Resumed automatically after: {error or 'a busy computer'}",
                stage="queued", severity="info",
            )
        except Exception:  # noqa: BLE001
            pass
    return resumed


# ---scheduler deferral: finish nearly-done artifacts before starting new work ---
#
# The owner approved this as standing behaviour, not a one-off: when valuable
# work is nearly finished (an approved idea's script, a production package),
# new research missions wait. Deferred runs keep every checkpoint, stored
# concept and idea, and resume automatically when the higher-priority queue
# drains. `attention_required` runs are never deferred or resumed this way —
# they have a real blocker a human must clear.
DEFERRED_MARKER = "deferred_by_scheduler"
# Kinds that outrank fresh research (see scheduler.INTERACTIVE_KINDS).
HIGH_PRIORITY_KINDS = (
    "video_script", "video_script_part", "production_package",
    "production_package_fill", "story_treatment",
)
_RESUME_BATCH = 2


def defer_active_research(autonomous_only: bool = False,
                          reason: str | None = None) -> int:
    """Checkpoint and defer running research so nearly-finished artifacts win.

    Nothing is failed or deleted: the run stops at its next checkpoint and its
    evidence, candidates and ideas stay. Only runs that were not already paused
    or cancelled are touched.

    ``autonomous_only`` defers just the scheduled (``mode = 'daily'``) runs, for
    a brief the creator explicitly asked for: their request gets the computer
    and the scheduled background work resumes when it drains.
    """
    scope = " AND mode = 'daily'" if autonomous_only else ""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE research_runs SET pause_requested = true, "
                "counters = counters || jsonb_build_object(%s, true) "
                "WHERE status IN ('running', 'waiting') "
                "AND cancel_requested = false AND pause_requested = false "
                f"AND COALESCE(counters->>%s, '') <> 'true'{scope} "
                "RETURNING id::text",
                (DEFERRED_MARKER, DEFERRED_MARKER),
            )
            ids = [r[0] for r in cur.fetchall()]
    message = (reason or "Deferred: a nearly-finished artifact has the "
               "computer. Resumes automatically when it is done.")
    for run_id in ids:
        try:
            from . import research_events

            research_events.emit(run_id, "pipeline_deferred", message,
                                 stage="queued", severity="info")
        except Exception:  # noqa: BLE001
            pass
    return len(ids)


def resume_deferred_research() -> int:
    """Resume scheduler-deferred research, a few at a time, when nothing more
    valuable is waiting. Never touches `attention_required` runs."""
    # Resume only when neither a nearly-finished artifact nor another brief is
    # using the computer: a deferred run must not return to compete with the
    # creator's own request.
    row = db.read(
        "SELECT count(*) FROM jobs WHERE state IN ('queued', 'running') "
        "AND (payload->>'kind' = ANY(%s) OR payload->>'kind' = ANY(%s))",
        (list(HIGH_PRIORITY_KINDS), list(_current_research_kinds())), fetch="one",
    )
    if row and int(row[0] or 0) >= _RESUME_BATCH:
        return 0
    rows = db.read(
        "SELECT r.id::text, "
        "(SELECT j.payload->>'user_id' FROM jobs j "
        " WHERE j.payload->>'run_id' = r.id::text "
        " AND j.kind = ANY(%s) ORDER BY j.created_at DESC LIMIT 1) "
        "FROM research_runs r WHERE r.status = 'paused' "
        "AND r.counters->>%s = 'true' AND r.cancel_requested = false "
        "ORDER BY r.created_at LIMIT %s",
        (_current_research_kinds(), DEFERRED_MARKER, _RESUME_BATCH),
    ) or []
    resumed = 0
    for run_id, user_id in rows:
        if not user_id:
            continue
        try:
            resume_topic_run(run_id, {"id": user_id})
            resumed += 1
        except ValueError:
            continue
    return resumed


def prioritize_high_value_work() -> dict:
    """The standing priority rule, run by the per-minute sweeper.

    While an approved idea's script or a production package is waiting on the
    computer, new research is checkpointed and deferred; when that work drains,
    deferred research resumes a few runs at a time. Lower-priority work is
    delayed, never cancelled, and cannot starve forever.
    """
    row = db.read(
        "SELECT count(*) FROM jobs WHERE state IN ('queued', 'running') "
        "AND payload->>'kind' = ANY(%s)",
        (list(HIGH_PRIORITY_KINDS),), fetch="one",
    )
    busy = bool(row and int(row[0] or 0))
    if busy:
        return {"deferred": defer_active_research(), "resumed": 0,
                "high_priority_jobs": int(row[0] or 0)}
    return {"deferred": 0, "resumed": resume_deferred_research(),
            "high_priority_jobs": 0}


def recover_interrupted() -> int:
    """Mark orphan runs interrupted; a run with a live lease belongs to a worker.

    The job itself is reaped back to ``queued`` by the research runner, so a
    completed stage is never executed twice. Stale ``waiting`` runs (no worker
    arrived within ``waiting_limit_seconds()``) are interrupted with an actionable error;
    their orphaned queued inference children are failed, not completed.
    """
    with db.session() as conn:
        with conn.cursor() as cur:
            # Only a run nothing will continue: its job is gone or finished, or
            # it is `running` with a dead lease. A run whose job is still
            # `queued` is waiting its turn and is left alone — before this,
            # every API restart (any deployment on the shared database) marked
            # every queued run "interrupted" a few minutes after it was started.
            cur.execute(
                "UPDATE research_runs r SET status = 'interrupted', "
                "error = 'interrupted before completion', finished_at = now() "
                "WHERE r.status = 'running' AND r.topic_id IS NOT NULL "
                "AND NOT EXISTS ("
                "  SELECT 1 FROM jobs j WHERE j.id = r.job_id AND ("
                "    j.state = 'queued' OR (j.state = 'running' "
                "    AND (j.heartbeat_at IS NULL "
                "         OR j.heartbeat_at > now() - interval '15 minutes')))"
                ")"
            )
            interrupted = cur.rowcount
            interrupted += len(_interrupt_stale_waiting(cur))
            # A job left `running` by a dead worker blocks the run's own Resume
            # button (resume sees an active job and returns a duplicate). Reclaim
            # those leases at boot so the owner can continue immediately.
            cur.execute(
                "UPDATE jobs j SET state = 'queued', locked_by = NULL, "
                "available_at = now(), updated_at = now() "
                "WHERE j.kind = ANY(%s) AND j.state = 'running' "
                "AND (j.heartbeat_at IS NULL "
                "     OR j.heartbeat_at < now() - interval '15 minutes')",
                (_current_research_kinds(),),
            )
            # An interrupted run's own queued research job must not be claimed
            # and silently re-executed; fail it so the live queue drains and the
            # owner sees the truth instead of a pile of "Queued" research.
            cur.execute(
                "UPDATE jobs j SET state = 'failed', "
                "error = 'the parent research run was interrupted', "
                "updated_at = now() "
                "WHERE j.state = 'queued' "
                "AND j.kind IN ('research_topic.v2', 'research_deepen.v2') "
                "AND j.payload->>'run_id' IN ("
                "  SELECT id::text FROM research_runs WHERE status = 'interrupted'"
                ")"
            )
            return interrupted


def _serialize_run(row) -> dict:
    return {
        "id": str(row[0]),
        "topic_id": str(row[1]) if row[1] else None,
        "status": row[2],
        "stage": row[3],
        "detail": row[4],
        "counters": row[5],
        "source_counts": row[6],
        "ideas_count": row[7],
        "fallback": row[8],
        "source_fallback": row[9],
        "ai_fallback": row[10],
        "error": row[11],
        "result": row[12],
        "created_at": row[13].isoformat() if row[13] else None,
        "finished_at": row[14].isoformat() if row[14] else None,
        "cancel_requested": bool(row[15]) if len(row) > 15 else False,
        "job_id": str(row[16]) if len(row) > 16 and row[16] else None,
        "checkpoints": list(row[17]) if len(row) > 17 and row[17] else [],
        "channel_id": str(row[18]) if len(row) > 18 and row[18] else None,
        "mode": row[19] if len(row) > 19 and row[19] else "daily",
    }


RUN_SELECT = (
    "r.id, r.topic_id, r.status, r.stage, r.detail, r.counters, r.source_counts, "
    "r.ideas_count, r.fallback, r.source_fallback, r.ai_fallback, r.error, "
    "r.result, r.created_at, r.finished_at, r.cancel_requested, r.job_id, "
    "r.checkpoints, r.channel_id, r.mode"
)


def get_run(run_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {RUN_SELECT} FROM research_runs r WHERE r.id = %s", (run_id,)
            )
            row = cur.fetchone()
    return _serialize_run(row) if row else None


def recent_runs(topic_id: str | None = None, channel_id: str | None = None,
                limit: int = 10) -> list[dict]:
    query = f"SELECT {RUN_SELECT} FROM research_runs r"
    params: tuple = ()
    where: list[str] = []
    if topic_id:
        where.append("r.topic_id = %s")
        params += (topic_id,)
    if channel_id:
        where.append("r.channel_id = %s")
        params += (channel_id,)
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY r.created_at DESC LIMIT %s"
    params += (limit,)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    return [_serialize_run(r) for r in rows]


def evidence_for(topic_id: str, limit: int = 50) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT provider, method, source_url, external_id, title, summary, "
                "published_at, retrieved_at, allowed_usage, fingerprint "
                "FROM evidence_items WHERE topic_id = %s ORDER BY retrieved_at DESC LIMIT %s",
                (topic_id, limit),
            )
            rows = cur.fetchall()
    return [
        {
            "provider": r[0], "method": r[1], "source_url": r[2], "external_id": r[3],
            "title": r[4], "summary": r[5],
            "published_at": r[6].isoformat() if r[6] else None,
            "retrieved_at": r[7].isoformat() if r[7] else None,
            "allowed_usage": r[8], "fingerprint": connectors.logical_fingerprint(r[9]),
        }
        for r in rows
    ]
