"""Creative treatment: the persistent decision of how a video should look and behave.

Mission 020. A treatment is a named creative format — a product demonstration, a
challenge, a tutorial, a comparison — resolved into the concrete plan settings it
implies: canvas style, camera behaviour, caption treatment, motion graphics, audio
and ending. It is data, not a model hallucination: every field maps to a plan
value the renderer already understands, and a format never invents footage or
words. A format with no title produces no title overlay; a highlight is only
placed where real cursor evidence puts a region.

The block is stored on ``drafts.plan`` under ``treatment`` and versioned with the
plan, so a creator can revise it and every change stays reversible.
"""
from __future__ import annotations

from . import camera

VERSION = 1

# Camera styles (Mission 020 §8). Every value is a validated ``camera`` setting,
# so a style is a real rendering difference and not a cosmetic label.
CAMERA_STYLES = {
    "subtle": {
        "enabled": True, "default_level": 1.5, "min_level": 1.1, "max_zoom": 1.8,
        "transition": 1.4, "easing": "smoother", "merge_gap": 5.0,
        "lead_in": 1.4, "hold": 2.2, "min_duration": 3.0, "min_gap": 2.5,
    },
    "natural": {
        "enabled": True, "default_level": 2.0, "min_level": 1.2, "max_zoom": 2.2,
        "transition": 0.9, "easing": "ease-in-out-cubic", "merge_gap": 3.0,
        "lead_in": 0.9, "hold": 1.5, "min_duration": 2.0, "min_gap": 1.5,
    },
    "dynamic": {
        "enabled": True, "default_level": 2.4, "min_level": 1.3, "max_zoom": 2.5,
        "transition": 0.5, "easing": "ease-out-cubic", "merge_gap": 2.0,
        "lead_in": 0.6, "hold": 1.0, "min_duration": 1.2, "min_gap": 0.8,
    },
    "presentation": {
        "enabled": True, "default_level": 1.6, "min_level": 1.15, "max_zoom": 1.9,
        "transition": 1.2, "easing": "ease-in-out-quint", "merge_gap": 4.0,
        "lead_in": 1.2, "hold": 2.0, "min_duration": 2.5, "min_gap": 2.0,
    },
    # Manual applies no automatic camera decisions; the creator's regions stay.
    "manual": {"enabled": False},
}

# The ten supported formats (Mission 020 §5). ``graphics`` entries are
# ``{kind, when, ...}``: ``title`` needs a real title, ``regions`` needs real
# cursor evidence, ``always`` is unconditional. Nothing else is invented.
FORMATS = {
    "invention": {
        "label": "Entertaining invention",
        "experience": "A fast, curious reveal of something the creator built.",
        "tone": "Playful, punchy, a little mischievous.",
        "opening": "Open on the result, then show how it was made.",
        "pacing": "Tight; cut anything that does not move the reveal forward.",
        "narration": "Short reactions and one-line explanations.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "title", "when": "title", "x": 0.5, "y": 0.32, "span": 2.6},
            {"kind": "end_card", "when": "title", "span": 2.0},
        ],
        "audio": {"ducking": True, "level": 0.9},
        "ending": "End card with the idea title.",
        "aspect": "9:16",
        "style": {"aspect": "9:16", "padding": 0.08, "cornerRadius": 18,
                  "background": {"kind": "gradient", "angle": 135,
                                 "stops": [{"color": "#151515", "at": 0.0},
                                           {"color": "#2B2A27", "at": 1.0}]}},
        "camera_style": "dynamic",
    },
    "product_demo": {
        "label": "Product demonstration",
        "experience": "A calm, trustworthy walkthrough of what a product does.",
        "tone": "Clear, confident, unshowy.",
        "opening": "State the job it does, then demonstrate it.",
        "pacing": "Measured; let each action finish before the next.",
        "narration": "One thought per line, ordinary vocabulary.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "title", "when": "title", "x": 0.5, "y": 0.3, "span": 2.8},
            {"kind": "progress", "when": "always"},
        ],
        "audio": {"ducking": True, "level": 0.85},
        "ending": "Progress bar completes; a quiet end card.",
        "aspect": "16:9",
        "style": {"aspect": "16:9", "padding": 0.09, "cornerRadius": 14,
                  "background": {"kind": "solid", "color": "#101010"}},
        "camera_style": "natural",
    },
    "tech_discovery": {
        "label": "Technology discovery",
        "experience": "An honest look at something new and what it actually does.",
        "tone": "Curious, sceptical, concrete.",
        "opening": "Show the thing, then the first real observation.",
        "pacing": "Steady; hold on the result long enough to read it.",
        "narration": "Observations first, judgement second.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "title", "when": "title", "x": 0.5, "y": 0.3, "span": 2.8},
            {"kind": "highlight", "when": "regions", "width": 0.36, "height": 0.36},
        ],
        "audio": {"ducking": True, "level": 0.85},
        "ending": "A plain end card, no hard sell.",
        "aspect": "16:9",
        "style": {"aspect": "16:9", "padding": 0.08, "cornerRadius": 12,
                  "background": {"kind": "gradient", "angle": 135,
                                 "stops": [{"color": "#0B0B0B", "at": 0.0},
                                           {"color": "#1A1A1A", "at": 1.0}]}},
        "camera_style": "natural",
    },
    "comparison": {
        "label": "Visual comparison",
        "experience": "Two things side by side, with the difference made obvious.",
        "tone": "Direct, fair, a little dramatic.",
        "opening": "Show both sides before any judgement.",
        "pacing": "Alternate deliberately; never rush the second side.",
        "narration": "Short contrast lines, no statistics.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "label", "when": "always", "text": "Before", "x": 0.25, "y": 0.12, "span": 3.0},
            {"kind": "label", "when": "always", "text": "After", "x": 0.75, "y": 0.12, "span": 3.0},
        ],
        "audio": {"ducking": True, "level": 0.85},
        "ending": "Return to the side that won.",
        "aspect": "16:9",
        "style": {"aspect": "16:9", "padding": 0.07, "cornerRadius": 10,
                  "background": {"kind": "solid", "color": "#0B0B0B"}},
        "camera_style": "presentation",
    },
    "challenge": {
        "label": "Creative challenge",
        "experience": "A time-boxed attempt with a real outcome.",
        "tone": "Energetic but controlled.",
        "opening": "State the constraint, then start the clock.",
        "pacing": "Fast; the timer carries the tension.",
        "narration": "Reactions and short status lines.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "timer", "when": "always", "x": 0.85, "y": 0.1},
            {"kind": "end_card", "when": "title", "span": 2.0},
        ],
        "audio": {"ducking": True, "level": 0.9},
        "ending": "The result and the final time.",
        "aspect": "9:16",
        "style": {"aspect": "9:16", "padding": 0.06, "cornerRadius": 16,
                  "background": {"kind": "gradient", "angle": 180,
                                 "stops": [{"color": "#151515", "at": 0.0},
                                           {"color": "#242A12", "at": 1.0}]}},
        "camera_style": "dynamic",
    },
    "walkthrough": {
        "label": "Software walkthrough",
        "experience": "A readable, step-by-step demonstration of a tool.",
        "tone": "Patient, precise, helpful.",
        "opening": "The goal first, then the first step.",
        "pacing": "Unhurried; hold on each result.",
        "narration": "Short imperative lines.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "title", "when": "title", "x": 0.5, "y": 0.3, "span": 2.8},
            {"kind": "progress", "when": "always"},
        ],
        "audio": {"ducking": True, "level": 0.8},
        "ending": "Progress bar completes; a quiet end card.",
        "aspect": "16:9",
        "style": {"aspect": "16:9", "padding": 0.1, "cornerRadius": 16,
                  "background": {"kind": "solid", "color": "#F5F2EA"}},
        "camera_style": "presentation",
    },
    "documentary": {
        "label": "Mini-documentary",
        "experience": "A short, composed story with a beginning and an end.",
        "tone": "Restrained, observational, warm.",
        "opening": "An establishing overview before any detail.",
        "pacing": "Slow enough to read; long holds.",
        "narration": "Full short sentences, no exclamations.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "title", "when": "title", "x": 0.5, "y": 0.3, "span": 3.0},
            {"kind": "lower_third", "when": "title", "x": 0.08, "y": 0.82, "span": 3.4},
        ],
        "audio": {"ducking": True, "level": 0.8},
        "ending": "A held final frame and a quiet end card.",
        "aspect": "16:9",
        "style": {"aspect": "16:9", "padding": 0.09, "cornerRadius": 8,
                  "background": {"kind": "solid", "color": "#0B0B0B"}},
        "camera_style": "subtle",
    },
    "educational": {
        "label": "Educational explanation",
        "experience": "One idea explained clearly, with the evidence on screen.",
        "tone": "Plain, friendly, exact.",
        "opening": "The question, then the answer in one line.",
        "pacing": "Deliberate; one idea at a time.",
        "narration": "One thought per line, ordinary vocabulary.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "title", "when": "title", "x": 0.5, "y": 0.3, "span": 2.8},
            {"kind": "highlight", "when": "regions", "width": 0.36, "height": 0.36},
        ],
        "audio": {"ducking": True, "level": 0.8},
        "ending": "A summary line and an end card.",
        "aspect": "16:9",
        "style": {"aspect": "16:9", "padding": 0.1, "cornerRadius": 14,
                  "background": {"kind": "solid", "color": "#FBF9F4"}},
        "camera_style": "presentation",
    },
    "transformation": {
        "label": "Before-and-after transformation",
        "experience": "A visible change, with the difference made unmistakable.",
        "tone": "Satisfying, matter-of-fact.",
        "opening": "The before state, held long enough to judge.",
        "pacing": "Two beats: before, then after.",
        "narration": "Short contrast lines.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "label", "when": "always", "text": "Before", "x": 0.25, "y": 0.12, "span": 3.0},
            {"kind": "label", "when": "always", "text": "After", "x": 0.75, "y": 0.12, "span": 3.0},
            {"kind": "end_card", "when": "title", "span": 2.0},
        ],
        "audio": {"ducking": True, "level": 0.85},
        "ending": "The after state and the result.",
        "aspect": "1:1",
        "style": {"aspect": "1:1", "padding": 0.08, "cornerRadius": 14,
                  "background": {"kind": "gradient", "angle": 135,
                                 "stops": [{"color": "#151515", "at": 0.0},
                                           {"color": "#2B2A27", "at": 1.0}]}},
        "camera_style": "subtle",
    },
    "reaction": {
        "label": "Genuine reaction",
        "experience": "An honest first response to something worth seeing.",
        "tone": "Unscripted, specific, human.",
        "opening": "The thing itself, before any commentary.",
        "pacing": "Natural; keep the pauses that carry the reaction.",
        "narration": "Exact observations, no artificial enthusiasm.",
        "captions": {"mode": "sentence", "position": "lower"},
        "graphics": [
            {"kind": "title", "when": "title", "x": 0.5, "y": 0.3, "span": 2.6},
            {"kind": "highlight", "when": "regions", "width": 0.36, "height": 0.36},
        ],
        "audio": {"ducking": True, "level": 0.9},
        "ending": "A plain end card.",
        "aspect": "9:16",
        "style": {"aspect": "9:16", "padding": 0.07, "cornerRadius": 18,
                  "background": {"kind": "gradient", "angle": 180,
                                 "stops": [{"color": "#151515", "at": 0.0},
                                           {"color": "#242A12", "at": 1.0}]}},
        "camera_style": "dynamic",
    },
}

FORMAT_ORDER = tuple(FORMATS)


class TreatmentError(RuntimeError):
    """A treatment cannot be resolved to a plan."""


def _num(value, default: float, lo: float, hi: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return float(default)
    return max(lo, min(hi, out))


def get_format(fmt: str) -> dict:
    fmt = str(fmt or "").strip()
    if fmt not in FORMATS:
        raise TreatmentError(f"unsupported treatment format {fmt!r}")
    return FORMATS[fmt]


def get_camera_style(name: str) -> dict:
    name = str(name or "").strip()
    if name not in CAMERA_STYLES:
        raise TreatmentError(f"unsupported camera style {name!r}")
    return CAMERA_STYLES[name]


def normalize_treatment(raw, duration: float = 0.0) -> dict:
    """Resolve a format id or a stored block into a validated treatment.

    A creator may override the style, the camera style/settings and the graphics
    policy; everything else is the format's definition. ``duration`` is only used
    to clamp the preview windows, so it may be 0.
    """
    if isinstance(raw, str):
        raw = {"format": raw}
    if not isinstance(raw, dict) or not raw:
        raise TreatmentError("a treatment must be an object")
    fmt = get_format(raw.get("format"))
    base = fmt
    style = {**base["style"], **{k: v for k, v in (raw.get("style") or {}).items()
                                 if k in ("aspect", "padding", "cornerRadius", "background")}}
    camera_style = str(raw.get("camera_style") or base["camera_style"])
    settings = {**get_camera_style(base["camera_style"]),
                **get_camera_style(camera_style)}
    settings.update({k: v for k, v in (raw.get("camera_settings") or {}).items()
                     if k in CAMERA_STYLES["natural"]})
    graphics = raw.get("graphics") if isinstance(raw.get("graphics"), list) else base["graphics"]
    for item in graphics:
        if not isinstance(item, dict) or str(item.get("kind") or "") not in (
                "title", "label", "callout", "highlight", "lower_third",
                "progress", "timer", "counter", "end_card"):
            raise TreatmentError("a treatment graphic has an unsupported kind")
        if str(item.get("when") or "") not in ("title", "regions", "always"):
            raise TreatmentError("a treatment graphic needs when = title|regions|always")
    return {
        "version": VERSION,
        "format": raw.get("format"),
        "label": str(raw.get("label") or base["label"]),
        "experience": base["experience"],
        "tone": base["tone"],
        "opening": base["opening"],
        "pacing": base["pacing"],
        "narration": base["narration"],
        "captions": {**base["captions"], **{k: v for k, v in (raw.get("captions") or {}).items()
                                            if k in ("mode", "position", "scale")}},
        "graphics": [dict(g) for g in graphics],
        "audio": {**base["audio"], **{k: v for k, v in (raw.get("audio") or {}).items()
                                      if k in ("ducking", "level")}},
        "ending": base["ending"],
        "output": {"aspect": str((raw.get("output") or {}).get("aspect") or style.get("aspect"))},
        "style": style,
        "camera_style": camera_style,
        "camera_settings": settings,
    }


def describe(treatment: dict) -> list[str]:
    """Plain-language summary of what a treatment will do to the picture."""
    if not isinstance(treatment, dict):
        return []
    style = treatment.get("style") or {}
    bg = style.get("background") or {}
    background = bg.get("color") if bg.get("kind") == "solid" else "gradient"
    return [
        f"{treatment.get('label')} · {treatment.get('camera_style')} camera",
        f"{style.get('aspect')} canvas, {background} background, "
        f"{int(float(style.get('padding') or 0) * 100)}% padding",
    ]


# ---------------------------------------------------------------------------
# Concrete plan commands
# ---------------------------------------------------------------------------

def _graphic_command(spec: dict, plan: dict | None, duration: float, title: str,
                     regions: list[dict]) -> dict | None:
    """Build one real ``add_graphic`` command, or ``None`` when it needs evidence
    that does not exist (no title, no region). Nothing is invented."""
    kind = str(spec.get("kind") or "")
    when = str(spec.get("when") or "always")
    if when == "title" and not title:
        return None
    if when == "regions" and not regions:
        return None
    span = float(spec.get("span") or 2.6)
    start = max(0.0, _num(spec.get("start"), 0.2, 0.0, max(0.0, duration)))
    end = min(max(start + 0.4, duration), start + span)
    if kind in ("title", "end_card"):
        start = 0.2 if kind == "title" else max(0.0, duration - span)
        end = min(max(start + 0.4, duration), start + span)
        cmd = {"op": "add_graphic", "kind": kind, "start": round(start, 3),
               "end": round(end, 3), "x": float(spec.get("x") or 0.5),
               "y": float(spec.get("y") or 0.5), "text": title}
        if kind == "end_card":
            cmd.pop("text")
            cmd["title"] = title
        return cmd
    if kind == "label":
        return {"op": "add_graphic", "kind": "label", "start": round(start, 3),
                "end": round(end, 3), "x": float(spec.get("x") or 0.5),
                "y": float(spec.get("y") or 0.28), "text": str(spec.get("text") or "Note")}
    if kind == "callout":
        return {"op": "add_graphic", "kind": "callout", "start": round(start, 3),
                "end": round(end, 3), "x": float(spec.get("x") or 0.5),
                "y": float(spec.get("y") or 0.28), "text": str(spec.get("text") or "Look here")}
    if kind == "highlight":
        # Place on real evidence: the busiest region's focus, or the centre of
        # the largest region. With no region there is nothing to highlight.
        if regions:
            target = max(regions, key=lambda r: float(r.get("zoom") or 1.0))
            x = float(target.get("focus_x") or 0.5)
            y = float(target.get("focus_y") or 0.5)
        else:
            x = y = 0.5
        return {"op": "add_graphic", "kind": "highlight", "start": round(start, 3),
                "end": round(end, 3), "x": x, "y": y,
                "width": float(spec.get("width") or 0.36),
                "height": float(spec.get("height") or 0.36)}
    if kind == "lower_third":
        return {"op": "add_graphic", "kind": "lower_third", "start": round(start, 3),
                "end": round(end, 3), "x": float(spec.get("x") or 0.08),
                "y": float(spec.get("y") or 0.8), "title": title}
    if kind == "progress":
        return {"op": "add_graphic", "kind": "progress", "start": 0.0,
                "end": max(0.4, duration), "x": 0.08, "y": 0.965}
    if kind == "timer":
        item = next((i for i in (plan or {}).get("items") or []
                     if float(i.get("timeline_end", 0)) - float(i.get("timeline_start", 0)) >= 3.0),
                    None)
        if item:
            start = float(item["timeline_start"])
            end = float(item["timeline_end"])
        else:
            start, end = 0.0, max(0.4, duration)
        return {"op": "add_graphic", "kind": "timer", "start": round(start, 3),
                "end": round(end, 3), "x": float(spec.get("x") or 0.85),
                "y": float(spec.get("y") or 0.1)}
    if kind == "counter":
        return {"op": "add_graphic", "kind": "counter", "start": round(start, 3),
                "end": round(end, 3), "x": float(spec.get("x") or 0.15),
                "y": float(spec.get("y") or 0.1), "from": 0, "to": 100, "suffix": "%"}
    return None


def suggest_regions(telemetry: dict, duration: float, config: dict) -> list[dict]:
    """Camera regions from real telemetry; an empty telemetry means none.

    ``camera.suggest_regions`` requires a real frame size, so a treatment applied
    to a plan with no sidecar must produce no zoom rather than raise.
    """
    t = telemetry or {}
    try:
        if float(t.get("width") or 0) <= 0 or float(t.get("height") or 0) <= 0:
            return []
    except (TypeError, ValueError):
        return []
    return camera.suggest_regions(t, duration, config)


def camera_commands(treatment: dict, telemetry: dict, duration: float) -> list[dict]:
    """Camera settings plus real regions from the treatment's camera style."""
    settings = dict(treatment.get("camera_settings") or {})
    commands = []
    if settings.get("enabled") is False:
        # Manual: keep the creator's regions, only stop new automatic ones.
        return [{"op": "set_camera_settings", "enabled": False}]
    config = {k: settings[k] for k in (
        "default_level", "min_level", "max_zoom", "transition", "easing",
        "merge_gap", "lead_in", "hold", "min_duration", "min_gap") if k in settings}
    commands.append({"op": "set_camera_settings", "settings": config})
    commands.append({"op": "clear_zooms"})
    regions = suggest_regions(telemetry, duration, config)
    for region in regions:
        commands.append({
            "op": "add_zoom", "id": region["id"], "start": region["start"],
            "end": region["end"], "focus_x": region["focus_x"],
            "focus_y": region["focus_y"], "zoom": region["zoom"],
            "reason": region.get("reason") or "treatment camera",
        })
    return commands


def treatment_commands(treatment: dict, plan: dict | None, telemetry: dict,
                       duration: float, title: str = "") -> list[dict]:
    """Resolve a treatment into one reversible command transaction.

    The first command records the treatment on the plan, so the creator can see
    and revise what produced the picture. The rest are the concrete style,
    camera, graphic and cursor settings the format implies.
    """
    treatment = normalize_treatment(treatment, duration)
    title = str(title or (plan or {}).get("title") or "").strip()
    plan = plan or {}
    commands: list[dict] = [{"op": "set_treatment", "treatment": treatment}]
    commands.append({"op": "set_style", "style": dict(treatment["style"])})
    commands.extend(camera_commands(treatment, telemetry, duration))
    commands.append({"op": "clear_graphics"})
    regions = camera.clamp_regions(
        (plan.get("camera") or {}).get("regions") or [], duration)
    # Regions for graphic placement come from the *suggestion*, not the plan:
    # a treatment applied to a plan with no regions must still place a highlight
    # where the real clicks are.
    suggested = [] if treatment["camera_settings"].get("enabled") is False else [
        r for r in suggest_regions(telemetry, duration, treatment["camera_settings"])]
    for spec in treatment["graphics"]:
        cmd = _graphic_command(spec, plan, duration, title, suggested)
        if cmd is not None:
            commands.append(cmd)
    cursor = treatment.get("cursor")
    if isinstance(cursor, dict) and cursor:
        commands.append({"op": "set_cursor_effects", "cursor": cursor})
    captions = treatment.get("captions") or {}
    commands.append({
        "op": "set_caption_style",
        "mode": str(captions.get("mode") or "sentence"),
        "scale": _num(captions.get("scale"), 1.0, 0.6, 1.6),
    })
    return commands


def preview_graphics(treatment: dict, duration: float, title: str,
                     regions: list[dict] | None = None) -> dict | None:
    """A graphics block for a representative preview frame (Mission 020 §11)."""
    treatment = normalize_treatment(treatment, duration)
    title = str(title or "").strip()
    commands = []
    for spec in treatment["graphics"]:
        cmd = _graphic_command(spec, {"title": title}, duration, title, regions or [])
        if cmd is not None:
            commands.append({k: v for k, v in cmd.items() if k != "op"})
    if not commands:
        return None
    return {"version": 1, "items": commands}
