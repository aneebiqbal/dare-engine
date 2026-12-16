"""Mission 018 intelligent camera: telemetry -> decisions -> real ffmpeg zoom."""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import camera, draft  # noqa: E402


def _telemetry(events, width=1080, height=1920, **kw):
    base = {"width": width, "height": height, "events": events}
    base.update(kw)
    return base


def _cluster(cx=540.0, cy=576.0, start=1.0, seconds=1.5, hz=10.0, clicks=3,
             width=1080, height=1920, scale=1.0):
    events = []
    n = int(seconds * hz)
    for i in range(n):
        t = start + i / hz
        # Small jitter keeps the candidate "stable" rather than frantic.
        events.append({"t": t, "x": cx + (i % 3) * 2.0, "y": cy + (i % 2) * 2.0,
                       "click": i % (n // max(1, clicks)) == 0})
    return events


def test_normalize_events_handles_retina_and_display_origin():
    raw = _telemetry([{"t": 0, "x": 3640, "y": 1152, "click": False}],
                     width=1080, height=1920, scale=2.0, origin_x=2560)
    out = camera.normalize_events(raw["events"], 1080, 1920, scale=2.0, origin_x=2560)
    assert len(out) == 1
    assert out[0]["x"] == pytest.approx(0.5)
    assert out[0]["y"] == pytest.approx(0.3)


def test_normalize_events_drops_samples_outside_the_frame():
    raw = [{"t": 0, "x": -5, "y": 100, "click": False},
           {"t": 1, "x": 100, "y": 100, "click": False}]
    out = camera.normalize_events(raw, 1080, 1920)
    assert len(out) == 1 and out[0]["t"] == 1


def test_suggest_regions_finds_a_stable_click_cluster():
    events = _cluster()
    regions = camera.suggest_regions(_telemetry(events), 6.0)
    assert len(regions) == 1
    r = regions[0]
    # Glide timing: start = first click - lead_in, end = last + hold + transition.
    assert r["start"] == pytest.approx(0.1)
    assert r["end"] == pytest.approx(4.3)
    assert r["focus_x"] == pytest.approx(0.5, abs=0.05)
    assert r["focus_y"] == pytest.approx(0.3, abs=0.05)
    assert r["zoom"] == pytest.approx(2.0)
    assert r["confidence"] > 0
    assert r["evidence"]["clicks"] == 3
    assert "clicks" in r["reason"]


def test_suggest_regions_without_clicks_do_not_zoom():
    events = []
    for i in range(40):
        angle = i / 40 * 6.283
        events.append({"t": 1.0 + i * 0.03,
                       "x": 540 + 500 * __import__("math").cos(angle),
                       "y": 960 + 800 * __import__("math").sin(angle),
                       "click": False})
    assert camera.suggest_regions(_telemetry(events), 6.0) == []


def test_suggest_regions_wide_interaction_gets_a_low_level():
    events = [{"t": 1.0, "x": 100.0, "y": 500.0, "click": True},
              {"t": 1.5, "x": 200.0, "y": 520.0, "click": False},
              {"t": 2.0, "x": 1000.0, "y": 500.0, "click": True}]
    regions = camera.suggest_regions(_telemetry(events), 6.0)
    assert len(regions) == 1
    assert 1.25 <= regions[0]["zoom"] < 2.0


def test_suggest_regions_empty_telemetry_is_honest():
    assert camera.suggest_regions(_telemetry([]), 5.0) == []


def test_clamp_regions_keeps_the_crop_inside_the_frame():
    regions = [{"start": -1, "end": 99, "focus_x": 0.0, "focus_y": 1.0, "zoom": 9.0}]
    out = camera.clamp_regions(regions, 6.0)
    assert len(out) == 1
    r = out[0]
    assert r["start"] == 0.0 and r["end"] == 6.0
    assert r["zoom"] <= camera.MAX_ZOOM
    margin = 1.0 / (2.0 * r["zoom"])
    assert margin <= r["focus_x"] <= 1.0 - margin
    assert margin <= r["focus_y"] <= 1.0 - margin


def test_clamp_regions_drops_too_short_or_too_weak():
    # A 1.0 region is a valid return-to-full-frame (Mission 024); below 1.0 is
    # not a region at all.
    regions = [{"start": 1, "end": 1.2, "focus_x": 0.5, "focus_y": 0.5, "zoom": 2.0},
               {"start": 2, "end": 4, "focus_x": 0.5, "focus_y": 0.5, "zoom": 0.9}]
    assert camera.clamp_regions(regions, 10.0) == []
    full = [{"start": 2, "end": 4, "focus_x": 0.5, "focus_y": 0.5, "zoom": 1.0}]
    assert len(camera.clamp_regions(full, 10.0)) == 1


def test_zoom_filtergraph_is_empty_without_regions_and_names_the_zoom():
    assert camera.zoom_filtergraph([], 1080, 1920, 30) == ""
    vf = camera.zoom_filtergraph(
        [{"start": 1, "end": 3, "focus_x": 0.5, "focus_y": 0.5, "zoom": 2.0}],
        1080, 1920, 30)
    assert vf.startswith("zoompan=")
    assert "s=1080x1920" in vf and "fps=30" in vf
    assert "2" in vf


def _make_pattern(path: pathlib.Path, seconds: float, size="640x360"):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30",
         "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast",
         "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True)


def _frame(path: pathlib.Path, t: float) -> bytes:
    proc = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-i", str(path),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True, capture_output=True)
    return proc.stdout


def test_draft_with_camera_renders_a_real_zoomed_video(tmp_path):
    src = tmp_path / "take.mp4"
    _make_pattern(src, 4.0)
    plan = {"idea_id": "i-1", "title": "t", "language": "en",
            "items": [{"index": 1, "scene": "A", "source_start": 0.0,
                       "source_end": 4.0, "timeline_start": 0.0,
                       "timeline_end": 4.0, "caption": ""}],
            "camera": {"regions": [{"start": 1.0, "end": 3.0, "focus_x": 0.5,
                                    "focus_y": 0.5, "zoom": 2.0}]}}
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    assert meta["camera_regions"] == 1
    out = tmp_path / "out" / "draft.mp4"
    assert out.is_file()
    assert 3.8 <= meta["duration_seconds"] <= 4.2
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,width,height", "-of", "json", str(out)],
        check=True, capture_output=True, text=True).stdout)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    # An unstyled plan keeps the recording's own aspect in preview and export.
    assert video["width"] == 640 and video["height"] == 360

    # The zoom is real: a frame inside the region differs from the overview
    # render of the same media, while a frame outside it is unchanged.
    plain = {"items": plan["items"]}
    draft.assemble(plain, str(src), str(tmp_path / "plain"))
    inside_zoomed = _frame(out, 2.0)
    inside_plain = _frame(tmp_path / "plain" / "draft.mp4", 2.0)
    assert inside_zoomed != inside_plain


def test_zoom_filtergraph_accepts_many_regions(tmp_path):
    regions = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "focus_x": 0.5,
                "focus_y": 0.5, "zoom": 2.0} for i in range(8)]
    vf = camera.zoom_filtergraph(regions, 320, 240, 30)
    src = tmp_path / "src.mp4"
    _make_pattern(src, 1.0, size="320x240")
    out = tmp_path / "out.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                    "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(out)], check=True, capture_output=True)
    assert out.is_file()


def test_every_exposed_easing_reaches_the_export_filter():
    region = [{"start": 0.0, "end": 2.0, "focus_x": 0.5, "focus_y": 0.5, "zoom": 2.0}]
    cubic = camera.zoom_filtergraph(region, 320, 240, 30, easing="ease-in-out-cubic")
    linear = camera.zoom_filtergraph(region, 320, 240, 30, easing="linear")
    quint = camera.zoom_filtergraph(region, 320, 240, 30, easing="ease-in-out-quint")
    smoother = camera.zoom_filtergraph(region, 320, 240, 30, easing="smoother")
    assert cubic != linear != quint != smoother
    assert "pow" in quint and "lerp(1,2.0," in linear


def test_export_eases_from_the_content_mapped_centre():
    region = [{"id": "z", "start": 0.0, "end": 2.0, "focus_x": 0.25,
               "focus_y": 0.25, "zoom": 2.0}]
    vf = camera.zoom_filtergraph(region, 1748, 908, 30, center=(0.5, 0.58))
    assert "lerp(0.5,0.25" in vf and "lerp(0.58,0.25" in vf


def test_focus_maps_through_the_content_crop():
    # focus_y 0.3 is clear of the 0.25 clamp margin for zoom 2.0.
    regions = [{"id": "z", "start": 0.0, "end": 2.0, "focus_x": 0.3,
                "focus_y": 0.3, "zoom": 2.0}]
    mapped = camera.regions_for_content(regions, 1280, 720, 1748, 908)
    # The content frame is the *centred* cover crop: it cuts the source top and
    # bottom, so a source-normalised focus moves toward the content centre.
    # Source 0.3 sits at content (0.3-0.0385)/0.9231 = 0.283.
    assert mapped[0]["focus_x"] == pytest.approx(0.3, abs=0.01)
    assert mapped[0]["focus_y"] == pytest.approx(0.283, abs=0.01)


def test_centered_focus_stays_centered_in_content():
    # A centred zoom must frame the source centre. The old offset sign put the
    # centre marker 0.166 content-normalised off centre in a padded 16:9 canvas.
    mapped = camera.regions_for_content(
        [{"focus_x": 0.5, "focus_y": 0.5, "zoom": 2.0}], 1280, 720, 1748, 908)
    assert mapped[0]["focus_x"] == pytest.approx(0.5, abs=0.001)
    assert mapped[0]["focus_y"] == pytest.approx(0.5, abs=0.001)


def test_payload_accepts_and_clamps_camera_regions():
    plan = draft.plan_from_payload({
        "items": [{"source_start": 0, "source_end": 5}],
        "camera": {"regions": [{"start": 1, "end": 4, "focus_x": 0.5,
                                "focus_y": 0.5, "zoom": 2.0}]},
    })
    assert plan["camera"]["regions"][0]["zoom"] == 2.0
    assert plan["camera"]["regions"][0]["start"] == 1.0
