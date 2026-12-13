"""Intelligent camera: cursor telemetry -> validated zoom regions -> ffmpeg zoom.

Mission 018. Clipdesk is MIT; Recordly is AGPL-3.0, so no Recordly source is
used. The zoom *model* is adapted from Glide ``studio-core`` (MIT OR
Apache-2.0) in :mod:`app.studio_core`; this module is the Clipdesk boundary
around it.

The module is deterministic and honest:

* `normalize_events` maps raw pointer samples into the recorded frame, handling
  Retina scaling, multi-display origins and cropped regions.
* `suggest_regions` turns recorded clicks into a small number of structured
  camera decisions (Glide's clustering, lead-in/hold, span-fitted level).
* `clamp_regions` keeps every crop inside the frame and every region inside the
  recording, so an unsafe suggestion can never produce an unreadable frame.
* `zoom_filtergraph` is the single composition model shared by the renderer. The
  preview and the export both read the same region list and the same cubic
  easing; the export renders it with FFmpeg `zoompan`.

Coordinates are normalised: ``focus_x``/``focus_y`` are 0..1 across the recorded
frame, ``zoom`` is a magnification (1.0 is the overview), times are seconds on
the media clock.
"""
from __future__ import annotations

from . import studio_core

# Below this a "zoom" is not worth a cut; suggestions are dropped instead.
MIN_REGION_ZOOM = 1.2
MAX_ZOOM = 2.5
MIN_REGION_SECONDS = 0.8

DEFAULTS = {
    "default_level": 2.0,
    "min_level": 1.25,
    "max_zoom": MAX_ZOOM,
    "transition": 0.8,
    "easing": studio_core.Easing.EASE_IN_OUT_CUBIC,
    "merge_gap": 3.0,
    "lead_in": 0.9,
    "hold": 1.5,
    "min_duration": 2.0,
    "min_gap": 1.5,
}


class CameraError(RuntimeError):
    """A camera decision cannot be produced from the telemetry given."""


# ---------------------------------------------------------------------------
# Telemetry
# ---------------------------------------------------------------------------

def normalize_events(events, width: float, height: float, *,
                     scale: float = 1.0, origin_x: float = 0.0,
                     origin_y: float = 0.0) -> list[dict]:
    """Map raw pointer samples to normalised coordinates in the recorded frame.

    ``scale`` is the device pixel ratio (Retina is 2.0); ``origin_x``/``origin_y``
    is the recorded display's origin in the global pointer space, so a second
    display and a cropped region both resolve correctly. Samples outside the
    frame are dropped — they cannot be framed.
    """
    if width <= 0 or height <= 0:
        raise CameraError("the recorded frame needs a positive size")
    scale = scale or 1.0
    out: list[dict] = []
    for e in events or []:
        if not isinstance(e, dict):
            continue
        try:
            t = float(e.get("t"))
            x = (float(e.get("x")) - origin_x) / scale / width
            y = (float(e.get("y")) - origin_y) / scale / height
        except (TypeError, ValueError):
            continue
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            continue
        out.append({"t": t, "x": x, "y": y, "click": bool(e.get("click"))})
    out.sort(key=lambda e: e["t"])
    return out


# ---------------------------------------------------------------------------
# Suggestions
# ---------------------------------------------------------------------------

def suggest_regions(telemetry: dict, duration: float, config: dict | None = None) -> list[dict]:
    """Produce structured camera decisions from cursor telemetry.

    ``telemetry`` is ``{width, height, events:[{t,x,y,click}], scale?,
    origin_x?, origin_y?}`` in raw pointer coordinates. Returns a list of
    regions with reason, confidence and evidence; an empty list means "no
    zoom is warranted", which is a valid, honest answer.

    The segment model is Glide's (click clustering, lead-in/hold, span-fitted
    level), adapted in :mod:`app.studio_core`.
    """
    cfg = {**DEFAULTS, **(config or {})}
    if duration <= 0:
        return []
    width = float((telemetry or {}).get("width") or 0)
    height = float((telemetry or {}).get("height") or 0)
    events = normalize_events(
        (telemetry or {}).get("events"), width, height,
        scale=float(telemetry.get("scale") or 1.0),
        origin_x=float(telemetry.get("origin_x") or 0.0),
        origin_y=float(telemetry.get("origin_y") or 0.0),
    )
    if not events:
        return []

    settings = studio_core.ZoomSettings(
        auto_zoom=True,
        default_level=float(cfg.get("default_level", 2.0)),
        min_level=float(cfg.get("min_level", 1.25)),
        max_level=float(cfg.get("max_zoom", MAX_ZOOM)),
        transition=float(cfg.get("transition", 0.8)),
        easing=cfg.get("easing", studio_core.Easing.EASE_IN_OUT_CUBIC),
        merge_gap=float(cfg.get("merge_gap", 3.0)),
        lead_in=float(cfg.get("lead_in", 0.9)),
        hold=float(cfg.get("hold", 1.5)),
        min_duration=float(cfg.get("min_duration", 2.0)),
        min_gap=float(cfg.get("min_gap", 1.5)),
    )
    track = studio_core.CursorTrack(
        source_width=1.0, source_height=1.0,
        samples=[studio_core.CursorSample(t=e["t"], x=e["x"], y=e["y"]) for e in events],
        clicks=[studio_core.ClickEvent(t=e["t"], x=e["x"], y=e["y"], button="left")
                for e in events if e["click"]],
    )
    segments = studio_core.generate_segments(track, duration, settings)
    regions: list[dict] = []
    for s in segments:
        anchor = s.anchor or (0.5, 0.5)
        clicks = sum(1 for c in track.clicks if s.start <= c.t <= s.end)
        regions.append({
            "id": s.id,
            "start": round(s.start, 4),
            "end": round(s.end, 4),
            "focus_x": round(anchor[0], 4),
            "focus_y": round(anchor[1], 4),
            "zoom": round(s.level, 4),
            "entry": "ease-in-out-cubic-in",
            "exit": "ease-in-out-cubic-out",
            "reason": (f"{clicks} click{'' if clicks == 1 else 's'} clustered "
                       f"over {s.end - s.start:.1f}s"),
            "confidence": round(min(1.0, 0.45 + 0.15 * clicks), 3),
            "evidence": {
                "clicks": clicks,
                "level": round(s.level, 4),
                "anchor": [round(anchor[0], 4), round(anchor[1], 4)],
                "auto": s.auto,
            },
        })
    return clamp_regions(regions, duration)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def clamp_regions(regions: list[dict], duration: float) -> list[dict]:
    """Clamp every region so its crop stays inside the frame and the media.

    Focus is constrained to ``[1/(2z), 1-1/(2z)]`` so the magnified crop never
    runs off an edge; zoom is capped; windows are clamped to the recording.
    """
    out: list[dict] = []
    for n, r in enumerate(regions or [], start=1):
        try:
            start = max(0.0, min(float(r.get("start")), float(duration)))
            end = max(0.0, min(float(r.get("end")), float(duration)))
            zoom = float(r.get("zoom"))
            fx = float(r.get("focus_x"))
            fy = float(r.get("focus_y"))
        except (TypeError, ValueError):
            continue
        if end - start < MIN_REGION_SECONDS or zoom < MIN_REGION_ZOOM:
            continue
        zoom = min(MAX_ZOOM, zoom)
        margin = 1.0 / (2.0 * zoom)
        fx = min(1.0 - margin, max(margin, fx))
        fy = min(1.0 - margin, max(margin, fy))
        out.append({
            "id": r.get("id") or f"zoom-{n}",
            "start": round(start, 3),
            "end": round(end, 3),
            "focus_x": round(fx, 4),
            "focus_y": round(fy, 4),
            "zoom": round(zoom, 3),
            "entry": r.get("entry") or "smooth-step-in",
            "exit": r.get("exit") or "smooth-step-out",
            "reason": str(r.get("reason") or "creator zoom")[:160],
            "confidence": round(max(0.0, min(1.0, float(r.get("confidence") or 0))), 3),
            "evidence": r.get("evidence") if isinstance(r.get("evidence"), dict) else {},
        })
    out.sort(key=lambda r: r["start"])
    return out


# ---------------------------------------------------------------------------
# Composition (shared by preview and export)
# ---------------------------------------------------------------------------

def regions_for_content(regions: list[dict], src_w: float, src_h: float,
                        out_w: int, out_h: int) -> list[dict]:
    """Re-express source-normalised focus points in content-frame coordinates.

    The renderer crops the source to the content aspect (Glide's
    ``force_original_aspect_ratio=increase`` + ``crop``). A region focus is
    recorded in source coordinates, so both preview and export must map it
    through the same crop or an off-centre zoom lands on a different pixel.
    """
    if src_w <= 0 or src_h <= 0 or out_w <= 0 or out_h <= 0:
        return regions
    scale = max(out_w / src_w, out_h / src_h)
    rw, rh = src_w * scale, src_h * scale
    ox, oy = (out_w - rw) / 2.0, (out_h - rh) / 2.0
    out = []
    for region in regions:
        merged = dict(region)
        try:
            fx = float(region["focus_x"])
            fy = float(region["focus_y"])
            zoom = max(1.0, min(MAX_ZOOM, float(region.get("zoom") or 1.0)))
        except (KeyError, TypeError, ValueError):
            out.append(merged)
            continue
        margin = 1.0 / (2.0 * zoom)
        cx = min(1.0 - margin, max(margin, (fx * rw - ox) / out_w))
        cy = min(1.0 - margin, max(margin, (fy * rh - oy) / out_h))
        merged["focus_x"] = round(cx, 4)
        merged["focus_y"] = round(cy, 4)
        out.append(merged)
    return out


def _ease_expr(var: str, easing: str = studio_core.Easing.EASE_IN_OUT_CUBIC) -> str:
    """An FFmpeg expression for the same curve ``Easing.apply`` evaluates.

    Every easing the preview offers is implemented here, so an exported frame
    cannot silently ignore the creator's choice. ``var`` must already be
    clamped to 0..1.
    """
    if easing == studio_core.Easing.LINEAR:
        return var
    if easing == studio_core.Easing.EASE_IN_OUT_QUINT:
        return f"if(lt({var},0.5),16*pow({var},5),1-pow(-2*{var}+2,5)/2)"
    if easing == studio_core.Easing.EASE_OUT_CUBIC:
        return f"1-pow(1-{var},3)"
    if easing == studio_core.Easing.SMOOTHER:
        return f"{var}*{var}*{var}*({var}*(6*{var}-15)+10)"
    return f"if(lt({var},0.5),4*{var}*{var}*{var},1-pow(-2*{var}+2,3)/2)"


def zoom_filtergraph(regions: list[dict], out_w: int, out_h: int, fps: int,
                     transition: float = 0.8,
                     easing: str = studio_core.Easing.EASE_IN_OUT_CUBIC,
                     center: tuple[float, float] = (0.5, 0.5)) -> str:
    """Build one FFmpeg ``zoompan`` filter from validated regions.

    ``center`` is the content-frame point the camera eases away from at the
    start of a region. It must be the content-mapped source centre, matching
    ``simple_camera_path``'s ``0.5`` in source coordinates.
    """
    """Build one FFmpeg ``zoompan`` filter from validated regions.

    This is the single composition model: the same region list, the same
    ``transition`` and the same easing expression drive the preview and the
    export, so a frame cannot silently differ between them.
    """
    regions = clamp_regions(regions or [], 1e9)
    if not regions:
        return ""
    fade = max(1, int(round(float(transition) * fps)))

    z_expr = "1"
    x_expr = "0"
    y_expr = "0"
    for r in reversed(regions):
        s = int(round(float(r["start"]) * fps))
        e = int(round(float(r["end"]) * fps))
        half = max(1, (e - s) // 2)
        fade_in = min(fade, half)
        fade_out = min(fade, half)
        z = float(r["zoom"])
        fx = float(r["focus_x"])
        fy = float(r["focus_y"])
        u_in = f"min(1,max(0,(in-{s})/{fade_in}))"
        u_out = f"min(1,max(0,(in-{e - fade_out})/{fade_out}))"
        # The pan must follow the *same eased progress* as the zoom. Deriving it
        # from the ``zoom`` variable looked equivalent but is not evaluated the
        # same way inside x/y, which made an off-centre frame drift during the
        # transition and only settle at the hold.
        progress = (
            f"if(lt(in,{s + fade_in}),{_ease_expr(u_in, easing)},"
            f"if(lt(in,{e - fade_out}),1,{_ease_expr(u_out, easing)}))"
        )
        inner = (
            f"if(lt(in,{s + fade_in}),lerp(1,{z},{_ease_expr(u_in, easing)}),"
            f"if(lt(in,{e - fade_out}),{z},"
            f"lerp({z},1,{_ease_expr(u_out, easing)})))"
        )
        z_expr = f"max({z_expr},if(between(in,{s},{e}),{inner},1))"
        rx = f"iw*(lerp({center[0]},{fx},{progress})-1/(2*zoom))"
        ry = f"ih*(lerp({center[1]},{fy},{progress})-1/(2*zoom))"
        x_expr = f"if(between(in,{s},{e}),{rx},{x_expr})"
        y_expr = f"if(between(in,{s},{e}),{ry},{y_expr})"

    return (
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}'"
        f":d=1:s={out_w}x{out_h}:fps={fps}"
    )
