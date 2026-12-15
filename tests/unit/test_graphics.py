"""Mission 019 motion graphics: real overlays, real renders, real pixels."""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import draft, editing, graphics  # noqa: E402


def _make_video(path: pathlib.Path, seconds: float) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30",
         "-f", "lavfi", "-i", "sine=frequency=220:r=44100",
         "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        check=True, capture_output=True)


def _plan(graphics_block=None, *, style=True):
    plan = {
        "idea_id": "i-g", "title": "graphics", "language": "en",
        "items": [{"index": 1, "scene": "A", "source_start": 0.0, "source_end": 3.0,
                   "timeline_start": 0.0, "timeline_end": 3.0, "caption": ""}],
        "planned_duration_seconds": 3.0,
    }
    if style:
        plan["style"] = {"aspect": "1:1", "padding": 0.08, "cornerRadius": 12,
                         "background": {"kind": "solid", "color": "#101010"}}
    if graphics_block is not None:
        plan["graphics"] = graphics_block
    return plan


def _frame(path: pathlib.Path, at: float, out: pathlib.Path) -> pathlib.Image:
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{at:.3f}",
         "-i", str(path), "-vframes", "1", "-y", str(out)],
        check=True, capture_output=True)
    from PIL import Image
    return Image.open(out).convert("RGB")


def _close_to(rgb, target, tol=40) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(rgb, target))


def test_normalize_block_rejects_an_unknown_kind():
    with pytest.raises(graphics.GraphicsError):
        graphics.normalize_block({"version": 1, "items": [{"kind": "hologram"}]}, 10.0)


def test_normalize_block_clamps_to_the_real_duration():
    block = graphics.normalize_block(
        {"version": 1, "items": [{"kind": "title", "start": -1, "end": 99,
                                  "text": "hi"}]}, 5.0)
    item = block["items"][0]
    assert item["start"] == 0.0
    assert item["end"] == 5.0
    assert item["font_size"] == pytest.approx(0.10)


def test_empty_block_is_none_and_filtergraph_is_none():
    assert graphics.normalize_block(None, 5.0) is None
    assert graphics.normalize_block({"version": 1, "items": []}, 5.0) is None
    assert graphics.filtergraph({"items": []}, 1080, 1080, "/tmp", 5.0) is None


def test_assemble_renders_every_graphic_kind(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 3.0)
    block = {"version": 1, "items": [
        {"kind": "title", "start": 0.0, "end": 1.2, "text": "The build",
         "x": 0.5, "y": 0.3},
        {"kind": "label", "start": 0.2, "end": 1.6, "text": "step one",
         "x": 0.2, "y": 0.2},
        {"kind": "highlight", "start": 0.0, "end": 2.0, "x": 0.5, "y": 0.5,
         "width": 0.4, "height": 0.4},
        {"kind": "progress", "start": 0.0, "end": 3.0},
        {"kind": "timer", "start": 0.0, "end": 3.0, "x": 0.85, "y": 0.1},
        {"kind": "counter", "start": 0.0, "end": 3.0, "x": 0.15, "y": 0.1,
         "from": 0, "to": 42},
        {"kind": "lower_third", "start": 0.4, "end": 2.4, "x": 0.08, "y": 0.8,
         "title": "Clipdesk", "subtitle": "record → edit → export"},
        {"kind": "end_card", "start": 2.2, "end": 3.0, "x": 0.5, "y": 0.5,
         "title": "Done", "subtitle": "clipdesk"},
    ]}
    meta = draft.assemble(_plan(block), str(src), str(tmp_path / "out"))
    assert meta["graphics"] == 8
    assert meta["graphics_error"] is None
    assert (tmp_path / "out" / "draft.mp4").is_file()
    assert meta["resolution"] == "1080x1080"


def test_highlight_really_changes_the_pixels(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 2.0)
    plain = draft.assemble(_plan(None), str(src), str(tmp_path / "plain"))
    block = {"version": 1, "items": [
        {"kind": "highlight", "start": 0.0, "end": 2.0, "x": 0.5, "y": 0.5,
         "width": 0.5, "height": 0.5, "color": "#D7FF3E"}]}
    styled = draft.assemble(_plan(block), str(src), str(tmp_path / "styled"))
    assert styled["graphics"] == 1 and styled["graphics_error"] is None

    a = _frame(tmp_path / "plain" / "draft.mp4", 1.0, tmp_path / "a.png")
    b = _frame(tmp_path / "styled" / "draft.mp4", 1.0, tmp_path / "b.png")
    # The highlight border is at x = 0.25 * 1080 on the 1080px canvas.
    border = b.getpixel((270, 540))
    assert _close_to(border, (0xD7, 0xFF, 0x3E)), border
    assert a.getpixel((270, 540)) != border


def _ass_path(filtergraph: str) -> pathlib.Path:
    value = filtergraph.split("ass=", 1)[1]
    return pathlib.Path(value.split(":", 1)[0].replace("\\:", ":"))


def test_urdu_graphic_shapes_and_renders(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 2.0)
    block = {"version": 1, "items": [
        {"kind": "title", "start": 0.0, "end": 2.0, "x": 0.5, "y": 0.5,
         "text": "یہ اردو ہے"}]}
    meta = draft.assemble(_plan(block), str(src), str(tmp_path / "out"))
    assert meta["graphics_error"] is None
    # The ASS the renderer writes carries the Urdu line and the RTL font.
    fg = graphics.filtergraph(block, 1080, 1080, str(tmp_path / "fg"), 2.0)
    text = _ass_path(fg).read_text(encoding="utf-8")
    assert "یہ اردو ہے" in text
    assert graphics.FONT_RTL in text


def test_the_bundled_font_is_actually_resolved():
    """The renderer must find the bundled Noto font.

    `fonts_dir()` returned `<root>/api/worker/clip/fonts`, which exists neither
    in the source tree nor in `Resources/app/api/worker/...` when packaged, so
    the copy into `fontsdir` was silently skipped and Urdu graphics depended on
    whatever fontconfig found on the host.
    """
    assert (graphics.fonts_dir() / "NotoNaskhArabic-Regular.ttf").is_file()


def test_the_font_is_copied_into_the_render_fontsdir(tmp_path):
    block = {"version": 1, "items": [
        {"kind": "title", "start": 0.0, "end": 2.0, "x": 0.5, "y": 0.5,
         "text": "یہ اردو ہے"}]}
    graphics.filtergraph(block, 1080, 1080, str(tmp_path / "fg"), 2.0)
    assert (tmp_path / "fg" / "fonts" / "NotoNaskhArabic-Regular.ttf").is_file()


def test_timer_and_counter_advance(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 4.0)
    block = {"version": 1, "items": [
        {"kind": "timer", "start": 0.0, "end": 4.0, "x": 0.5, "y": 0.2},
        {"kind": "counter", "start": 0.0, "end": 4.0, "x": 0.5, "y": 0.4,
         "from": 0, "to": 100, "suffix": "%"}]}
    fg = graphics.filtergraph(block, 1080, 1080, str(tmp_path / "fg"), 4.0)
    text = _ass_path(fg).read_text(encoding="utf-8")
    assert "00:00" in text and "00:03" in text
    assert "0%" in text and "100%" in text


def test_urdu_caption_renders(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 2.0)
    plan = _plan(None)
    plan["items"][0]["caption"] = "یہ اردو ہے"
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    assert meta["captions"] is True
    srt = (tmp_path / "out" / "captions.srt").read_text(encoding="utf-8")
    assert "یہ اردو ہے" in srt


def test_editing_add_modify_remove_graphic():
    plan = {"idea_id": "i", "revision": 1, "planned_duration_seconds": 5.0,
            "items": [{"index": 1, "source_start": 0, "source_end": 5,
                       "timeline_start": 0, "timeline_end": 5}]}
    ctx = {"ownership_ok": True, "idea_id": "i", "revision": 1}
    next_plan = editing.apply_transaction(plan, [
        {"op": "add_graphic", "kind": "title", "start": 0, "end": 2, "text": "Hi"},
    ], ctx)
    assert next_plan["graphics"]["items"][0]["text"] == "Hi"
    gid = next_plan["graphics"]["items"][0]["id"]
    next_plan = editing.apply_transaction(next_plan, [
        {"op": "modify_graphic", "id": gid, "text": "Hello"},
    ], {**ctx, "revision": 2})
    assert next_plan["graphics"]["items"][0]["text"] == "Hello"
    next_plan = editing.apply_transaction(next_plan, [
        {"op": "remove_graphic", "id": gid},
    ], {**ctx, "revision": 3})
    assert next_plan["graphics"]["items"] == []


def test_plan_from_payload_normalises_graphics():
    plan = draft.plan_from_payload({
        "idea_id": "i", "items": [{"source_start": 0, "source_end": 3}],
        "graphics": {"version": 1, "items": [
            {"kind": "label", "start": 0, "end": 3, "text": "note"}]},
    })
    assert plan["graphics"]["items"][0]["kind"] == "label"
    with pytest.raises(Exception):
        draft.plan_from_payload({
            "idea_id": "i", "items": [{"source_start": 0, "source_end": 3}],
            "graphics": {"version": 1, "items": [{"kind": "nope"}]},
        })


def test_bundled_media_tools_are_resolved_from_the_environment(monkeypatch, tmp_path):
    import os
    from app import media
    tool = tmp_path / "ffmpeg"
    tool.write_text("#!/bin/sh\n")
    monkeypatch.setenv("CLIPDESK_FFMPEG", str(tool))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    media.ensure_tools()
    assert os.environ["PATH"].split(os.pathsep)[0] == str(tmp_path)
