"""Mission 018 visual composition: aspect, background, padding, rounded corners."""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import draft, styling  # noqa: E402


def _make_video(path: pathlib.Path, seconds: float, size="1080x1920"):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30",
         "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast",
         "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True)


def _probe(path: pathlib.Path) -> dict:
    return json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,width,height", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout)


def _frame_pixel(path: pathlib.Path, xy=(2, 2)) -> tuple[int, int, int]:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
                    "-frames:v", "1", "-y", str(path.with_suffix(".png"))],
                   check=True, capture_output=True)
    from PIL import Image
    im = Image.open(path.with_suffix(".png")).convert("RGB")
    return im.getpixel(xy)


def test_canvas_and_content_sizes():
    assert styling.canvas_size("9:16") == (1080, 1920)
    assert styling.canvas_size("16:9") == (1920, 1080)
    assert styling.canvas_size("1:1") == (1080, 1080)
    assert styling.canvas_size("4:5") == (1080, 1350)
    cw, ch = styling.content_size("16:9", padding=0.1)
    assert cw == 1920 - 2 * round(0.1 * 1080)
    assert ch == 1080 - 2 * round(0.1 * 1080)


def test_unsupported_aspect_raises():
    with pytest.raises(styling.StyleError):
        styling.canvas_size("2:1")


def test_gradient_png_is_written(tmp_path):
    p = tmp_path / "g.png"
    styling._gradient_png(p, 64, 64, 135.0, [
        {"color": "#000000", "at": 0.0}, {"color": "#ffffff", "at": 1.0}])
    assert p.is_file()
    from PIL import Image
    im = Image.open(p).convert("RGB")
    assert im.size == (64, 64)


def test_apply_style_solid_16x9(tmp_path):
    src = tmp_path / "src.mp4"
    _make_video(src, 2.0)
    out = tmp_path / "out.mp4"
    info = styling.apply_style(str(src), str(out), {
        "aspect": "16:9", "padding": 0.08, "cornerRadius": 20,
        "background": {"kind": "solid", "color": "#151515"},
    }, str(tmp_path))
    assert info["width"] == 1920 and info["height"] == 1080
    probe = _probe(out)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1920, 1080)
    # Rounded corners show the background colour, not the recording.
    px = _frame_pixel(out)
    assert px[0] < 60 and px[1] < 60 and px[2] < 60


def test_apply_style_gradient_square(tmp_path):
    src = tmp_path / "src.mp4"
    _make_video(src, 1.0)
    out = tmp_path / "out.mp4"
    styling.apply_style(str(src), str(out), {
        "aspect": "1:1", "padding": 0.1,
        "background": {"kind": "gradient", "angle": 90.0,
                       "stops": [{"color": "#101010", "at": 0.0},
                                 {"color": "#404040", "at": 1.0}]},
    }, str(tmp_path))
    video = next(s for s in _probe(out)["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1080)


def test_apply_style_blurred_background(tmp_path):
    src = tmp_path / "src.mp4"
    _make_video(src, 1.0)
    out = tmp_path / "out.mp4"
    styling.apply_style(str(src), str(out), {
        "aspect": "16:9", "padding": 0.08, "backgroundBlur": True,
    }, str(tmp_path))
    assert out.is_file()


def test_draft_with_style_renders_that_canvas(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 3.0)
    plan = {"idea_id": "i-1", "title": "t", "language": "en",
            "items": [{"index": 1, "scene": "A", "source_start": 0.0,
                       "source_end": 3.0, "timeline_start": 0.0,
                       "timeline_end": 3.0, "caption": ""}],
            "style": {"aspect": "16:9", "padding": 0.08,
                      "background": {"kind": "solid", "color": "#151515"}}}
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    assert meta["aspect"] == "16:9"
    assert meta["resolution"] == "1920x1080"
    video = next(s for s in _probe(tmp_path / "out" / "draft.mp4")["streams"]
                 if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1920, 1080)


def test_payload_accepts_style():
    plan = draft.plan_from_payload({
        "items": [{"source_start": 0, "source_end": 5}],
        "style": {"aspect": "1:1", "padding": 0.1},
    })
    assert plan["style"]["aspect"] == "1:1"
