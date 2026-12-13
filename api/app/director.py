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

from . import camera, editing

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
    return commands


def apply_composition(plan: dict, telemetry: dict, duration: float, ctx: dict,
                      prefs: dict | None = None) -> dict:
    """Apply :func:`auto_compose` to ``plan`` in one validated transaction."""
    return editing.apply_transaction(plan, auto_compose(telemetry, duration, prefs), ctx)


def expand_intent(result: dict, telemetry: dict, duration: float,
                  prefs: dict | None = None) -> list[dict]:
    """Resolve the ``auto_compose`` marker into real commands.

    The marker exists so an intent can be shown to the creator before the
    telemetry is touched; the server expands it at apply time.
    """
    commands: list[dict] = []
    for command in result.get("commands") or []:
        if command.get("op") == "auto_compose":
            commands.extend(auto_compose(telemetry, duration, prefs))
        else:
            commands.append(command)
    return commands


_ASPECT_PATTERNS = (
    (re.compile(r"\b(vertical|9:16|short|shorts|tiktok)\b"), "9:16"),
    (re.compile(r"\b(horizontal|16:9|wide|landscape|youtube)\b"), "16:9"),
    (re.compile(r"\b(square|1:1|instagram)\b"), "1:1"),
    (re.compile(r"\b4:5\b"), "4:5"),
)


def parse_intent(text: str, playhead: float = 0.0) -> dict:
    """Map a supported request to commands, or say it needs review.

    Supported: aspect changes, zoom in/out at the playhead, smoother camera,
    and "make this look professional" (one-click composition).
    """
    text = str(text or "").strip().lower()
    if not text:
        return {"commands": [], "needs_review": True, "reason": "empty request"}
    for pattern, aspect in _ASPECT_PATTERNS:
        if pattern.search(text):
            return {"commands": [{"op": "set_aspect", "aspect": aspect}],
                    "needs_review": False, "reason": f"set aspect {aspect}"}
    if re.search(r"\b(professional|premium|polish|look better|looks? (?:more )?professional|styled|style)\b", text):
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
    if re.search(r"\bzoom in\b|\bmagnif", text):
        return {"commands": [{"op": "add_zoom", "start": max(0.0, playhead - 0.4),
                              "end": playhead + 2.0, "focus_x": 0.5, "focus_y": 0.5,
                              "zoom": 2.0}],
                "needs_review": False, "reason": "zoom at the playhead"}
    unsupported = (
        (r"\bwebcam\b", "webcam moves are not implemented yet"),
        (r"\bcaption", "caption restyling is not implemented yet"),
        (r"\b(opening|intro|result first|waiting|silence|boring)\b",
         "structural story edits are not implemented yet"),
    )
    for pattern, reason in unsupported:
        if re.search(pattern, text):
            return {"commands": [], "needs_review": True, "reason": reason}
    return {"commands": [], "needs_review": True,
            "reason": "no supported edit matched; ask for an aspect, a zoom, smoother camera or a professional look"}
