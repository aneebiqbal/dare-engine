"""Mission 020 creative treatment: a format resolves to real, reversible plan edits."""
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import ai_director, camera, draft, editing, treatment  # noqa: E402

TELEMETRY = {
    "width": 1440, "height": 900, "scale": 2.0,
    "events": [
        {"t": 0.5, "x": 100, "y": 100, "click": True},
        {"t": 0.8, "x": 120, "y": 110, "click": True},
        {"t": 1.2, "x": 200, "y": 150, "click": True},
        {"t": 4.0, "x": 900, "y": 600, "click": True},
    ],
}


def _plan(title="My invention"):
    return {
        "idea_id": "i-t", "title": title, "language": "en", "revision": 1,
        "items": [{"index": 1, "scene": "A", "source_start": 0.0, "source_end": 6.0,
                   "timeline_start": 0.0, "timeline_end": 6.0, "caption": "hello"}],
        "planned_duration_seconds": 6.0,
    }


def _ctx(revision=1):
    return {"ownership_ok": True, "idea_id": "i-t", "revision": revision,
            "source_duration": 6.0}


def _make_video(path: pathlib.Path, seconds: float) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30",
         "-f", "lavfi", "-i", "sine=frequency=220:r=44100",
         "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        check=True, capture_output=True)


def test_every_format_normalises_and_has_a_real_camera_style():
    for fmt in treatment.FORMAT_ORDER:
        block = treatment.normalize_treatment(fmt, 6.0)
        assert block["version"] == 1
        assert block["format"] == fmt
        assert block["camera_settings"]["enabled"] is True or fmt is None
        # Every style key is one the renderer understands.
        assert block["style"]["aspect"] in ("9:16", "16:9", "1:1", "4:5")
        assert 0.0 <= block["style"]["padding"] <= 0.35
        assert treatment.describe(block)


def test_unknown_format_and_camera_style_are_rejected():
    with pytest.raises(treatment.TreatmentError):
        treatment.normalize_treatment("hologram")
    with pytest.raises(treatment.TreatmentError):
        treatment.normalize_treatment({"format": "invention", "camera_style": "wild"})


def test_camera_styles_are_real_different_valid_settings():
    subtle = treatment.get_camera_style("subtle")
    dynamic = treatment.get_camera_style("dynamic")
    assert subtle["transition"] > dynamic["transition"]
    assert subtle["default_level"] < dynamic["default_level"]
    for style in treatment.CAMERA_STYLES.values():
        camera.suggest_regions(TELEMETRY, 6.0, style)  # must not raise
    assert treatment.get_camera_style("manual")["enabled"] is False


def test_treatment_commands_are_one_reversible_transaction():
    plan = _plan()
    commands = treatment.treatment_commands("invention", plan, TELEMETRY, 6.0, "My invention")
    assert commands[0]["op"] == "set_treatment"
    assert {c["op"] for c in commands} >= {"set_style", "set_camera_settings",
                                           "clear_zooms", "clear_graphics",
                                           "set_caption_style"}
    next_plan = editing.apply_transaction(plan, commands, _ctx())
    assert next_plan["treatment"]["format"] == "invention"
    assert next_plan["style"]["aspect"] == "9:16"
    assert next_plan["camera"]["transition"] == treatment.get_camera_style("dynamic")["transition"]
    # The original plan is untouched (a transaction returns a new plan).
    assert "treatment" not in plan
    assert plan["revision"] == 1


def test_graphics_selection_follows_the_format_not_a_generic_overlay():
    comparison = treatment.treatment_commands("comparison", _plan(), TELEMETRY, 6.0, "Before/After")
    kinds = [c["kind"] for c in comparison if c["op"] == "add_graphic"]
    assert "label" in kinds
    labels = [c["text"] for c in comparison if c["op"] == "add_graphic" and c["kind"] == "label"]
    assert labels == ["Before", "After"]

    challenge = treatment.treatment_commands("challenge", _plan(), TELEMETRY, 6.0, "Challenge")
    assert "timer" in [c["kind"] for c in challenge if c["op"] == "add_graphic"]


def test_no_title_means_no_invented_title_overlay():
    commands = treatment.treatment_commands("documentary", _plan(""), TELEMETRY, 6.0, "")
    graphics = [c for c in commands if c["op"] == "add_graphic"]
    assert graphics == []  # a documentary with no title has no overlay at all


def test_highlight_needs_real_cursor_evidence():
    no_telemetry = treatment.treatment_commands("tech_discovery", _plan(), {}, 6.0, "Discovery")
    assert "highlight" not in [c["kind"] for c in no_telemetry if c["op"] == "add_graphic"]
    with_telemetry = treatment.treatment_commands("tech_discovery", _plan(), TELEMETRY, 6.0, "Discovery")
    assert "highlight" in [c["kind"] for c in with_telemetry if c["op"] == "add_graphic"]


def test_manual_camera_style_keeps_the_creator_regions():
    plan = _plan()
    plan["camera"] = {"regions": [{"id": "keep", "start": 0, "end": 2, "focus_x": 0.5,
                                   "focus_y": 0.5, "zoom": 2.0, "reason": "mine"}]}
    commands = treatment.treatment_commands(
        {"format": "invention", "camera_style": "manual"}, plan, TELEMETRY, 6.0, "Mine")
    assert {"op": "set_camera_settings", "enabled": False} in commands
    assert "clear_zooms" not in [c["op"] for c in commands]
    next_plan = editing.apply_transaction(plan, commands, _ctx())
    assert [r["id"] for r in next_plan["camera"]["regions"]] == ["keep"]


def test_director_language_selects_a_treatment():
    for text, fmt in (("make this a product demo", "product_demo"),
                      ("turn this into a tutorial", "walkthrough"),
                      ("make this more cinematic", "invention"),
                      ("this is a before and after", "transformation")):
        result = ai_director.parse_intent(text)
        assert result["commands"] == [{"op": "_apply_treatment", "format": fmt}]


def test_director_subtle_graphics_and_result_zoom():
    plan = _plan()
    assert ai_director.parse_intent("make the graphics more subtle")["commands"] == [
        {"op": "_subtle_graphics"}]
    assert ai_director.parse_intent("make the captions simpler")["commands"] == [
        {"op": "_captions_simple"}]
    subtle = ai_director.expand_intent({"commands": [{"op": "_subtle_graphics"}]},
                                       TELEMETRY, 6.0, plan=plan)
    assert [c["op"] for c in subtle[0]] == ["clear_graphics", "add_graphic", "add_graphic"]
    zoom = ai_director.expand_intent({"commands": [{"op": "_zoom_result"}]},
                                     TELEMETRY, 6.0, plan=plan)
    assert zoom[0][0]["op"] == "add_zoom"
    # No telemetry means no honest zoom, reported rather than invented.
    empty = ai_director.expand_intent({"commands": [{"op": "_zoom_result"}]},
                                      {}, 6.0, plan=plan)
    assert empty[0] == [] and empty[1]


def test_plan_from_payload_accepts_a_treatment():
    plan = draft.plan_from_payload({
        "idea_id": "i", "items": [{"source_start": 0, "source_end": 3}],
        "treatment": {"format": "challenge"},
    })
    assert plan["treatment"]["format"] == "challenge"
    with pytest.raises(Exception):
        draft.plan_from_payload({
            "idea_id": "i", "items": [{"source_start": 0, "source_end": 3}],
            "treatment": {"format": "nope"},
        })


def test_treatment_renders_in_the_real_pipeline(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 6.0)
    plan = _plan()
    commands = treatment.treatment_commands("challenge", plan, TELEMETRY, 6.0, "My invention")
    plan = editing.apply_transaction(plan, commands, _ctx())
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    assert meta["treatment"] == "challenge"
    assert meta["treatment_label"] == "Creative challenge"
    assert meta["graphics"] >= 1
    assert meta["graphics_error"] is None
    assert meta["resolution"] == "1080x1920"  # 9:16 canvas
    assert (tmp_path / "out" / "draft.mp4").is_file()


def test_caption_style_none_really_removes_captions(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 3.0)
    plan = _plan()
    plan["items"][0]["caption"] = "hello"
    plan["caption_style"] = {"version": 1, "mode": "none", "scale": 1.0}
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    assert meta["captions"] is False
    assert meta["caption_mode"] == "none"


def test_caption_style_command_is_reversible_and_validated():
    plan = _plan()
    next_plan = editing.apply_transaction(plan, [
        {"op": "set_caption_style", "mode": "sentence", "scale": 0.9}], _ctx())
    assert next_plan["caption_style"] == {"version": 1, "mode": "sentence", "scale": 0.9}
    assert "caption_style" not in plan
    with pytest.raises(editing.EditingError):
        editing.apply_transaction(plan, [
            {"op": "set_caption_style", "mode": "karaoke", "scale": 1.0}], _ctx())


def test_treatment_preview_graphics_are_real_overlays():
    block = treatment.preview_graphics("product_demo", 3.0, "Demo")
    assert block["items"][0]["kind"] == "title"
    assert block["items"][0]["text"] == "Demo"
    assert any(i["kind"] == "progress" for i in block["items"])


def test_treatment_preview_renders_a_real_overlay(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 4.0)
    block = treatment.normalize_treatment("product_demo", 3.0)
    out = draft._treatment_sample(src, block, "Demo", "", str(tmp_path / "prev"))
    assert out.is_file()
    frame = tmp_path / "frame.png"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", "1.0",
         "-i", str(out), "-vframes", "1", "-y", str(frame)],
        check=True, capture_output=True)
    from PIL import Image

    img = Image.open(frame).convert("RGB")
    w, h = img.size
    whites = sum(
        1 for y in range(int(h * 0.2), int(h * 0.45), 2)
        for x in range(0, w, 4)
        if all(channel > 200 for channel in img.getpixel((x, y))))
    assert whites > 20, "the title overlay did not render"
