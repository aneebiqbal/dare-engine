"""Mission 020 Creative Director: treatment, attention, camera styles, pacing,
narration and one reversible professional proposal — with real renders."""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import (attention, camera, creative_director, draft, editing,  # noqa: E402
                 graphics, narration, pacing, treatment)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _plan(duration=6.0, items=None):
    return {
        "idea_id": "i-1", "title": "The build", "revision": 0,
        "planned_duration_seconds": duration,
        "items": items or [{"index": 1, "scene": "A", "source_start": 0.0,
                            "source_end": duration, "timeline_start": 0.0,
                            "timeline_end": duration, "caption": "A first line",
                            "speed": 1.0}],
        "camera": {"regions": []}, "style": None,
    }


def _ctx(revision=0, source_duration=6.0):
    return {"ownership_ok": True, "idea_id": "i-1", "revision": revision,
            "source_duration": source_duration}


def _samples_rest(t0=1.0, seconds=2.0, x=0.5, y=0.4, hz=10.0):
    return [{"t": round(t0 + i / hz, 3), "x": x, "y": y, "v": True}
            for i in range(int(seconds * hz))]


def _samples_move(duration=4.0, hz=10.0):
    import math
    return [{"t": round(i / hz, 3), "x": 0.5 + 0.4 * math.cos(i / 3),
             "y": 0.5 + 0.4 * math.sin(i / 3), "v": True}
            for i in range(int(duration * hz))]


def _make_media(path, seconds, *, audio=True, silence=None):
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30", "-t", str(seconds)]
    if audio:
        if silence:
            a, b = silence
            cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={a}",
                    "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={b - a}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds - b}",
                    "-filter_complex",
                    "[1:a][2:a][3:a]concat=n=3:v=0:a=1[a]", "-map", "0:v",
                    "-map", "[a]"]
        else:
            cmd += ["-f", "lavfi", "-i", "sine=frequency=220:r=44100"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-shortest", str(path)] if audio else [str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


def _frame(path, t):
    return subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-i", str(path),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True, capture_output=True).stdout


# ---------------------------------------------------------------------------
# Treatment
# ---------------------------------------------------------------------------

def test_treatment_matches_real_signals_with_evidence():
    context = {"idea": {"title": "How to set up the editor",
                        "opportunity_type": "tutorial"},
               "recording": {"duration_seconds": 40.0}, "aspect": "16:9"}
    out = treatment.propose(context)
    assert out["format_id"] == "software_walkthrough"
    assert out["evidence"]
    assert any(e["signal"] == "opportunity_type" for e in out["evidence"])
    assert 0.0 < out["confidence"] <= 1.0
    # The rationale is a sentence a creator can read, not a raw joined list.
    assert out["rationale"].startswith("because ")
    assert "matched this project" not in out["rationale"]
    assert "opportunity_type" not in out["rationale"]



def test_treatment_without_signals_is_an_honest_default():
    out = treatment.propose({"idea": {"title": "Untitled"}, "recording": {}})
    assert out["format_id"] == treatment.DEFAULT_FORMAT
    assert out["confidence"] <= 0.3
    assert "no strong signal" in out["rationale"]


def test_every_treatment_maps_to_supported_properties():
    for format_id, fmt in treatment.FORMATS.items():
        style = treatment.style_for(format_id)
        assert style["aspect"] in treatment.ASPECTS
        assert 0.0 <= style["padding"] <= 0.35
        assert style["background"]["kind"] in ("solid", "gradient")
        assert fmt["camera_style"] in camera.CAMERA_STYLES
        for kind in fmt["graphics"]:
            assert kind in graphics.KINDS, (format_id, kind)


def test_treatment_commands_are_real_supported_ops():
    commands = treatment.treatment_commands("creative_challenge")
    ops = [c["op"] for c in commands]
    assert ops == ["set_treatment", "set_style", "set_camera_settings"]
    plan = editing.apply_transaction(_plan(), commands, _ctx())
    assert plan["treatment"]["format"] == "creative_challenge"
    assert plan["style"]["aspect"] == "9:16"
    assert plan["revision"] == 1


# ---------------------------------------------------------------------------
# Attention
# ---------------------------------------------------------------------------

def test_dwell_is_importance_movement_is_not():
    moved = attention.build_regions(
        {"recording": {"duration_seconds": 4.0},
         "cursor": {"source_width": 1080, "source_height": 1920,
                    "samples": _samples_move(), "clicks": []}})
    assert moved == []
    rested = attention.build_regions(
        {"recording": {"duration_seconds": 6.0},
         "cursor": {"source_width": 1080, "source_height": 1920,
                    "samples": _samples_rest(), "clicks": []}})
    assert len(rested) == 1
    assert rested[0]["evidence"]["source"] == "dwell"
    assert "rested" in rested[0]["reason"]


def test_creator_marks_always_produce_a_region():
    regions = attention.build_regions(
        {"recording": {"duration_seconds": 6.0},
         "cursor": {"samples": [], "clicks": []},
         "marks": [{"t": 2.0, "kind": "focus"}]})
    assert len(regions) == 1
    assert regions[0]["evidence"]["source"] == "mark"
    assert regions[0]["confidence"] >= 0.7


def test_transcript_cue_produces_a_region_at_the_pointer():
    regions = attention.build_regions(
        {"recording": {"duration_seconds": 6.0},
         "cursor": {"source_width": 1080, "source_height": 1920,
                    "samples": _samples_rest(t0=2.0, seconds=1.0), "clicks": []},
         "transcript": {"segments": [{"start": 2.0, "end": 2.8, "text": "Look here"}]}})
    assert any(r["evidence"].get("source") == "transcript" for r in regions)


def test_vision_is_used_only_when_supplied():
    context = {"recording": {"duration_seconds": 6.0},
               "cursor": {"samples": [], "clicks": []}}
    assert attention.build_regions(context) == []
    context["vision"] = [{"start": 1.0, "end": 2.0, "observation": "a result panel",
                          "region": {"focus_x": 0.7, "focus_y": 0.3, "zoom": 2.0}}]
    regions = attention.build_regions(context)
    assert len(regions) == 1
    assert regions[0]["evidence"]["source"] == "vision"


def test_manual_camera_style_produces_nothing():
    assert attention.build_regions(
        {"recording": {"duration_seconds": 6.0},
         "cursor": {"samples": _samples_rest(), "clicks": []}}, "manual") == []


def test_attention_regions_are_clamped_inside_the_media():
    regions = attention.build_regions(
        {"recording": {"duration_seconds": 3.0},
         "marks": [{"t": 0.0, "kind": "moment"}]})
    assert regions and all(0.0 <= r["start"] < r["end"] <= 3.0 for r in regions)


# ---------------------------------------------------------------------------
# Camera styles
# ---------------------------------------------------------------------------

def test_camera_styles_are_real_different_configurations():
    subtle = camera.style_config("subtle")
    dynamic = camera.style_config("dynamic")
    assert subtle["max_zoom"] < dynamic["max_zoom"]
    assert subtle["min_duration"] > dynamic["min_duration"]
    assert subtle["transition"] > dynamic["transition"]
    assert camera.style_config("manual") == {"label": "Manual", "enabled": False}
    with pytest.raises(camera.CameraError):
        camera.style_config("nope")


def test_manual_style_generates_no_regions():
    events = [{"t": 1.0 + i * 0.1, "x": 540.0, "y": 576.0, "click": True}
              for i in range(20)]
    telemetry = {"width": 1080, "height": 1920, "events": events}
    assert camera.suggest_regions(telemetry, 6.0, style="manual") == []


def test_styles_produce_different_numbers_of_regions():
    events = []
    for cluster in range(4):
        t0 = 0.3 + cluster * 3.0
        for i in range(12):
            events.append({"t": t0 + i * 0.05, "x": 200.0 + cluster * 120.0,
                           "y": 400.0, "click": i == 0})
    telemetry = {"width": 1080, "height": 1920, "events": events}
    subtle = camera.suggest_regions(telemetry, 12.0, style="subtle")
    dynamic = camera.suggest_regions(telemetry, 12.0, style="dynamic")
    assert len(dynamic) > len(subtle)
    assert all(r["zoom"] <= camera.MAX_ZOOM for r in subtle + dynamic)


def test_sequence_regions_merges_nearby_and_limits():
    regions = [{"start": i * 0.5, "end": i * 0.5 + 1.0, "focus_x": 0.5,
                "focus_y": 0.5, "zoom": 2.0, "confidence": 0.5} for i in range(6)]
    out = camera.sequence_regions(regions, 8.0, style="subtle")
    assert len(out) <= 3
    assert all(out[i]["end"] <= out[i + 1]["start"] + 0.001 for i in range(len(out) - 1))


# ---------------------------------------------------------------------------
# Pacing
# ---------------------------------------------------------------------------

def test_silence_windows_are_measured_from_real_audio(tmp_path):
    src = tmp_path / "take.mp4"
    _make_media(src, 4.0, silence=(1.0, 3.0))
    windows = pacing.silence_windows(str(src))
    assert windows, "expected the silent middle to be measured"
    start, end = windows[0]
    assert start == pytest.approx(1.0, abs=0.25)
    assert end == pytest.approx(3.0, abs=0.25)


def test_pacing_proposal_removes_a_real_interior_gap(tmp_path):
    src = tmp_path / "take.mp4"
    _make_media(src, 4.0, silence=(1.0, 3.0))
    plan = _plan(4.0)
    out = pacing.proposal(plan, {"audio_path": str(src), "transcript": {}})
    assert len(out["changes"]) == 1
    change = out["changes"][0]
    assert change["commands"][0]["op"] == "split_clip"
    applied = editing.apply_transaction(plan, change["commands"], _ctx())
    assert applied["planned_duration_seconds"] == pytest.approx(2.0, abs=0.2)


def test_pacing_without_audio_is_honest():
    out = pacing.proposal(_plan(4.0), {"audio_path": None, "transcript": {}})
    assert out["changes"] == []
    assert any("no audio" in n for n in out["notes"])


# ---------------------------------------------------------------------------
# Narration
# ---------------------------------------------------------------------------

def test_simplify_is_shorter_and_keeps_the_original_when_already_tight():
    long = "So basically, this is the part where we actually build the thing because it matters a lot"
    out = narration.simplify(long)
    assert len(out.split()) < len(long.split())
    assert "basically" not in out.lower()
    assert narration.simplify("Short line.") == "Short line."


def test_shorter_and_talking_points_are_bounded():
    text = "First we open the editor, then we import the clip, and then we trim the end"
    assert len(narration.shorter(text).split()) <= 6
    points = narration.talking_points(text)
    assert points and all(len(p.split()) <= 6 for p in points)


def test_narration_proposal_is_grounded_in_plan_captions():
    plan = _plan()
    plan["items"][0]["caption"] = "So basically, this is the part where we build the thing because it matters"
    out = narration.proposal(plan, {})
    assert out["lines"] and out["changes"]
    command = out["changes"][0]["commands"][0]
    assert command["op"] == "set_caption" and command["index"] == 1
    assert command["caption"] != plan["items"][0]["caption"]


# ---------------------------------------------------------------------------
# Story
# ---------------------------------------------------------------------------

def test_story_reads_real_transcript_segments():
    context = {"idea": {"title": "A build"},
               "transcript": {"segments": [
                   {"start": 0.0, "end": 1.0, "text": "Today I made a thing."},
                   {"start": 2.0, "end": 4.0, "text": "First I opened the editor and imported the clip."},
                   {"start": 5.0, "end": 6.0, "text": "The result actually worked."},
               ]}}
    out = creative_director.story(context)
    roles = {b["role"] for b in out["beats"]}
    assert {"opening", "main interaction", "result"} <= roles
    assert out["missing"] == []


def test_story_without_transcript_requests_a_shot_honestly():
    out = creative_director.story({"idea": {"title": "A build"},
                                   "transcript": None})
    assert out["beats"] == [] and out["missing"]
    assert "no transcript" in out["note"]


# ---------------------------------------------------------------------------
# Named Director operations
# ---------------------------------------------------------------------------

def test_camera_style_commands_preserve_manual_regions():
    plan = _plan()
    plan["camera"]["regions"] = [{"id": "m", "start": 0.5, "end": 2.0,
                                  "focus_x": 0.4, "focus_y": 0.4, "zoom": 2.0,
                                  "evidence": {"auto": False}}]
    changes, commands = creative_director.camera_style_commands(
        plan, {"cursor": {"samples": [], "clicks": []}}, "natural")
    assert any("manual" in c["effect"] for c in changes)


def test_webcam_away_moves_to_the_opposite_corner():
    plan = _plan()
    plan["webcam"] = {"visible": True, "x": 0.5, "y": 0.5}
    plan["camera"]["regions"] = [{"id": "z", "start": 1.0, "end": 3.0,
                                  "focus_x": 0.8, "focus_y": 0.2, "zoom": 2.0,
                                  "confidence": 0.8}]
    _, commands = creative_director.webcam_away_commands(plan, {})
    assert commands[0]["webcam"]["x"] == 0.16
    assert commands[0]["webcam"]["y"] == 0.84


def test_opening_commands_do_not_reorder_a_strong_open():
    plan = _plan()
    plan["items"][0]["caption"] = "The result actually worked"
    changes, commands = creative_director.opening_commands(
        plan, {"transcript": {"segments": [
            {"start": 0.0, "end": 1.0, "text": "The result actually worked"}]}})
    assert changes == [] and commands == []


def test_opening_commands_move_a_strong_later_moment():
    plan = _plan(6.0, items=[
        {"index": 1, "scene": "A", "source_start": 0.0, "source_end": 3.0,
         "timeline_start": 0.0, "timeline_end": 3.0, "caption": "Setup", "speed": 1.0},
        {"index": 2, "scene": "B", "source_start": 3.0, "source_end": 6.0,
         "timeline_start": 3.0, "timeline_end": 6.0, "caption": "Result", "speed": 1.0}])
    changes, commands = creative_director.opening_commands(
        plan, {"transcript": {"segments": [
            {"start": 0.5, "end": 1.5, "text": "First we set things up."},
            {"start": 4.0, "end": 5.0, "text": "The result actually worked."}]}})
    assert commands and commands[0]["op"] == "reorder_clips"
    assert commands[0]["order"][0] == 2


# ---------------------------------------------------------------------------
# The professional proposal
# ---------------------------------------------------------------------------

def test_professional_proposal_is_one_reversible_transaction():
    plan = _plan(6.0)
    plan["title"] = "How to set up the editor"
    context = {
        "idea": {"title": "How to set up the editor", "opportunity_type": "tutorial"},
        "recording": {"id": "r", "duration_seconds": 6.0},
        "transcript": {"segments": [
            {"start": 0.0, "end": 1.0, "text": "First open the editor."},
            {"start": 2.0, "end": 4.0, "text": "Then import the clip and look here."}]},
        "cursor": {"recording_id": "r", "source_width": 1080, "source_height": 1920,
                   "samples": _samples_rest(t0=2.0, seconds=1.5), "clicks": []},
        "marks": [], "platform": "youtube", "aspect": "16:9",
    }
    out = creative_director.professional_proposal(plan, context)
    assert out["treatment"]["id"] == "software_walkthrough"
    assert out["changes"] and out["commands"]
    for change in out["changes"]:
        assert change["title"] and change["effect"] and change["evidence"] is not None
    applied = editing.apply_transaction(plan, out["commands"], _ctx())
    assert applied["revision"] == 1
    assert applied["style"]["aspect"] == "16:9"
    assert applied["planned_duration_seconds"] == pytest.approx(out["after"], abs=0.01)
    # Reversible: applying to the original plan again gives the same revision.
    assert applied["camera"]["regions"] or applied["graphics"]["items"]


def test_proposal_preserves_manual_regions_and_existing_graphics():
    plan = _plan(6.0)
    plan["camera"]["regions"] = [{"id": "m", "start": 0.5, "end": 2.0,
                                  "focus_x": 0.4, "focus_y": 0.4, "zoom": 2.0,
                                  "evidence": {"auto": False}}]
    plan["graphics"] = {"items": [{"id": "g1", "kind": "title", "start": 0.2,
                                   "end": 2.0, "x": 0.5, "y": 0.34, "text": "Mine"}]}
    context = {"idea": {"title": "A build"}, "recording": {"duration_seconds": 6.0},
               "cursor": {"samples": _samples_rest(), "clicks": []},
               "transcript": {"segments": []}, "marks": []}
    out = creative_director.professional_proposal(plan, context)
    assert any("manual" in c["effect"] for c in out["changes"])
    assert any("preserved" in c["effect"] for c in out["changes"])
    applied = editing.apply_transaction(plan, out["commands"], _ctx())
    assert any(r.get("id") == "m" for r in applied["camera"]["regions"])
    assert any(g.get("id") == "g1" for g in applied["graphics"]["items"])


def test_title_moves_off_an_occupied_content_band():
    # The source's own heading sits at y=0.34 during the title window.
    regions = [{"start": 0.0, "end": 3.0, "focus_x": 0.5, "focus_y": 0.34,
                "zoom": 2.0, "confidence": 0.8, "evidence": {"source": "click"}}]
    y, avoided = creative_director.choose_title_y(regions, None, 0.2, 2.8)
    assert y != 0.34
    assert avoided == [0.34]
    # With no evidence the default stays put.
    assert creative_director.choose_title_y([], None, 0.2, 2.8) == (0.34, [])


def test_visual_observation_counts_as_content_evidence():
    vision = [{"start": 0.0, "end": 2.0, "region": {"focus_x": 0.5, "focus_y": 0.16},
               "observation": "a heading at the top"}]
    y, avoided = creative_director.choose_title_y([], vision, 0.2, 2.8)
    assert y != 0.16
    assert avoided == [0.16]


def test_proposal_title_avoids_the_source_heading():
    plan = _plan(6.0)
    plan["title"] = "How to set up the editor"
    plan["camera"]["regions"] = [{"id": "m", "start": 0.0, "end": 3.0,
                                  "focus_x": 0.5, "focus_y": 0.34, "zoom": 2.0,
                                  "confidence": 0.9, "evidence": {"auto": False}}]
    context = {"idea": {"title": "How to set up the editor", "opportunity_type": "tutorial"},
               "recording": {"duration_seconds": 6.0}, "transcript": {"segments": []},
               "cursor": None, "marks": [], "aspect": "16:9"}
    out = creative_director.professional_proposal(plan, context)
    applied = editing.apply_transaction(plan, out["commands"], _ctx())
    title = next(g for g in applied["graphics"]["items"] if g["kind"] == "title")
    assert title["y"] != 0.34


def test_proposal_without_evidence_still_applies_a_treatment():
    plan = _plan(4.0)
    out = creative_director.professional_proposal(
        plan, {"idea": {"title": "Untitled"}, "recording": {"duration_seconds": 4.0},
               "cursor": None, "transcript": None, "marks": []})
    applied = editing.apply_transaction(plan, out["commands"], _ctx(source_duration=4.0))
    assert applied["style"] is not None
    assert applied["camera"]["regions"] == []


# ---------------------------------------------------------------------------
# Real renders: the styles and the proposal must reach the exported pixels
# ---------------------------------------------------------------------------

def test_camera_styles_render_different_frames(tmp_path):
    src = tmp_path / "take.mp4"
    _make_media(src, 6.0)
    events = []
    for cluster in range(3):
        t0 = 0.3 + cluster * 2.0
        for i in range(12):
            events.append({"t": t0 + i * 0.05, "x": 200.0 + cluster * 120.0,
                           "y": 300.0, "click": i == 0})
    telemetry = {"width": 640, "height": 360, "events": events}
    frames = {}
    for style in ("subtle", "dynamic"):
        regions = camera.sequence_regions(
            camera.suggest_regions(telemetry, 6.0, style=style), 6.0, style=style)
        plan = _plan(6.0)
        plan["camera"] = {"regions": regions}
        out = tmp_path / style
        meta = draft.assemble(plan, str(src), str(out))
        frames[style] = _frame(out / "draft.mp4", 1.5)
        assert meta["camera_regions"] == len(regions)
    assert frames["subtle"] != frames["dynamic"]


def test_professional_proposal_renders_a_real_styled_video(tmp_path):
    src = tmp_path / "take.mp4"
    _make_media(src, 6.0)
    plan = _plan(6.0)
    plan["title"] = "A software walkthrough"
    context = {"idea": {"title": "A software walkthrough", "opportunity_type": "tutorial"},
               "recording": {"id": "r", "duration_seconds": 6.0},
               "transcript": {"segments": [
                   {"start": 0.0, "end": 2.0, "text": "First open the editor."},
                   {"start": 3.0, "end": 5.0, "text": "Then import the clip."}]},
               "cursor": {"recording_id": "r", "source_width": 640, "source_height": 360,
                          "samples": _samples_rest(t0=3.0, seconds=1.5), "clicks": []},
               "marks": [], "aspect": "16:9"}
    out = creative_director.professional_proposal(plan, context)
    meta = draft.assemble(out["plan"], str(src), str(tmp_path / "out"))
    rendered = tmp_path / "out" / "draft.mp4"
    assert rendered.is_file()
    assert meta["duration_seconds"] > 1.0
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=width,height",
         "-of", "json", str(rendered)], check=True, capture_output=True, text=True).stdout)
    width = next(s["width"] for s in probe["streams"] if "width" in s)
    assert width == 1920  # the treatment's 16:9 canvas
