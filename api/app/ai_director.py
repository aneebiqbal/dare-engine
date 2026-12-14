"""The Director: natural-language intent and one-click composition.

Mission 018. Two things, both honest:

* ``auto_compose`` turns a recording's real cursor telemetry into a reversible
  first composition (aspect, background, padding, rounded frame and camera
  regions). It invents nothing: no region without clicks, no caption without a
  transcript.
* ``parse_intent`` maps a supported natural-language request to validated
  editing commands. A request it cannot safely perform is returned as
  ``needs_review`` with a plain reason — never as a fake edit.

Commands are applied through :mod:`app.editing`, so ownership, revision and
range checks are the same as every other edit.
"""
from __future__ import annotations

import re

from . import camera, editing, treatment

# A calm graphite gradient (the Clipdesk palette), not a copied asset.
DEFAULT_STYLE = {
    "aspect": "9:16",
    "padding": 0.08,
    "cornerRadius": 14,
    "background": {
        "kind": "gradient",
        "angle": 135.0,
        "stops": [{"color": "#151515", "at": 0.0}, {"color": "#2B2A27", "at": 1.0}],
    },
}


def auto_compose(telemetry: dict, duration: float, prefs: dict | None = None) -> list[dict]:
    """A reversible first composition from real telemetry.

    Returns a command transaction; the caller applies it with
    :func:`app.editing.apply_transaction`. An empty telemetry produces only the
    style command — no invented zooms.
    """
    prefs = prefs or {}
    title = str(prefs.get("title") or "").strip()
    treatment_block = prefs.get("treatment")
    if treatment_block:
        # Mission 020: a named treatment resolves the whole picture — style,
        # camera behaviour, graphics and ending — in one reversible transaction.
        return treatment.treatment_commands(treatment_block, {"title": title},
                                           telemetry, duration, title)
    style = {**DEFAULT_STYLE, **{k: v for k, v in prefs.items()
                                 if k in ("aspect", "padding", "cornerRadius")}}
    if prefs.get("background"):
        style["background"] = prefs["background"]
    commands: list[dict] = [{"op": "set_style", "style": style}, {"op": "clear_zooms"}]
    for region in camera.suggest_regions(telemetry, duration):
        commands.append({
            "op": "add_zoom",
            "id": region["id"],
            "start": region["start"],
            "end": region["end"],
            "focus_x": region["focus_x"],
            "focus_y": region["focus_y"],
            "zoom": region["zoom"],
            "reason": region.get("reason") or "AI zoom",
        })
    # A professional finish opens with the idea's own title and closes on an end
    # card. No title means no invented words: the overlay is simply omitted.
    if title and duration > 1.0:
        commands.append({"op": "add_graphic", "kind": "title",
                         "start": 0.2, "end": min(duration, 2.8),
                         "x": 0.5, "y": 0.34, "text": title})
        commands.append({"op": "add_graphic", "kind": "end_card",
                         "start": max(0.0, duration - 2.0), "end": max(0.4, duration),
                         "x": 0.5, "y": 0.5, "text": title})
    return commands


def apply_composition(plan: dict, telemetry: dict, duration: float, ctx: dict,
                      prefs: dict | None = None) -> dict:
    """Apply :func:`auto_compose` to ``plan`` in one validated transaction."""
    return editing.apply_transaction(plan, auto_compose(telemetry, duration, prefs), ctx)


def _active_item(plan: dict | None, t: float) -> dict | None:
    for item in (plan or {}).get("items") or []:
        try:
            if float(item["timeline_start"]) <= t < float(item["timeline_end"]):
                return item
        except (KeyError, TypeError, ValueError):
            continue
    return None


# Graphics defaults: where each overlay sits when the request does not say.
_GRAPHIC_DEFAULTS = {
    "title": {"x": 0.5, "y": 0.34, "span": 2.6},
    "label": {"x": 0.5, "y": 0.28, "span": 2.4},
    "callout": {"x": 0.5, "y": 0.28, "span": 2.6},
    "highlight": {"x": 0.5, "y": 0.5, "span": 3.0, "width": 0.36, "height": 0.36},
    "lower_third": {"x": 0.08, "y": 0.8, "span": 3.2},
    "timer": {"x": 0.85, "y": 0.1, "span": None},
    "counter": {"x": 0.15, "y": 0.1, "span": None},
    "progress": {"x": 0.08, "y": 0.965, "span": None},
    "end_card": {"x": 0.5, "y": 0.5, "span": 2.0},
}


def _graphic_command(command: dict, plan: dict | None, playhead: float,
                      duration: float) -> dict:
    """Build a real ``add_graphic`` command from a spoken request.

    The window is bounded by the recording: a timer or counter covers the clip
    under the playhead, a progress bar covers the whole draft, and an end card
    sits at the end. Nothing is placed outside the media.
    """
    kind = str(command.get("kind") or "")
    d = _GRAPHIC_DEFAULTS.get(kind, {"x": 0.5, "y": 0.5, "span": 2.5})
    title = str((plan or {}).get("title") or "").strip()
    item = _active_item(plan, playhead)
    if kind in ("timer", "counter") and item is not None:
        start = float(item["timeline_start"])
        end = float(item["timeline_end"])
    elif kind == "progress":
        start, end = 0.0, max(0.4, duration)
    elif kind == "end_card":
        start, end = max(0.0, duration - float(d["span"])), max(0.4, duration)
    else:
        start = max(0.0, playhead - 0.2)
        end = min(max(0.4, duration), start + float(d["span"]))
    cmd: dict = {"op": "add_graphic", "kind": kind,
                 "start": round(start, 3), "end": round(max(start + 0.4, end), 3),
                 "x": d["x"], "y": d["y"]}
    if kind in ("title", "end_card"):
        cmd["text"] = title or "Clipdesk"
    elif kind == "label":
        cmd["text"] = str(command.get("text") or "Note")
    elif kind == "callout":
        cmd["text"] = str(command.get("text") or "Look here")
    elif kind == "lower_third":
        cmd["title"] = title or "Clipdesk"
        cmd["subtitle"] = str(command.get("subtitle") or "record → edit → export")
    elif kind == "highlight":
        cmd["width"] = float(d["width"])
        cmd["height"] = float(d["height"])
    elif kind == "counter":
        cmd["from"] = 0
        cmd["to"] = 100
        cmd["suffix"] = "%"
    return cmd


def _shade(color: str, delta: float) -> str:
    """Move a hex colour toward black (delta < 0) or white (delta > 0)."""
    raw = str(color or "").lstrip("#")
    if len(raw) != 6:
        return "#151515" if delta < 0 else "#F5F2EA"
    out = []
    for i in (0, 2, 4):
        value = int(raw[i:i + 2], 16)
        if delta < 0:
            value = int(round(value * (1 + delta)))
        else:
            value = int(round(value + (255 - value) * delta))
        out.append(f"{max(0, min(255, value)):02x}")
    return "#" + "".join(out)


def _background_command(style: dict | None, delta: float) -> dict:
    background = style.get("background") if isinstance(style, dict) else None
    if not isinstance(background, dict) or background.get("kind") not in ("solid", "gradient"):
        return {"op": "set_background",
                "background": {"kind": "solid",
                               "color": "#0B0B0B" if delta < 0 else "#FBF9F4"}}
    if background["kind"] == "solid":
        return {"op": "set_background",
                "background": {"kind": "solid",
                               "color": _shade(background.get("color", "#151515"), delta)}}
    stops = [{"color": _shade(s.get("color", "#000000"), delta),
              "at": float(s.get("at", 0.0))}
             for s in background.get("stops") or []]
    if len(stops) < 2:
        stops = [{"color": "#0B0B0B" if delta < 0 else "#F5F2EA", "at": 0.0},
                 {"color": "#242A12" if delta < 0 else "#FBF9F4", "at": 1.0}]
    return {"op": "set_background",
            "background": {"kind": "gradient", "angle": float(background.get("angle", 135)),
                           "stops": stops}}


def expand_intent(result: dict, telemetry: dict, duration: float,
                  prefs: dict | None = None, plan: dict | None = None,
                  playhead: float = 0.0) -> tuple[list[dict], list[str]]:
    """Resolve markers into validated commands.

    Returns ``(commands, unresolved)``. A non-empty ``unresolved`` means the
    request could not be bounded safely (for example "speed up" with no clip
    under the playhead); the caller then reports ``needs_review`` and changes
    nothing.
    """
    commands: list[dict] = []
    unresolved: list[str] = []
    for command in result.get("commands") or []:
        op = command.get("op")
        if op == "auto_compose":
            prefs = {**(prefs or {}), "title": (plan or {}).get("title")}
            commands.extend(auto_compose(telemetry, duration, prefs))
        elif op == "_background":
            style = (plan or {}).get("style")
            commands.append(_background_command(style if isinstance(style, dict) else None,
                                                float(command.get("delta", -0.25))))
        elif op == "_add_graphic":
            commands.append(_graphic_command(command, plan, playhead, duration))
        elif op == "_apply_treatment":
            fmt = str(command.get("format") or "product_demo")
            try:
                block = treatment.normalize_treatment(fmt, duration)
            except treatment.TreatmentError as exc:
                unresolved.append(str(exc))
                continue
            prefs = {**(prefs or {}), "title": (plan or {}).get("title"),
                     "treatment": block}
            commands.extend(auto_compose(telemetry, duration, prefs))
        elif op == "_subtle_graphics":
            # Keep only the title and the end card; drop every other overlay.
            commands.append({"op": "clear_graphics"})
            title = str((plan or {}).get("title") or "").strip()
            if title:
                commands.append({"op": "add_graphic", "kind": "title",
                                 "start": 0.2, "end": min(duration, 2.8),
                                 "x": 0.5, "y": 0.34, "text": title})
                commands.append({"op": "add_graphic", "kind": "end_card",
                                 "start": max(0.0, duration - 2.0),
                                 "end": max(0.4, duration), "x": 0.5, "y": 0.5,
                                 "title": title})
        elif op == "_captions_simple":
            commands.append({"op": "set_caption_style", "mode": "sentence", "scale": 0.9})
        elif op == "_zoom_result":
            # The busiest real region, not the playhead: the result is where the
            # most clicks cluster. No telemetry means no honest zoom.
            regions = treatment.suggest_regions(telemetry, duration, camera.DEFAULTS)
            if not regions:
                unresolved.append("the recording has no cursor evidence to find the result")
                continue
            best = max(regions, key=lambda r: int((r.get("evidence") or {}).get("clicks") or 0))
            commands.append({
                "op": "add_zoom", "id": best["id"], "start": best["start"],
                "end": best["end"], "focus_x": best["focus_x"],
                "focus_y": best["focus_y"], "zoom": best["zoom"],
                "reason": best.get("reason") or "the important result",
            })
        elif op in ("_active_speed", "_trim_active_end", "_remove_active"):
            item = _active_item(plan, playhead)
            if item is None:
                unresolved.append("no clip is under the playhead")
                continue
            index = int(item["index"])
            if op == "_active_speed":
                speed = float(item.get("speed") or 1.0) * float(command.get("factor", 1.5))
                commands.append({"op": "set_speed", "index": index,
                                 "speed": round(min(4.0, max(0.25, speed)), 3)})
            elif op == "_trim_active_end":
                end = float(item["source_end"]) - float(command.get("seconds", 0.5))
                if end - float(item["source_start"]) < 0.4:
                    unresolved.append("that clip is already as short as it can be")
                    continue
                commands.append({"op": "trim_clip", "index": index, "source_end": round(end, 3)})
            else:
                commands.append({"op": "remove_clip", "index": index})
        else:
            commands.append(command)
    return commands, unresolved


_ASPECT_PATTERNS = (
    (re.compile(r"\b(vertical|9:16|short|shorts|tiktok)\b"), "9:16"),
    (re.compile(r"\b(horizontal|16:9|wide|landscape|youtube)\b"), "16:9"),
    (re.compile(r"\b(square|1:1|instagram)\b"), "1:1"),
    (re.compile(r"\b4:5\b"), "4:5"),
)

# A spoken format resolves to a real treatment (Mission 020 §5). These are
# matched before the generic "professional" catch-all so "make this a product
# demo" does not collapse to the default composition.
_TREATMENT_INTENT = re.compile(
    r"\b(make|turn|transform|want|give|as|this is|it is|look like|like a|into a|into an)\b")

_TREATMENT_PATTERNS = (
    (re.compile(r"\b(product|app|software)\s+(demo|demonstration|launch|walkthrough)\b|"
                r"\bproduct launch\b"), "product_demo"),
    (re.compile(r"\b(tutorial|walkthrough|how[- ]to|step[- ]by[- ]step)\b"), "walkthrough"),
    (re.compile(r"\b(challenge|time[- ]?box|speedrun)\b"), "challenge"),
    (re.compile(r"\b(comparison|compare|versus|\bvs\b|side[- ]by[- ]side)\b"), "comparison"),
    (re.compile(r"\b(before[- ]and[- ]after|transformation|transform|makeover)\b"), "transformation"),
    (re.compile(r"\b(documentary|mini[- ]?doc|story|narrative)\b"), "documentary"),
    (re.compile(r"\b(educational|explain|explanation|lesson|teach)\b"), "educational"),
    (re.compile(r"\b(reaction|react|first impressions?)\b"), "reaction"),
    (re.compile(r"\b(invention|invented|i built|something i made)\b"), "invention"),
    (re.compile(r"\b(discovery|discovered|found this|technology)\b"), "tech_discovery"),
    (re.compile(r"\b(cinematic|more cinematic|movie[- ]like)\b"), "invention"),
)


def _webcam_corner(text: str):
    """Map a spoken corner to a content-normalised webcam centre."""
    vertical = "top" if re.search(r"\btop\b", text) else "bottom" if re.search(r"\bbottom\b", text) else None
    horizontal = "left" if re.search(r"\bleft\b", text) else "right" if re.search(r"\bright\b", text) else None
    if vertical and horizontal:
        return (0.16 if horizontal == "left" else 0.84,
                0.16 if vertical == "top" else 0.84,
                f"{vertical} {horizontal}")
    if re.search(r"\bcentre|center\b", text):
        return (0.5, 0.5, "centre")
    return None


def parse_intent(text: str, playhead: float = 0.0) -> dict:
    """Map a supported request to commands, or say it needs review.

    Supported: aspect changes, zoom in/out at the playhead, smoother camera,
    one-click composition, frame padding, playback speed of the clip under the
    playhead, trimming/removing that clip, and a darker/lighter background.
    Requests that would need another clip, another time range or an unbound
    natural-language action stay ``needs_review`` — they are never guessed.
    """
    text = str(text or "").strip().lower()
    if not text:
        return {"commands": [], "needs_review": True, "reason": "empty request"}
    for pattern, aspect in _ASPECT_PATTERNS:
        if pattern.search(text):
            return {"commands": [{"op": "set_aspect", "aspect": aspect}],
                    "needs_review": False, "reason": f"set aspect {aspect}"}
    for pattern, fmt in _TREATMENT_PATTERNS:
        # A format word alone is not a treatment request: "add a timer for this
        # challenge" is a graphic edit, not a request to re-treat the video.
        if pattern.search(text) and _TREATMENT_INTENT.search(text):
            return {"commands": [{"op": "_apply_treatment", "format": fmt}],
                    "needs_review": False,
                    "reason": f"apply the {fmt.replace('_', ' ')} treatment"}
    if re.search(r"\b(simpler|subtle|subtler|less|fewer|toned?[- ]?down)\b.*"
                 r"\b(graphic|graphics|overlay|overlays)\b|"
                 r"\b(graphic|graphics|overlay|overlays)\b.*"
                 r"\b(subtle|subtler|simpler|less|fewer)\b", text):
        return {"commands": [{"op": "_subtle_graphics"}],
                "needs_review": False, "reason": "reduce the overlays to a title and an end card"}
    if re.search(r"\b(simpler|subtle|subtler|less|fewer|smaller|shorter)\b.*"
                 r"\b(caption|captions)\b|"
                 r"\b(caption|captions)\b.*"
                 r"\b(simpler|subtle|subtler|less|fewer|smaller|shorter)\b", text):
        return {"commands": [{"op": "_captions_simple"}],
                "needs_review": False, "reason": "simpler captions: one sentence line, slightly smaller"}
    if re.search(r"\b(important|key|main)\b.*\b(result|moment|part|bit)\b.*\b(zoom|magnif|focus)\b|"
                 r"\bzoom\b.*\b(important|key|main)\b.*\b(result|moment|part|bit)\b", text):
        return {"commands": [{"op": "_zoom_result"}],
                "needs_review": False, "reason": "zoom into the busiest real moment"}
    if re.search(r"\b(professional|premium|polish|look better|looks? (?:more )?professional|styled)\b", text):
        # Expanded server-side by the caller, which has the telemetry.
        return {"commands": [{"op": "auto_compose"}], "needs_review": False,
                "reason": "one-click composition"}
    if re.search(r"\b(smoother|smooth(?:er)? (?:camera|movement|transitions?)|ease)\b", text):
        return {"commands": [{"op": "set_camera_settings", "transition": 1.2,
                              "easing": "ease-in-out-cubic"}],
                "needs_review": False, "reason": "longer, smoother transitions"}
    if re.search(r"\b(no zoom|remove (?:the )?zoom|zoom out|disable (?:auto[- ]?)?zoom)\b", text):
        return {"commands": [{"op": "set_camera_settings", "enabled": False}],
                "needs_review": False, "reason": "camera movement disabled"}
    if re.search(r"\bzoom\s+in(?:to)?\b|\bmagnif", text):
        return {"commands": [{"op": "add_zoom", "start": max(0.0, playhead - 0.4),
                              "end": playhead + 2.0, "focus_x": 0.5, "focus_y": 0.5,
                              "zoom": 2.0}],
                "needs_review": False, "reason": "zoom at the playhead"}
    if re.search(r"\b(darker|dim|darken)\b", text):
        return {"commands": [{"op": "_background", "delta": -0.25}],
                "needs_review": False, "reason": "darken the background"}
    if re.search(r"\b(lighter|brighten|brighter)\b", text):
        return {"commands": [{"op": "_background", "delta": 0.25}],
                "needs_review": False, "reason": "brighten the background"}
    if re.search(r"\b(speed up|faster|increase (?:the )?(?:playback )?speed|quicker)\b", text):
        return {"commands": [{"op": "_active_speed", "factor": 1.5}],
                "needs_review": False, "reason": "speed up the clip at the playhead"}
    if re.search(r"\b(slow down|slower|reduce (?:the )?(?:playback )?speed)\b", text):
        return {"commands": [{"op": "_active_speed", "factor": 0.7}],
                "needs_review": False, "reason": "slow down the clip at the playhead"}
    if re.search(r"\b(trim|shorten|tighter cut)\b", text):
        return {"commands": [{"op": "_trim_active_end", "seconds": 0.5}],
                "needs_review": False, "reason": "trim the clip at the playhead"}
    if re.search(r"\bremove (?:this|that) (?:section|part|bit|clip)\b", text):
        return {"commands": [{"op": "_remove_active"}],
                "needs_review": False, "reason": "remove the clip at the playhead"}
    if re.search(r"\b(smaller|tighter|less|reduce)\b.*\b(frame|crop|padding|margin)\b", text):
        return {"commands": [{"op": "set_padding", "padding": 0.03}],
                "needs_review": False, "reason": "tighter frame"}
    if re.search(r"\b(bigger|larger|more)\b.*\b(frame|crop|padding|margin)\b", text):
        return {"commands": [{"op": "set_padding", "padding": 0.16}],
                "needs_review": False, "reason": "larger frame margin"}
    if re.search(r"\bcursor\b|\bpointer\b|\bclick\b", text):
        if re.search(r"\b(hide|remove|disable|turn off|off)\b", text):
            return {"commands": [{"op": "set_cursor_effects", "cursor": {"visible": False}}],
                    "needs_review": False, "reason": "cursor overlay hidden"}
        if re.search(r"\b(bigger|larger|easier to follow|emphasise|emphasize)\b", text):
            return {"commands": [{"op": "set_cursor_effects",
                                  "cursor": {"visible": True, "size": 1.6}}],
                    "needs_review": False, "reason": "larger cursor"}
        if re.search(r"\b(smaller|subtler|less)\b", text):
            return {"commands": [{"op": "set_cursor_effects",
                                  "cursor": {"visible": True, "size": 0.7}}],
                    "needs_review": False, "reason": "smaller cursor"}
        if re.search(r"\b(highlight|emphasis|click)\b", text):
            return {"commands": [{"op": "set_cursor_effects",
                                  "cursor": {"click_emphasis": True, "click_ripple": True}}],
                    "needs_review": False, "reason": "click emphasis on"}
        return {"commands": [], "needs_review": True,
                "reason": "supported cursor edits: hide, bigger, smaller, highlight clicks"}
    if re.search(r"\bwebcam\b", text):
        corner = _webcam_corner(text)
        if corner is not None:
            return {"commands": [{"op": "set_webcam", "webcam": {"x": corner[0], "y": corner[1]}}],
                    "needs_review": False, "reason": f"webcam to the {corner[2]}"}
        if re.search(r"\b(hide|remove|disable|turn off|off)\b", text):
            return {"commands": [{"op": "set_webcam", "webcam": {"visible": False}}],
                    "needs_review": False, "reason": "webcam overlay hidden"}
        if re.search(r"\b(bigger|larger)\b", text):
            return {"commands": [{"op": "set_webcam", "webcam": {"size": 0.34}}],
                    "needs_review": False, "reason": "larger webcam"}
        if re.search(r"\b(smaller|subtler)\b", text):
            return {"commands": [{"op": "set_webcam", "webcam": {"size": 0.16}}],
                    "needs_review": False, "reason": "smaller webcam"}
        return {"commands": [], "needs_review": True,
                "reason": "supported webcam edits: move to a corner, bigger, smaller, hide"}
    graphic_patterns = (
        (r"\b(title|headline|intro text|opening text|text overlay)\b", "title"),
        (r"\b(label|annotate|annotation|call ?out|point (?:at|out))\b", "callout"),
        (r"\bhighlight\b", "highlight"),
        (r"\blower[- ]?third\b", "lower_third"),
        (r"\b(timer|countdown|elapsed)\b", "timer"),
        (r"\b(counter|counting up|running total)\b", "counter"),
        (r"\bprogress (?:bar|indicator)\b", "progress"),
        (r"\b(end card|outro|closing card)\b", "end_card"),
    )
    for pattern, kind in graphic_patterns:
        if re.search(pattern, text):
            return {"commands": [{"op": "_add_graphic", "kind": kind}],
                    "needs_review": False,
                    "reason": f"add a {kind.replace('_', ' ')} overlay"}
    unsupported = (
        (r"\bcaption", "caption restyling is not implemented yet"),
        (r"\b(opening|intro|result first|waiting|silence|boring)\b",
         "structural story edits are not implemented yet"),
    )
    for pattern, reason in unsupported:
        if re.search(pattern, text):
            return {"commands": [], "needs_review": True, "reason": reason}
    return {"commands": [], "needs_review": True,
            "reason": "no supported edit matched; ask for an aspect, a zoom, frame padding, speed, a background change, smoother camera, a title, a highlight, a timer or a professional look"}
