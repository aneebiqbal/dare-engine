"""Creator execution intelligence: what can this creator actually film today?

The research and writing engines answer "what is worth making". This module
answers the owner's real question: *can I start recording this today, at my
desk, with what I have, without showing my face?*

Everything here is deterministic. It reads stored concept/script/package fields
and the channel persona's recording preferences; it never calls a model and
never invents a result. The filmability verdict, format, time estimates, first
action and create-first plan are derived from those fields, so every surface
that shows them agrees.

Section map (Mission 013): §5 recording preferences, §6 beginner mode,
§7 creative mechanisms, §8 filmability gate, §11 recording-first formats,
§12 create-first/narrate-later, §14 speaking alternatives, §17 camera-optional
approaches, §20 simple editing, §10 idea-shelf recovery.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException, Request

from . import db
from .dashboard import _IDEA_VISIBLE, _params
from .users import audit, current_user

router = APIRouter(tags=["creator-execution"])

# ---------------------------------------------------------------------------
# §5 — recording preferences (stored in the persona JSON under ``recording``)
# ---------------------------------------------------------------------------

PREF_DEFAULTS = {
    "mode": "standard",                # beginner | standard | advanced
    "comfortable_speaking_seconds": 20,
    "camera_confidence": "medium",     # low | medium | high
    "face_camera": "optional",         # required | optional | avoid
    "voiceover_comfort": "medium",     # low | medium | high
    "screen_record_comfort": "high",   # low | medium | high
    "improvisation_comfort": "low",    # low | medium | high
    "available_recording_minutes": 30,
    "equipment": [],
    "editing_experience": "some",      # none | some | experienced
    "language": "en",                  # en | ur | mixed
    "speaking_style": "conversational",
    "preferred_video_length": "30-60s",
    "max_preparation_minutes": 20,
}

_CHOICES = {
    "mode": ("beginner", "standard", "advanced"),
    "camera_confidence": ("low", "medium", "high"),
    "face_camera": ("required", "optional", "avoid"),
    "voiceover_comfort": ("low", "medium", "high"),
    "screen_record_comfort": ("low", "medium", "high"),
    "improvisation_comfort": ("low", "medium", "high"),
    "editing_experience": ("none", "some", "experienced"),
    "language": ("en", "ur", "mixed"),
}


def _unwrap(value):
    """Accept a persona value whether it is plain or ``{value, provenance}``."""
    if isinstance(value, dict) and set(value.keys()) <= {"value", "provenance", "source"}:
        return value.get("value")
    return value


def _recording_block(persona: dict | None) -> dict:
    """The recording block lives under ``persona.recording``; accept flat aliases."""
    persona = persona or {}
    for holder in (persona.get("persona"), persona):
        if not isinstance(holder, dict):
            continue
        for key in ("recording", "recording_preferences", "production_preferences"):
            block = _unwrap(holder.get(key))
            if isinstance(block, dict) and block:
                return block
    return {}


def normalize_prefs(persona: dict | None) -> dict:
    """Merge the persona's ``recording`` block onto the defaults, valid values only."""
    raw = _recording_block(persona)
    if not isinstance(raw, dict):
        raw = {}
    out = dict(PREF_DEFAULTS)
    for key, default in PREF_DEFAULTS.items():
        value = _unwrap(raw.get(key))
        if value is None:
            continue
        if isinstance(default, int):
            try:
                out[key] = max(0, int(value))
            except (TypeError, ValueError):
                out[key] = default
        elif key in _CHOICES:
            out[key] = value if value in _CHOICES[key] else default
        elif isinstance(default, list):
            out[key] = [str(v) for v in value if str(v).strip()] if isinstance(value, list) else default
        else:
            out[key] = str(value).strip() or default
    # Beginner mode is deliberately forgiving: it assumes the shortest comfort
    # window until the creator says otherwise, so the first video stays small.
    if out["mode"] == "beginner":
        out["comfortable_speaking_seconds"] = min(out["comfortable_speaking_seconds"], 15)
        out["max_preparation_minutes"] = min(out["max_preparation_minutes"], 15)
    return out


def prefs_prompt_block(prefs: dict) -> str:
    """One prompt line carrying the practical constraints to the writers."""
    return (
        f"Recording preferences: {prefs['mode']} mode; "
        f"comfortable speaking {prefs['comfortable_speaking_seconds']}s at a time; "
        f"face camera {prefs['face_camera']}; voiceover {prefs['voiceover_comfort']}; "
        f"screen recording {prefs['screen_record_comfort']}; "
        f"improvisation {prefs['improvisation_comfort']}; "
        f"about {prefs['available_recording_minutes']} minutes available; "
        f"editing {prefs['editing_experience']}; language {prefs['language']}."
    )


def target_runtime(prefs: dict) -> float:
    """Seconds the creator can comfortably record, from their stated length.

    A 30–60 second preference becomes a 45-second plan; '15-30s' becomes 30.
    Anything unparsed falls back to the comfortable speaking window, because a
    short comfort window must produce a short video rather than a long one.
    """
    raw = str(prefs.get("preferred_video_length") or "")
    match = re.search(r"(\d+)\s*-\s*(\d+)\s*s", raw, re.I)
    if match:
        return (int(match.group(1)) + int(match.group(2))) / 2
    match = re.search(r"(\d+)\s*(?:sec|s|second)", raw, re.I)
    if match:
        return float(int(match.group(1)))
    match = re.search(r"(\d+)\s*min", raw, re.I)
    if match:
        return float(int(match.group(1)) * 60)
    return float(max(20, min(90, int(prefs.get("comfortable_speaking_seconds") or 20) * 2)))


# ---------------------------------------------------------------------------
# §7 — reusable creative mechanisms (not fixed titles)
# ---------------------------------------------------------------------------

MECHANISMS = (
    {"id": "build_ridiculous", "label": "Build something ridiculous",
     "prompt": "Build a small, absurd version of a familiar tool and show it working.",
     "formats": ["make_reveal", "interactive_invention"], "beginner": True},
    {"id": "annoying_tool", "label": "Make a useful tool intentionally annoying",
     "prompt": "Take a useful utility and add one deliberate annoyance, then demonstrate it.",
     "formats": ["try_react", "transformation"], "beginner": True},
    {"id": "ai_strange_task", "label": "Give AI a strange task",
     "prompt": "Ask a local AI to do something oddly specific and show its actual output.",
     "formats": ["try_react", "mini_story"], "beginner": True},
    {"id": "unusual_website", "label": "Test an unusual website",
     "prompt": "Open an odd site and try the task it claims to do on camera.",
     "formats": ["try_react", "visual_explanation"], "beginner": True},
    {"id": "recreate_familiar", "label": "Recreate something familiar",
     "prompt": "Rebuild a familiar interface or object in a deliberately wrong way.",
     "formats": ["make_reveal"], "beginner": False},
    {"id": "compare_two", "label": "Compare two simple approaches",
     "prompt": "Do the same small task two ways and show both results side by side.",
     "formats": ["comparison"], "beginner": True},
    {"id": "five_minute_challenge", "label": "Attempt a five-minute challenge",
     "prompt": "Set a timer and attempt one concrete task before it rings.",
     "formats": ["challenge"], "beginner": True},
    {"id": "fix_annoyance", "label": "Fix an everyday annoyance",
     "prompt": "Name a small daily annoyance and patch it with software on screen.",
     "formats": ["transformation", "make_reveal"], "beginner": True},
    {"id": "absurd_software", "label": "Try an absurd software idea",
     "prompt": "Implement the smallest possible version of an absurd app idea.",
     "formats": ["make_reveal", "interactive_invention"], "beginner": False},
    {"id": "let_someone_test", "label": "Let someone test something you built",
     "prompt": "Hand a thing you made to another person and record their reaction.",
     "formats": ["try_react", "mini_story"], "beginner": False},
    {"id": "surprising_feature", "label": "Explore a surprising feature",
     "prompt": "Find one little-known feature and demonstrate what it actually does.",
     "formats": ["visual_explanation"], "beginner": True},
    {"id": "misconception", "label": "Demonstrate a common misconception",
     "prompt": "Test the thing people believe and show whether it holds.",
     "formats": ["visual_explanation", "try_react"], "beginner": True},
    {"id": "ordinary_experiment", "label": "Turn an ordinary task into an experiment",
     "prompt": "Measure an ordinary task as if it were an experiment and show the numbers.",
     "formats": ["try_react", "transformation"], "beginner": True},
    {"id": "capture_failure", "label": "Capture an unexpected failure",
     "prompt": "Deliberately push a tool past its limit and keep the failure on tape.",
     "formats": ["mini_story"], "beginner": True},
    {"id": "visually_satisfying", "label": "Make something visually satisfying",
     "prompt": "Build or capture a process whose result is pleasing to watch.",
     "formats": ["transformation", "make_reveal"], "beginner": True},
)

_MECHANISM_IDS = {m["id"]: m for m in MECHANISMS}

# §8 — creative format intelligence. The Brain chooses a filmmaking format
# before any narration is written, so the script serves the way the idea is
# actually shown. These are formats, not titles; a mechanism picks the format
# that fits the thing it builds.
FORMATS = (
    {"id": "make_reveal", "letter": "A", "label": "Make and reveal",
     "description": "Build something unusual, then reveal the result.",
     "cue": r"\b(build|make|create|recreate|fix|modify|change|rebuild|invent|implement)\b"},
    {"id": "try_react", "letter": "B", "label": "Try and react",
     "description": "Try a strange app, feature or experiment and record the reaction.",
     "cue": r"\b(try|react|attempt|test|use|open|explore|ask)\b"},
    {"id": "visual_explanation", "letter": "C", "label": "Visual explanation",
     "description": "Explain one idea through a simple visual demonstration.",
     "cue": r"\b(explain|why|how|what|misconception|actually|really|believe)\b"},
    {"id": "challenge", "letter": "D", "label": "Challenge",
     "description": "Attempt a small task under an interesting constraint.",
     "cue": r"\b(challenge|timer|race|beat|before|within|five.minute|limit)\b"},
    {"id": "comparison", "letter": "E", "label": "Comparison",
     "description": "Compare two approaches through a clear observable difference.",
     "cue": r"\b(compare|vs|versus|two|side.by.side|difference|better)\b"},
    {"id": "transformation", "letter": "F", "label": "Transformation",
     "description": "Show a satisfying before-and-after result.",
     "cue": r"\b(before|after|transform|turn|convert|clean|satisfying)\b"},
    {"id": "mini_story", "letter": "G", "label": "Mini-story",
     "description": "Tell a short story from a real discovery, mistake or outcome.",
     "cue": r"\b(story|mistake|failed|unexpected|happened|found|discovered|refuses)\b"},
    {"id": "interactive_invention", "letter": "H", "label": "Interactive invention",
     "description": "Make something viewers understand immediately and can try.",
     "cue": r"\b(website|app|tool|game|keyboard|click|type|play|keyboard_physics)\b"},
)

_FORMAT_IDS = {f["id"]: f for f in FORMATS}

# Legacy ids kept so a stored filmability verdict from an earlier mission still
# resolves to a label instead of a KeyError.
_FORMAT_ALIASES = {
    "show_and_tell": "visual_explanation",
    "challenge_reaction": "try_react",
}

_FORMATS = {f["id"]: f["label"] for f in FORMATS}
_FORMATS.update({alias: _FORMAT_IDS[target]["label"]
                 for alias, target in _FORMAT_ALIASES.items()})


def format_library() -> list[dict]:
    """The A–H format library, for a picker or an inspector."""
    return [dict(f) for f in FORMATS]


def mechanism_for(candidate: dict) -> dict | None:
    """The mechanism the stored concept already names, if any."""
    concept = candidate.get("concept") or {}
    named = str(concept.get("mechanism") or candidate.get("mechanism") or "").strip().lower()
    if named in _MECHANISM_IDS:
        return _MECHANISM_IDS[named]
    return None


def choose_format(candidate: dict, script: dict | None = None) -> str:
    """Pick a filmmaking format from what the concept actually involves.

    The mechanism the concept names is the strongest signal; without one, the
    premise/demonstration/visible-result vocabulary is matched against each
    format's cue. A tie resolves to the earliest format in the A–H order, so the
    answer is deterministic. The default is a visual explanation: it is the
    least demanding format to record and the safest thing to show.
    """
    mech = mechanism_for(candidate)
    if mech and mech["formats"]:
        return mech["formats"][0]
    concept = candidate.get("concept") or {}
    text = " ".join(str(concept.get(k) or "") for k in
                    ("premise", "demonstration", "visible_result")).lower()
    text = f"{candidate.get('title') or ''} {text}"
    best, best_hits = "visual_explanation", 0
    for fmt in FORMATS:
        hits = len(re.findall(fmt["cue"], text))
        if hits > best_hits:
            best, best_hits = fmt["id"], hits
    return best


# ---------------------------------------------------------------------------
# §17 — camera-optional production approaches
# ---------------------------------------------------------------------------

def approaches(candidate: dict, prefs: dict, face_state: str, script: dict | None) -> list[dict]:
    """A–D, with honest tradeoffs. Switching never regenerates the idea.

    The order follows what the concept actually needs, not a fixed list: a
    screen-only demonstration is not recommended with a face camera first, and
    an idea that needs a presenter is not recommended silently.
    """
    narration = [b for b in ((script or {}).get("narrative") or [])
                 if str((b or {}).get("narration") or "").strip()]
    voice_ok = prefs["voiceover_comfort"] != "low"
    face_ok = face_state != "not_needed"
    a = {"id": "A", "label": "Face camera + demonstration",
         "works": face_ok,
         "tradeoff": ("Most direct, but needs you on camera." if face_ok
                      else "Not needed for a screen-only demonstration.")}
    b = {"id": "B", "label": "Screen recording + voiceover",
         "works": voice_ok,
         "tradeoff": "No face needed; you talk over the screen."}
    c = {"id": "C", "label": "Screen recording + captions",
         "works": True,
         "tradeoff": "No face and no voice; captions carry the words."}
    d = {"id": "D", "label": "Record first, narrate afterwards",
         "works": True,
         "tradeoff": "Capture the activity, then write the narration from what happened."}
    if face_state == "required":
        return [a, b, d]
    if face_state == "optional":
        return ([b, a, c, d] if voice_ok else [c, a, d])
    # Screen-only: silent captions first, then voiceover, then narrate later.
    if narration and voice_ok:
        return [b, c, d, a]
    return [c, b, d, a]


# ---------------------------------------------------------------------------
# §8 — the filmability gate
# ---------------------------------------------------------------------------

# Keywords that mean the idea cannot be filmed at a desk with existing gear.
_EQUIPMENT = re.compile(
    r"\b(drone|studio|gimbal|green screen|lighting kit|ring light|microphone|mic\b|"
    r"professional camera|cinema camera|mirrorless|soldering iron|oscilloscope|"
    r"multimeter|location scout|travel|interview|guest|actor|licensed footage|"
    r"permissions? required|paid course)\b", re.I)
_HEAVY_EXPLANATION = re.compile(
    r"\b(theorem|proof|derive|derivation|algorithm complexity|math|equation|"
    r"research paper|phd|thesis|statistics|p-value|regression|neural architecture|"
    r"kernel|compiler|protocol specification)\b", re.I)
_VISUAL = re.compile(
    r"\b(screen|demo|demonstrat|build|show|open|click|type|run|code|editor|"
    r"browser|app|website|terminal|window|file|folder|result|before|after|"
    r"compare|chart|graph|image|video|game|tool)\b", re.I)
# A screen artefact is something the viewer can watch happen in a window. This
# is what makes a demonstration filmable without a face.
_SCREEN_MEDIUM = re.compile(
    r"\b(button|calendar|screen|browser|app|window|page|click|type|email|chart|"
    r"graph|table|grid|counter|input|menu|desktop|website|terminal|file|pdf|"
    r"document|search bar|tile|keyboard|mouse|cursor|animation|spreadsheet|"
    r"dashboard|interface|ui)\b", re.I)
# A face is required only when the concept says so. Silence is not a request.
_FACE_CUE = re.compile(
    r"\b(talking head|face camera|on camera|to camera|my face|"
    r"talking to the camera|speak directly|presenter|host the|vlogger|"
    r"look into the lens|address the viewer)\b", re.I)
_GENERIC = re.compile(
    r"\b(tips|tricks|things? you (should|need to) know|explained|overview|"
    r"ultimate guide|complete guide|everything about|top \d+|listicle|"
    r"in today'?s (world|landscape|rapidly))\b", re.I)


def _concept(candidate: dict) -> dict:
    concept = candidate.get("concept")
    return concept if isinstance(concept, dict) else {}


def _visual_signals(candidate: dict, script: dict | None) -> tuple[int, list[str]]:
    """How much can actually be shown, and why."""
    concept = _concept(candidate)
    signals: list[str] = []
    for key in ("demonstration", "visible_result"):
        text = str(concept.get(key) or "").strip()
        if len(text) >= 12 and _VISUAL.search(text):
            signals.append(key)
    beats = [b for b in ((script or {}).get("narrative") or []) if isinstance(b, dict)]
    if beats:
        with_visual = sum(1 for b in beats if len(str(b.get("visual") or b.get("show") or "").strip()) >= 5)
        if with_visual >= max(1, len(beats) // 2):
            signals.append("script_visuals")
    shots = [s for s in ((script or {}).get("shot_list") or []) if str(s).strip()]
    if len(shots) >= 2:
        signals.append("shot_list")
    return len(set(signals)), signals


def why_interesting(idea: dict, format_label: str) -> str:
    """Why a viewer would watch, from stored fields only.

    The premise is the promise; the hook is the angle; the visible result is the
    payoff. When the concept stores none of them the format label is used rather
    than an invented justification.
    """
    concept = _concept(idea)
    parts = [
        str(concept.get("premise") or idea.get("premise") or "").strip(),
        str(idea.get("hook") or concept.get("hook") or "").strip(),
        str(concept.get("visible_result") or "").strip(),
    ]
    parts = [p for p in parts if p]
    if parts:
        return " ".join(parts)
    return f"A {str(format_label or 'short film').lower()}."


def viewer_sees(idea: dict, plan: dict) -> str:
    """What the viewer will actually see on screen.

    The concept's visible result first, then the last planned capture (the
    result is captured last), then the honest generic outcome.
    """
    concept = _concept(idea)
    visible = str(concept.get("visible_result") or "").strip()
    if visible:
        return visible
    capture = [str(c).strip() for c in (plan.get("capture") or []) if str(c).strip()]
    if capture:
        return capture[-1].split(":", 1)[-1].strip().rstrip(".")
    return str(plan.get("outcome") or
               "A result the viewer can see — win, fail or surprise.").rstrip(".")


def recording_approach(approaches: list[dict]) -> dict | None:
    """The first approach that works for this creator, with its tradeoff."""
    for approach in approaches or []:
        if approach.get("works"):
            return {"id": approach.get("id"), "label": approach.get("label"),
                    "tradeoff": approach.get("tradeoff")}
    return None


def face_state(candidate: dict, prefs: dict, script: dict | None = None) -> str:
    """required | optional | not_needed, from the concept and the creator.

    A screen demonstration is not a face-camera plan because the script failed
    to say "no face". Only an explicit cue, or the creator's own setting,
    requires a face.
    """
    concept = _concept(candidate)
    text = " ".join([
        str(candidate.get("title") or ""), str(candidate.get("angle") or ""),
        str(concept.get("premise") or ""), str(concept.get("demonstration") or ""),
        str(concept.get("visible_result") or ""),
    ])
    if prefs["face_camera"] == "required" or _FACE_CUE.search(text):
        return "required"
    if _SCREEN_MEDIUM.search(text):
        return "not_needed"
    return "optional"


def filmability(idea: dict, creator: dict | None = None,
                script: dict | None = None) -> dict:
    """Can this creator start recording this today? Deterministic, 0–100.

    Hard gates move an idea to the future-project shelf; they are never averaged
    away by a good originality score. Uncertainty is recorded, not blocking.
    """
    prefs = normalize_prefs((creator or {}).get("persona") or creator or {})
    candidate = dict(idea or {})
    candidate["concept"] = _concept(candidate)
    if script is None:
        script = candidate.get("script") if isinstance(candidate.get("script"), dict) else {}
    concept = _concept(candidate)
    title = str(candidate.get("title") or "")
    angle = str(candidate.get("angle") or candidate.get("promise") or "")
    premise = str(concept.get("premise") or candidate.get("premise") or "")
    demonstration = str(concept.get("demonstration") or candidate.get("demonstration") or "")
    visible = str(concept.get("visible_result") or candidate.get("visible_result") or "")

    gates: list[dict] = []
    notes: list[str] = []

    effort = str(candidate.get("production_effort")
                 or (script or {}).get("production_effort") or "medium").lower()
    prep = [str(x) for x in ((script or {}).get("recording_prep") or [])
            if str(x).strip()]
    demo = [str(x) for x in ((script or {}).get("demo_requirements") or [])
            if str(x).strip()]
    broll = [str(x) for x in ((script or {}).get("broll_requirements") or [])
             if str(x).strip()]

    # --- hard production gates -------------------------------------------------
    text_all = " ".join([title, angle, premise, demonstration, visible,
                         " ".join(prep), " ".join(demo), " ".join(broll)])
    equipment_hits = sorted(set(m.group(1).lower()
                                for m in _EQUIPMENT.finditer(text_all)))
    if equipment_hits:
        gates.append({"code": "needs_equipment",
                      "label": f"Mentions gear the creator may not have: {', '.join(equipment_hits[:4])}"})
    if _HEAVY_EXPLANATION.search(text_all):
        gates.append({"code": "heavy_explanation",
                      "label": "Needs a technical explanation that is hard to deliver naturally"})
    if _GENERIC.search(title) or _GENERIC.search(premise):
        gates.append({"code": "generic_premise",
                      "label": "Packaging premise (guide/tips/explained) with no concrete object"})
    if not (demonstration.strip() or visible.strip() or premise.strip()):
        gates.append({"code": "no_demonstration",
                      "label": "Nothing is shown or done on camera"})

    visual_count, visual_reasons = _visual_signals(candidate, script)

    # --- face-camera fit -------------------------------------------------------
    # The concept decides. A screen demonstration does not become a face-camera
    # plan because the script failed to say "no face"; only an explicit cue (or
    # the creator's own setting) requires a face.
    face_pref = prefs["face_camera"]
    face_state_value = face_state(candidate, prefs, script)
    face_required = face_state_value == "required"
    if face_pref == "avoid" and face_required:
        gates.append({"code": "face_camera_conflict",
                      "label": "You asked not to show your face and this plan needs it"})

    # --- scoring ---------------------------------------------------------------
    seconds = 0.0
    try:
        seconds = float((script or {}).get("estimated_minutes") or 0) * 60
    except (TypeError, ValueError):
        seconds = 0.0
    if seconds <= 0:
        seconds = target_runtime(prefs)

    beats = [b for b in ((script or {}).get("narrative") or []) if isinstance(b, dict)]
    longest_line = 0
    for beat in beats:
        for line in str(beat.get("narration") or "").splitlines():
            longest_line = max(longest_line, len(line.split()))

    prep_minutes = 5 + 3 * len(prep) + (5 if demo else 0) + (5 if broll else 0)
    record_minutes = max(5, round(seconds / 60 * 1.5))  # retakes included
    edit_minutes = 10 if prefs["editing_experience"] == "experienced" else (
        20 if prefs["editing_experience"] == "some" else 30)
    edit_minutes = edit_minutes + max(0, len(beats) - 4) * 2

    score = 55.0
    score += min(20, visual_count * 7)                     # something to show
    score += {"low": 15, "medium": 7, "high": 0}.get(effort, 5)
    score += 8 if len(beats) >= 3 else (4 if beats else 0)
    score -= 10 if longest_line > 22 else 0
    score -= 8 if prep_minutes > prefs["max_preparation_minutes"] else 0
    score -= 8 if record_minutes > prefs["available_recording_minutes"] else 0
    if prefs["mode"] == "beginner":
        # Beginner mode rewards short, simple, screen-first work explicitly.
        if seconds <= 60:
            score += 6
        if effort == "low":
            score += 4
        if prefs["face_camera"] == "avoid" and not face_required:
            score += 3
    if gates:
        score -= 25 * len(gates)
    score = max(0.0, min(100.0, round(score)))

    verdict = ("film_today" if score >= 70 and not gates
               else "film_this_week" if score >= 45 and not gates
               else "future_project")

    fmt = choose_format(candidate, script)
    mech = mechanism_for(candidate)
    begin_ok = (prefs["mode"] == "beginner" and verdict != "future_project"
                and seconds <= 90 and effort == "low" and not face_required)

    plan = action_plan(candidate, prefs=prefs, script=script)
    first = first_action(candidate, script=script, fmt=fmt, verdict=verdict)
    approaches_list = approaches(candidate, prefs, face_state_value, script)

    reasons = _reasons(candidate, script, visual_reasons, seconds, effort, verdict, gates)
    out = {
        "score": score,
        "verdict": verdict,
        "film_today": verdict == "film_today",
        "beginner_friendly": bool(begin_ok),
        "hard_gates": gates,
        "uncertainty": [r for r in reasons if r.startswith("uncertainty:")],
        "format": {"id": fmt, "label": _FORMATS[fmt]},
        "mechanism": ({"id": mech["id"], "label": mech["label"]} if mech else None),
        "prep_minutes": prep_minutes,
        "record_minutes": record_minutes,
        "edit_minutes": edit_minutes,
        "total_minutes": prep_minutes + record_minutes + edit_minutes,
        "face_camera": face_state_value,
        "first_action": first,
        "approaches": approaches_list,
        "plan": plan,
        "reasons": [r for r in reasons if not r.startswith("uncertainty:")],
        "preferences": {k: prefs[k] for k in
                        ("mode", "face_camera", "available_recording_minutes",
                         "preferred_video_length", "language")},
        "computed_from": {
            "title": title[:120], "seconds": seconds, "effort": effort,
            "beats": len(beats), "visual_signals": visual_reasons,
        },
    }
    # The three things a creator asks before committing: why it is worth
    # watching, what they will actually see, and whether they are ready to
    # record it. All derived from stored fields; none invented.
    out["why_interesting"] = why_interesting(candidate, out["format"]["label"])
    out["viewer_sees"] = viewer_sees(candidate, plan)
    out["recording_approach"] = recording_approach(approaches_list)
    out["prep_ready"] = (not gates) and prep_minutes <= prefs["max_preparation_minutes"]
    out["prep_notes"] = {
        "tools": plan.get("tools") or [],
        "within_budget": prep_minutes <= prefs["max_preparation_minutes"],
        "budget_minutes": prefs["max_preparation_minutes"],
    }
    return out


def _reasons(candidate: dict, script: dict | None, visual_reasons: list[str],
             seconds: float, effort: str, verdict: str, gates: list[dict]) -> list[str]:
    concept = _concept(candidate)
    out: list[str] = []
    if visual_reasons:
        out.append("Something is shown on screen: " + ", ".join(visual_reasons))
    else:
        out.append("No clear visual demonstration is stored yet.")
    out.append(f"Planned runtime {int(seconds)}s; production effort {effort}.")
    if concept.get("experiment_status") in ("PROPOSED_EXPERIMENT", None, ""):
        out.append("uncertainty: the outcome is a proposal, never invented.")
    if gates:
        out.append("Held for: " + "; ".join(g["label"] for g in gates))
    elif verdict == "film_today":
        out.append("Filmed at a desk with what you already have.")
    return out


# ---------------------------------------------------------------------------
# §12 — create-first, narrate-later
# ---------------------------------------------------------------------------

def first_action(candidate: dict, *, script: dict | None = None,
                 fmt: str | None = None, verdict: str | None = None) -> dict:
    """The one next action, derived from what exists — never hardcoded."""
    idea_id = candidate.get("id")
    if not idea_id:
        return {"label": "Open the idea", "href": None, "kind": "link"}
    has_script = bool(script) and bool((script or {}).get("narrative"))
    if verdict == "future_project":
        return {"label": "Save for later", "href": f"/research/ideas/{idea_id}",
                "kind": "link"}
    if not has_script:
        return {"label": "See the action plan", "href": f"/research/ideas/{idea_id}?tab=script",
                "kind": "link"}
    if fmt == "make_reveal":
        return {"label": "Start building and record", "href": f"/record/{idea_id}",
                "kind": "record"}
    if fmt in ("challenge", "try_react"):
        return {"label": "Attempt it on camera", "href": f"/record/{idea_id}",
                "kind": "record"}
    return {"label": "Open the recording coach", "href": f"/record/{idea_id}",
            "kind": "record"}


_SOFTWARE = re.compile(
    r"\b(build|make|create|code|app|website|tool|game|script|program|bot|plugin|"
    r"extension|interface|ui|prototype)\b", re.I)


def action_plan(candidate: dict, *, prefs: dict | None = None,
                script: dict | None = None) -> dict:
    """What to do before any narration exists: objective, tools, capture, outcome.

    The plan is a proposed experiment. Its outcome is always "we will see",
    never a stated result, and it carries conditional branches so the creator
    can speak after the fact whatever happens.
    """
    prefs = prefs or normalize_prefs(None)
    concept = _concept(candidate)
    premise = str(concept.get("premise") or candidate.get("premise") or "").strip()
    demonstration = str(concept.get("demonstration") or candidate.get("demonstration") or "").strip()
    visible = str(concept.get("visible_result") or candidate.get("visible_result") or "").strip()
    title = str(candidate.get("title") or premise or "this idea")
    fmt = choose_format(candidate, script)
    software = bool(_SOFTWARE.search(" ".join([premise, demonstration, title])))

    objective = f"Show {title.rstrip('.')} in under {int(target_runtime(prefs))} seconds."
    tools = _tools_for(demonstration, software)
    build_or_try = demonstration or premise or "Run the demonstration the concept describes."

    beats = [b for b in ((script or {}).get("narrative") or []) if isinstance(b, dict)]
    capture = []
    for i, beat in enumerate(beats[:6], start=1):
        visual = str(beat.get("visual") or beat.get("show") or "").strip()
        if visual:
            capture.append(f"{i}. Capture: {visual}")
    if not capture:
        capture = [
            "Record the before state (the screen or object as it is now).",
            "Record the moment you run the demonstration.",
            "Record the result, even if it fails.",
        ]
    moments = [{"label": str(beat.get("beat") or f"Beat {i}"),
                "duration_seconds": int(beat.get("duration_seconds") or 0)}
               for i, beat in enumerate(beats[:6], start=1)]
    lines = _plan_lines(candidate, beats, prefs)

    return {
        "objective": objective,
        "format": fmt,
        "tools": tools,
        "build_or_try": build_or_try,
        "capture": capture,
        "moments": moments,
        "lines": lines,
        "outcome": visible or "A result the viewer can see — win, fail or surprise.",
        "branches": [
            {"if": "it works", "say": "Say what you expected and what surprised you."},
            {"if": "it fails", "say": "Keep the failure; say what you would change next."},
            {"if": "it surprises you", "say": "Describe what you saw, not what you assumed."},
        ],
        "implementation_prompt": (implementation_prompt(candidate, tools)
                                   if software else None),
        "first_action": first_action(candidate, script=script, fmt=fmt),
    }


def _tools_for(demonstration: str, software: bool) -> list[str]:
    tools = ["Screen recording"]
    if software:
        tools += ["Code editor", "Terminal or browser"]
    if re.search(r"\b(browser|website|site|web)\b", demonstration, re.I):
        tools.append("Browser")
    if re.search(r"\b(file|folder|text|csv|json|image)\b", demonstration, re.I):
        tools.append("A sample file to work on")
    return list(dict.fromkeys(tools))


def _plan_lines(candidate: dict, beats: list[dict], prefs: dict) -> list[str]:
    """Optional short spoken lines. Empty means the visuals can carry it."""
    if prefs.get("mode") == "beginner":
        return []
    concept = _concept(candidate)
    hook = str((candidate.get("hook") or concept.get("hook") or "").strip())
    lines = []
    if hook:
        lines.append(hook)
    for beat in beats[:2]:
        first = str(beat.get("narration") or "").splitlines()
        if first and first[0].strip():
            lines.append(first[0].strip())
    return lines[:4]


def implementation_prompt(candidate: dict, tools: list[str]) -> str | None:
    """A ready-to-paste coding-agent prompt for a small prototype."""
    concept = _concept(candidate)
    premise = str(concept.get("premise") or candidate.get("premise") or "").strip()
    demonstration = str(concept.get("demonstration") or "").strip()
    visible = str(concept.get("visible_result") or "").strip()
    if not (premise or demonstration):
        return None
    if not _SOFTWARE.search(" ".join([premise, demonstration])):
        return None
    return (
        "Build a tiny, throwaway prototype for a short video. Scope: one screen, "
        "under ~150 lines, no backend, no tests, no polish. "
        f"Premise: {premise[:300]}\n"
        f"Demonstrate: {demonstration[:300]}\n"
        f"The viewer should see: {visible[:300]}\n"
        f"Tools: {', '.join(tools)}. Deliver runnable source and the exact steps "
        "to reproduce the demonstration on screen."
    )


# ---------------------------------------------------------------------------
# §14 — speaking alternatives (deterministic, one action each)
# ---------------------------------------------------------------------------

_SIMPLER = (
    ("utilize", "use"), ("demonstrate", "show"), ("approximately", "about"),
    ("numerous", "many"), ("obtain", "get"), ("require", "need"),
    ("commence", "start"), ("sufficient", "enough"), ("additional", "more"),
    ("prior to", "before"), ("in order to", "to"), ("due to the fact", "because"),
    ("at this point in time", "right now"), ("in the event that", "if"),
    ("a large number of", "many"), ("is able to", "can"), ("has the ability to", "can"),
    ("in close proximity to", "near"), ("with regard to", "about"),
)

_COMPLEX = re.compile(
    r"\b(utilize|demonstrat\w*|approximately|numerous|obtain|commence|sufficient|"
    r"additional|prior to|in order to|facilitat\w*|implement\w*|configur\w*|"
    r"optimiz\w*|integrat\w*|functionality|methodology|leverage)\b", re.I)
_STOP = set("""a an the and or but if then than that this these those of to in on
for with from by as at is are was were be been being it its we our you your i me
my they their them he she his her not no so do does did done can could will would
should may might about into over after before under between""".split())


def simpler_line(line: str) -> str:
    """Same meaning, easier words. Never adds a fact."""
    out = line
    for old, new in _SIMPLER:
        out = re.sub(rf"\b{old}\b", new, out, flags=re.I)
    return " ".join(out.split())


def talking_points(line: str) -> str:
    """Keywords only, for a creator who wants to improvise."""
    words = re.findall(r"[A-Za-z][A-Za-z0-9.\-]{2,}", line or "")
    keep = [w for w in words if w.lower() not in _STOP]
    seen: list[str] = []
    for w in keep:
        if w.lower() not in {k.lower() for k in seen}:
            seen.append(w)
    return " · ".join(seen[:8])


def alternatives(line: str, prefs: dict | None = None) -> dict:
    """Exact, simpler, talking points, natural improv, and no-narration.

    The exact line stays the default for a creator who struggles to improvise;
    the rest are one switch away and never replace the meaning.
    """
    prefs = prefs or normalize_prefs(None)
    exact = " ".join(str(line or "").split())
    simpler = simpler_line(exact)
    points = talking_points(exact)
    improv = _improv_frame(exact, prefs)
    return {
        "exact": exact,
        "simpler": simpler if simpler != exact else exact,
        "points": points,
        "improv": improv,
        "none": "",
        "default": "exact" if prefs.get("improvisation_comfort") == "low" else "simpler",
        "language": prefs.get("language") or "en",
        "translated": None,
    }


def _improv_frame(line: str, prefs: dict) -> str:
    """A shorter, first-person way to say the same thing."""
    text = line.strip()
    if not text:
        return ""
    text = re.sub(r"^(so|well|okay|ok|and|but)\s+", "", text, flags=re.I)
    words = text.split()
    if len(words) > 12:
        text = " ".join(words[:12])
    if prefs.get("language") == "ur":
        return text
    return text[0].lower() + text[1:] if len(text) > 1 else text


def scene_alternatives(scene: dict, prefs: dict | None = None) -> dict:
    """Alternatives for each spoken line of one scene."""
    prefs = prefs or normalize_prefs(None)
    lines = [ln.strip() for ln in str(scene.get("narration") or "").splitlines() if ln.strip()]
    if not lines:
        lines = [str(scene.get("narration") or "").strip()]
    return {"lines": [alternatives(ln, prefs) for ln in lines if ln],
            "default_language": prefs.get("language") or "en"}


# ---------------------------------------------------------------------------
# §20 — a compact assembly plan
# ---------------------------------------------------------------------------

def simple_edit(script: dict | None, candidate: dict | None = None) -> list[dict]:
    """Clip-by-clip assembly: source, duration, line, visual, cut, caption.

    Plain language, no professional terminology. Derived from stored beats and
    scenes only; an empty script yields an empty plan rather than a guess.
    """
    beats = [b for b in ((script or {}).get("narrative") or []) if isinstance(b, dict)]
    clips: list[dict] = []
    for index, beat in enumerate(beats, start=1):
        narration = str(beat.get("narration") or "").strip()
        first_line = narration.splitlines()[0].strip() if narration else ""
        visual = str(beat.get("visual") or beat.get("show") or "").strip()
        dur = int(beat.get("duration_seconds") or 0)
        role = str(beat.get("role") or "").lower()
        label = {1: "Opening line", "curiosity": "Opening line",
                 "payoff": "Result"}.get(role if role in ("curiosity", "payoff") else index,
                                         f"Part {index}")
        clips.append({
            "clip": len(clips) + 1,
            "source": label,
            "duration_seconds": dur,
            "keep": f"Keep the middle {max(1, dur - 2)}s: in on the action, out before the pause.",
            "spoken_line": first_line,
            "visual_action": visual,
            "essential_cut": "Cut on the action; drop any hesitation.",
            "caption": (visual or first_line)[:80],
        })
    if not clips:
        return []
    clips[0]["source"] = "Opening line"
    clips[-1]["source"] = "Result"
    clips[-1]["essential_cut"] = "End on the result, not on a goodbye."
    return clips


def assembly_plan(idea: dict, script: dict | None = None) -> dict:
    """The beginner's assembly: which clip, which section, what to say, where to cut.

    Practical editing assistance (Mission 014 §8). It reuses the same stored
    beats as the recording plan, so the cut list and the shot list can never
    disagree. A draft render is only offered when the idea actually has footage;
    otherwise the plan says so instead of implying a finished video.
    """
    if script is None:
        script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    clips = simple_edit(script, idea)
    has_footage = bool(idea.get("recording_id"))
    return {
        "clips": clips,
        "assembly_order": [c["clip"] for c in clips],
        "instructions": [
            "Import the recordings in clip order; do not colour or mix yet.",
            "Cut each clip to the kept section only. The caption goes on the same cut.",
            "Put the spoken line over the visual it describes, not over the pause.",
            "Watch it once without touching anything. If a cut feels early, it is early.",
        ],
        "draft": {
            "available": has_footage,
            "reason": ("The idea has an attached recording, so a draft can be assembled."
                       if has_footage else
                       "No recording is attached to this idea yet, so there is no footage to assemble. "
                       "Record first; the cut list above still applies."),
            "engine": "clipdesk draft engine (deterministic ffmpeg cut+concat)" if has_footage else None,
        },
    }


# ---------------------------------------------------------------------------
# §10 — idea-shelf recovery: duplicates, difficulty, simplification
# ---------------------------------------------------------------------------

def _tokens(text: str) -> set[str]:
    norm = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower())
    return {w for w in norm.split() if w not in _STOP and len(w) > 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _idea_tokens(idea: dict) -> set[str]:
    """The idea's creative content, not its packaging.

    Two ideas that use different words for the same premise, promise,
    demonstration and visible result must still be flagged as near-duplicates;
    comparing only the title let a reworded repeat through. Production
    requirements enter too, so the same subject with a different mechanism is
    not called a duplicate.
    """
    concept = _concept(idea)
    return _tokens(" ".join([
        str(idea.get("title") or ""), str(idea.get("angle") or ""),
        str(concept.get("premise") or ""),
        str(idea.get("promise") or ""),
        str(concept.get("demonstration") or ""),
        str(concept.get("visible_result") or ""),
    ]))


# How two ideas relate, so a shelf can say "variant" instead of pretending two
# near-identical premises are two original ideas. Ordered from most to least
# specific; the first match wins.
def classify_similarity(a: dict, b: dict) -> str:
    """One of: near_duplicate, variant, repeated_subject, new_application,
    new_mechanism. Deterministic, from stored fields only."""
    ma, mb = mechanism_for(a), mechanism_for(b)
    same_mechanism = bool(ma and mb and ma["id"] == mb["id"])
    j = _jaccard(_idea_tokens(a), _idea_tokens(b))
    if same_mechanism and j >= 0.55:
        return "near_duplicate"
    if same_mechanism and j >= 0.25:
        return "variant"
    if not same_mechanism and j >= 0.5:
        return "repeated_subject"
    if not same_mechanism and j >= 0.2:
        return "new_application"
    return "new_mechanism"


def simplify_idea(idea: dict, film: dict | None = None) -> dict:
    """A simpler demonstration of the same premise, preserving the original.

    The transformation is a suggestion, never an overwrite: it keeps the
    original title/premise and proposes one smaller on-screen action.
    """
    concept = _concept(idea)
    premise = str(concept.get("premise") or idea.get("premise") or idea.get("title") or "")
    demonstration = str(concept.get("demonstration") or idea.get("demonstration") or "")
    fmt = (film or {}).get("format", {}).get("id") or choose_format(idea)
    fmt = _FORMAT_ALIASES.get(fmt, fmt)
    suggestions = {
        "make_reveal": f"Build the smallest possible version and show only the result.",
        "try_react": f"Open “{premise[:80]}” and record what actually happens.",
        "visual_explanation": "Show one concrete step of the thing itself.",
        "challenge": f"Set a timer and attempt the smallest version of “{premise[:80]}”.",
        "comparison": "Do the smallest version two ways and show both results.",
        "transformation": "Show the before, then the after, nothing else.",
        "mini_story": "Show the moment it went wrong and what it taught you.",
        "interactive_invention": "Strip it to one control and let the viewer try it.",
    }
    return {
        "original_title": idea.get("title"),
        "keep_premise": premise,
        "simpler_action": suggestions.get(fmt, suggestions["visual_explanation"]),
        "format": fmt,
        "preserves_original": True,
    }


def audit_shelf(ideas: list[dict], creator: dict | None = None) -> dict:
    """Near-duplicates, difficulty, genericism and immediate-record shortlist.

    Read-only: nothing is deleted, archived or rewritten. Each idea keeps its
    own filmability verdict; duplicates stay in the shelf and are grouped.
    """
    by_id = {str(idea.get("id")): idea for idea in ideas}
    tokens = {iid: _idea_tokens(idea) for iid, idea in by_id.items()}
    # Greedy near-duplicate grouping: two ideas are the same video when their
    # title/angle/premise vocabulary overlaps enough. Nothing is deleted; every
    # member keeps its own row and its own filmability verdict.
    groups: list[list[str]] = []
    for iid in by_id:
        for group in groups:
            if any(_jaccard(tokens[iid], tokens[other]) >= 0.6 for other in group):
                group.append(iid)
                break
        else:
            groups.append([iid])

    duplicates = [ids for ids in groups if len(ids) > 1]
    # A group is labelled by the strongest relationship between its members, so
    # the shelf can tell a variant from a repeated subject instead of treating
    # every overlap as the same joke.
    relationships: dict[str, int] = {}
    labelled_groups = []
    for ids in duplicates:
        pair = [classify_similarity(by_id[ids[0]], by_id[other]) for other in ids[1:]]
        order = ("near_duplicate", "variant", "repeated_subject", "new_application")
        relationship = next((r for r in order if r in pair), "new_application")
        relationships[relationship] = relationships.get(relationship, 0) + 1
        labelled_groups.append({
            "ids": ids,
            "titles": [by_id[i].get("title") for i in ids],
            "relationship": relationship,
        })
    films = {iid: filmability(by_id[iid], creator) for iid in by_id}
    immediate = sorted(
        (iid for iid, f in films.items() if f["verdict"] == "film_today"),
        key=lambda i: films[i]["score"], reverse=True,
    )
    # The shortlist keeps one representative per near-duplicate group.
    group_of = {iid: gi for gi, group in enumerate(groups) for iid in group}
    seen_groups: set[int] = set()
    deduped: list[str] = []
    for iid in immediate:
        gi = group_of.get(iid)
        if gi is not None and gi in seen_groups:
            continue
        if gi is not None:
            seen_groups.add(gi)
        deduped.append(iid)
    immediate = deduped
    simplifiable = [iid for iid, f in films.items()
                    if f["verdict"] == "future_project" and not f["hard_gates"]]
    difficult = [iid for iid, f in films.items() if f["hard_gates"]]
    shortlist = [{
        "id": iid,
        "title": by_id[iid].get("title"),
        "score": films[iid]["score"],
        "format": films[iid]["format"],
        "total_minutes": films[iid]["total_minutes"],
        "face_camera": films[iid]["face_camera"],
        "first_action": films[iid]["first_action"],
    } for iid in immediate[:12]]
    explored = [iid for iid, idea in by_id.items()
                if idea.get("script_state") == "ready" or idea.get("approved")]
    future = [{
        "id": iid,
        "title": by_id[iid].get("title"),
        "reason": ("; ".join(g["label"] for g in films[iid]["hard_gates"])
                   or "A better fit another day."),
    } for iid, f in films.items() if f["verdict"] == "future_project"]
    return {
        "total": len(ideas),
        "duplicate_groups": labelled_groups,
        "relationships": relationships,
        "duplicates": sum(len(ids) - 1 for ids in duplicates),
        "immediate_ids": immediate,
        "shortlist": shortlist,
        "difficult_ids": difficult,
        "simplifiable": [{
            "id": iid, "title": by_id[iid].get("title"),
            "simplification": simplify_idea(by_id[iid], films[iid]),
        } for iid in simplifiable[:12]],
        # The shelf answers in plain collections (Mission 014 §9): what to make
        # now, what is already being explored, and what waits for another day.
        "already_explored": [{
            "id": iid, "title": by_id[iid].get("title"),
            "script_state": by_id[iid].get("script_state"),
            "approved": bool(by_id[iid].get("approved")),
        } for iid in explored[:20]],
        "future_projects": future[:12],
        "preserved": True,
    }


def pick_of_the_day(ideas: list[dict], creator: dict | None = None) -> dict:
    """ONE best video to make today, plus at most two useful alternatives.

    Ranking is filmability first, then the editorial score as a tie-breaker;
    an exciting but impractical idea is never presented as the best thing to
    record today. Feedback signals tilt within the filmable set only.
    """
    if not ideas:
        return {"pick": None, "alternatives": [], "why": "No ideas on this channel yet."}
    scored = []
    for idea in ideas:
        film = filmability(idea, creator)
        editorial = 0.0
        try:
            editorial = float(idea.get("_editorial_score") or 0)
        except (TypeError, ValueError):
            editorial = 0.0
        scored.append((film, editorial, idea))
    filmable = [s for s in scored if s[0]["verdict"] != "future_project"]
    future = [s for s in scored if s[0]["verdict"] == "future_project"]
    if not filmable:
        # An exciting but impractical idea is never the best thing to record
        # today: it goes to the future-project collection, clearly labelled.
        ordered = sorted(future, key=lambda s: s[0]["score"], reverse=True)
        return {
            "pick": None,
            "alternatives": [],
            "why": ("Nothing on this shelf can be filmed at a desk today. "
                    "The strongest future projects are kept below, not offered as today's video."),
            "future_projects": len(future),
            "future_sample": [_pick_payload(f, i) for f, _e, i in ordered[:2]],
        }
    pool = filmable
    # Filmability first; the editorial score breaks ties exactly as the
    # docstring promises, then the shorter film wins a further tie.
    pool.sort(key=lambda s: (s[0]["score"], s[1], -s[0]["total_minutes"]),
               reverse=True)
    top = pool[0]
    alternatives = [s for s in pool[1:] if s[2].get("id") != top[2].get("id")][:2]
    return {
        "pick": _pick_payload(top[0], top[2]),
        "alternatives": [_pick_payload(f, i) for f, _e, i in alternatives],
        "why": _why(top[0], top[2]),
        "future_projects": len(future),
        "future_sample": [_pick_payload(f, i) for f, _e, i in
                          sorted(future, key=lambda s: s[0]["score"], reverse=True)[:2]],
    }


def _lane(idea: dict) -> str:
    """Which discovery lane a concept came from, honestly labelled.

    An original experiment asserts no fact a historical source must carry; an
    evidence-backed concept cites retrieved records. The feed shows which.
    """
    concept = idea.get("concept") or {}
    status = str(concept.get("experiment_status") or "").upper()
    if status in ("CREATIVE_EXPERIMENT", "PROPOSED_EXPERIMENT") \
            or idea.get("opportunity_type") == "creative_experiment":
        return "experiment"
    if int(idea.get("source_count") or 0) > 0:
        return "evidence"
    return "idea"


def _freshness(idea: dict) -> dict:
    """How old the discovery is, labelled so an old idea is never shown as new."""
    from datetime import datetime, timezone

    raw = idea.get("created_at")
    try:
        stamp = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return {"label": "Earlier", "date": None, "days": None}
    days = (datetime.now(timezone.utc) - stamp).days
    label = "New today" if days <= 1 else "This week" if days <= 7 else "Earlier"
    return {"label": label, "date": stamp.date().isoformat(), "days": days}


def _preparation_method(film: dict) -> str:
    """How this concept should be prepared: a browser demonstration, or a
    concise recording brief when the idea needs a real tool, audio, a physical
    experiment or an external comparison a browser page cannot perform.

    Not every idea should be forced into a browser demo; the blocker names the
    method that actually applies.
    """
    concept = film.get("concept") or {}
    plan = film.get("plan") or {}
    text = " ".join([
        str(concept.get("demonstration") or ""),
        str(concept.get("visible_result") or ""),
        " ".join(str(t) for t in (plan.get("tools") or [])),
        str(plan.get("build_or_try") or ""),
    ]).lower()
    external = ("audio input", "microphone", "record your", "physical",
                "hardware", "go outside", "camera", "buy ", "purchase")
    return "brief" if any(k in text for k in external) else "demonstration"


def _pick_payload(film: dict, idea: dict) -> dict:
    has_script = bool((idea.get("script") or {}).get("narrative"))
    # Readiness is earned, not assumed: a concept is only "ready" when its
    # script exists and the preparation its method requires is present. A
    # browser demonstration is required only for a browser-demonstrable idea.
    method = _preparation_method(film)
    blockers = []
    if not has_script:
        blockers.append("script")
    if method == "demonstration" and not idea.get("preview"):
        blockers.append("demonstration")
    return {
        "id": idea.get("id"),
        "title": idea.get("title"),
        "channel_id": idea.get("channel_id"),
        "score": film["score"],
        "verdict": film["verdict"],
        "film_today": film["film_today"],
        "beginner_friendly": film["beginner_friendly"],
        "format": film["format"],
        "mechanism": film["mechanism"],
        "prep_minutes": film["prep_minutes"],
        "record_minutes": film["record_minutes"],
        "edit_minutes": film["edit_minutes"],
        "total_minutes": film["total_minutes"],
        "face_camera": film["face_camera"],
        "first_action": film["first_action"],
        "hard_gates": film["hard_gates"],
        "plan": film["plan"],
        "why_interesting": film.get("why_interesting"),
        "viewer_sees": film.get("viewer_sees"),
        "prep_ready": film.get("prep_ready"),
        "prep_notes": film.get("prep_notes"),
        "recording_approach": film.get("recording_approach"),
        "has_script": has_script,
        "script_state": idea.get("script_state"),
        "ready_blockers": blockers,
        "preparation_method": method,
        "prep_ready": bool(film.get("prep_ready")) and not blockers,
        "lane": _lane(idea),
        "freshness": _freshness(idea),
        "source_count": int(idea.get("source_count") or 0),
        "preview": idea.get("preview"),
    }


def discover_feed(ideas: list[dict], creator: dict | None = None,
                  limit: int = 7) -> list[dict]:
    """Up to `limit` filmable concepts, best first, for the Discover feed.

    The daily pick is one recommendation; Discover is the editorial feed. The
    ranking is the same (filmability first, editorial score as the tie-break),
    and an impractical idea is never offered as today's video.
    """
    scored = []
    for idea in ideas:
        film = filmability(idea, creator)
        try:
            editorial = float(idea.get("_editorial_score") or 0)
        except (TypeError, ValueError):
            editorial = 0.0
        scored.append((film, editorial, idea))
    # A low editorial score is a real quality signal: the feed never fills a
    # slot with a generic candidate just to reach a number.
    filmable = [s for s in scored
                if s[0]["verdict"] != "future_project" and s[1] >= 50]
    filmable.sort(key=lambda s: (s[0]["score"], s[1], -s[0]["total_minutes"]),
                  reverse=True)
    return [_pick_payload(f, i) for f, _e, i in filmable[:limit]]


def _why(film: dict, idea: dict) -> str:
    if film["verdict"] == "future_project":
        gates = "; ".join(g["label"] for g in film["hard_gates"]) or "a better fit another day"
        return f"Not today: {gates}."
    return (f"Filmed at a desk in about {film['total_minutes']} minutes "
            f"({film['format']['label'].split(' — ')[0].lower()}), "
            f"with {'no face camera' if film['face_camera'] == 'not_needed' else 'your choice of camera'}.")


# ---------------------------------------------------------------------------
# API — the creator's execution surfaces
# ---------------------------------------------------------------------------

def _persona_for_channel(channel_id: str) -> dict:
    rows = db.read(
        "SELECT c.persona FROM creator_channels c WHERE c.id = %s", (channel_id,))
    return (rows[0][0] if rows else None) or {}


def _creator_context(user: dict, channel_id: str | None) -> dict:
    """The persona plus the creator profile, matching the writers' context."""
    persona: dict = {}
    if channel_id:
        persona = _persona_for_channel(channel_id)
    rows = db.read(
        "SELECT expertise, interests, audience, language, production_resources "
        "FROM creator_profiles WHERE user_id = %s", (user.get("id"),))
    profile = rows[0] if rows else None
    return {
        "persona": persona,
        "expertise": list(profile[0] or []) if profile else [],
        "interests": list(profile[1] or []) if profile else [],
        "audience": profile[2] if profile else None,
        "language": (profile[3] if profile else None) or persona.get("language"),
        "production_resources": (profile[4] if profile else None) or {},
    }


def _owned_channel(user: dict, channel_id: str) -> str:
    from .creators import _owned_channel_id

    try:
        return _owned_channel_id(user, channel_id)
    except HTTPException:
        raise HTTPException(404, "channel not found")


def _execution_rows(user: dict, channel_id: str | None, limit: int = 60) -> list[dict]:
    """Idea rows carrying the concept and script the filmability gate needs.

    The normal feed deliberately omits the heavy bodies; this read is only for
    the execution surfaces (daily pick, shelf audit, filmability refresh).
    """
    params = _params(user, limit=limit)
    where = _IDEA_VISIBLE + " AND i.status NOT IN ('archived', 'rejected') "
    if channel_id:
        where += "AND i.channel_id = %(channel)s "
        params = dict(params)
        params["channel"] = channel_id
    sql = (
        "SELECT i.id, left(i.title, 160), i.channel_id, cc.display_name, "
        "i.created_at, i.status, i.production_status, i.concept, i.script, "
        "i.production_effort, i.script_state, i.recording_profile, "
        "CASE WHEN jsonb_typeof(i.claims) = 'array' THEN jsonb_array_length(i.claims) "
        "ELSE 0 END, i.editorial->>'score', i.editorial->>'verdict', "
        "(i.approved_version IS NOT NULL AND i.approved_version = i.current_version), "
        "i.opportunity_type, "
        "CASE WHEN jsonb_typeof(i.sources) = 'array' THEN jsonb_array_length(i.sources) "
        "ELSE 0 END, "
        # A prepared demonstration is real preview imagery; absent one, the card
        # shows none rather than a generic stand-in.
        "(SELECT '/api/execution/workshop-preview/' || w.preview_token "
        " FROM workshop_versions w WHERE w.idea_id = i.id AND w.approved LIMIT 1) "
        "FROM video_ideas i LEFT JOIN creator_channels cc ON cc.id = i.channel_id "
        f"WHERE {where} ORDER BY i.created_at DESC, i.id DESC LIMIT %(limit)s"
    )
    rows = db.read(sql, params)
    out = []
    for r in rows:
        out.append({
            "id": str(r[0]), "title": r[1], "channel_id": str(r[2]) if r[2] else None,
            "channel_name": r[3], "created_at": r[4].isoformat() if hasattr(r[4], "isoformat") else r[4],
            "status": r[5], "production_status": r[6], "concept": r[7] or {},
            "script": r[8] if isinstance(r[8], dict) else {},
            "production_effort": r[9], "script_state": r[10],
            "recording_profile": r[11] or {}, "claims_total": int(r[12] or 0),
            "score": float(r[13]) if r[13] not in (None, "") else None,
            "verdict": r[14], "approved": bool(r[15]),
            "opportunity_type": r[16], "source_count": int(r[17] or 0),
            "preview": r[18],
        })
    return out


def refresh_execution(idea_id: str, user: dict | None = None) -> dict:
    """Recompute and store filmability + action_plan for one stored idea."""
    from .ideas import get_idea

    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    channel_id = idea.get("channel_id")
    creator = _creator_context(user, channel_id) if user else {"persona": _persona_for_channel(channel_id)}
    film = filmability(idea, creator)
    plan = film.pop("plan")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET filmability = %s, action_plan = %s, "
                "updated_at = now() WHERE id = %s",
                (json.dumps(film), json.dumps(plan), idea_id),
            )
    return {"filmability": film, "action_plan": plan}


def simplify_to_filmable(idea_id: str, user: dict) -> dict:
    """Create a smaller, filmable version of an existing idea.

    The original is never edited or archived: the simplification is a new idea
    row that keeps the premise and proposes one concrete on-screen action, so a
    future project can become today's video without starting from nothing.
    """
    from .ideas import get_idea, save_idea

    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    channel_id = idea.get("channel_id")
    creator = _creator_context(user, channel_id)
    film = filmability(idea, creator)
    simplification = simplify_idea(idea, film)
    concept = _concept(idea)
    title = f"{idea.get('title') or 'Untitled'} (simpler version)"
    demonstration = simplification["simpler_action"]
    candidate = {
        "title": title,
        "angle": simplification["simpler_action"],
        "audience": idea.get("audience") or "A curious viewer",
        "why_now": idea.get("why_now") or demonstration,
        "promise": concept.get("visible_result") or demonstration,
        "hook": idea.get("hook") or demonstration,
        "sources": idea.get("sources") or [],
        "concept": {
            "premise": simplification["keep_premise"] or (idea.get("title") or ""),
            "demonstration": demonstration,
            "visible_result": concept.get("visible_result") or demonstration,
            "mechanism": concept.get("mechanism") or "",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
    }
    script = {
        "hook": candidate["hook"],
        "estimated_minutes": 1,
        "production_effort": "low",
        "narrative": [{
            "beat": "The simpler version",
            "role": "curiosity",
            "duration_seconds": 30,
            "narration": demonstration,
            "visual": demonstration,
        }],
        "thumbnail_concept": idea.get("thumbnail_concept"),
    }
    with db.session() as conn:
        with conn.cursor() as cur:
            new_id, created = save_idea(
                cur, topic_id=idea.get("topic_id"), run_id=idea.get("run_id"),
                candidate=candidate, script=script, claims=[],
                editorial={"score": 0, "verdict": "SIMPLIFIED"},
                rules_applied=["simplified_from_existing"],
                creator=creator, owner_id=user["id"],
                channel_id=channel_id, concept=candidate["concept"],
            )
    if not new_id:
        raise HTTPException(409, "the simpler version already exists")
    return {
        "id": new_id,
        "created": bool(created),
        "original_id": idea_id,
        "title": title,
        "simplification": simplification,
        "filmability": filmability(get_idea(new_id) or candidate, creator),
    }


@router.get("/execution/today")
def execution_today(request: Request, channel_id: str | None = None):
    """ONE best video to make today, two alternatives at most, and why."""
    user = current_user(request)
    if channel_id:
        channel_id = _owned_channel(user, channel_id)
    ideas = _execution_rows(user, channel_id)
    creator = _creator_context(user, channel_id) if channel_id else {"persona": {}}
    scored = []
    for idea in ideas:
        row = dict(idea)
        try:
            row["_editorial_score"] = float(idea.get("score") or 0)
        except (TypeError, ValueError):
            row["_editorial_score"] = 0.0
        scored.append(row)
    result = pick_of_the_day(scored, creator)
    result["generated_at"] = db.read("SELECT now()")[0][0].isoformat()
    result["preferences"] = normalize_prefs(creator.get("persona"))
    first = (creator.get("persona") or {}).get("first_video")
    if isinstance(first, dict) and first.get("idea_id"):
        result["first_video"] = first
    return result


@router.get("/execution/discover")
def execution_discover(request: Request, channel_id: str | None = None):
    """The editorial daily feed: up to seven filmable concepts, best first."""
    user = current_user(request)
    if channel_id:
        channel_id = _owned_channel(user, channel_id)
    ideas = _execution_rows(user, channel_id)
    creator = _creator_context(user, channel_id) if channel_id else {"persona": {}}
    for idea in ideas:
        try:
            idea["_editorial_score"] = float(idea.get("score") or 0)
        except (TypeError, ValueError):
            idea["_editorial_score"] = 0.0
    return {
        "items": discover_feed(ideas, creator),
        "generated_at": db.read("SELECT now()")[0][0].isoformat(),
        "preferences": normalize_prefs(creator.get("persona")),
    }


@router.get("/execution/ideas/{idea_id}/filmability")
def idea_filmability(idea_id: str, request: Request):
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    creator = _creator_context(user, idea.get("channel_id"))
    film = filmability(idea, creator)
    plan = film.pop("plan")
    return {"id": idea_id, "filmability": film, "action_plan": plan,
            "preferences": normalize_prefs(creator.get("persona"))}


@router.post("/execution/ideas/{idea_id}/refresh")
def idea_refresh(idea_id: str, request: Request):
    from .ideas import load_for_viewer

    user, _idea = load_for_viewer(request, idea_id)
    out = refresh_execution(idea_id, user)
    audit(user["id"], "execution.refresh", "video_idea", idea_id, {})
    return out


@router.post("/execution/ideas/{idea_id}/simplify")
def idea_simplify(idea_id: str, request: Request):
    """Create a smaller, filmable version of this idea. The original is preserved."""
    from .ideas import load_for_viewer

    user, _idea = load_for_viewer(request, idea_id)
    out = simplify_to_filmable(idea_id, user)
    audit(user["id"], "execution.simplify", "video_idea", idea_id,
          {"new_idea_id": out.get("id")})
    return out


@router.get("/execution/ideas/{idea_id}/alternatives")
def idea_alternatives(idea_id: str, request: Request):
    """Speaking alternatives for each scene, from the stored narration only."""
    from .ideas import load_for_viewer
    from .production import recording_plan

    user, idea = load_for_viewer(request, idea_id)
    prefs = normalize_prefs(_creator_context(user, idea.get("channel_id")).get("persona"))
    plan = recording_plan(idea)
    scenes = [{"key": s["key"], "index": s["index"], "beat": s["beat"],
               "alternatives": scene_alternatives(s, prefs)} for s in plan["scenes"]]
    return {"id": idea_id, "language": prefs["language"], "scenes": scenes}


@router.post("/execution/ideas/{idea_id}/approach")
def idea_approach(idea_id: str, request: Request, payload: dict):
    """Persist the chosen capture approach without regenerating anything."""
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    approach = str((payload or {}).get("approach") or "").strip().upper()
    if approach and approach not in ("A", "B", "C", "D"):
        raise HTTPException(422, "approach must be A, B, C or D")
    current = idea.get("recording_profile") if isinstance(idea.get("recording_profile"), dict) else {}
    patch = dict(current)
    if approach:
        patch["approach"] = approach
    face = (payload or {}).get("face_camera")
    if face in ("required", "optional", "avoid"):
        patch["face_camera"] = face
    if isinstance((payload or {}).get("practice"), bool):
        patch["practice"] = bool((payload or {}).get("practice"))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET recording_profile = %s, updated_at = now() "
                "WHERE id = %s",
                (json.dumps(patch), idea_id),
            )
    audit(user["id"], "execution.approach", "video_idea", idea_id, {"approach": approach})
    return {"id": idea_id, "recording_profile": patch}


@router.get("/execution/channels/{channel_id}/shelf")
def channel_shelf(channel_id: str, request: Request):
    """Audit the idea shelf: duplicates, difficulty, simplifications, shortlist."""
    user = current_user(request)
    channel_id = _owned_channel(user, channel_id)
    ideas = _execution_rows(user, channel_id, limit=300)
    creator = _creator_context(user, channel_id)
    scored = []
    for idea in ideas:
        row = dict(idea)
        try:
            row["_editorial_score"] = float(idea.get("score") or 0)
        except (TypeError, ValueError):
            row["_editorial_score"] = 0.0
        scored.append(row)
    return audit_shelf(scored, creator)


_DECISION_SIGNALS = {
    "easier": "easier_to_record",
    "funnier": "funnier",
    "no_face": "less_technical",
    "another": "different_direction",
    "make_it": "more_like_this",
}


@router.post("/execution/feedback")
def execution_feedback(request: Request, payload: dict):
    """Record the creator's decision on the daily pick (bounded, reversible)."""
    from .creative_memory import record_signal

    user = current_user(request)
    decision = str((payload or {}).get("decision") or "").strip()
    channel_id = str((payload or {}).get("channel_id") or "").strip()
    idea_id = str((payload or {}).get("idea_id") or "").strip() or None
    if decision not in _DECISION_SIGNALS:
        raise HTTPException(422, f"unknown decision; expected one of {sorted(_DECISION_SIGNALS)}")
    if not channel_id:
        raise HTTPException(422, "channel_id is required")
    channel_id = _owned_channel(user, channel_id)
    signal = _DECISION_SIGNALS[decision]
    try:
        return record_signal(user["id"], channel_id, idea_id, signal,
                             note=str((payload or {}).get("note") or "") or None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
