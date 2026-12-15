"""Video treatment intelligence (Mission 020).

A *treatment* is the creative decision that precedes editing: what the viewer
should feel, how the video opens, how the camera behaves, how it ends. Before
Mission 020 the Director could only apply isolated commands, so every video
risked the same look. This module chooses a treatment from the creator's actual
persisted context and maps it to real, supported plan properties.

It is deterministic and honest:

* Every format below maps to properties the renderer already supports (style,
  camera settings, graphics kinds, caption policy). Nothing here invents a
  control that does not exist.
* :func:`propose` scores formats against real signals — the idea's opportunity
  type, its title/concept/script, the transcript, the recording length, the
  platform and the requested aspect. Each match is recorded as evidence with
  the value that produced it. No signal means a low-confidence default, never a
  fabricated justification.
* A treatment is persisted inside the versioned ``drafts.plan`` (see
  :mod:`app.creative_director`), so it travels with the plan versions and an
  undo restores the previous treatment.
"""
from __future__ import annotations

import re

# Graphite/porcelain palette only — original values, never a copied asset.
GRAPHITE = "#151515"
GRAPHITE_2 = "#1F1F1D"
GRAPHITE_3 = "#2B2A27"
PORCELAIN = "#F5F2EA"
PAPER = "#FBF9F4"
LIME = "#D4FF45"
CORAL = "#FF725E"
LAVENDER = "#B9A7FF"

ASPECTS = ("9:16", "16:9", "1:1", "4:5", "auto")


class TreatmentError(RuntimeError):
    """A treatment cannot be produced from the context given."""


def _style(aspect: str, padding: float, radius: int, background: dict) -> dict:
    return {"aspect": aspect, "padding": padding, "cornerRadius": radius,
            "background": background}


def _solid(color: str) -> dict:
    return {"kind": "solid", "color": color}


def _gradient(angle: float, a: str, b: str) -> dict:
    return {"kind": "gradient", "angle": angle,
            "stops": [{"color": a, "at": 0.0}, {"color": b, "at": 1.0}]}


# Each format: real viewer experience, real supported properties, and the
# signals that justify it. ``weight`` is only a scoring hint; the evidence is
# always the matched value from the creator's own context.
FORMATS: dict[str, dict] = {
    "entertaining_invention": {
        "label": "Entertaining invention",
        "viewer_experience": "a fast, curious browser experiment with a payoff",
        "tone": "playful, curious, a little mischievous",
        "opening": "show the strange result in the first two seconds",
        "style": _style("9:16", 0.09, 18, _gradient(180, GRAPHITE, GRAPHITE_3)),
        "camera_style": "dynamic",
        "pacing": "tight; cut every pause before the result",
        "narration": "short reacting lines, one thought at a time",
        "captions": "short, punchy, one line at a time",
        "graphics": ["title", "counter"],
        "audio": "keep the room tone; duck under narration",
        "ending": "end on the result, then a title card",
        "output": {"aspect": "9:16"},
        "signals": {
            "keywords": ["invent", "build", "made", "weird", "fun", "browser",
                         "experiment", "hack", "creative"],
            "opportunity_types": ["creative", "invention", "experiment"],
            "aspects": ["9:16"],
            "duration_max": 90.0,
        },
    },
    "product_demo": {
        "label": "Product demonstration",
        "viewer_experience": "a clear, trustworthy walkthrough of one thing working",
        "tone": "calm, competent, concrete",
        "opening": "one sentence of what the viewer will see working",
        "style": _style("16:9", 0.1, 20, _solid(PAPER)),
        "camera_style": "presentation",
        "pacing": "steady; hold on each result long enough to read",
        "narration": "one action per line, no salesmanship",
        "captions": "one action per line, sentence case",
        "graphics": ["title", "callout", "end_card"],
        "audio": "even level, duck under narration",
        "ending": "show the finished result, then an end card",
        "output": {"aspect": "16:9"},
        "signals": {
            "keywords": ["demo", "walkthrough", "product", "app", "software",
                         "feature", "review", "showcase"],
            "opportunity_types": ["product", "demo", "review"],
            "aspects": ["16:9", "4:5"],
            "duration_min": 20.0,
        },
    },
    "tech_discovery": {
        "label": "Technology discovery",
        "viewer_experience": "someone genuine finding something new and showing you",
        "tone": "curious, measured, a little wonder",
        "opening": "the discovery itself, not a logo",
        "style": _style("16:9", 0.1, 16, _gradient(135, GRAPHITE, "#242A12")),
        "camera_style": "natural",
        "pacing": "let the discovery breathe; cut only repeated navigation",
        "narration": "what was tried and what happened, plainly",
        "captions": "short observational lines",
        "graphics": ["highlight", "label"],
        "audio": "keep the source; duck under narration",
        "ending": "state what it means, then a title card",
        "output": {"aspect": "16:9"},
        "signals": {
            "keywords": ["discover", "found", "new", "tool", "ai", "model",
                         "test", "benchmark", "release"],
            "opportunity_types": ["technology", "discovery", "ai"],
            "aspects": ["16:9"],
        },
    },
    "visual_comparison": {
        "label": "Visual comparison",
        "viewer_experience": "two things side by side so the difference is obvious",
        "tone": "fair, direct, evidence-first",
        "opening": "name the two sides immediately",
        "style": _style("16:9", 0.08, 14, _solid(GRAPHITE)),
        "camera_style": "natural",
        "pacing": "alternate sides deliberately; hold on each difference",
        "narration": "what differs and why it matters",
        "captions": "label each side, not full sentences",
        "graphics": ["title", "label"],
        "audio": "keep both sides audible; duck under narration",
        "ending": "state the verdict, then an end card",
        "output": {"aspect": "16:9"},
        "signals": {
            "keywords": ["vs", "versus", "compare", "comparison", "difference",
                         "which is", "better"],
            "opportunity_types": ["comparison", "versus"],
            "aspects": ["16:9"],
        },
    },
    "creative_challenge": {
        "label": "Creative challenge",
        "viewer_experience": "a time-boxed attempt with a real constraint",
        "tone": "energetic but honest about the struggle",
        "opening": "state the constraint and start the clock",
        "style": _style("9:16", 0.09, 18, _gradient(160, GRAPHITE_2, GRAPHITE)),
        "camera_style": "dynamic",
        "pacing": "urgent; remove setup, keep the attempt",
        "narration": "short updates as the attempt unfolds",
        "captions": "short, urgent, one line at a time",
        "graphics": ["title", "timer", "counter"],
        "audio": "keep the attempt; duck under narration",
        "ending": "the outcome and the clock, then an end card",
        "output": {"aspect": "9:16"},
        "signals": {
            "keywords": ["challenge", "24 hours", "hour", "day", "attempt",
                         "try", "speedrun", "limit"],
            "opportunity_types": ["challenge", "creative"],
            "aspects": ["9:16"],
            "duration_max": 180.0,
        },
    },
    "software_walkthrough": {
        "label": "Software walkthrough",
        "viewer_experience": "a readable, step-by-step path through one task",
        "tone": "patient, precise, useful",
        "opening": "the task and the result, in one line",
        "style": _style("16:9", 0.1, 18, _solid(PORCELAIN)),
        "camera_style": "presentation",
        "pacing": "one step per beat; hold until the step is visible",
        "narration": "one step per line, imperative",
        "captions": "one step per line, sentence case",
        "graphics": ["title", "callout", "progress"],
        "audio": "even level, duck under narration",
        "ending": "the completed task, then an end card",
        "output": {"aspect": "16:9"},
        "signals": {
            "keywords": ["tutorial", "how to", "step", "guide", "walkthrough",
                         "setup", "install", "configure"],
            "opportunity_types": ["tutorial", "walkthrough", "education"],
            "aspects": ["16:9"],
            "duration_min": 20.0,
        },
    },
    "mini_documentary": {
        "label": "Mini-documentary",
        "viewer_experience": "a short true story with a beginning and an end",
        "tone": "observational, warm, unhurried",
        "opening": "a real moment, not a title",
        "style": _style("16:9", 0.12, 16, _gradient(120, GRAPHITE, GRAPHITE_2)),
        "camera_style": "subtle",
        "pacing": "slow; cut only repetition, keep the ambience",
        "narration": "short observational sentences, room for silence",
        "captions": "sparse; only what is said",
        "graphics": ["title", "lower_third"],
        "audio": "keep the room tone; gentle ducking",
        "ending": "a quiet closing image, then a title card",
        "output": {"aspect": "16:9"},
        "signals": {
            "keywords": ["story", "documentary", "history", "why", "behind",
                         "journey", "origins"],
            "opportunity_types": ["story", "documentary"],
            "aspects": ["16:9"],
        },
    },
    "educational_explanation": {
        "label": "Educational explanation",
        "viewer_experience": "one idea explained clearly, with the key thing visible",
        "tone": "clear, patient, concrete",
        "opening": "the question, then the answer",
        "style": _style("16:9", 0.1, 18, _solid(PAPER)),
        "camera_style": "presentation",
        "pacing": "one idea per beat; hold on the diagram",
        "narration": "one idea per line, ordinary words",
        "captions": "one idea per line, sentence case",
        "graphics": ["title", "callout", "label"],
        "audio": "even level, duck under narration",
        "ending": "restate the idea, then an end card",
        "output": {"aspect": "16:9"},
        "signals": {
            "keywords": ["explain", "what is", "how does", "why", "learn",
                         "science", "math", "concept"],
            "opportunity_types": ["education", "explainer"],
            "aspects": ["16:9"],
        },
    },
    "before_after": {
        "label": "Before-and-after transformation",
        "viewer_experience": "a visible change you can measure",
        "tone": "satisfying, honest about the work",
        "opening": "the before state, honestly",
        "style": _style("16:9", 0.08, 14, _solid(GRAPHITE_2)),
        "camera_style": "natural",
        "pacing": "hold on the before, move quickly through the work, hold on the after",
        "narration": "what changed and what it took",
        "captions": "before / after markers, not sentences",
        "graphics": ["title", "label"],
        "audio": "keep the source; duck under narration",
        "ending": "the after state, then an end card",
        "output": {"aspect": "16:9"},
        "signals": {
            "keywords": ["before", "after", "transform", "restore", "rebuild",
                         "fix", "result", "makeover"],
            "opportunity_types": ["transformation", "before_after"],
            "aspects": ["16:9", "9:16"],
        },
    },
    "genuine_reaction": {
        "label": "Genuine reaction",
        "viewer_experience": "a real first encounter, unfiltered",
        "tone": "honest, conversational, unscripted",
        "opening": "the moment of first contact",
        "style": _style("9:16", 0.09, 18, _gradient(180, GRAPHITE, GRAPHITE_3)),
        "camera_style": "natural",
        "pacing": "keep the reaction; cut only the waiting",
        "narration": "what you notice, as you notice it",
        "captions": "short, conversational",
        "graphics": ["title", "callout"],
        "audio": "keep the reaction audible; duck under narration",
        "ending": "the honest verdict, then a title card",
        "output": {"aspect": "9:16"},
        "signals": {
            "keywords": ["reaction", "react", "first time", "tried", "honest",
                         "thoughts", "impressions"],
            "opportunity_types": ["reaction"],
            "aspects": ["9:16"],
        },
    },
}

DEFAULT_FORMAT = "product_demo"


def get(format_id: str) -> dict:
    fmt = FORMATS.get(str(format_id or ""))
    if fmt is None:
        raise TreatmentError(f"unknown treatment {format_id!r}")
    return fmt


def _text(context: dict) -> str:
    idea = context.get("idea") or {}
    parts = [idea.get("title") or "", idea.get("angle") or "",
             idea.get("promise") or "", idea.get("concept") or ""]
    concept = idea.get("concept")
    if isinstance(concept, dict):
        parts.append(concept.get("summary") or concept.get("description") or "")
    script = idea.get("script")
    if isinstance(script, dict):
        parts.append(script.get("logline") or "")
        for beat in script.get("narrative") or []:
            if isinstance(beat, dict):
                parts.append(beat.get("beat") or "")
                parts.append(beat.get("visual") or "")
    transcript = context.get("transcript") or {}
    if isinstance(transcript, dict):
        parts.append(transcript.get("text") or "")
        for seg in transcript.get("segments") or []:
            if isinstance(seg, dict):
                parts.append(seg.get("text") or "")
    return "\n".join(str(p) for p in parts if p).lower()


def _transcript_text(context: dict) -> str:
    transcript = context.get("transcript") or {}
    if not isinstance(transcript, dict):
        return ""
    parts = [transcript.get("text") or ""]
    for seg in transcript.get("segments") or []:
        if isinstance(seg, dict):
            parts.append(seg.get("text") or "")
    return "\n".join(parts).lower()


def _duration(context: dict) -> float:
    rec = context.get("recording") or {}
    try:
        return float(rec.get("duration_seconds") or 0)
    except (TypeError, ValueError):
        return 0.0


def _rationale_phrase(evidence: dict) -> str:
    """One readable clause per piece of evidence, in the creator's language."""
    signal = str(evidence.get("signal") or "")
    matched = str(evidence.get("matched") or "")
    if signal == "keyword":
        return f"the idea says “{matched}”"
    if signal == "opportunity_type":
        return f"it is a {matched}"
    if signal == "aspect":
        return f"you asked for {matched}"
    if signal == "platform":
        return f"it is for {matched}"
    if signal == "duration":
        return f"the recording is {matched}"
    if signal == "transcript":
        return "there is speech to carry the narration"
    return matched


def propose(context: dict) -> dict:
    """Choose a treatment from real context, with evidence for every match.

    Returns ``{treatment, format_id, label, rationale, evidence, confidence,
    alternatives}``. ``evidence`` is a list of ``{signal, matched, weight}``
    records; a treatment chosen with no evidence says so at low confidence.
    """
    context = context or {}
    idea = context.get("idea") or {}
    haystack = _text(context)
    transcript = _transcript_text(context)
    opportunity = str(idea.get("opportunity_type") or "").lower()
    platform = str(context.get("platform") or "").lower()
    aspect = str(context.get("aspect") or "").lower()
    duration = _duration(context)

    scored: list[dict] = []
    for format_id, fmt in FORMATS.items():
        score = 0.0
        evidence: list[dict] = []
        signals = fmt.get("signals") or {}
        for keyword in signals.get("keywords") or []:
            if re.search(r"\b" + re.escape(keyword.lower()) + r"\b", haystack):
                score += 2.0
                evidence.append({"signal": "keyword", "matched": keyword, "weight": 2.0})
        for kind in signals.get("opportunity_types") or []:
            if opportunity and opportunity == kind.lower():
                score += 4.0
                evidence.append({"signal": "opportunity_type", "matched": kind, "weight": 4.0})
        for want in signals.get("aspects") or []:
            if aspect and aspect == want.lower():
                score += 1.5
                evidence.append({"signal": "aspect", "matched": want, "weight": 1.5})
        if platform:
            for want in signals.get("platforms") or []:
                if platform == want.lower():
                    score += 1.0
                    evidence.append({"signal": "platform", "matched": want, "weight": 1.0})
        dmax = signals.get("duration_max")
        dmin = signals.get("duration_min")
        if duration and dmax is not None and duration <= float(dmax):
            score += 1.0
            evidence.append({"signal": "duration", "matched": f"<= {dmax:g}s", "weight": 1.0})
        if duration and dmin is not None and duration >= float(dmin):
            score += 1.0
            evidence.append({"signal": "duration", "matched": f">= {dmin:g}s", "weight": 1.0})
        # Speech is a real signal: a silent recording cannot carry a narration
        # treatment, so formats that need speech lose a little when there is none.
        if transcript.strip() and fmt.get("narration"):
            score += 0.5
            evidence.append({"signal": "transcript", "matched": "spoken audio present", "weight": 0.5})
        scored.append({"format_id": format_id, "score": round(score, 3), "evidence": evidence})

    scored.sort(key=lambda s: (-s["score"], s["format_id"]))
    best = scored[0] if scored else {"format_id": DEFAULT_FORMAT, "score": 0.0, "evidence": []}
    if best["score"] <= 0:
        best = {"format_id": DEFAULT_FORMAT, "score": 0.0, "evidence": []}
        rationale = ("no strong signal in the idea, transcript or recording length; "
                     "defaulted to a calm product demonstration")
        confidence = 0.2
    else:
        rationale = "because " + "; ".join(
            _rationale_phrase(e) for e in best["evidence"][:3]
        )
        confidence = round(min(0.95, 0.4 + 0.12 * best["score"]), 3)
    fmt = FORMATS[best["format_id"]]
    alternatives = [s["format_id"] for s in scored[1:3] if s["score"] > 0]
    return {
        "format_id": best["format_id"],
        "label": fmt["label"],
        "treatment": {k: v for k, v in fmt.items() if k != "signals"},
        "rationale": rationale,
        "evidence": best["evidence"],
        "confidence": confidence,
        "alternatives": alternatives,
    }


def style_for(format_id: str) -> dict:
    """The real ``set_style`` payload for a treatment."""
    return dict(get(format_id)["style"])


def camera_for(format_id: str) -> dict:
    """The camera style id a treatment implies."""
    return {"style": get(format_id)["camera_style"]}


def graphics_kinds(format_id: str) -> list[str]:
    return list(get(format_id)["graphics"])


def caption_policy(format_id: str) -> str:
    return str(get(format_id).get("captions") or "")


def treatment_commands(format_id: str) -> list[dict]:
    """Real commands that apply a treatment's look and camera behaviour.

    Only supported ops are returned: a style change and the camera settings the
    treatment's camera style implies. Content-driven graphics and pacing are
    part of the full professional proposal, not of a bare treatment change.
    """
    from . import camera

    fmt = get(format_id)
    commands: list[dict] = [{"op": "set_treatment",
                             "treatment": {"format": str(format_id), "label": fmt["label"]}},
                            {"op": "set_style", "style": style_for(format_id)}]
    cfg = camera.style_config(fmt["camera_style"])
    cam: dict = {"op": "set_camera_settings"}
    if cfg.get("enabled") is False:
        cam["enabled"] = False
    else:
        cam["transition"] = round(float(cfg.get("transition", 0.8)), 3)
        cam["easing"] = "ease-in-out-cubic"
    commands.append(cam)
    return commands

