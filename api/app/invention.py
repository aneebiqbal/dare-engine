"""Creative Invention Lab: six specialists, twelve mechanisms, deterministic gates.

The lab answers one question: what is a genuinely original, filmable short video
for this topic that a newcomer understands and cares about? A broad subject is
not a video, so the module is built in two layers, mirroring ``creative.py``:

* deterministic — breadth rejection, duplication against the channel's ideas and
  the lab's own earlier runs, mechanism diversity and the ten-criteria ranking.
  Tests exercise these with synthetic input and no model.
 * model — one bounded call proposes a pool sized by the run's budget, one critic call
  rejects the boring/predictable/impractical with a written reason.

Nothing here treats the model's words as evidence: every candidate must cite a
stored evidence id, and an uncited candidate is dropped before it can be shown.
An empty or broad result is a visible ``failed`` run, never an empty success.
"""
from __future__ import annotations

import json
import re
import threading
import time
import traceback
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import creative, db, intelligence, playbook, research_worker
from .ai import (reset_queue_credit, run_ai, set_research_deadline,
                 set_research_run_id)
from .config import settings
from .remote_inference import RemotePending, RunBudgetSpent, RunCancelled
from .users import current_user

router = APIRouter(tags=["lab"])

# A job kind of its own, but the same Postgres queue, the same deployment and
# contract stamp as the research jobs, and the same capability fence that keeps
# the media worker and paired devices from claiming it.
KIND_LAB = "lab_invent.v1"
POLL_SECONDS = 1.0
SELECT_LIMIT = 5
MIN_POOL = 5
MAX_POOL = 8


def _pool_size(mode: str) -> tuple[int, int]:
    """Pool bounds per mode.

    One candidate costs roughly 500 output tokens. A 16-candidate pool
    measured about 8 minutes on the 27B and missed a 300s daily budget.
    Deep mode's budget is 900s, which is where 10-16 premises fit.
    """
    if mode == "quick":
        return 4, 6
    if mode == "deep":
        return 10, 16
    return MIN_POOL, MAX_POOL

# The instruction lenses the lab draws from. A candidate names exactly one.
# The playbook owns the list so prompts and gates share one catalog.
MECHANISMS = tuple(item[0] for item in playbook.CREATIVE_MECHANISMS)
MECHANISM_BRIEF = {item[0]: item[1] for item in playbook.CREATIVE_MECHANISMS}
HUMOR_MECHANISMS = {item[0] for item in playbook.CREATIVE_MECHANISMS if item[2]}
VISUAL_MECHANISMS = {item[0] for item in playbook.CREATIVE_MECHANISMS if item[3]}

# The critic's defects that reject a candidate outright. The rest are recorded
# as reasons and lower the ranking; a model criticism is never ground truth.
CRITIC_BLOCKING = frozenset({
    "GENERIC_TOPIC", "GENERIC_TUTORIAL", "LISTICLE", "COPIED_CONCEPT",
    "NO_DIFFERENTIATION", "REPETITIVE_FORMAT", "NEAR_DUPLICATE_PREMISE",
    "IMPLAUSIBLE_PRODUCTION", "FORCED_COMPARISON", "SPOILED_HOOK",
    "RESTATED_SOURCE", "EVIDENCE_MISMATCH",
    "TECHNICAL_EXPLANATION", "BORING_SUMMARY", "ARTICLE_RECOMMENDATION",
    "PREDICTABLE_TRY", "EMPTY_HUMOR",
})

SPECIALISTS = (
    "THE INVENTOR finds unconventional premises and useful inventions. "
    "THE COMEDY WRITER finds relatable humor, absurd contrast and visual jokes. "
    "THE STORYTELLER builds escalation and a real payoff. "
    "THE AUDIENCE STRATEGIST asks whether a newcomer can understand it and care. "
    "THE CREATIVE CRITIC rejects the boring, the predictable, the repetitive and "
    "the impractical, and writes the reason. "
    "THE PRODUCER makes the strongest idea recordable on the gear this creator "
    "actually has."
)

def lab_system(creator: dict | None = None) -> str:
    """Bounded lab system prompt with this channel's creative DNA (not engine defaults)."""
    return (
        "You are a room of six specialists inventing short-video concepts for one "
        "creator and one topic. " + SPECIALISTS + "\n"
        + playbook.dna_line(playbook.creative_dna(creator)) + "\n"
        "Every candidate uses exactly ONE mechanism from the list. Vary the "
        "mechanisms. A broad subject is NOT a video. Reject technical explainers, "
        "generic tutorials, product summaries, article recommendations, and "
        "'I try X' packaging when the try is not the hook. Each candidate names a "
        "specific audience problem, one sentence a stranger would click, a humor "
        "mechanism that is the comic logic rather than a random joke, and something "
        "the viewer watches happen on camera. Never invent a source, a statistic "
        "or a personal experience. Every candidate cites at least one evidence id "
        "exactly. Return JSON only."
    )

LAB_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "minItems": MIN_POOL,
            "maxItems": MAX_POOL,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 12, "maxLength": 120},
                    "premise": {"type": "string", "minLength": 20, "maxLength": 220},
                    "audience": {"type": "string", "minLength": 3, "maxLength": 60},
                    "reason_to_watch": {"type": "string", "minLength": 10, "maxLength": 140},
                    "audience_problem": {"type": "string", "minLength": 10, "maxLength": 160},
                    "originality_note": {"type": "string", "maxLength": 160},
                    "humor_mechanism": {"type": "string", "maxLength": 160},
                    "twist": {"type": "string", "maxLength": 160},
                    "visual_direction": {"type": "string", "maxLength": 200},
                    "viewer_payoff": {"type": "string", "maxLength": 160},
                    "effort": {"type": "string", "enum": ["quick", "moderate", "heavy"]},
                    "resources": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
                    "source_ids": {"type": "array", "minItems": 1, "maxItems": 4,
                                   "items": {"type": "string"}},
                    "mechanism": {"type": "string", "enum": list(MECHANISMS)},
                    "specialist_notes": {"type": "object"},
                },
                "required": ["title", "premise", "audience", "reason_to_watch",
                             "audience_problem", "humor_mechanism", "source_ids",
                             "mechanism", "effort"],
            },
        }
    },
    "required": ["candidates"],
}

_CONTRAST = re.compile(
    r"\b(but|yet|instead|actually|expect\w*|assum\w*|wrong|nobody|no one|"
    r"unexpect\w*|contrary|twist|contrast)\b", re.I,
)


# --- deterministic helpers ----------------------------------------------------

def _filled(text, min_len: int) -> bool:
    return len((text or "").strip()) >= min_len


def _concept_view(candidate: dict) -> dict:
    """The concept shape ``creative`` reads: premise, demonstration, payoff."""
    return {
        "premise": candidate.get("premise") or "",
        "demonstration": candidate.get("visual_direction") or "",
        "visible_result": candidate.get("viewer_payoff") or "",
        "audience_problem": candidate.get("audience_problem") or "",
        "unique_contribution": candidate.get("originality_note") or "",
        "archetype": candidate.get("mechanism") or "",
        "effort": candidate.get("effort") or "moderate",
    }


def _mechanism_brief() -> str:
    return "\n".join(f"- {name}: {MECHANISM_BRIEF[name]}" for name in MECHANISMS)


def _avoid_text(steer: dict) -> str:
    """The explicit avoid/steer block for 'research again'. Bounded."""
    parts: list[str] = []
    titles = [str(t)[:140] for t in (steer.get("titles")
                                     or steer.get("existing_titles") or []) if str(t).strip()]
    if titles:
        parts.append(
            "Already explored for this topic. Do NOT repeat, reword or lightly "
            "vary these concepts; find a different direction:\n"
            + "\n".join(f"- {t}" for t in titles[:25])
        )
    mechanisms = [str(m)[:60] for m in (steer.get("mechanisms") or []) if str(m).strip()]
    if mechanisms:
        parts.append(
            "Mechanisms already used. Choose a different mechanism for every new "
            "candidate:\n" + "\n".join(f"- {m}" for m in mechanisms[:12])
        )
    if steer.get("research_again"):
        parts.append("This is a 'research again' request: explore genuinely "
                     "different directions from everything above.")
    if steer.get("prompt"):
        parts.append(str(steer["prompt"]).strip()[:400])
    if steer.get("note"):
        parts.append(f"Creator note: {str(steer['note']).strip()[:300]}")
    memory = steer.get("memory_block") or ""
    if memory:
        parts.append(str(memory)[:1200])
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


def packaging_pack(candidate: dict) -> list[dict]:
    """Three deterministic title/thumbnail directions. No extra model call."""
    title = (candidate.get("title") or "").strip()
    visual = (candidate.get("visual_direction") or "").strip()
    twist = (candidate.get("twist") or "").strip()
    humor = (candidate.get("humor_mechanism") or "").strip()
    payoff = (candidate.get("viewer_payoff") or "").strip()
    problem = (candidate.get("audience_problem") or "").strip()
    focal = visual or payoff or title
    packs = [
        {
            "title": title[:120],
            "thumbnail": {
                "composition": "close subject mid-action",
                "focal_point": focal[:120],
                "contrast": "before vs after in one frame" if twist else "face vs result",
                "text": " ".join(title.split()[:4])[:24],
                "curiosity": (twist or humor or problem)[:120],
            },
        },
        {
            "title": ((twist or humor or problem)[:90] or title)[:120],
            "thumbnail": {
                "composition": "wide setup then inset result",
                "focal_point": (payoff or visual or title)[:120],
                "contrast": "expectation vs what happens",
                "text": " ".join((twist or title).split()[:3])[:24],
                "curiosity": (humor or problem or title)[:120],
            },
        },
        {
            "title": ((problem or payoff or title)[:90])[:120],
            "thumbnail": {
                "composition": "hands-on demo, readable UI or prop",
                "focal_point": (visual or payoff or title)[:120],
                "contrast": "mundane tool doing something unexpected",
                "text": " ".join((payoff or title).split()[:4])[:24],
                "curiosity": (candidate.get("reason_to_watch") or title)[:120],
            },
        },
    ]
    return packs


def enrich_idea_artifact(candidate: dict) -> dict:
    """Additive idea fields the creative contract expects on a selected concept."""
    out = dict(candidate)
    effort = (out.get("effort") or "moderate").lower()
    level = {"quick": "easy", "moderate": "moderate", "heavy": "hard"}.get(effort, "moderate")
    out["premise_sentence"] = out.get("premise") or ""
    out["target_audience"] = out.get("audience") or ""
    out["supporting_evidence_ids"] = list(out.get("source_ids") or out.get("evidence_ids") or [])
    out["original_contribution"] = out.get("originality_note") or ""
    out["production_effort"] = {
        "level": level,
        "why": (out.get("resources") and ", ".join(out["resources"][:3]))
               or f"{level} one-sitting record",
    }
    out["required_resources"] = list(out.get("resources") or [])
    out["packaging"] = packaging_pack(out)
    out["readiness"] = "concept_ready"
    out["exploratory"] = False
    out["critic_notes"] = [
        str(n.get("reason") or n.get("defect") or n)[:200]
        for n in (out.get("critic") or [])
    ][:8]
    notes = out.get("specialist_notes") or {}
    if isinstance(notes, dict):
        out["specialist_notes"] = {
            **notes,
            "producer": notes.get("producer") or out["production_effort"]["why"],
        }
    return out


def shape_lab_candidates(raw_candidates, labelled) -> list[dict]:
    """Model candidates as the lab stores them. An uncited candidate is dropped."""
    known = {item["id"]: item for item in labelled}
    out: list[dict] = []
    for raw in raw_candidates or []:
        raw = dict(raw)
        cited = [i for i in (raw.pop("source_ids", None) or []) if i in known]
        if not cited:
            continue  # never fabricate evidence
        mechanism = (raw.get("mechanism") or "").strip()
        notes = raw.get("specialist_notes")
        if isinstance(notes, str):
            notes = {"critic": notes} if notes.strip() else {}
        elif not isinstance(notes, dict):
            notes = {}
        notes = {str(k)[:40]: str(v)[:400] for k, v in notes.items() if str(v).strip()}
        candidate = {
            "title": " ".join(str(raw.get("title") or "").split()),
            "premise": " ".join(str(raw.get("premise") or "").split()),
            "audience": " ".join(str(raw.get("audience") or "").split()),
            "reason_to_watch": " ".join(str(raw.get("reason_to_watch") or "").split()),
            "audience_problem": " ".join(str(raw.get("audience_problem") or "").split()),
            "originality_note": " ".join(str(raw.get("originality_note") or "").split()),
            "humor_mechanism": " ".join(str(raw.get("humor_mechanism") or "").split()),
            "twist": " ".join(str(raw.get("twist") or "").split()),
            "visual_direction": " ".join(str(raw.get("visual_direction") or "").split()),
            "viewer_payoff": " ".join(str(raw.get("viewer_payoff") or "").split()),
            "effort": (raw.get("effort") or "moderate").strip().lower(),
            "resources": [str(r)[:120] for r in (raw.get("resources") or [])][:8],
            "mechanism": mechanism,
            "specialist_notes": notes,
            "promise": " ".join(str(raw.get("reason_to_watch") or "").split()),
            "angle": mechanism,
            "source_ids": cited,
            "sources": [known[i]["url"] for i in cited],
            "evidence_refs": [
                {"id": i, "title": known[i]["title"], "url": known[i]["url"],
                 "provider": known[i]["provider"], "authority": known[i]["authority"],
                 "published_at": known[i].get("published_at"),
                 "summary": known[i].get("summary")}
                for i in cited
            ],
        }
        candidate["concept"] = _concept_view(candidate)
        out.append(candidate)
    return out


def reject_broad(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """Deterministic breadth gate. Returns (kept, rejected-with-reasons).

    Mirrors the creative gate: a title that names a broad subject or uses
    generic packaging is refused even when the fields are filled, and a
    candidate with no premise, audience or reason to watch is incomplete.
    """
    kept: list[dict] = []
    rejected: list[dict] = []
    for candidate in candidates:
        title = (candidate.get("title") or "").strip()
        gates: list[str] = []
        if len(title) < 12:
            gates.append("too_short")
        elif creative.title_specificity(title) < 2:
            gates.append("broad_subject")
        elif creative.GENERIC_TITLE.search(title):
            gates.append("generic_packaging")
        if not _filled(candidate.get("premise"), 20):
            gates.append("thin_premise")
        if not _filled(candidate.get("audience"), 3):
            gates.append("missing_audience")
        if not _filled(candidate.get("reason_to_watch"), 10):
            gates.append("missing_reason_to_watch")
        if not (candidate.get("mechanism") or "").strip():
            gates.append("missing_mechanism")
        for code in creative.entertainment_block_codes(candidate):
            lowered = code.lower()
            if lowered not in gates:
                gates.append(lowered)
        # The lab always asks for comic logic. A missing field is the same
        # failure as a joke stub. Ideation leaves legacy rows without the field.
        if "empty_humor" not in gates and not creative.humor_is_meaningful(
                candidate.get("humor_mechanism") or ""):
            gates.append("empty_humor")
        if gates:
            rejected.append({
                "title": title, "mechanism": candidate.get("mechanism") or "",
                "premise": (candidate.get("premise") or "")[:200],
                "stage": "breadth", "reasons": gates,
            })
        else:
            kept.append(candidate)
    return kept, rejected


def dedupe_pool(candidates: list[dict], prior: list[dict]) -> tuple[list[dict], list[dict]]:
    """Drop rewordings of each other and of what the channel already has.

    Reuses ``intelligence.dedupe_concepts`` so the lab and the research pipeline
    agree on what a duplicate is; the rejection keeps the full record and the
    title it repeats.
    """
    by_title = {(c.get("title") or "").strip().lower(): c for c in candidates}
    kept, dropped = intelligence.dedupe_concepts(candidates, prior, [])
    rejected = []
    for item in dropped:
        candidate = by_title.get((item.get("title") or "").strip().lower(), {})
        rejected.append({
            "title": item.get("title"),
            "mechanism": candidate.get("mechanism") or "",
            "premise": (candidate.get("premise") or "")[:200],
            "stage": "dedupe",
            "reasons": item.get("gates") or [],
            "similar_to": item.get("similar_to"),
        })
    return kept, rejected


def apply_critic(candidates: list[dict], criticisms: list[dict]) -> tuple[list[dict], list[dict]]:
    """Record the critic's reasons; reject the ones its defect blocks.

    A criticism is never ground truth: only a blocking defect refuses a
    candidate, and the written reason travels with it.
    """
    by_index: dict[int, list[dict]] = {}
    for item in criticisms or []:
        index = item.get("index")
        if isinstance(index, int):
            by_index.setdefault(index, []).append(item)
    kept: list[dict] = []
    rejected: list[dict] = []
    for index, candidate in enumerate(candidates):
        notes = by_index.get(index, [])
        candidate["critic"] = notes
        reasons = [str(n.get("reason") or "").strip() for n in notes if n.get("reason")]
        blocking = [n for n in notes if n.get("defect") in CRITIC_BLOCKING]
        if blocking:
            rejected.append({
                "title": candidate.get("title"),
                "mechanism": candidate.get("mechanism") or "",
                "premise": (candidate.get("premise") or "")[:200],
                "stage": "critic",
                "reasons": reasons or [f"blocking defect: {blocking[0].get('defect')}"],
            })
        else:
            kept.append(candidate)
    return kept, rejected


def _channel_alignment(candidate: dict, creator: dict | None) -> int:
    """0-4 overlap with the channel's own niche, audience and pillars."""
    creator = creator or {}
    strategy = creator.get("strategy") if isinstance(creator.get("strategy"), dict) else {}
    pillars = creator.get("content_pillars") or strategy.get("content_pillars") or []
    if isinstance(pillars, str):
        pillars = [pillars]
    context = " ".join(str(x) for x in (creator.get("niche"), creator.get("audience"),
                                        *pillars) if x)
    if not context:
        return 1  # no persona: neutral, not a penalty
    terms = creative._terms(" ".join(
        candidate.get(k) or "" for k in ("title", "premise", "audience_problem")))
    shared = terms & (creative._terms(context) - creative._GENERIC_VERBS)
    if not shared:
        return 0
    return 2 if len(shared) < 3 else 3


def score_concept(candidate: dict, records: list[dict], creator: dict | None,
                  prior: list | None = None) -> dict:
    """The ten lab criteria, 0-4 each, deterministic. Never a gate.

    The subjective dimensions reuse ``creative.quality_scores`` (curiosity,
    originality, audience relevance, payoff, feasibility) and
    ``creative.evidence_score``; clarity, humor and visual potential are read
    from the candidate's own fields and mechanism, so no model can raise its
    own score.
    """
    scores = creative.quality_scores(candidate, records, creator, prior)
    evidence = creative.evidence_score(candidate, records)
    title = candidate.get("title") or ""
    premise = candidate.get("premise") or ""
    reason = candidate.get("reason_to_watch") or ""
    humor = candidate.get("humor_mechanism") or ""
    twist = candidate.get("twist") or ""
    visual = candidate.get("visual_direction") or ""
    mechanism = (candidate.get("mechanism") or "").strip().lower()

    clarity = 0
    if creative.title_specificity(title) >= 3:
        clarity += 1
    if len(premise) >= 40:
        clarity += 1
    if len(reason) >= 20:
        clarity += 1
    if _filled(candidate.get("audience_problem"), 15):
        clarity += 1

    humor_potential = 0
    if _filled(humor, 8):
        humor_potential += 1
    if _filled(twist, 15):
        humor_potential += 1
    if mechanism in HUMOR_MECHANISMS:
        humor_potential += 1
    if _CONTRAST.search(f"{premise} {twist}"):
        humor_potential += 1

    visual_potential = 0
    if _filled(visual, 15):
        visual_potential += 1
    if creative.payoff_device(candidate):
        visual_potential += 1
    if creative._ARTIFACT.search(visual):
        visual_potential += 1
    if mechanism in VISUAL_MECHANISMS:
        visual_potential += 1

    out = {
        "originality": scores["originality"]["score"],
        "audience_appeal": scores["audience_relevance"]["score"],
        "clarity": min(4, clarity),
        "humor_potential": min(4, humor_potential),
        "curiosity": scores["curiosity"]["score"],
        "visual_potential": min(4, visual_potential),
        "payoff": scores["payoff"]["score"],
        "ease_of_production": scores["feasibility"]["score"],
        "channel_alignment": _channel_alignment(candidate, creator),
        "evidence_quality": evidence["score"],
    }
    out["total"] = sum(out.values())
    return out


def select_concepts(scored: list[dict], limit: int = SELECT_LIMIT) -> tuple[list[dict], list[dict]]:
    """Strongest first, one per mechanism while the pool offers enough.

    ``scored`` holds ``index``, ``mechanism`` and ``scores``. Returns
    ``(selected, rejected)``; a rejected candidate names whether it lost on
    rank or repeated a mechanism.
    """
    ordered = sorted(scored, key=lambda s: (-s["scores"]["total"], s["index"]))
    first_of: dict[str, int] = {}
    for entry in ordered:
        first_of.setdefault((entry.get("mechanism") or "").strip().lower(), entry["index"])
    selected: list[dict] = []
    used: set[str] = set()
    deferred: list[dict] = []
    for entry in ordered:
        mechanism = (entry.get("mechanism") or "").strip().lower()
        if mechanism and mechanism in used:
            deferred.append(entry)
        else:
            selected.append(entry)
            used.add(mechanism)
    # Not enough distinct mechanisms: fill with the strongest repeats rather
    # than return fewer than the lab promised.
    for entry in deferred:
        if len(selected) >= limit:
            break
        selected.append(entry)
    selected = selected[:limit]
    chosen = {entry["index"] for entry in selected}
    rejected = []
    for entry in ordered:
        if entry["index"] in chosen:
            continue
        mechanism = (entry.get("mechanism") or "").strip().lower()
        reason = ("repeated_mechanism"
                  if entry["index"] != first_of.get(mechanism, entry["index"])
                  else "lower_ranked")
        rejected.append({**entry, "reason": reason})
    return selected, rejected


# --- prompt and generation -----------------------------------------------------

def _prompt(topic: dict, records: list[dict], creator: dict | None,
            steer: dict, labelled: list[dict],
            pool: tuple[int, int] = (MIN_POOL, MAX_POOL)) -> str:
    shown = [
        {"id": item["id"], "authority": item["authority"], "title": item["title"],
         "date": str(item.get("published_at") or "")[:10] or None,
         "summary": item["summary"]}
        for item in labelled
    ]
    return (
        intelligence.creator_brief(creator, topic)
        + playbook.dna_line(playbook.creative_dna(creator)) + "\n"
        + f"Topic: {topic['name']}\n"
        + f"Region: {topic.get('region') or 'unspecified'}\n"
        + f"Language: {topic.get('language') or 'unspecified'}\n\n"
        + "Evidence (cite ids exactly; never copy these titles):\n"
        + json.dumps(shown, ensure_ascii=False)
        + creative.lens_brief(labelled)
        + "\n\nMECHANISMS — give each candidate a different one:\n"
        + _mechanism_brief()
        + "\n\nPROPOSE " + f"{pool[0]}–{pool[1]} candidate premises. "
        "Each is a different video: a different mechanism, a different audience "
        "problem and a different on-camera demonstration. Prefer quick ideas "
        "this creator can film in one sitting. Never pad with a variation."
        + _avoid_text(steer)
    )


def _schema_for(pool: tuple[int, int]) -> dict:
    """The pool bounds the run's mode actually asked for."""
    schema = json.loads(json.dumps(LAB_SCHEMA))
    items = schema["properties"]["candidates"]
    items["minItems"], items["maxItems"] = pool
    return schema


def _relaxed_schema(pool: tuple[int, int]) -> dict:
    """One bounded retry for a model that cannot fill every field."""
    schema = _schema_for(pool)
    schema["properties"]["candidates"]["items"]["required"] = [
        "title", "premise", "source_ids", "mechanism",
    ]
    return schema


def generate_pool(user: dict, topic: dict, records: list[dict],
                  creator: dict | None, steer: dict,
                  mode: str = "daily") -> tuple[list[dict], bool]:
    """A bounded pool of cited candidates. Returns (candidates, fallback)."""
    labelled = intelligence.ideation_evidence(records)
    prompt = _prompt(topic, records, creator, steer, labelled, _pool_size(mode))
    pool = _pool_size(mode)
    model = settings.creative_model or settings.script_model or None
    system = lab_system(creator)
    result, fallback = run_ai(
        user, "lab", "lab_invent", system, prompt, _schema_for(pool),
        model=model, durable=True,
    )
    if fallback or not result or not result.get("candidates"):
        result, fallback = run_ai(
            user, "lab", "lab_invent_retry", system,
            prompt + f"\n\nReturn at least {pool[0]} candidates.",
            _relaxed_schema(pool),
            model=model, durable=True,
        )
    if fallback or not result:
        return [], True
    return shape_lab_candidates(result.get("candidates") or [], labelled), False


def run_critic(user: dict, candidates: list[dict], records: list[dict],
               creator: dict | None) -> tuple[list[dict], bool]:
    """One bounded critique pass. Returns (criticisms, fallback)."""
    if not candidates:
        return [], True
    return creative.critique(user, candidates, records, creator)


# --- run persistence ----------------------------------------------------------

_RUN_COLUMNS = (
    "id, topic_id, user_id, mode, steer, status, stage, detail, counters, "
    "reasons, job_id, created_at, finished_at"
)


def _run_row(run_id: str) -> dict | None:
    rows = db.read(f"SELECT {_RUN_COLUMNS} FROM lab_runs WHERE id = %s", (run_id,))
    if not rows:
        return None
    r = rows[0]
    return {
        "id": str(r[0]), "topic_id": str(r[1]),
        "user_id": str(r[2]) if r[2] else None,
        "mode": r[3], "steer": r[4] or {}, "status": r[5], "stage": r[6],
        "detail": r[7], "counters": r[8] or {}, "reasons": r[9] or {},
        "job_id": str(r[10]) if r[10] else None,
        "created_at": r[11], "finished_at": r[12],
    }


def _iso(value) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (
        str(value) if value else None)


def _set_status(run_id: str, status: str, stage: str, detail: str | None = None,
                counters: dict | None = None) -> None:
    db.write_one(
        "UPDATE lab_runs SET status = %s, stage = %s, "
        "detail = COALESCE(%s, detail), "
        "counters = COALESCE(%s::jsonb, counters), "
        "finished_at = CASE WHEN %s IN ('done', 'failed', 'cancelled') "
        "THEN now() ELSE finished_at END WHERE id = %s",
        (status, stage, detail,
         json.dumps(counters) if counters is not None else None, status, run_id),
    )


def _fail_run(run_id: str, reason: str, counters: dict | None = None) -> dict:
    db.write_one(
        "UPDATE lab_runs SET status = 'failed', stage = 'failed', detail = %s, "
        "counters = COALESCE(%s::jsonb, counters), finished_at = now() WHERE id = %s",
        (reason[:500], json.dumps(counters) if counters is not None else None, run_id),
    )
    return {"run_id": run_id, "status": "failed", "detail": reason}


_CONCEPT_COLUMNS = (
    "id, run_id, topic_id, title, premise, audience, reason_to_watch, "
    "audience_problem, originality_note, humor_mechanism, twist, visual_direction, "
    "viewer_payoff, effort, resources, evidence_ids, mechanism, specialist_notes, "
    "status, score, reasons, created_at"
)


def _concept_json(row) -> dict:
    notes = row[17] or {}
    packaging = notes.get("packaging") if isinstance(notes, dict) else None
    return {
        "id": str(row[0]), "run_id": str(row[1]), "topic_id": str(row[2]),
        "title": row[3], "premise": row[4], "audience": row[5],
        "reason_to_watch": row[6], "audience_problem": row[7],
        "originality_note": row[8], "humor_mechanism": row[9], "twist": row[10],
        "visual_direction": row[11], "viewer_payoff": row[12], "effort": row[13],
        "resources": row[14] or [], "evidence_ids": row[15] or [],
        "mechanism": row[16], "specialist_notes": notes,
        "packaging": packaging if isinstance(packaging, list) else [],
        "production_effort": (notes.get("production_effort")
                              if isinstance(notes, dict) else None),
        "status": row[18], "score": row[19], "reasons": row[20] or [],
        "created_at": _iso(row[21]),
    }


def _insert_concept(cur, run_id: str, topic_id: str, candidate: dict,
                    status: str, score: int, reasons: list) -> None:
    notes = dict(candidate.get("specialist_notes") or {})
    if candidate.get("packaging"):
        notes["packaging"] = candidate["packaging"]
    if candidate.get("production_effort"):
        notes["production_effort"] = candidate["production_effort"]
    if candidate.get("critic_notes"):
        notes["critic_notes"] = candidate["critic_notes"]
    cur.execute(
        "INSERT INTO lab_concepts (run_id, topic_id, title, premise, audience, "
        "reason_to_watch, audience_problem, originality_note, humor_mechanism, "
        "twist, visual_direction, viewer_payoff, effort, resources, evidence_ids, "
        "mechanism, specialist_notes, status, score, reasons) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "%s, %s, %s, %s)",
        (
            run_id, topic_id, candidate.get("title") or "", candidate.get("premise") or "",
            candidate.get("audience") or "", candidate.get("reason_to_watch") or "",
            candidate.get("audience_problem") or "", candidate.get("originality_note") or "",
            candidate.get("humor_mechanism") or "", candidate.get("twist") or "",
            candidate.get("visual_direction") or "", candidate.get("viewer_payoff") or "",
            candidate.get("effort") or "moderate",
            json.dumps(candidate.get("resources") or []),
            json.dumps(candidate.get("source_ids") or candidate.get("evidence_ids") or []),
            candidate.get("mechanism") or "",
            json.dumps(notes),
            status, int(score), json.dumps([str(r)[:400] for r in reasons][:12]),
        ),
    )


def _rejected_records(rejected: list[dict]) -> list[dict]:
    """Normalise gate and selection rejections for storage."""
    out = []
    for entry in rejected:
        candidate = entry.get("candidate")
        if candidate is None:
            # a gate rejection carries its own copy of the fields
            candidate = {k: entry.get(k) for k in (
                "title", "premise", "audience", "reason_to_watch",
                "audience_problem", "originality_note", "humor_mechanism",
                "twist", "visual_direction", "viewer_payoff", "effort",
                "resources", "mechanism", "specialist_notes")}
            candidate["source_ids"] = []
        out.append((candidate, entry.get("reasons") or [entry.get("reason") or ""]))
    return out


def _persist(run_id: str, topic_id: str, selected: list[dict],
             rejected: list[dict], counters: dict) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            for entry in selected:
                candidate = entry["candidate"]
                reasons = [str(n.get("reason") or n.get("defect") or "")
                           for n in (candidate.get("critic") or [])]
                _insert_concept(cur, run_id, topic_id, candidate, "selected",
                                entry["scores"]["total"], reasons)
            _store_rejected(cur, run_id, topic_id, rejected)
    _set_status(run_id, "done", "done", counters=counters)


def _store_rejected(cur, run_id: str, topic_id: str, rejected: list[dict]) -> None:
    for candidate, reasons in _rejected_records(rejected):
        _insert_concept(cur, run_id, topic_id, candidate, "rejected", 0, reasons)


def _persist_rejected(run_id: str, topic_id: str, rejected: list[dict]) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            _store_rejected(cur, run_id, topic_id, rejected)


def _prior_lab_steer(topic_id: str, limit: int = 25) -> dict:
    """Titles and mechanisms the lab already explored, so 'research again' moves."""
    rows = db.read(
        "SELECT title, mechanism FROM lab_concepts WHERE topic_id = %s "
        "AND status = 'selected' ORDER BY created_at DESC LIMIT %s",
        (topic_id, limit),
    )
    titles, mechanisms = [], []
    for title, mechanism in rows:
        if title and title not in titles:
            titles.append(title)
        if mechanism and mechanism not in mechanisms:
            mechanisms.append(mechanism)
    return {"titles": titles, "mechanisms": mechanisms}


def _prior_concepts(user: dict, topic_id: str) -> list[dict]:
    """The channel's stored ideas plus the lab's own earlier concepts."""
    prior: list[dict] = []
    try:
        prior.extend(intelligence._existing_concepts(user, None))
    except Exception:  # noqa: BLE001 - dedupe must never sink the run
        pass
    seen = {(p.get("title") or "").strip().lower() for p in prior}
    for title, premise, mechanism in db.read(
        "SELECT title, premise, mechanism FROM lab_concepts "
        "WHERE topic_id = %s AND status = 'selected' ORDER BY created_at DESC LIMIT 40",
        (topic_id,),
    ):
        if title and title.strip().lower() not in seen:
            seen.add(title.strip().lower())
            prior.append({"title": title, "angle": mechanism or "",
                          "concept": {"premise": premise or "", "archetype": mechanism or ""},
                          "status": "lab"})
    return prior


def _normalize_steer(value) -> dict:
    # The web client sends a plain phrase ("funnier", "easier to record"); the
    # API contract accepts an object. Both mean the same thing: a fresh run
    # that must go somewhere genuinely different.
    if isinstance(value, str):
        text = value.strip()[:400]
        return {"prompt": text, "research_again": True} if text else {}
    if not isinstance(value, dict):
        return {}
    out: dict = {}
    again = value.get("research_again")
    if isinstance(again, dict):
        out["research_again"] = True
        if again.get("prompt"):
            out["prompt"] = str(again["prompt"])[:400]
        for key in ("titles", "existing_titles", "avoid"):
            if isinstance(again.get(key), list):
                out["titles"] = [str(t)[:140] for t in again[key] if str(t).strip()][:30]
        if isinstance(again.get("mechanisms"), list):
            out["mechanisms"] = [str(m)[:60] for m in again["mechanisms"]][:12]
    elif again:
        out["research_again"] = True
    for key in ("note", "prompt"):
        if value.get(key):
            out[key] = str(value[key])[:400]
    for key, target in (("titles", "titles"), ("existing_titles", "titles"),
                        ("avoid", "titles"), ("mechanisms", "mechanisms")):
        if isinstance(value.get(key), list) and target not in out:
            out[target] = [str(x)[:140 if target == "titles" else 60]
                           for x in value[key] if str(x).strip()][:30]
    return out


# --- worker -------------------------------------------------------------------
# Same attempt_id fence as research_worker: a reaped-but-alive thread must not
# finish/fail/park a job another process has already re-claimed.

_fence = threading.local()
_FENCE = " AND (%s::uuid IS NULL OR attempt_id = %s::uuid)"

# Complete constant statements: the lease fence is part of each SQL literal, so
# no statement is assembled at the call and no untrusted text can reach it.
_FINISH_SQL = (
    "UPDATE jobs SET state = 'done', locked_by = NULL, heartbeat_at = now(), "
    "updated_at = now() WHERE id = %s" + _FENCE + " RETURNING id")
_RELEASE_SQL = (
    "UPDATE jobs SET state = 'queued', locked_by = NULL, "
    "attempts = GREATEST(attempts - 1, 0) WHERE id = %s" + _FENCE + " RETURNING id")
_PARK_SQL = (
    "UPDATE jobs SET state = 'queued', locked_by = NULL, "
    "attempts = GREATEST(attempts - 1, 0), "
    "available_at = now() + make_interval(secs => %s), updated_at = now() "
    "WHERE id = %s" + _FENCE + " RETURNING id")
_FAIL_SQL = (
    "UPDATE jobs SET state = 'failed', error = %s, locked_by = NULL, "
    "updated_at = now() WHERE id = %s" + _FENCE + " RETURNING id")

_LAB_CLAIM_SQL = """
    UPDATE jobs
       SET state = 'running', locked_by = %s, attempts = attempts + 1,
           attempt_id = gen_random_uuid(),
           heartbeat_at = now(), updated_at = now()
     WHERE id = (
         SELECT j.id FROM jobs j
          WHERE j.kind = %s AND j.state = 'queued' AND j.available_at <= now()
            AND j.payload->>'deployment_id' = %s
            AND j.payload->>'contract' = %s
            AND j.attempts < %s
          ORDER BY j.available_at, j.id
          FOR UPDATE OF j SKIP LOCKED LIMIT 1
     )
    RETURNING id, kind, payload, attempt_id
"""


def _hold(job_id: str, attempt_id) -> None:
    held = getattr(_fence, "held", None)
    if held is None:
        held = _fence.held = {}
    if attempt_id:
        held[job_id] = str(attempt_id)
    else:
        held.pop(job_id, None)


def _held(job_id: str) -> str | None:
    return (getattr(_fence, "held", None) or {}).get(job_id)


def _lease_lost(job_id: str, action: str) -> None:
    print(f"[lab-worker] lease lost on job {job_id}: {action} skipped "
          "(another worker holds it now)", flush=True)


def _fenced_write(sql: str, params: tuple, job_id: str, action: str) -> bool:
    """Run one complete constant UPDATE ... RETURNING id while holding the lease."""
    aid = _held(job_id)
    try:
        with db.session(direct=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (*params, aid, aid))
                row = cur.fetchone()
            conn.commit()
    except Exception:  # noqa: BLE001 - report lease loss rather than crash the loop
        traceback.print_exc()
        _lease_lost(job_id, action)
        return False
    if row is None:
        _lease_lost(job_id, action)
        return False
    return True

def _claim(worker_id: str):
    try:
        with db.session(direct=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    _LAB_CLAIM_SQL,
                    (worker_id, KIND_LAB, research_worker.deployment_id(),
                     str(research_worker.JOB_CONTRACT_VERSION),
                     research_worker.POISON_ATTEMPTS),
                )
                return cur.fetchone()
    except Exception:  # noqa: BLE001 - the loop must survive a dead connection
        traceback.print_exc()
        return None


def _finish(job_id: str) -> None:
    _fenced_write(_FINISH_SQL, (job_id,), job_id, "finish")


def _release(job_id: str) -> None:
    _fenced_write(_RELEASE_SQL, (job_id,), job_id, "release")


def _park(job_id: str, delay: int = 5) -> None:
    # A park is a wait, not a failed attempt: claim() already incremented.
    _fenced_write(_PARK_SQL, (max(1, int(delay)), job_id), job_id, "park")


def _fail(job_id: str, error: str) -> None:
    _fenced_write(_FAIL_SQL, (error[-2000:], job_id), job_id, "fail")

def _create_run(topic_id: str, user_id: str, mode: str, steer: dict,
                evidence_count: int) -> str:
    """Insert the run and its job in ONE transaction, so neither exists alone."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO lab_runs (topic_id, user_id, mode, steer, status, "
                "stage, detail, counters) VALUES (%s, %s, %s, %s, 'queued', "
                "'queued', 'Waiting for a worker…', %s) RETURNING id",
                (topic_id, user_id, mode, json.dumps(steer),
                 json.dumps({"evidence": evidence_count})),
            )
            run_id = str(cur.fetchone()[0])
            payload = {"run_id": run_id, "topic_id": topic_id,
                       "user_id": user_id, "mode": mode, "steer": steer}
            cur.execute(
                "INSERT INTO jobs (kind, capability, payload, idempotency_key) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (KIND_LAB, research_worker.CAPABILITY,
                 json.dumps(research_worker.stamp(payload)),
                 f"lab:{run_id}:{uuid.uuid4().hex}"),
            )
            job_id = str(cur.fetchone()[0])
            cur.execute("UPDATE lab_runs SET job_id = %s WHERE id = %s",
                        (job_id, run_id))
    return run_id


def execute_lab_run(run_id: str, topic_id: str, user: dict, job_id: str | None = None,
                    mode: str = "daily") -> dict:
    """Generate, gate, criticise and select. Persists the result. Never raises
    except for a remote-inference wait, which the caller parks."""
    run = _run_row(run_id)
    if run is None:
        raise ValueError("run not found")
    topic = intelligence.get_topic(topic_id)
    if topic is None:
        raise ValueError("topic not found")
    counters = dict(run.get("counters") or {})
    _set_status(run_id, "running", "generating")
    # One local runtime, one budget: remote-worker mode and its wait bounding
    # work exactly as they do for a research run.
    set_research_run_id(run_id)
    reset_queue_credit(0.0)
    set_research_deadline(
        time.time() + intelligence.run_budget_for_mode(
            mode if mode in ("quick", "deep") else "daily"))
    try:
        records = intelligence.evidence_for(topic_id, limit=intelligence.CREATIVE_EVIDENCE_LIMIT)
        counters["evidence"] = len(records)
        if not records:
            return _fail_run(run_id, "no stored evidence for this topic; run research first",
                             counters)
        channel_id = topic.get("channel_id")
        creator = intelligence._creator_context(user, channel_id)
        prior = _prior_concepts(user, topic_id)
        steer = {**_prior_lab_steer(topic_id), **(run.get("steer") or {})}
        if channel_id:
            try:
                from . import creative_memory
                block = creative_memory.memory_prompt_block(
                    channel_id, purpose="lab", topic=topic_id, limit=6)
                if block:
                    steer["memory_block"] = block
            except Exception:  # noqa: BLE001 - memory must never sink a lab run
                pass
        db.write_one("UPDATE lab_runs SET steer = %s WHERE id = %s",
                     (json.dumps(steer), run_id))
        pool, fallback = generate_pool(user, topic, records, creator, steer, mode)
        counters["generated"] = len(pool)
        counters["fallback"] = bool(fallback)
        if fallback and not pool:
            return _fail_run(run_id, "the model was unavailable; no concept was generated",
                             counters)
        if not pool:
            return _fail_run(run_id, "the model returned no candidates", counters)

        kept, rejected_broad = reject_broad(pool)
        counters["after_breadth"] = len(kept)
        kept, rejected_dedupe = dedupe_pool(kept, prior)
        counters["after_dedupe"] = len(kept)
        criticisms, critic_fallback = run_critic(user, kept, records, creator)
        counters["critic_fallback"] = bool(critic_fallback)
        kept, rejected_critic = apply_critic(kept, criticisms)
        counters["after_critic"] = len(kept)
        rejected = [{"candidate": None, **item}
                    for item in rejected_broad + rejected_dedupe + rejected_critic]
        if not kept:
            _persist_rejected(run_id, topic_id, rejected)
            return _fail_run(run_id,
                             "every candidate was rejected as broad, duplicative or "
                             "impractical; research again with a different steer",
                             counters)

        scored = []
        for index, candidate in enumerate(kept):
            scores = score_concept(candidate, records, creator, prior)
            scored.append({"index": index, "candidate": candidate,
                           "scores": scores, "mechanism": candidate.get("mechanism") or ""})
        selected, rejected_select = select_concepts(
            scored, 4 if mode == "quick" else SELECT_LIMIT)
        counters["selected"] = len(selected)
        if not selected:
            _persist_rejected(run_id, topic_id, rejected)
            return _fail_run(run_id, "no candidate could be ranked", counters)

        for entry in rejected_select:
            rejected.append({
                "candidate": entry["candidate"],
                "title": entry["candidate"].get("title"),
                "mechanism": entry["candidate"].get("mechanism") or "",
                "premise": (entry["candidate"].get("premise") or "")[:200],
                "stage": "selection",
                "reasons": [entry.get("reason") or "lower_ranked"],
            })
        for entry in selected:
            entry["candidate"] = enrich_idea_artifact(entry["candidate"])
        counters["rejected"] = len(rejected)
        _persist(run_id, topic_id, selected, rejected, counters)
        return {"run_id": run_id, "status": "done", "selected": len(selected)}
    except (RemotePending, RunCancelled, RunBudgetSpent):
        raise
    except Exception as exc:  # noqa: BLE001 - a failed run is a visible result
        traceback.print_exc()
        return _fail_run(run_id, f"{type(exc).__name__}: {exc}", counters)


def run_lab_once(worker_id: str = "api-lab") -> bool:
    row = _claim(worker_id)
    if row is None:
        return False
    job_id, _kind, payload = str(row[0]), row[1], row[2]
    _hold(job_id, row[3] if len(row) > 3 else None)
    try:
        if not research_worker.owns(payload):
            _release(job_id)
            return False
        run_id = (payload or {}).get("run_id")
        user_id = (payload or {}).get("user_id")
        if not run_id or not user_id:
            _fail(job_id, "LabRun: no run or user on the job")
            return True
        try:
            execute_lab_run(run_id, (payload or {}).get("topic_id"), {"id": user_id},
                            job_id=job_id, mode=(payload or {}).get("mode") or "daily")
            _finish(job_id)
        except RemotePending:
            _park(job_id)
        except (RunCancelled, RunBudgetSpent) as exc:
            _fail(job_id, f"{type(exc).__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001 - reported, never silent
            traceback.print_exc()
            _fail(job_id, f"{type(exc).__name__}: {exc}")
        return True
    finally:
        _hold(job_id, None)

_started = False


def start() -> None:
    """Start the lab runner once per process (idempotent)."""
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, name="lab-invent-worker", daemon=True).start()


def _loop() -> None:
    while True:
        try:
            ran = run_lab_once()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            ran = False
        if not ran:
            time.sleep(POLL_SECONDS)


# --- endpoints ----------------------------------------------------------------

@router.post("/lab/invent")
def invent(request: Request, payload: dict):
    user = current_user(request)
    body = payload or {}
    topic_id = (body.get("topic_id") or "").strip()
    mode = (body.get("mode") or "daily").strip().lower()
    if mode not in ("quick", "daily", "deep"):
        raise HTTPException(422, "mode must be quick, daily or deep")
    topic = intelligence.get_topic(topic_id)
    if topic is None:
        raise HTTPException(404, "topic not found")
    steer = _normalize_steer(body.get("steer"))
    # The existing evidence helper: the lab invents from stored evidence only.
    records = intelligence.evidence_for(topic_id, limit=intelligence.CREATIVE_EVIDENCE_LIMIT)
    run_id = _create_run(topic_id, user["id"], mode, steer, len(records))
    start()
    return {"run_id": run_id, "status": "queued", "evidence": len(records)}


@router.post("/lab/concepts/{concept_id}/signal")
def lab_concept_signal(request: Request, concept_id: str, payload: dict):
    """Record creative feedback on a lab concept and return a fresh invent hint."""
    user = current_user(request)
    body = payload or {}
    signal = str(body.get("signal") or "").strip()
    note = body.get("note")
    rows = db.read(
        "SELECT c.id, c.topic_id, c.title, t.channel_id "
        "FROM lab_concepts c JOIN topics t ON t.id = c.topic_id "
        "WHERE c.id = %s",
        (concept_id,),
    )
    if not rows:
        raise HTTPException(404, "concept not found")
    _cid, topic_id, title, channel_id = rows[0]
    if not channel_id:
        raise HTTPException(422, "topic has no channel; cannot store memory")
    from . import creative_memory
    if signal not in creative_memory.SIGNALS:
        raise HTTPException(422, f"unknown signal; expected one of "
                                 f"{sorted(creative_memory.SIGNALS)}")
    recorded = creative_memory.record_signal(
        user["id"], str(channel_id), str(concept_id), signal,
        note=str(note) if note else f"Lab concept: {title}",
        topic_id=str(topic_id),
    )
    return {"ok": True, "signal": recorded, "topic_id": str(topic_id),
            "title": title}


@router.get("/lab/runs/{run_id}")
def lab_run(request: Request, run_id: str):
    user = current_user(request)
    run = _run_row(run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    if run.get("user_id") and run["user_id"] != user["id"] and user.get("role") != "admin":
        raise HTTPException(404, "run not found")
    rows = db.read(
        f"SELECT {_CONCEPT_COLUMNS} FROM lab_concepts WHERE run_id = %s "
        "ORDER BY status, score DESC, created_at",
        (run_id,),
    )
    concepts: list[dict] = []
    rejected: list[dict] = []
    reasons: dict[str, list] = {}
    for row in rows:
        item = _concept_json(row)
        if item["status"] == "selected":
            concepts.append(item)
        else:
            rejected.append(item)
        if item["reasons"]:
            reasons[item["title"]] = item["reasons"]
    if run.get("status") == "failed" and run.get("detail"):
        reasons["_run"] = [run["detail"]]
    return {
        "run_id": run_id,
        "topic_id": run["topic_id"],
        "status": run["status"],
        "stage": run.get("stage"),
        "mode": run.get("mode"),
        "detail": run.get("detail"),
        "concepts": concepts,
        "rejected": rejected,
        "reasons": reasons,
        "counters": run.get("counters") or {},
        "steer": run.get("steer") or {},
        "created_at": _iso(run.get("created_at")),
        "finished_at": _iso(run.get("finished_at")),
    }
