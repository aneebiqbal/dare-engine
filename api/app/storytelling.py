"""Story treatment: the complete idea artifact, generated and versioned.

A treatment is the bridge between a qualified idea and its production book:
three title/thumbnail directions, the humour and the twist, and a scene plan
that separates what is SAID from what is RECORDED. Spoken lines are short and
sayable; camera, b-roll, editing and sound are production instructions and are
never mixed into the narration.

Nothing here treats the model's words as fact. The treatment is written from
the idea's validated claims, and every scene is scanned for a result or a
personal experience the evidence does not contain; such a scene is marked
``depends_on_result`` instead of being presented as already measured. A model
failure is surfaced (``fallback`` + ``model_error``), never silently replaced
by a thin outline labelled as a treatment.
"""
from __future__ import annotations

import json

import jsonschema
from fastapi import APIRouter, Request

from . import claims, creative, db, ideas, scripts
from .ai import run_ai
from .config import settings
from .users import audit

router = APIRouter(tags=["storytelling"])

# The spoken body is written by the model; the production fields it cannot
# judge (equipment, software, shot list, editing plan) are assembled
# deterministically from the scenes and the concept, as in `scripts`.
TREATMENT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "creative_direction": {"type": "string", "minLength": 10},
        "premise": {"type": "string", "minLength": 10},
        "viewer_promise": {"type": "string", "minLength": 10},
        "tone": {"type": "string", "minLength": 4},
        "title_options": {
            "type": "array", "minItems": 3, "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string", "minLength": 8},
                    "thumbnail": {"type": "string", "minLength": 8},
                    "composition": {"type": "string"},
                    "focal_point": {"type": "string"},
                    "contrast": {"type": "string"},
                    "text": {"type": "string"},
                    "curiosity": {"type": "string", "minLength": 8},
                },
                "required": ["title", "thumbnail", "curiosity"],
            },
        },
        "humor_beats": {
            "type": "array", "minItems": 0, "maxItems": 6,
            "items": {"type": "string", "minLength": 4},
        },
        "twist_beat": {"type": "string", "minLength": 8},
        "scenes": {
            "type": "array", "minItems": 4, "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "number": {"type": "integer", "minimum": 1, "maximum": 12},
                    "purpose": {"type": "string", "minLength": 4},
                    "duration_seconds": {"type": "number", "minimum": 3, "maximum": 300},
                    # Optional fallback only: normally the stored script's
                    # spoken lines are used (see assemble_treatment).
                    "narration": {"type": "string", "minLength": 10},
                    "show": {"type": "string", "minLength": 4},
                    "camera": {"type": "string", "minLength": 1},
                    "broll": {"type": "string", "minLength": 1},
                    "editing": {"type": "string", "minLength": 1},
                    "sound": {"type": "string", "minLength": 1},
                    "transition": {"type": "string", "minLength": 1},
                    "depends_on_result": {"type": "boolean"},
                },
                # No `narration` here: the script already holds the spoken
                # lines, and asking for them again made the treatment rewrite
                # them (measured ~99 s p50, ~1,900 completion tokens, on top of
                # the narration the script writer had already produced).
                # assemble_treatment takes them from the stored script.
                "required": ["number", "purpose", "duration_seconds",
                             "show", "camera", "broll", "editing", "sound",
                             "transition"],
            },
        },
        "depends_on_result": {
            "type": "array", "maxItems": 24,
            "items": {"type": "string", "minLength": 5},
        },
        "invented_result_flags": {
            "type": "array", "maxItems": 24,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "scene": {"type": "integer"},
                    "text": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["scene", "text", "reason"],
            },
        },
        "publishing_description": {"type": "string", "minLength": 20},
        "shorts": {
            "type": "array", "minItems": 0, "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string", "minLength": 6},
                    "hook": {"type": "string", "minLength": 6},
                    "script": {"type": "string", "minLength": 20},
                },
                "required": ["title", "hook", "script"],
            },
        },
        "production": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "equipment": {"type": "array", "items": {"type": "string", "minLength": 2}},
                "software": {"type": "array", "items": {"type": "string", "minLength": 2}},
                "preparation": {"type": "array", "items": {"type": "string", "minLength": 4}},
                "editing_plan": {"type": "array", "items": {"type": "string", "minLength": 4}},
                "shot_list": {"type": "array", "items": {"type": "string", "minLength": 4}},
            },
        },
    },
    "required": ["creative_direction", "premise", "viewer_promise", "tone",
                 "title_options", "humor_beats", "twist_beat", "scenes",
                 "publishing_description"],
}

TREATMENT_SYSTEM = (
    "You are a senior video producer and storyteller writing the complete "
    "treatment for a creator's idea: what the viewer is promised, three distinct "
    "title/thumbnail directions, the humour and the twist, and a scene-by-scene "
    "plan of what is said and what is recorded. THE TEST IN THIS VIDEO HAS NOT "
    "BEEN RUN YET: write what the creator WILL do and what the viewer should "
    "watch for, in the future tense. Never state a result, a reaction, a timing, "
    "a winner or a personal experience as if it already happened. Factual "
    "statements may ONLY come from the validated facts; never invent a number, "
    "date, quote or source. Narration is short spoken lines a person can say out "
    "loud: one idea per line, 8 to 20 words, never a paragraph. The three title "
    "options must be genuinely different directions, not three spellings of one "
    "idea. Return JSON only."
)

_FIELD_INSTRUCTION = (
    "\n\nFIELDS\n"
    "- creative_direction: two or three sentences on the feel and the frame of "
    "the video.\n"
    "- premise / viewer_promise: the one idea a viewer remembers, and what they "
    "can do or understand at the end.\n"
    "- tone: a few words (warm, deadpan, urgent, ...).\n"
    "- title_options: exactly 3. Each has a `title`, a `thumbnail` (what is "
    "literally on screen), `composition`, `focal_point`, `contrast`, optional "
    "on-thumbnail `text`, and `curiosity` (the question the viewer is left "
    "with). The three must differ in direction.\n"
    "- humor_beats: up to 6 short beats; empty only if the idea has no humour.\n"
    "- twist_beat: the turn that reframes what the viewer just saw.\n"
    "- scenes: 4 to 12. Do NOT write `narration` — the spoken lines already "
    "exist in the script and are reused verbatim. Write `purpose`, `show` "
    "(the action on screen), `camera`, `broll`, `editing`, `sound` and "
    "`transition`: the production instructions only.\n"
    "- publishing_description: two or three plain sentences, no hashtags.\n"
    "- shorts: up to 3, each reusing only what the scenes already say.\n"
    "- production: equipment, software, preparation, editing_plan and shot_list. "
    "One short line per item; prepare only what these scenes actually show.\n"
)


def _s(value) -> str:
    return " ".join(str(value or "").split())


def validated_facts(idea: dict) -> list[dict]:
    """The idea's validated claims, labelled f1.. as the script writer labels them."""
    return [
        {"id": f"f{i + 1}", "text": c.get("text")}
        for i, c in enumerate(
            c for c in (idea.get("claims") or [])
            if c.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED")
            and c.get("text")
        )
    ]


def _covered_texts(idea: dict, records: list[dict]) -> list[str]:
    covered = [
        f"{r.get('title') or ''} {r.get('summary') or ''}" for r in records or []
    ]
    covered += [f.get("text") or "" for f in validated_facts(idea)]
    concept = idea.get("concept") or {}
    covered += [
        concept.get("demonstration") or "", concept.get("visible_result") or "",
        idea.get("title") or "", (idea.get("script") or {}).get("hook") or "",
    ]
    return covered


def result_flags(text: str, idea: dict, records: list[dict]) -> list[dict]:
    """Deterministic scan: a result or personal experience the evidence lacks.

    A heuristic, labelled as such. A scene that asserts an outcome the concept
    has not produced is marked, never silently passed.
    """
    text = _s(text)
    if not text:
        return []
    concept = idea.get("concept") or {}
    if concept.get("experiment_status") in creative.OUTCOME_SUPPORTED:
        # A creator-supplied or verified result is not an invention.
        return []
    covered = _covered_texts(idea, records)
    flags = [dict(f) for f in claims.detect_fabricated_outcomes(text, covered)]
    probe = {"title": "", "sources": idea.get("sources") or [],
             "concept": {"premise": text}}
    for _field, phrase in creative.outcome_assertions(probe, records):
        flags.append({
            "text": text, "source_ids": [],
            "reason": f"states a result as already found: {phrase!r}",
        })
    for _field, phrase in creative.invented_experiences(probe):
        flags.append({
            "text": text, "source_ids": [],
            "reason": f"reports a personal experience nobody supplied: {phrase!r}",
        })
    return list({(f["text"], f["reason"]): f for f in flags}.values())


def treatment_prompt(topic: dict | None, idea: dict, creator: dict | None = None,
                     facts: list[dict] | None = None) -> str:
    concept = idea.get("concept") or {}
    script = idea.get("script") or {}
    language = (creator or {}).get("language") or idea.get("language") or "en"
    lines = [
        f"Topic: {(topic or {}).get('name') or idea.get('topic_id') or 'unspecified'}",
        f"Region: {(topic or {}).get('region') or 'unspecified'}",
        f"Language: {language}",
        f"Platform: {idea.get('platform') or 'youtube_long'}",
        f"Title: {idea.get('title')}",
        f"Angle: {idea.get('angle')}",
        f"Audience: {idea.get('audience')}",
        f"Promise: {idea.get('promise')}",
        f"Hook: {idea.get('hook')}",
        f"Premise: {concept.get('premise')}",
        f"Viewer problem: {concept.get('audience_problem')}",
        f"Demonstration: {concept.get('demonstration')}",
        f"Visible result: {concept.get('visible_result')}",
        f"Viewer transformation: {concept.get('viewer_transformation')}",
        f"Unique contribution: {concept.get('unique_contribution')}",
        f"Experiment status: {concept.get('experiment_status') or 'PROPOSED_EXPERIMENT'}",
    ]
    if creator:
        lines.append(
            "Creator resources: "
            + json.dumps(creator.get("production_resources") or {}, ensure_ascii=False)
        )
    narrative = [b for b in script.get("narrative") or [] if isinstance(b, dict)]
    if narrative:
        lines.append(
            "Existing script beats (context only; write fresh short spoken lines, "
            "never copy a paragraph): "
            + json.dumps(
                [{"beat": b.get("beat"), "point": b.get("point"),
                  "visual": b.get("visual")} for b in narrative],
                ensure_ascii=False,
            )
        )
    facts = validated_facts(idea) if facts is None else facts
    if facts:
        lines.append(
            "\nVALIDATED FACTS — the only factual statements you may use "
            "(general framing without specific facts is allowed):\n"
            + json.dumps(facts, ensure_ascii=False)
        )
    else:
        lines.append(
            "\nNo validated facts: write framing only; state no specific fact, "
            "number, date or named entity."
        )
    if concept.get("experiment_status") not in creative.OUTCOME_SUPPORTED:
        lines.append(scripts.UNRUN_TEST_RULE)
    return "\n".join(lines) + _FIELD_INSTRUCTION


def _scene(text: str) -> dict:
    return {
        "number": 0,
        "purpose": "",
        "duration_seconds": 0,
        "narration": _s(text),
        "show": "",
        "camera": "",
        "broll": "",
        "editing": "",
        "sound": "",
        "transition": "",
        "depends_on_result": False,
    }


def _shorts(scenes: list[dict], raw: dict) -> list[dict]:
    """Shorts the treatment already says, or verbatim runs of its scenes."""
    out = []
    for item in raw.get("shorts") or []:
        if not isinstance(item, dict):
            continue
        title = _s(item.get("title"))
        hook = _s(item.get("hook"))
        body = _s(item.get("script"))
        if title and hook and body:
            out.append({"title": title, "hook": hook, "script": body})
    if out:
        return out[:3]
    for scene in scenes:
        cut = scripts._short_from({
            "beat": f"Scene {scene['number']}",
            "point": scene.get("purpose"),
            "narration": scene.get("narration"),
        })
        if cut:
            out.append({k: cut[k] for k in ("title", "hook", "script")})
        if len(out) >= 3:
            break
    return out


def _production_block(raw: dict, scenes: list[dict], idea: dict) -> dict:
    concept = idea.get("concept") or {}
    script = idea.get("script") or {}
    production = raw.get("production") or {}
    equipment = [_s(x) for x in production.get("equipment") or [] if _s(x)]
    software = [_s(x) for x in production.get("software") or [] if _s(x)]
    preparation = [_s(x) for x in production.get("preparation") or [] if _s(x)]
    editing = [_s(x) for x in production.get("editing_plan") or [] if _s(x)]
    shots = [_s(x) for x in production.get("shot_list") or [] if _s(x)]
    demo = _s(concept.get("demonstration"))
    visible = _s(concept.get("visible_result"))
    if demo:
        preparation.append(f"Set up and rehearse the demonstration: {demo}")
    if visible:
        preparation.append(f"Make sure the end result is captured on camera: {visible}")
    for item in script.get("recording_prep") or []:
        if _s(item):
            preparation.append(_s(item))
    show = [s["show"] for s in scenes if s["show"]]
    camera = [s["camera"] for s in scenes if s["camera"]]
    if not shots:
        shots = list(dict.fromkeys(show + camera))[:12]
    if not editing:
        editing = list(dict.fromkeys(
            [s["editing"] for s in scenes if s["editing"]]
            + [s["transition"] for s in scenes if s["transition"]]
        ))[:8]
    return {
        "equipment": equipment,
        "software": software,
        "preparation": list(dict.fromkeys(preparation)),
        "editing_plan": editing,
        "shot_list": shots,
    }


def assemble_treatment(raw: dict, idea: dict, records: list[dict]) -> dict:
    """Normalize a model reply into the contract, marking result dependence.

    Raises ``ValueError``/``jsonschema.ValidationError`` when the reply is not a
    treatment; the caller then falls back and says so.
    """
    concept = idea.get("concept") or {}
    script = idea.get("script") or {}
    scenes: list[dict] = []
    scene_flags: list[list[dict]] = []
    narrative = [b for b in (script.get("narrative") or []) if isinstance(b, dict)]
    for i, item in enumerate(raw.get("scenes") or [], start=1):
        # The spoken lines already exist in the stored script; reuse them
        # instead of having the treatment model rewrite the whole script.
        spoken = scripts.shape_spoken(narrative[i - 1].get("narration")) \
            if i <= len(narrative) else ""
        if not spoken:
            spoken = scripts.shape_spoken(_s(item.get("narration")))
        scene = {
            "number": i,
            "purpose": _s(item.get("purpose")),
            "duration_seconds": item.get("duration_seconds") or 30,
            "narration": spoken,
            "show": _s(item.get("show")),
            "camera": _s(item.get("camera")),
            "broll": _s(item.get("broll")),
            "editing": _s(item.get("editing")),
            "sound": _s(item.get("sound")),
            "transition": _s(item.get("transition")),
            "depends_on_result": False,
        }
        text = " ".join([scene["narration"], scene["show"], scene["purpose"]])
        flags = result_flags(text, idea, records)
        scene["depends_on_result"] = bool(flags)
        scene_flags.append(flags)
        scenes.append(scene)
    if len(scenes) < 4:
        raise ValueError(f"only {len(scenes)} scene(s); a treatment needs 4")

    titles = []
    for item in raw.get("title_options") or []:
        titles.append({
            "title": _s(item.get("title")),
            "thumbnail": _s(item.get("thumbnail") or item.get("thumbnail_concept")),
            "composition": _s(item.get("composition")),
            "focal_point": _s(item.get("focal_point")),
            "contrast": _s(item.get("contrast")),
            "text": _s(item.get("text")),
            "curiosity": _s(item.get("curiosity")),
        })
    titles = _pad_titles(titles, idea, script)
    if len(titles) != 3:
        raise ValueError("the treatment needs exactly 3 title/thumbnail options")

    flags: list[dict] = []
    depends: list[str] = []
    for scene, flags_for_scene in zip(scenes, scene_flags):
        for flag in flags_for_scene:
            flags.append({"scene": scene["number"], "text": flag["text"],
                          "reason": flag["reason"]})
            depends.append(
                f"scene {scene['number']} states a result the experiment has "
                f"not produced: {flag['reason']}"
            )
    payload = {
        "creative_direction": _s(raw.get("creative_direction")),
        "premise": _s(raw.get("premise")),
        "viewer_promise": _s(raw.get("viewer_promise")),
        "tone": _s(raw.get("tone")),
        "title_options": titles,
        "humor_beats": [_s(x) for x in raw.get("humor_beats") or [] if _s(x)],
        "twist_beat": _s(raw.get("twist_beat")),
        "scenes": scenes,
        "depends_on_result": list(dict.fromkeys(depends)),
        "invented_result_flags": flags,
        "publishing_description": _s(raw.get("publishing_description")),
        "shorts": _shorts(scenes, raw),
        "production": _production_block(raw, scenes, idea),
    }
    jsonschema.validate(payload, TREATMENT_SCHEMA)
    return payload


def _pad_titles(titles: list[dict], idea: dict, script: dict) -> list[dict]:
    """Top up missing directions from stored fields; never invent a direction."""
    out = [t for t in titles if t["title"] and t["thumbnail"] and t["curiosity"]]
    if len(out) >= 3:
        return out[:3]
    concept = idea.get("concept") or {}
    stored = [
        (idea.get("title"), script.get("thumbnail_concept") or idea.get("thumbnail_concept")),
        (idea.get("hook"), concept.get("visible_result")),
        (idea.get("promise"), concept.get("demonstration")),
    ]
    for title, thumb in stored:
        title = _s(title)
        thumb = _s(thumb)
        if len(out) >= 3 or not title or not thumb:
            continue
        if any(t["title"] == title for t in out):
            continue
        out.append({
            "title": title, "thumbnail": thumb, "composition": "",
            "focal_point": "", "contrast": "", "text": "",
            "curiosity": "the stored title and result, before a model direction",
        })
    return out[:3]


def _concept_scenes(idea: dict, concept: dict, existing: list[dict]) -> list[dict]:
    """A structural scene plan from the concept when no script beats exist."""
    script = idea.get("script") or {}
    hook = _s(script.get("hook")) or _s(idea.get("hook"))
    payoff = _s(script.get("payoff")) or _s(concept.get("viewer_transformation"))
    plan = [
        ("Hook the viewer on the problem", hook, concept.get("audience_problem")),
        ("Establish the premise", concept.get("premise"), concept.get("premise")),
        ("Show the demonstration", concept.get("demonstration"), concept.get("demonstration")),
        ("Land the payoff", payoff or concept.get("visible_result"),
         concept.get("visible_result")),
    ]
    scenes = list(existing)
    for purpose, narration, show in plan[len(scenes):]:
        scene = _scene(narration)
        scene.update({
            "purpose": _s(purpose),
            "duration_seconds": 30,
            "show": _s(show),
            "camera": "", "broll": "", "editing": "", "sound": "", "transition": "",
        })
        scenes.append(scene)
    return scenes[:12]


def derived_treatment(idea: dict) -> dict:
    """The deterministic structural outline, used only when the model fails.

    It carries the same keys as a generated treatment and copies the stored
    script's spoken lines and visuals, but it never invents a title direction, a
    humour beat, a camera or a sound cue: those stay empty and are marked. It is
    always returned with ``fallback=True``.
    """
    concept = idea.get("concept") or {}
    script = idea.get("script") or {}
    scenes: list[dict] = []
    for i, beat in enumerate(script.get("narrative") or [], start=1):
        if not isinstance(beat, dict):
            continue
        scene = _scene(beat.get("narration"))
        scene.update({
            "number": i,
            "purpose": _s(beat.get("point")) or _s(beat.get("beat")) or f"Scene {i}",
            "duration_seconds": beat.get("duration_seconds") or 30,
            "show": _s(beat.get("visual")),
        })
        scenes.append(scene)
    scenes = _concept_scenes(idea, concept, scenes)
    for i, scene in enumerate(scenes, start=1):
        scene["number"] = i
        text = " ".join([scene["narration"], scene["show"], scene["purpose"]])
        scene["depends_on_result"] = bool(result_flags(text, idea, []))

    titles = _pad_titles([], idea, script)
    flags: list[dict] = []
    depends: list[str] = []
    for scene in scenes:
        text = " ".join([scene["narration"], scene["show"], scene["purpose"]])
        for flag in result_flags(text, idea, []):
            flags.append({"scene": scene["number"], "text": flag["text"],
                          "reason": flag["reason"]})
            depends.append(
                f"scene {scene['number']} states a result the experiment has "
                f"not produced: {flag['reason']}"
            )
    payload = {
        "creative_direction": _s(concept.get("premise")) or _s(idea.get("angle")),
        "premise": _s(concept.get("premise")),
        "viewer_promise": _s(concept.get("viewer_transformation"))
        or _s(idea.get("promise")),
        "tone": "derived from the stored concept",
        "title_options": titles,
        "humor_beats": [],
        "twist_beat": _s(concept.get("why_keep_watching"))
        or _s(concept.get("visible_result")),
        "scenes": scenes,
        "depends_on_result": list(dict.fromkeys(depends)),
        "invented_result_flags": flags,
        "publishing_description": _s(script.get("publishing_description"))
        or _s(idea.get("promise")),
        "shorts": _shorts(scenes, {}),
        "production": _production_block({}, scenes, idea),
    }
    return {**payload, "source": "derived_structure", "fallback": True,
            "model_error": None}


def generate_treatment(user: dict, idea: dict, records: list[dict],
                       creator: dict | None = None) -> tuple[dict, dict]:
    """Return (treatment, meta). A model failure is surfaced, not hidden."""
    result, fallback = run_ai(
        user, "research", "story_treatment", TREATMENT_SYSTEM,
        treatment_prompt(None, idea, creator),
        TREATMENT_SCHEMA,
        # Route through the same resident-aware router as the script instead of
        # pinning creative_model: the treatment runs right after the script, and
        # a pinned 27B there forced a 35B->27B->35B reload around every script
        # (measured 2026-12-06: a 162-token package fill took 114 s, a reload).
        model=settings.script_model or None,
        durable=False,
    )
    if fallback or not result:
        payload = derived_treatment(idea)
        return payload, {
            "fallback": True, "source": "derived_structure",
            "model_error": "the treatment model returned no usable result",
        }
    try:
        payload = assemble_treatment(result, idea, records)
    except (jsonschema.ValidationError, ValueError) as exc:
        payload = derived_treatment(idea)
        return payload, {
            "fallback": True, "source": "derived_structure",
            "model_error": f"the treatment did not match the contract: {str(exc)[:200]}",
        }
    return {**payload, "source": "model", "fallback": False,
            "model_error": None}, {"fallback": False, "source": "model",
                                   "model_error": None}


def save_treatment(cur, idea_id: str, payload: dict, *, fallback: bool,
                   source: str, model_error: str | None, user_id: str) -> dict:
    """Append the next immutable version. Returns {id, version}."""
    cur.execute(
        "INSERT INTO story_treatments (idea_id, version, payload, fallback, source, "
        "model_error, created_by) VALUES "
        "(%s, COALESCE((SELECT max(version) FROM story_treatments WHERE idea_id = %s), 0) + 1, "
        "%s, %s, %s, %s, %s) RETURNING id, version",
        (idea_id, idea_id, json.dumps(payload), bool(fallback), source,
         model_error, user_id),
    )
    row = cur.fetchone()
    return {"id": str(row[0]), "version": int(row[1])}


def treatment_version(idea_id: str, version: int | None = None) -> dict | None:
    if version is None:
        rows = db.read(
            "SELECT id, version, payload, fallback, source, model_error, created_at "
            "FROM story_treatments WHERE idea_id = %s ORDER BY version DESC LIMIT 1",
            (idea_id,),
        )
    else:
        rows = db.read(
            "SELECT id, version, payload, fallback, source, model_error, created_at "
            "FROM story_treatments WHERE idea_id = %s AND version = %s",
            (idea_id, int(version)),
        )
    if not rows:
        return None
    row = rows[0]
    return {
        "id": str(row[0]), "version": int(row[1]), "payload": row[2],
        "fallback": bool(row[3]), "source": row[4], "model_error": row[5],
        "created_at": row[6].isoformat() if row[6] else None,
    }


@router.post("/story/treatment")
def story_treatment(request: Request, payload: dict | None = None):
    """Generate (or regenerate) the complete story treatment for an idea.

    Every call appends an immutable version. A model failure is returned with
    ``fallback: true`` and the real ``model_error``; it is never presented as a
    generated treatment.
    """
    payload = payload or {}
    idea_id = _s(payload.get("idea_id"))
    user, idea = ideas.load_for_viewer(request, idea_id)
    _channel, creator, records = ideas._production_context(user, idea)
    treatment, meta = generate_treatment(user, idea, records, creator)
    with db.session() as conn:
        with conn.cursor() as cur:
            saved = save_treatment(
                cur, idea["id"], treatment, fallback=meta["fallback"],
                source=meta["source"], model_error=meta["model_error"],
                user_id=user["id"],
            )
    audit(user["id"], "story.treatment", "video_idea", idea["id"], {
        "version": saved["version"], "fallback": meta["fallback"],
        "source": meta["source"],
    })
    return {
        "treatment": treatment, "treatment_id": saved["id"],
        "version": saved["version"], "idea_id": idea["id"],
        "fallback": meta["fallback"], "source": meta["source"],
        "model_error": meta["model_error"],
    }
