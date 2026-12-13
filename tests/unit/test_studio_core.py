"""Glide-derived camera/cursor core: behaviour ported from studio-core's tests."""
import math
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import studio_core as sc  # noqa: E402


def _click(t, x, y, button="left"):
    return sc.ClickEvent(t=t, x=x, y=y, button=button, up=t + 0.08)


def _track(waypoints, clicks=(), jitter=0.0, rate=120.0):
    """Linear waypoints sampled at ``rate`` with alternating jitter."""
    samples = []
    end = waypoints[-1][0]
    i = 0
    k = 0
    t = 0.0
    while t <= end + 1e-9:
        while i + 1 < len(waypoints) and waypoints[i + 1][0] < t:
            i += 1
        a = waypoints[i]
        b = waypoints[min(i + 1, len(waypoints) - 1)]
        f = min(1.0, max(0.0, (t - a[0]) / (b[0] - a[0]))) if b[0] > a[0] else 0.0
        j = jitter if k % 2 == 0 else -jitter
        samples.append(sc.CursorSample(t=t, x=a[1] + (b[1] - a[1]) * f + j,
                                       y=a[2] + (b[2] - a[2]) * f - j,
                                       shape=0, visible=True))
        k += 1
        t += 1.0 / rate
    return sc.CursorTrack(source_width=1920, source_height=1080,
                          samples=samples, clicks=list(clicks))


def test_easings_hit_endpoints_and_are_monotonic():
    for e in [sc.Easing.LINEAR, sc.Easing.EASE_IN_OUT_CUBIC,
              sc.Easing.EASE_IN_OUT_QUINT, sc.Easing.EASE_OUT_CUBIC, sc.Easing.SMOOTHER]:
        assert abs(sc.Easing.apply(e, 0.0)) < 1e-12
        assert abs(sc.Easing.apply(e, 1.0) - 1.0) < 1e-12
        prev = 0.0
        for i in range(1, 1001):
            v = sc.Easing.apply(e, i / 1000.0)
            assert v + 1e-12 >= prev
            prev = v


def test_smooth_damp_is_exact_and_rate_independent():
    def run(dt, steps):
        v = [0.3]
        x = 0.0
        for _ in range(steps):
            x = sc.smooth_damp(x, 1.0, v, 0.4, dt)
        return x, v[0]
    a, va = run(0.5, 1)
    b, vb = run(0.001, 500)
    assert abs(a - b) < 1e-9 and abs(va - vb) < 1e-9


def test_smooth_follow_is_monotonic_and_comes_to_rest():
    dt = 1.0 / 120.0
    f = sc.SmoothFollow.at(0.0)
    prev = 0.0
    rest_at = None
    for i in range(480):
        x = f.step(1.0, 0.4, dt, 1e-5)
        assert prev - 1e-15 <= x <= 1.0 + 1e-12
        if rest_at is None and f.at_rest():
            rest_at = i * dt
        prev = x
    assert rest_at is not None and rest_at < 2.0
    assert abs(f.pos() - 1.0) < 1e-9


def test_raw_at_interpolates_short_gaps_and_holds_long_ones():
    tr = sc.CursorTrack(samples=[sc.CursorSample(0.0, 0.0, 0.0),
                                 sc.CursorSample(0.05, 100.0, 0.0),
                                 sc.CursorSample(5.0, 500.0, 0.0)])
    assert tr.raw_at(0.025) == (50.0, 0.0)
    assert tr.raw_at(2.0) == (100.0, 0.0)


def test_cursor_smoothing_reduces_jitter():
    samples = [sc.CursorSample(t=i / 120.0, x=500.0 + (4.0 if i % 2 == 0 else -4.0),
                               y=500.0) for i in range(240)]
    tr = sc.CursorTrack(source_width=1000, source_height=1000, samples=samples)
    raw = sc.cursor_path(tr, 2.0, 60.0, smoothing=0.0)
    smooth = sc.cursor_path(tr, 2.0, 60.0, smoothing=0.15)
    jitter = lambda p: max(abs(p[i + 1]["x"] - p[i]["x"]) for i in range(30, len(p) - 1))
    assert jitter(smooth) < jitter(raw) * 0.5


def test_no_clicks_no_zoom_and_camera_stays_centered():
    tr = _track([(0.0, 100.0, 100.0), (10.0, 1800.0, 900.0)])
    s = sc.ZoomSettings()
    segs = sc.generate_segments(tr, 10.0, s)
    assert segs == []
    path = sc.camera_path(segs, tr, s, 10.0, 60.0)
    assert all(f["zoom"] == 1.0 and abs(f["x"] - 0.5) < 1e-12 for f in path)


def test_auto_zoom_disabled_generates_nothing():
    tr = _track([(0.0, 100.0, 100.0), (10.0, 100.0, 100.0)],
                clicks=[_click(3.0, 100.0, 100.0)])
    s = sc.ZoomSettings(auto_zoom=False)
    assert sc.generate_segments(tr, 10.0, s) == []


def test_clicks_group_by_time_and_far_apart_clicks_split():
    clicks = [_click(2.0, 400.0, 300.0), _click(3.0, 450.0, 320.0),
              _click(4.5, 500.0, 330.0), _click(20.0, 1500.0, 800.0)]
    tr = _track([(0.0, 400.0, 300.0), (30.0, 1500.0, 800.0)], clicks)
    s = sc.ZoomSettings()
    segs = sc.generate_segments(tr, 30.0, s)
    assert len(segs) == 2
    assert abs(segs[0].start - (2.0 - s.lead_in)) < 1e-9
    assert abs(segs[0].end - (4.5 + s.hold + s.transition)) < 1e-9
    assert segs[0].anchor_time == 2.0
    assert all(x.auto and x.enabled for x in segs)


def test_double_clicks_are_one_interaction_and_close_segments_merge():
    clicks = [_click(2.0, 400.0, 300.0), _click(2.2, 401.0, 300.0),
              _click(6.5, 420.0, 310.0)]
    tr = _track([(0.0, 400.0, 300.0), (12.0, 400.0, 300.0)], clicks)
    segs = sc.generate_segments(tr, 12.0, sc.ZoomSettings())
    assert len(segs) == 1


def test_wide_interactions_get_a_lower_zoom_level():
    clicks = [_click(2.0, 100.0, 500.0), _click(3.0, 1800.0, 500.0)]
    tr = _track([(0.0, 100.0, 500.0), (10.0, 1800.0, 500.0)], clicks)
    s = sc.ZoomSettings()
    segs = sc.generate_segments(tr, 10.0, s)
    assert len(segs) == 1
    assert s.min_level <= segs[0].level < s.default_level


def test_segments_are_clamped_to_recording():
    clicks = [_click(0.2, 400.0, 300.0), _click(9.9, 400.0, 300.0)]
    tr = _track([(0.0, 400.0, 300.0), (10.0, 400.0, 300.0)], clicks)
    segs = sc.generate_segments(tr, 10.0, sc.ZoomSettings(merge_gap=1.0))
    for s in segs:
        assert 0.0 <= s.start and s.end <= 10.0 and s.end > s.start


def test_zoom_envelope_and_camera_path_are_continuous():
    clicks = [_click(3.0, 400.0, 300.0)]
    tr = _track([(0.0, 400.0, 300.0), (8.0, 400.0, 300.0)], clicks)
    s = sc.ZoomSettings()
    segs = sc.generate_segments(tr, 8.0, s)
    path = sc.camera_path(segs, tr, s, 8.0, 60.0)
    assert path[0]["zoom"] == 1.0
    assert max(f["zoom"] for f in path) <= s.max_level + 1e-9
    # No frame-to-frame jump large enough to read as a cut.
    for a, b in zip(path, path[1:]):
        assert abs(b["zoom"] - a["zoom"]) < 0.2
        assert math.hypot(b["x"] - a["x"], b["y"] - a["y"]) < 0.1


def test_track_from_dict_parses_and_skips_malformed():
    tr = sc.track_from_dict({
        "source_width": 1080, "source_height": 1920,
        "samples": [{"t": 0.0, "x": 1.0, "y": 2.0, "s": 3, "v": False},
                    {"t": "bad", "x": 0, "y": 0}, "junk"],
        "clicks": [{"t": 1.0, "x": 5.0, "y": 6.0, "button": "left", "up": 1.1},
                   {"t": None}],
    })
    assert (tr.source_width, tr.source_height) == (1080, 1920)
    assert len(tr.samples) == 1 and tr.samples[0].visible is False
    assert len(tr.clicks) == 1 and tr.clicks[0].up == 1.1


def test_preview_tracks_are_flat_and_aligned():
    clicks = [_click(3.0, 400.0, 300.0)]
    tr = _track([(0.0, 400.0, 300.0), (6.0, 400.0, 300.0)], clicks)
    s = sc.ZoomSettings()
    segs = sc.generate_segments(tr, 6.0, s)
    model = sc.preview_tracks(segs, tr, s, 6.0, rate=30.0)
    assert model["rate"] == 30.0
    assert len(model["camera"]) == 181
    assert all(len(c) == 3 for c in model["camera"])
    assert len(model["cursor"]) == 181
    assert all(len(c) == 4 for c in model["cursor"])
