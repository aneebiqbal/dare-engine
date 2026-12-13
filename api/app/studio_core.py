"""Camera, cursor and easing core — adapted from Glide ``studio-core``.

Glide is Copyright (c) 2026 Glide contributors, licensed MIT OR Apache-2.0
(https://github.com/madesh-ops/glide-recorder, revision
``225b6d88c7940f1cf78a32cf366c487dc660442c``). This module is a platform-neutral
Python adaptation of its ``camera.rs``, ``cursor.rs`` and ``easing.rs``, used
here so Clipdesk's preview and export evaluate the *same* camera trajectory.
The Glide licence texts are vendored in ``docs/mission-018/provenance/LICENSES``
and the adaptation is recorded in ``upstream-sources.json``.

The algorithm is Glide's: click clustering with a merge gap, lead-in/hold
timing, a zoom level fitted to the interaction's span, cubic easing, a
dead-zone cursor follow and a 6th-order critically damped smoothing filter.
Coordinates are normalised to the recorded frame (0..1); times are seconds on
the media clock. Nothing here touches the network or the filesystem.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Easing and critically damped smoothing (Glide easing.rs)
# ---------------------------------------------------------------------------

class Easing:
    LINEAR = "linear"
    EASE_IN_OUT_CUBIC = "ease-in-out-cubic"
    EASE_IN_OUT_QUINT = "ease-in-out-quint"
    EASE_OUT_CUBIC = "ease-out-cubic"
    SMOOTHER = "smoother"

    @staticmethod
    def apply(easing: str, t: float) -> float:
        t = min(1.0, max(0.0, float(t)))
        if easing == Easing.LINEAR:
            return t
        if easing == Easing.EASE_IN_OUT_CUBIC:
            return 4.0 * t ** 3 if t < 0.5 else 1.0 - (-2.0 * t + 2.0) ** 3 / 2.0
        if easing == Easing.EASE_IN_OUT_QUINT:
            return 16.0 * t ** 5 if t < 0.5 else 1.0 - (-2.0 * t + 2.0) ** 5 / 2.0
        if easing == Easing.EASE_OUT_CUBIC:
            return 1.0 - (1.0 - t) ** 3
        if easing == Easing.SMOOTHER:
            return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
        return t


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = min(1.0, max(0.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def finite_or(value: float, default: float) -> float:
    return float(value) if math.isfinite(float(value)) else float(default)


def smooth_damp(current: float, target: float, velocity: list[float],
                smooth_time: float, dt: float) -> float:
    """Exact critically damped step for a target constant over the step."""
    if smooth_time <= 1e-6:
        velocity[0] = 0.0
        return target
    if dt <= 0.0:
        return current
    omega = 2.0 / smooth_time
    x0 = current - target
    b = velocity[0] + omega * x0
    e = math.exp(-omega * dt)
    velocity[0] = (velocity[0] - omega * b * dt) * e
    return target + (x0 + b * dt) * e


def smooth_damp_ramp(current: float, frm: float, to: float, velocity: list[float],
                     smooth_time: float, dt: float) -> float:
    """Exact step for a target moving linearly from ``frm`` to ``to``."""
    if smooth_time <= 1e-6:
        velocity[0] = 0.0
        return to
    if dt <= 0.0:
        return current
    omega = 2.0 / smooth_time
    k = (to - frm) / dt
    lag = 2.0 * k / omega
    du = [velocity[0] - k]
    u = smooth_damp(current - frm + lag, 0.0, du, smooth_time, dt)
    velocity[0] = du[0] + k
    return to - lag + u


@dataclass
class Spring:
    pos: float = 0.0
    vel: float = 0.0
    target: float = 0.0

    @classmethod
    def at(cls, pos: float) -> "Spring":
        return cls(pos=pos, vel=0.0, target=pos)

    def step(self, target: float, smooth_time: float, dt: float) -> float:
        vel = [self.vel]
        self.pos = smooth_damp_ramp(self.pos, self.target, target, vel, smooth_time, dt)
        self.vel = vel[0]
        self.target = target
        return self.pos

    def settle(self, target: float, eps: float, dt: float) -> None:
        if abs(self.pos - target) < eps and abs(self.vel * dt) < eps:
            self.pos = target
            self.vel = 0.0


@dataclass
class SmoothFollow:
    """Three critically damped springs in series (6th-order, no overshoot)."""

    inner: Spring = field(default_factory=Spring)
    mid: Spring = field(default_factory=Spring)
    outer: Spring = field(default_factory=Spring)

    @classmethod
    def at(cls, pos: float) -> "SmoothFollow":
        return cls(inner=Spring.at(pos), mid=Spring.at(pos), outer=Spring.at(pos))

    def pos(self) -> float:
        return self.outer.pos

    def at_rest(self) -> bool:
        return (self.inner.vel == 0.0 and self.mid.vel == 0.0
                and self.outer.vel == 0.0 and self.inner.pos == self.outer.pos
                and self.mid.pos == self.outer.pos)

    def step(self, target: float, smooth_time: float, dt: float, rest_eps: float) -> float:
        part = smooth_time / 3.0
        self.inner.step(target, part, dt)
        self.inner.settle(target, rest_eps, dt)
        self.mid.step(self.inner.pos, part, dt)
        self.mid.settle(self.inner.pos, rest_eps, dt)
        self.outer.step(self.mid.pos, part, dt)
        self.outer.settle(self.mid.pos, rest_eps, dt)
        return self.outer.pos


# ---------------------------------------------------------------------------
# Cursor track (Glide cursor.rs)
# ---------------------------------------------------------------------------

@dataclass
class CursorSample:
    t: float
    x: float
    y: float
    shape: int = 0
    visible: bool = True


@dataclass
class ClickEvent:
    t: float
    x: float
    y: float
    button: str = "left"
    up: float | None = None


@dataclass
class CursorTrack:
    source_width: float = 1.0
    source_height: float = 1.0
    samples: list[CursorSample] = field(default_factory=list)
    clicks: list[ClickEvent] = field(default_factory=list)

    def raw_at(self, t: float) -> tuple[float, float] | None:
        """Position at ``t``: interpolate short gaps, hold across long ones."""
        if not self.samples:
            return None
        times = [s.t for s in self.samples]
        import bisect
        i = bisect.bisect_right(times, t)
        if i == 0:
            s = self.samples[0]
            return (s.x, s.y)
        a = self.samples[i - 1]
        if i < len(self.samples):
            b = self.samples[i]
            gap = b.t - a.t
            if 1e-6 < gap < 0.1:
                return (a.x + (b.x - a.x) * ((t - a.t) / gap),
                        a.y + (b.y - a.y) * ((t - a.t) / gap))
        return (a.x, a.y)

    def sample_at(self, t: float) -> CursorSample | None:
        if not self.samples:
            return None
        import bisect
        times = [s.t for s in self.samples]
        i = bisect.bisect_right(times, t)
        if i == 0:
            return self.samples[0]
        return self.samples[i - 1]


# ---------------------------------------------------------------------------
# Zoom settings and segments (Glide camera.rs)
# ---------------------------------------------------------------------------

@dataclass
class ZoomSettings:
    auto_zoom: bool = True
    default_level: float = 2.0
    min_level: float = 1.25
    max_level: float = 4.0
    transition: float = 0.8
    easing: str = Easing.EASE_IN_OUT_CUBIC
    follow_smoothing: float = 0.45
    dead_zone: float = 0.55
    merge_gap: float = 3.0
    lead_in: float = 0.9
    hold: float = 1.5
    min_duration: float = 2.0
    min_gap: float = 1.5

    def sanitize(self) -> None:
        self.min_level = min(8.0, max(1.0, finite_or(self.min_level, 1.25)))
        self.max_level = min(8.0, max(self.min_level, finite_or(self.max_level, 4.0)))
        self.default_level = min(self.max_level,
                                 max(self.min_level, finite_or(self.default_level, 2.0)))
        self.transition = min(3.0, max(0.05, finite_or(self.transition, 0.8)))
        self.follow_smoothing = min(3.0, max(0.0, finite_or(self.follow_smoothing, 0.45)))
        self.dead_zone = min(0.95, max(0.0, finite_or(self.dead_zone, 0.55)))
        self.merge_gap = min(30.0, max(0.0, finite_or(self.merge_gap, 3.0)))
        self.lead_in = min(5.0, max(0.0, finite_or(self.lead_in, 0.9)))
        self.hold = min(10.0, max(0.0, finite_or(self.hold, 1.5)))
        self.min_duration = min(30.0, max(0.2, finite_or(self.min_duration, 2.0)))
        self.min_gap = min(30.0, max(0.0, finite_or(self.min_gap, 1.5)))


@dataclass
class ZoomSegment:
    id: str
    start: float
    end: float
    level: float
    focus: str = "auto"          # "auto" follows the cursor; "manual" is fixed
    focus_x: float = 0.5
    focus_y: float = 0.5
    enabled: bool = True
    auto: bool = True
    anchor: tuple[float, float] | None = None
    anchor_time: float | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "start": round(self.start, 4),
            "end": round(self.end, 4),
            "level": round(self.level, 4),
            "focus": self.focus,
            "focusX": round(self.focus_x, 4),
            "focusY": round(self.focus_y, 4),
            "enabled": self.enabled,
            "auto": self.auto,
            "anchor": [round(self.anchor[0], 4), round(self.anchor[1], 4)] if self.anchor else None,
            "anchorTime": self.anchor_time,
        }


def _segment_id() -> str:
    import uuid
    return uuid.uuid4().hex[:12]


DOUBLE_CLICK_TIME = 0.35
DOUBLE_CLICK_DIST = 12.0
CURSOR_PREFILTER = 0.12
REST_FRACTION = 4e-6
LEVEL_SMOOTHING = 0.2
GROUP_FILL = 0.7


def generate_segments(track: CursorTrack, duration: float, settings: ZoomSettings,
                      source_width: float | None = None,
                      source_height: float | None = None) -> list[ZoomSegment]:
    """Turn recorded clicks into zoom segments (Glide camera.rs).

    Clicks in ``track.clicks`` are in source pixels. The source size defaults to
    the track's; pass 1.0 × 1.0 explicitly when the track is normalised.
    """
    settings.sanitize()
    if not settings.auto_zoom or duration <= 0.0:
        return []
    sw = float(source_width if source_width is not None else track.source_width) or 1.0
    sh = float(source_height if source_height is not None else track.source_height) or 1.0

    clicks: list[ClickEvent] = []
    for c in track.clicks:
        if c.button not in ("left", "right"):
            continue
        if c.t < 0.0 or c.t > duration:
            continue
        if c.x < 0.0 or c.y < 0.0 or c.x > sw or c.y > sh:
            continue
        if clicks:
            p = clicks[-1]
            if c.t - p.t < DOUBLE_CLICK_TIME and math.hypot(c.x - p.x, c.y - p.y) < DOUBLE_CLICK_DIST:
                continue
        clicks.append(c)

    groups: list[list[ClickEvent]] = []
    for c in clicks:
        if groups and c.t - groups[-1][-1].t <= settings.merge_gap:
            groups[-1].append(c)
        else:
            groups.append([c])

    segments: list[ZoomSegment] = []
    for g in groups:
        xs = [c.x for c in g]
        ys = [c.y for c in g]
        span = max((max(xs) - min(xs)) / sw, (max(ys) - min(ys)) / sh)
        fit = GROUP_FILL / span if span > 1e-9 else float("inf")
        level = min(settings.default_level, fit)
        level = min(settings.max_level, max(settings.min_level, level))
        first, last = g[0], g[-1]
        segments.append(ZoomSegment(
            id=_segment_id(),
            start=max(0.0, first.t - settings.lead_in),
            end=min(duration, last.t + settings.hold + settings.transition),
            level=level,
            focus="auto",
            enabled=True,
            auto=True,
            anchor=(first.x / sw, first.y / sh),
            anchor_time=first.t,
        ))

    merged: list[ZoomSegment] = []
    for s in segments:
        if merged and s.start - merged[-1].end < settings.min_gap:
            merged[-1].end = max(merged[-1].end, s.end)
            merged[-1].level = min(merged[-1].level, s.level)
        else:
            merged.append(s)

    for s in merged:
        if s.end - s.start < settings.min_duration:
            s.end = min(duration, s.start + settings.min_duration)
            s.start = max(0.0, s.end - settings.min_duration)

    out: list[ZoomSegment] = []
    for s in merged:
        if out and s.start <= out[-1].end:
            out[-1].end = max(out[-1].end, s.end)
            out[-1].level = min(out[-1].level, s.level)
        else:
            out.append(s)
    return [s for s in out if s.end - s.start >= 0.3]


def segment_zoom(seg: ZoomSegment, t: float, transition: float, easing: str) -> float:
    if not seg.enabled or t <= seg.start or t >= seg.end or seg.level <= 1.0:
        return 1.0
    tr = max(1e-3, min(transition, (seg.end - seg.start) / 2.0))
    if t < seg.start + tr:
        k = Easing.apply(easing, (t - seg.start) / tr)
    elif t > seg.end - tr:
        k = Easing.apply(easing, (seg.end - t) / tr)
    else:
        k = 1.0
    return 1.0 + (seg.level - 1.0) * k


def zoom_at(segments: list[ZoomSegment], t: float, settings: ZoomSettings) -> tuple[float, int | None]:
    best = (1.0, None)
    for i, s in enumerate(segments):
        z = segment_zoom(s, t, settings.transition, settings.easing)
        if z > best[0] + 1e-12:
            best = (z, i)
    return best


def _follow_axis(target: float, p: float, half: float) -> float:
    if p > target + half:
        return p - half
    if p < target - half:
        return p + half
    return target


def _clamp_center(c: tuple[float, float], z: float) -> tuple[float, float]:
    half = 0.5 / z
    return (min(1.0 - half, max(half, c[0])), min(1.0 - half, max(half, c[1])))


def camera_path(segments: list[ZoomSegment], track: CursorTrack, settings: ZoomSettings,
                duration: float, rate: float = 60.0) -> list[dict]:
    """Simulate the camera at ``rate`` Hz (Glide ``CameraPath::compute``).

    Returns one ``{t, x, y, zoom}`` frame per step; ``(x, y)`` is the centre of
    the visible window in normalised source coordinates.
    """
    dt = 1.0 / rate
    n = int(math.ceil(max(0.0, duration) * rate)) + 1
    frames: list[dict] = []
    center = (0.5, 0.5)
    start = track.raw_at(0.0) or center
    cur_x, cur_y = Spring.at(start[0]), Spring.at(start[1])
    fx, fy = SmoothFollow.at(center[0]), SmoothFollow.at(center[1])
    target = center
    active: int | None = None
    ref_level = Spring.at(1.0)

    for i in range(n):
        t = i * dt
        z, dom = zoom_at(segments, t, settings)
        raw = track.raw_at(t)
        cursor = None
        if raw is not None:
            cursor = (cur_x.step(raw[0], CURSOR_PREFILTER, dt),
                      cur_y.step(raw[1], CURSOR_PREFILTER, dt))
        if dom is not None:
            seg = segments[dom]
            level = max(1.0 + 1e-6, seg.level)
            entering = active != dom
            if entering:
                active = dom
                if seg.focus == "manual":
                    target = (seg.focus_x, seg.focus_y)
                elif seg.anchor is not None:
                    target = seg.anchor
                else:
                    target = cursor or center
                target = _clamp_center(target, level)
                if ref_level.pos <= 1.0 + 1e-3 or not frames:
                    ref_level = Spring.at(level)
            if seg.focus == "manual":
                target = (seg.focus_x, seg.focus_y)
            elif seg.anchor_time is not None and t >= seg.anchor_time and cursor is not None:
                half = 0.5 / level * settings.dead_zone
                target = (_follow_axis(target[0], cursor[0], half),
                          _follow_axis(target[1], cursor[1], half))
            target = _clamp_center(target, level)

            rl = max(1.0 + 1e-6, ref_level.step(level, LEVEL_SMOOTHING, dt))
            s = min(1.0, max(0.0, (1.0 - 1.0 / z) / (1.0 - 1.0 / rl)))
            if entering and s < 0.02:
                fx, fy = SmoothFollow.at(target[0]), SmoothFollow.at(target[1])
            else:
                eps = REST_FRACTION / level
                fx.step(target[0], settings.follow_smoothing, dt, eps)
                fy.step(target[1], settings.follow_smoothing, dt, eps)
            c = (center[0] + (fx.pos() - center[0]) * s,
                 center[1] + (fy.pos() - center[1]) * s)
        else:
            active = None
            ref_level = Spring.at(1.0)
            c = center
        c = _clamp_center(c, z)
        frames.append({"t": round(t, 6), "x": c[0], "y": c[1], "zoom": z})
    return frames


# ---------------------------------------------------------------------------
# Cursor path (Glide CursorPath::compute)
# ---------------------------------------------------------------------------

IDLE_FADE = 0.25
MOVE_EPS = 1.5


def cursor_path(track: CursorTrack, duration: float, rate: float = 60.0,
                smoothing: float = 0.12, hide_when_idle: float = 0.0) -> list[dict]:
    if not track.samples or duration <= 0.0:
        return []
    dt = 1.0 / rate
    n = int(math.ceil(duration * rate)) + 1
    first = track.raw_at(0.0)
    if first is None:
        return []
    sx, sy = Spring.at(first[0]), Spring.at(first[1])
    last_raw = first
    last_move_t = 0.0
    frames: list[dict] = []
    for i in range(n):
        t = i * dt
        raw = track.raw_at(t)
        if raw is None:
            break
        sample = track.sample_at(t)
        if math.hypot(raw[0] - last_raw[0], raw[1] - last_raw[1]) > MOVE_EPS:
            last_move_t = t
            last_raw = raw
        if i == 0:
            x, y = raw[0], raw[1]
        else:
            x = sx.step(raw[0], smoothing, dt)
            y = sy.step(raw[1], smoothing, dt)
        opacity = 1.0 if (sample and sample.visible) else 0.0
        if hide_when_idle > 0.0:
            idle = t - last_move_t - hide_when_idle
            if idle > 0.0:
                opacity *= min(1.0, max(0.0, 1.0 - idle / IDLE_FADE))
        frames.append({"t": round(t, 6), "x": x, "y": y,
                       "shape": sample.shape if sample else 0, "opacity": opacity})
    return frames


def track_from_dict(data: dict | None) -> CursorTrack:
    """Build a cursor track from the recorder's JSON sidecar.

    ``{source_width, source_height, samples:[{t,x,y,s,v}], clicks:[{t,x,y,button,up}]}``
    (Glide's ``CursorTrack`` shape). Malformed entries are skipped.
    """
    data = data or {}
    try:
        sw = float(data.get("source_width") or 1.0)
        sh = float(data.get("source_height") or 1.0)
    except (TypeError, ValueError):
        sw = sh = 1.0
    samples: list[CursorSample] = []
    for s in data.get("samples") or []:
        if not isinstance(s, dict):
            continue
        try:
            samples.append(CursorSample(t=float(s.get("t")), x=float(s.get("x")),
                                        y=float(s.get("y")),
                                        shape=int(s.get("s", 0)),
                                        visible=bool(s.get("v", True))))
        except (TypeError, ValueError):
            continue
    clicks: list[ClickEvent] = []
    for c in data.get("clicks") or []:
        if not isinstance(c, dict):
            continue
        try:
            clicks.append(ClickEvent(t=float(c.get("t")), x=float(c.get("x")),
                                     y=float(c.get("y")),
                                     button=str(c.get("button") or "left"),
                                     up=(float(c["up"]) if c.get("up") is not None else None)))
        except (TypeError, ValueError):
            continue
    samples.sort(key=lambda s: s.t)
    clicks.sort(key=lambda c: c.t)
    return CursorTrack(source_width=sw, source_height=sh, samples=samples, clicks=clicks)


def regions_to_segments(regions: list[dict]) -> list[ZoomSegment]:
    """Adapt Clipdesk camera regions to Glide segments.

    A region is ``{start, end, focus_x, focus_y, zoom, focus?}``; the anchor is
    the region focus. This keeps ``drafts.plan`` the single persisted model.
    """
    out: list[ZoomSegment] = []
    for n, r in enumerate(regions or [], start=1):
        try:
            out.append(ZoomSegment(
                id=str(r.get("id") or f"zoom-{n}"),
                start=float(r.get("start")),
                end=float(r.get("end")),
                level=float(r.get("zoom")),
                focus="manual",
                focus_x=float(r.get("focus_x")),
                focus_y=float(r.get("focus_y")),
                enabled=bool(r.get("enabled", True)),
                auto=False,
                anchor=(float(r.get("focus_x")), float(r.get("focus_y"))),
                anchor_time=float(r.get("start")),
            ))
        except (TypeError, ValueError):
            continue
    return out


def simple_camera_path(segments: list[ZoomSegment], duration: float, rate: float,
                       settings: ZoomSettings) -> list[dict]:
    """The camera model the FFmpeg ``zoompan`` export implements.

    Zoom is the max of the segment envelopes; focus eases from the canvas
    centre to the segment anchor during the fade-in, holds, and eases back
    during the fade-out. Preview tracks and export read this same function, so
    they cannot drift.
    """
    settings.sanitize()
    dt = 1.0 / rate
    n = int(math.ceil(max(0.0, duration) * rate)) + 1
    frames: list[dict] = []
    for i in range(n):
        t = i * dt
        z, dom = zoom_at(segments, t, settings)
        x = y = 0.5
        if dom is not None:
            seg = segments[dom]
            if seg.focus == "manual":
                target = (seg.focus_x, seg.focus_y)
            else:
                target = seg.anchor or (0.5, 0.5)
            tr = max(1e-3, min(settings.transition, (seg.end - seg.start) / 2.0))
            if t < seg.start + tr:
                k = Easing.apply(settings.easing, (t - seg.start) / tr)
            elif t > seg.end - tr:
                k = Easing.apply(settings.easing, (seg.end - t) / tr)
            else:
                k = 1.0
            x = 0.5 + (target[0] - 0.5) * k
            y = 0.5 + (target[1] - 0.5) * k
        frames.append({"t": round(t, 6), "x": x, "y": y, "zoom": z})
    return frames


def preview_tracks(segments: list[ZoomSegment], track: CursorTrack, settings: ZoomSettings,
                   duration: float, rate: float = 60.0) -> dict:
    """Flat per-frame tracks for the preview player (Glide ``build_preview``).

    The browser applies ``camera`` and ``cursor`` to a <video> so the preview
    and the export read the same segments through the same evaluation code.
    """
    cam = simple_camera_path(segments, duration, rate, settings)
    cur = cursor_path(track, duration, rate,
                      smoothing=0.12, hide_when_idle=0.0)
    return {
        "rate": rate,
        "camera": [[round(f["x"], 6), round(f["y"], 6), round(f["zoom"], 6)] for f in cam],
        "cursor": [[round(f["x"], 6), round(f["y"], 6), f["shape"], round(f["opacity"], 4)]
                   for f in cur],
        "clicks": [{"t": c.t, "x": c.x, "y": c.y, "button": c.button}
                   for c in track.clicks if c.button in ("left", "right")],
    }
