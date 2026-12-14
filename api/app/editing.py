"""Validated editing commands over the canonical ``drafts.plan``.

Mission 018. A command is a plain dict ``{"op": ..., ...}``. Every command is
validated against the plan, the idea, the recording range and the caller's
revision, and returns a **new** plan (the input is never mutated). A transaction
is all-or-nothing: either every command applies or none does.

No command touches the filesystem, the network or the shell. Ownership is a
caller-supplied assertion from ``ideas.load_for_viewer``; the route enforces it,
the command layer refuses to run without it.
"""
from __future__ import annotations

import copy

from . import camera, graphics, styling, treatment

SCHEMA = "clipdesk.editing/v1"
MIN_SPEED = 0.25
MAX_SPEED = 4.0


class EditingError(RuntimeError):
    """A command is not safe or not applicable to this plan."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EditingError(message)


def _items(plan: dict) -> list[dict]:
    """The plan's actual item list (mutations must reach ``plan``)."""
    items = plan.get("items")
    if not isinstance(items, list):
        items = []
    items = [i for i in items if isinstance(i, dict)]
    plan["items"] = items
    return items


def _regions(plan: dict) -> list[dict]:
    """The plan's actual region list (mutations must reach ``plan``)."""
    camera_block = plan.get("camera")
    if not isinstance(camera_block, dict):
        camera_block = {}
        plan["camera"] = camera_block
    regions = camera_block.get("regions")
    if not isinstance(regions, list):
        regions = []
    camera_block["regions"] = regions
    return regions


def _duration(plan: dict) -> float:
    try:
        return float(plan.get("planned_duration_seconds") or 0)
    except (TypeError, ValueError):
        return 0.0


def _reindex(items: list[dict]) -> None:
    """Recompute each item's index and timeline window in order."""
    cursor = 0.0
    for n, item in enumerate(items, start=1):
        item["index"] = n
        span = float(item.get("source_end") - item.get("source_start"))
        speed = float(item.get("speed") or 1.0)
        length = span / speed if speed > 0 else span
        item["timeline_start"] = round(cursor, 3)
        item["timeline_end"] = round(cursor + length, 3)
        cursor += length
    return


def _total(items: list[dict]) -> float:
    return round(sum(float(i["timeline_end"]) - float(i["timeline_start"]) for i in items), 3)


def _validate_context(plan: dict, ctx: dict) -> None:
    _require(bool(ctx.get("ownership_ok")), "ownership was not established by the server")
    _require(str(ctx.get("idea_id") or "") == str(plan.get("idea_id") or ""),
             "the plan belongs to a different idea")
    expected = ctx.get("revision")
    _require(expected is not None, "an expected revision is required")
    _require(int(expected) == int(plan.get("revision") or 0),
             f"the plan changed (expected revision {expected}, found {plan.get('revision') or 0})")


def _clamp_region(region: dict, duration: float) -> dict:
    out = camera.clamp_regions([region], duration)
    _require(out, "the zoom region is outside the recording or too short")
    return out[0]


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def _op_add_zoom(plan: dict, cmd: dict, ctx: dict) -> None:
    duration = _duration(plan)
    region = _clamp_region({
        "start": cmd.get("start"),
        "end": cmd.get("end"),
        "focus_x": cmd.get("focus_x", 0.5),
        "focus_y": cmd.get("focus_y", 0.5),
        "zoom": cmd.get("zoom", cmd.get("magnification", 2.0)),
        "reason": cmd.get("reason") or "AI zoom",
    }, duration)
    region["id"] = str(cmd.get("id") or f"zoom-{len(_regions(plan)) + 1}")
    _regions(plan).append(region)


def _op_modify_zoom(plan: dict, cmd: dict, ctx: dict) -> None:
    duration = _duration(plan)
    regions = _regions(plan)
    zoom_id = str(cmd.get("id") or "")
    match = next((r for r in regions if str(r.get("id")) == zoom_id), None)
    _require(match is not None, f"no zoom region {zoom_id!r}")
    merged = {**match, **{k: v for k, v in cmd.items()
                          if k in ("start", "end", "focus_x", "focus_y", "zoom", "reason")}}
    match.update(_clamp_region(merged, duration))


def _op_remove_zoom(plan: dict, cmd: dict, ctx: dict) -> None:
    zoom_id = str(cmd.get("id") or "")
    regions = _regions(plan)
    _require(any(str(r.get("id")) == zoom_id for r in regions), f"no zoom region {zoom_id!r}")
    plan["camera"]["regions"] = [r for r in regions if str(r.get("id")) != zoom_id]


def _op_clear_zooms(plan: dict, cmd: dict, ctx: dict) -> None:
    """Remove every generated or manual region, keeping the camera settings."""
    _regions(plan).clear()


def _op_trim_clip(plan: dict, cmd: dict, ctx: dict) -> None:
    items = _items(plan)
    item = _item(items, cmd)
    source_duration = float(ctx.get("source_duration") or 0)
    start = float(cmd.get("source_start", item["source_start"]))
    end = float(cmd.get("source_end", item["source_end"]))
    _require(0 <= start < end, "a trim needs 0 <= start < end")
    if source_duration:
        _require(end <= source_duration + 1e-6, "the trim runs past the recording")
    _require(end - start >= 0.4, "a clip shorter than 0.4s is not usable")
    item["source_start"], item["source_end"] = round(start, 3), round(end, 3)
    item["clamped"] = bool(cmd.get("clamped"))
    _reindex(items)


def _op_split_clip(plan: dict, cmd: dict, ctx: dict) -> None:
    items = _items(plan)
    item = _item(items, cmd)
    at = float(cmd.get("at"))
    start, end = float(item["source_start"]), float(item["source_end"])
    _require(start + 0.4 <= at <= end - 0.4, "the split must leave two usable clips")
    second = {**item, "source_start": round(at, 3), "source_end": item["source_end"],
              "caption": "", "timeline_start": 0.0, "timeline_end": 0.0}
    item["source_end"] = round(at, 3)
    items.insert(item["index"], second)
    _reindex(items)


def _op_reorder_clips(plan: dict, cmd: dict, ctx: dict) -> None:
    items = _items(plan)
    order = cmd.get("order")
    _require(isinstance(order, list) and len(order) == len(items), "order must list every clip")
    by_index = {int(i["index"]): i for i in items}
    _require(sorted(int(x) for x in order) == sorted(by_index), "order must be a permutation")
    plan["items"] = [by_index[int(x)] for x in order]
    _reindex(plan["items"])


def _op_remove_clip(plan: dict, cmd: dict, ctx: dict) -> None:
    items = _items(plan)
    _require(len(items) > 1, "a draft needs at least one clip")
    item = _item(items, cmd)
    items.remove(item)
    _reindex(items)


def _op_set_speed(plan: dict, cmd: dict, ctx: dict) -> None:
    item = _item(_items(plan), cmd)
    speed = float(cmd.get("speed"))
    _require(MIN_SPEED <= speed <= MAX_SPEED, f"speed must be between {MIN_SPEED} and {MAX_SPEED}")
    item["speed"] = round(speed, 3)
    _reindex(_items(plan))


def _op_set_caption(plan: dict, cmd: dict, ctx: dict) -> None:
    item = _item(_items(plan), cmd)
    item["caption"] = str(cmd.get("caption") or "")[:160]


def _op_set_style(plan: dict, cmd: dict, ctx: dict) -> None:
    style = copy.deepcopy(cmd.get("style") or {})
    _require(isinstance(style, dict) and style, "a style must be an object")
    aspect = str(style.get("aspect") or "9:16")
    styling.canvas_size(aspect)  # raises StyleError on an unsupported aspect
    plan["style"] = style


def _style(plan: dict) -> dict:
    style = plan.get("style")
    if not isinstance(style, dict):
        style = {}
        plan["style"] = style
    return style


def _op_set_aspect(plan: dict, cmd: dict, ctx: dict) -> None:
    aspect = str(cmd.get("aspect") or "")
    styling.canvas_size(aspect)
    _style(plan)["aspect"] = aspect


def _op_set_background(plan: dict, cmd: dict, ctx: dict) -> None:
    background = copy.deepcopy(cmd.get("background") or {})
    _require(isinstance(background, dict) and background.get("kind") in ("solid", "gradient", "image"),
             "background must be solid, gradient or image")
    _style(plan)["background"] = background


def _op_set_padding(plan: dict, cmd: dict, ctx: dict) -> None:
    padding = float(cmd.get("padding"))
    _require(0.0 <= padding <= 0.35, "padding must be between 0 and 0.35")
    _style(plan)["padding"] = padding


def _op_set_corner_radius(plan: dict, cmd: dict, ctx: dict) -> None:
    radius = float(cmd.get("cornerRadius", cmd.get("corner_radius", 0)))
    _require(0.0 <= radius <= 200.0, "corner radius must be between 0 and 200")
    _style(plan)["cornerRadius"] = radius


_CAMERA_NUMERIC = {
    "default_level": (1.0, 4.0),
    "min_level": (1.0, 4.0),
    "max_zoom": (1.0, camera.MAX_ZOOM),
    "transition": (0.05, 3.0),
    "merge_gap": (0.0, 10.0),
    "lead_in": (0.0, 3.0),
    "hold": (0.0, 6.0),
    "min_duration": (0.4, 10.0),
    "min_gap": (0.0, 10.0),
}
_CAMERA_EASINGS = ("linear", "ease-in-out-cubic", "ease-in-out-quint",
                   "ease-out-cubic", "smoother")


def _op_set_camera_settings(plan: dict, cmd: dict, ctx: dict) -> None:
    """Merge validated camera settings, from a single key or a ``settings`` map.

    A treatment carries a whole validated camera style, so the command accepts a
    map as well as the individual keys the Director has always used.
    """
    settings = copy.deepcopy(plan.get("camera") or {})
    if not isinstance(settings, dict):
        settings = {}
    patch = {k: v for k, v in (cmd.get("settings") or {}).items()
             if k in _CAMERA_NUMERIC or k in _CAMERA_EASINGS or k == "enabled"}
    patch.update({k: v for k, v in cmd.items() if k in _CAMERA_NUMERIC
                  or k in _CAMERA_EASINGS or k == "enabled"})
    for key, value in patch.items():
        if key == "enabled":
            settings["enabled"] = bool(value)
        elif key == "easing":
            easing = str(value)
            _require(easing in _CAMERA_EASINGS, "unknown easing")
            settings["easing"] = easing
        else:
            lo, hi = _CAMERA_NUMERIC[key]
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise EditingError(f"{key} must be a number")
            _require(lo <= number <= hi, f"{key} must be between {lo} and {hi}")
            settings[key] = round(number, 4)
    regions = settings.get("regions")
    if not isinstance(regions, list):
        settings["regions"] = []
    plan["camera"] = settings


def _op_set_treatment(plan: dict, cmd: dict, ctx: dict) -> None:
    """Record the creative treatment that produced this plan.

    The block is validated against the format library; a creator override of the
    style, camera style or graphics policy is preserved.
    """
    raw = cmd.get("treatment") or cmd.get("format")
    fmt_id = raw if isinstance(raw, str) else (raw or {}).get("format") or (raw or {}).get("id")
    try:
        fmt = treatment.get(fmt_id)
    except treatment.TreatmentError as exc:
        raise EditingError(str(exc))
    plan["treatment"] = {"format": str(fmt_id), "label": fmt.get("label") or str(fmt_id)}


def _op_set_caption_style(plan: dict, cmd: dict, ctx: dict) -> None:
    """Store the caption treatment: sentence lines, or no captions at all.

    ``scale`` is a real font-size multiplier the renderer honours; it is not a
    cosmetic label. ``word``-level timing needs word timestamps, so a plan that
    asks for them without a transcript falls back to sentence lines at render
    time and says so, rather than inventing timing.
    """
    mode = str(cmd.get("mode") or "sentence")
    _require(mode in ("sentence", "word", "none"), "caption mode must be sentence, word or none")
    scale = float(cmd.get("scale", 1.0))
    _require(0.6 <= scale <= 1.6, "caption scale must be between 0.6 and 1.6")
    plan["caption_style"] = {"version": 1, "mode": mode, "scale": round(scale, 3)}


def _op_set_cursor_effects(plan: dict, cmd: dict, ctx: dict) -> None:
    effects = copy.deepcopy(cmd.get("cursor") or cmd.get("effects") or {})
    _require(isinstance(effects, dict), "cursor effects must be an object")
    plan["cursor"] = effects


def _op_set_webcam(plan: dict, cmd: dict, ctx: dict) -> None:
    from . import webcam

    block = webcam.webcam_block(cmd.get("webcam") or cmd.get("block") or {})
    _require(block is not None, "set_webcam needs a webcam block")
    plan["webcam"] = block


def _graphics(plan: dict) -> list[dict]:
    """The plan's actual graphic list (mutations must reach ``plan``)."""
    block = plan.get("graphics")
    if not isinstance(block, dict):
        block = {}
        plan["graphics"] = block
    items = block.get("items")
    if not isinstance(items, list):
        items = []
    block["items"] = items
    return items


def _op_add_graphic(plan: dict, cmd: dict, ctx: dict) -> None:
    item = graphics.normalize_item(cmd, _duration(plan))
    item["id"] = str(cmd.get("id") or f"{item['kind']}-{len(_graphics(plan)) + 1}")
    _graphics(plan).append(item)


def _op_modify_graphic(plan: dict, cmd: dict, ctx: dict) -> None:
    items = _graphics(plan)
    graphic_id = str(cmd.get("id") or "")
    match = next((g for g in items if str(g.get("id")) == graphic_id), None)
    _require(match is not None, f"no graphic {graphic_id!r}")
    patch = {k: v for k, v in cmd.items() if k not in ("op", "id")}
    items[items.index(match)] = graphics.normalize_item({**match, **patch}, _duration(plan))


def _op_remove_graphic(plan: dict, cmd: dict, ctx: dict) -> None:
    items = _graphics(plan)
    graphic_id = str(cmd.get("id") or "")
    _require(any(str(g.get("id")) == graphic_id for g in items), f"no graphic {graphic_id!r}")
    plan["graphics"]["items"] = [g for g in items if str(g.get("id")) != graphic_id]


def _op_clear_graphics(plan: dict, cmd: dict, ctx: dict) -> None:
    _graphics(plan).clear()


def _op_set_graphics(plan: dict, cmd: dict, ctx: dict) -> None:
    block = graphics.normalize_block(cmd.get("block") or cmd.get("graphics"), _duration(plan))
    plan["graphics"] = block or {}


def _op_add_mark(plan: dict, cmd: dict, ctx: dict) -> None:
    t = float(cmd.get("t"))
    _require(t >= 0, "a mark needs a non-negative time")
    marks = plan.setdefault("marks", [])
    marks.append({"t": round(t, 3), "label": str(cmd.get("label") or "moment")[:80]})
    marks.sort(key=lambda m: m["t"])


def _op_create_draft(plan: dict, cmd: dict, ctx: dict) -> None:
    """Marker: the caller renders the returned plan through the draft route."""
    return None


def _op_export(plan: dict, cmd: dict, ctx: dict) -> None:
    """Marker: the caller exports the returned plan through the draft route."""
    return None


def _item(items: list[dict], cmd: dict) -> dict:
    index = int(cmd.get("index") or 0)
    match = next((i for i in items if int(i.get("index") or 0) == index), None)
    _require(match is not None, f"no clip {index}")
    return match


OPS = {
    "add_zoom": _op_add_zoom,
    "modify_zoom": _op_modify_zoom,
    "remove_zoom": _op_remove_zoom,
    "clear_zooms": _op_clear_zooms,
    "trim_clip": _op_trim_clip,
    "split_clip": _op_split_clip,
    "reorder_clips": _op_reorder_clips,
    "remove_clip": _op_remove_clip,
    "set_speed": _op_set_speed,
    "set_caption": _op_set_caption,
    "set_style": _op_set_style,
    "set_aspect": _op_set_aspect,
    "set_background": _op_set_background,
    "set_padding": _op_set_padding,
    "set_corner_radius": _op_set_corner_radius,
    "set_camera_settings": _op_set_camera_settings,
    "set_treatment": _op_set_treatment,
    "set_caption_style": _op_set_caption_style,
    "set_cursor_effects": _op_set_cursor_effects,
    "set_webcam": _op_set_webcam,
    "add_graphic": _op_add_graphic,
    "modify_graphic": _op_modify_graphic,
    "remove_graphic": _op_remove_graphic,
    "clear_graphics": _op_clear_graphics,
    "set_graphics": _op_set_graphics,
    "add_mark": _op_add_mark,
    "create_draft": _op_create_draft,
    "export": _op_export,
}


def _apply(plan: dict, command: dict, ctx: dict, check_revision: bool) -> dict:
    _require(isinstance(command, dict), "a command must be an object")
    op = str(command.get("op") or "")
    handler = OPS.get(op)
    _require(handler is not None, f"unsupported command {op!r}")
    next_plan = copy.deepcopy(plan)
    if check_revision:
        _validate_context(next_plan, ctx)
    else:
        _require(bool(ctx.get("ownership_ok")), "ownership was not established by the server")
        _require(str(ctx.get("idea_id") or "") == str(next_plan.get("idea_id") or ""),
                 "the plan belongs to a different idea")
    handler(next_plan, command, ctx)
    next_plan["revision"] = int(next_plan.get("revision") or 0) + 1
    next_plan["planned_duration_seconds"] = _total(_items(next_plan))
    return next_plan


def apply_command(plan: dict, command: dict, ctx: dict) -> dict:
    """Apply one command to a copy of ``plan``; raise :class:`EditingError`."""
    return _apply(plan, command, ctx, check_revision=True)


def apply_transaction(plan: dict, commands: list[dict], ctx: dict) -> dict:
    """Apply every command or none. Returns the new plan with a bumped revision."""
    _require(isinstance(commands, list) and commands, "a transaction needs at least one command")
    _validate_context(plan, ctx)  # revision is checked once, against the base plan
    working = copy.deepcopy(plan)
    for command in commands:
        working = _apply(working, command, ctx, check_revision=False)
    working["revision"] = int(plan.get("revision") or 0) + 1
    working["planned_duration_seconds"] = _total(_items(working))
    return working


def propose(plan: dict, commands: list[dict], ctx: dict) -> dict:
    """Dry-run a transaction and return the plan that *would* result."""
    return apply_transaction(plan, commands, ctx)
