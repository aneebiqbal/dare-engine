"""Evidence-grounded visual attention (Mission 020).

The camera engine decides *where* to zoom from clicks. This module decides
*whether a moment matters* from the evidence the creator actually produced:
where the pointer rested, where they clicked, the moments and focus marks they
pressed while recording, what they said at the time, and (when a visual pass
ran) what was observed on screen.

The rule that matters: **pointer movement is not importance.** A sample is a
position, not a vote. Only a *rest* (the pointer staying in one place), an
explicit click, a creator mark, a spoken cue or a visual observation produces a
region. Every region carries a reason and the evidence that produced it, so the
creator can see why the camera moved and reject it.

Nothing here claims visual understanding unless a visual observation was
actually supplied. Without one, the module reasons only from pointer, marks and
transcript and says so.
"""
from __future__ import annotations

from . import camera

# Words that usually accompany the viewer being directed to something on screen.
_CUE_WORDS = (
    "look", "here", "this", "now", "watch", "notice", "see", "result",
    "finally", "finished", "worked", "happened", "instead", "actually",
)
_NUMBERS = ("one", "two", "three", "1", "2", "3", "%", "times", "seconds")


class AttentionError(RuntimeError):
    """An attention region cannot be produced from the evidence given."""


def _samples(cursor: dict | None) -> list[dict]:
    """Normalise either telemetry shape into sorted ``{t,x,y}`` samples."""
    cursor = cursor or {}
    raw = cursor.get("samples")
    if isinstance(raw, list) and raw:
        out = []
        for s in raw:
            if not isinstance(s, dict):
                continue
            try:
                out.append({"t": float(s.get("t")), "x": float(s.get("x")),
                            "y": float(s.get("y"))})
            except (TypeError, ValueError):
                continue
        out.sort(key=lambda s: s["t"])
        return out
    # Raw telemetry shape: {width, height, events:[{t,x,y,click}]}
    width = float(cursor.get("width") or cursor.get("source_width") or 0)
    height = float(cursor.get("height") or cursor.get("source_height") or 0)
    events = cursor.get("events")
    if not width or not height or not isinstance(events, list):
        return []
    try:
        return camera.normalize_events(
            events, width, height,
            scale=float(cursor.get("scale") or 1.0),
            origin_x=float(cursor.get("origin_x") or 0.0),
            origin_y=float(cursor.get("origin_y") or 0.0),
        )
    except camera.CameraError:
        return []


def _clicks(cursor: dict | None) -> list[dict]:
    cursor = cursor or {}
    raw = cursor.get("clicks")
    if isinstance(raw, list):
        out = []
        for c in raw:
            if not isinstance(c, dict):
                continue
            try:
                out.append({"t": float(c.get("t")), "x": float(c.get("x")),
                            "y": float(c.get("y"))})
            except (TypeError, ValueError):
                continue
        out.sort(key=lambda c: c["t"])
        return out
    return []


def _nearest(samples: list[dict], t: float, window: float) -> dict | None:
    best = None
    for s in samples:
        dt = abs(s["t"] - t)
        if dt <= window and (best is None or dt < abs(best["t"] - t)):
            best = s
    return best


def _region(start: float, end: float, x: float, y: float, zoom: float,
            reason: str, confidence: float, evidence: dict) -> dict:
    return {
        "start": round(max(0.0, start), 3),
        "end": round(max(0.0, end), 3),
        "focus_x": round(min(1.0, max(0.0, x)), 4),
        "focus_y": round(min(1.0, max(0.0, y)), 4),
        "zoom": round(zoom, 3),
        "reason": reason[:160],
        "confidence": round(min(1.0, max(0.0, confidence)), 3),
        "evidence": evidence,
    }


def dwell_regions(samples: list[dict], duration: float, cfg: dict,
                  clicks: list[dict]) -> list[dict]:
    """Regions where the pointer *rested*, not where it passed through."""
    if not samples or duration <= 0:
        return []
    radius = 0.05
    min_rest = 1.2
    lead = float(cfg.get("lead_in", 0.9))
    hold = float(cfg.get("hold", 1.5))
    zoom = float(cfg.get("default_level", 2.0))
    click_times = [c["t"] for c in clicks]
    out: list[dict] = []
    run_start = samples[0]
    run = [samples[0]]
    for prev, cur in zip(samples, samples[1:]):
        near = abs(cur["x"] - run[-1]["x"]) <= radius and abs(cur["y"] - run[-1]["y"]) <= radius
        if near:
            run.append(cur)
            continue
        # Close the run; keep it only if it rested long enough.
        if run[-1]["t"] - run_start["t"] >= min_rest:
            out.append((run_start, run[-1], run))
        run_start, run = cur, [cur]
    if run and run[-1]["t"] - run_start["t"] >= min_rest:
        out.append((run_start, run[-1], run))

    regions = []
    for start_s, end_s, run in out:
        mid = (start_s["t"] + end_s["t"]) / 2.0
        if any(abs(mid - ct) < 1.5 for ct in click_times):
            continue  # a click cluster already explains this moment
        xs = sum(s["x"] for s in run) / len(run)
        ys = sum(s["y"] for s in run) / len(run)
        regions.append(_region(
            start_s["t"] - lead, end_s["t"] + hold, xs, ys, zoom,
            f"the pointer rested here for {end_s['t'] - start_s['t']:.1f}s",
            0.55,
            {"source": "dwell", "samples": len(run),
             "from": round(start_s["t"], 3), "to": round(end_s["t"], 3)},
        ))
    return regions


def mark_regions(marks: list[dict], samples: list[dict], cfg: dict) -> list[dict]:
    """Creator moment/focus marks are explicit: they always produce a region."""
    zoom = float(cfg.get("default_level", 2.0))
    out = []
    for mark in marks or []:
        if not isinstance(mark, dict):
            continue
        try:
            t = float(mark.get("t"))
        except (TypeError, ValueError):
            continue
        kind = str(mark.get("kind") or mark.get("label") or "moment")
        near = _nearest(samples, t, 0.8)
        x = near["x"] if near else 0.5
        y = near["y"] if near else 0.5
        out.append(_region(
            t - 0.6, t + 2.2, x, y, zoom,
            f"you marked {kind} at {t:.1f}s",
            0.8,
            {"source": "mark", "kind": kind, "at": round(t, 3)},
        ))
    return out


def transcript_regions(transcript: dict | None, samples: list[dict],
                       cfg: dict) -> list[dict]:
    """Spoken cues produce a region only when the pointer was somewhere then."""
    zoom = float(cfg.get("default_level", 2.0))
    segs = (transcript or {}).get("segments")
    if not isinstance(segs, list) or not samples:
        return []
    out = []
    for seg in segs:
        if not isinstance(seg, dict):
            continue
        text = str(seg.get("text") or "").lower()
        if not text:
            continue
        hit = next((w for w in _CUE_WORDS if w in text), None)
        number = next((w for w in _NUMBERS if w in text), None)
        if hit is None and number is None:
            continue
        try:
            start = float(seg.get("start"))
            end = float(seg.get("end") or start + 1.0)
        except (TypeError, ValueError):
            continue
        near = _nearest(samples, start, 1.5)
        x = near["x"] if near else 0.5
        y = near["y"] if near else 0.5
        why = f"you said “{hit or number}” at {start:.1f}s"
        out.append(_region(
            start - 0.3, max(end + 0.6, start + 1.2), x, y, zoom,
            why, 0.6,
            {"source": "transcript", "cue": hit or number,
             "at": round(start, 3), "text": text[:120]},
        ))
    return out


def vision_regions(vision: list[dict] | None, cfg: dict) -> list[dict]:
    """Regions from a real visual pass, used only when one was supplied."""
    zoom = float(cfg.get("default_level", 2.0))
    out = []
    for obs in vision or []:
        if not isinstance(obs, dict):
            continue
        region = obs.get("region")
        if not isinstance(region, dict):
            continue
        try:
            start = float(obs.get("start"))
            end = float(obs.get("end") or start + 1.5)
            x = float(region.get("focus_x", region.get("x", 0.5)))
            y = float(region.get("focus_y", region.get("y", 0.5)))
            z = float(region.get("zoom") or zoom)
        except (TypeError, ValueError):
            continue
        out.append(_region(
            start, end, x, y, z,
            str(obs.get("observation") or "observed on screen")[:160],
            0.7,
            {"source": "vision", "observation": str(obs.get("observation") or "")[:160],
             "at": round(start, 3)},
        ))
    return out


def build_regions(context: dict, style: str | None = None) -> list[dict]:
    """All evidence-grounded regions for one recording, merged and clamped.

    ``context`` carries ``cursor``, ``marks``, ``transcript``, ``moments`` and
    optional ``vision``. The returned list is ready for
    :func:`app.camera.clamp_regions` and for the validated ``add_zoom`` command.
    """
    cfg = camera.style_config(style) if style is not None else dict(camera.DEFAULTS)
    if cfg.get("enabled") is False:
        return []
    cursor = context.get("cursor") or {}
    samples = _samples(cursor)
    clicks = _clicks(cursor)
    duration = 0.0
    try:
        duration = float((context.get("recording") or {}).get("duration_seconds") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0:
        return []

    regions: list[dict] = []
    regions += dwell_regions(samples, duration, cfg, clicks)
    regions += mark_regions(context.get("marks"), samples, cfg)
    regions += transcript_regions(context.get("transcript"), samples, cfg)
    regions += vision_regions(context.get("vision"), cfg)

    # Merge regions that overlap heavily, keeping the stronger evidence.
    regions.sort(key=lambda r: (r["start"], -r["confidence"]))
    merged: list[dict] = []
    for region in regions:
        if merged and float(region["start"]) <= float(merged[-1]["end"]) + 0.2:
            last = merged[-1]
            if float(region["confidence"]) > float(last["confidence"]):
                merged[-1] = region
                last = region
            last["end"] = max(float(last["end"]), float(region["end"]))
            last["start"] = min(float(last["start"]), float(region["start"]))
            continue
        merged.append(region)
    return camera.clamp_regions(merged, duration)
