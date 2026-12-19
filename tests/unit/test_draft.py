"""Mission 015 automatic first draft: deterministic plan + real ffmpeg assembly."""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import draft, studio_core  # noqa: E402


def _idea(beats, **kw):
    base = {
        "id": "i-1",
        "title": "The Keyboard That Types Too Hard",
        "concept": {"premise": "A keyboard that throws letters", "mechanism": "build_ridiculous",
                    "demonstration": "Type and throw", "visible_result": "Letters fly."},
        "script": {"narrative": beats, "hook": "hook", "payoff": "payoff"},
    }
    base.update(kw)
    return base


def _beats(n=3, dur=8):
    return [{"beat": f"Shot {i}", "role": "setup", "duration_seconds": dur,
             "narration": f"Line {i}", "visual": f"Show {i}"}
            for i in range(1, n + 1)]


def _make_video(path: pathlib.Path, seconds: float, *, audio: bool = True) -> None:
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30",
           "-t", str(seconds)]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=220:r=44100"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-shortest", str(path)] if audio else [str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


def test_plan_uses_planned_scene_windows():
    plan = draft.plan_from_idea(_idea(_beats(3, 8)), source={
        "recording_id": "r", "filename": "take.mp4", "duration_seconds": 24.0})
    assert [i["source_start"] for i in plan["items"]] == [0.0, 8.0, 16.0]
    assert plan["items"][0]["caption"] == "Line 1"
    assert plan["planned_duration_seconds"] == 24.0
    assert plan["missing"] == []


def test_plan_clamps_and_reports_missing_when_recording_is_short():
    plan = draft.plan_from_idea(_idea(_beats(3, 8)), source={
        "recording_id": "r", "filename": "take.mp4", "duration_seconds": 10.0})
    assert len(plan["items"]) == 2
    assert plan["items"][-1]["clamped"] is True
    assert plan["items"][-1]["source_end"] == 10.0
    assert plan["missing"] and "ends before" in plan["missing"][0]["reason"]


def test_plan_without_source_still_previews_but_marks_no_recording():
    plan = draft.plan_from_idea(_idea(_beats(2, 5)))
    assert plan["source"] is None
    assert len(plan["items"]) == 2


def test_payload_rejects_bad_windows():
    with pytest.raises(Exception):
        draft.plan_from_payload({"items": [{"source_start": 3, "source_end": 1}]})
    with pytest.raises(Exception):
        draft.plan_from_payload({"items": []})


def test_payload_reindexes_and_sets_timeline():
    plan = draft.plan_from_payload({"items": [
        {"source_start": 0, "source_end": 2, "caption": "a"},
        {"source_start": 1, "source_end": 4, "caption": "b"},
    ]})
    assert plan["items"][1]["timeline_start"] == 2.0
    assert plan["items"][1]["timeline_end"] == 5.0
    assert plan["planned_duration_seconds"] == 5.0


def test_assemble_produces_a_real_playable_video(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 6.0)
    plan = {"idea_id": "i-1", "title": "t", "language": "en",
            "items": [
                {"index": 1, "scene": "A", "source_start": 0.0, "source_end": 2.0,
                 "timeline_start": 0.0, "timeline_end": 2.0, "caption": "First line"},
                {"index": 2, "scene": "B", "source_start": 3.0, "source_end": 5.0,
                 "timeline_start": 2.0, "timeline_end": 4.0, "caption": "Second line"},
            ]}
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    out = tmp_path / "out" / "draft.mp4"
    assert out.is_file()
    assert meta["clips"] == 2
    assert meta["captions"] is True
    assert 3.9 <= meta["duration_seconds"] <= 4.2
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,width,height", "-of", "json", str(out)],
        check=True, capture_output=True, text=True).stdout)
    kinds = {s["codec_type"] for s in probe["streams"]}
    assert {"video", "audio"} <= kinds
    assert (tmp_path / "out" / "captions.srt").read_text().count("-->") == 2


def test_assemble_without_audio_still_makes_a_track(tmp_path):
    src = tmp_path / "silent.mp4"
    _make_video(src, 2.0, audio=False)
    plan = {"items": [{"index": 1, "source_start": 0.0, "source_end": 1.5,
                       "timeline_start": 0.0, "timeline_end": 1.5, "caption": "x"}]}
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    assert meta["duration_seconds"] > 1.0


def test_preview_tracks_from_plan_match_the_export_model():
    plan = {"planned_duration_seconds": 6.0,
            "camera": {"regions": [{"start": 1.0, "end": 4.0, "focus_x": 0.5,
                                    "focus_y": 0.5, "zoom": 2.0}]}}
    track = studio_core.track_from_dict({
        "source_width": 1, "source_height": 1,
        "samples": [{"t": 0.0, "x": 0.5, "y": 0.5, "v": True}],
        "clicks": []})
    model = draft.preview_tracks(plan, track, rate=30.0)
    assert model["rate"] == 30.0
    assert max(f[2] for f in model["camera"]) == pytest.approx(2.0, abs=0.05)
    assert model["camera"][0][2] == 1.0


def test_plan_from_payload_keeps_camera_settings_cursor_and_marks():
    payload = {
        "items": [{"source_start": 0.0, "source_end": 2.0, "caption": "a"}],
        "camera": {"enabled": True, "transition": 1.4, "easing": "smoother",
                   "regions": [{"start": 0.5, "end": 1.5, "focus_x": 0.4,
                                "focus_y": 0.6, "zoom": 2.0}]},
        "style": {"aspect": "9:16", "padding": 0.08},
        "cursor": {"version": 1, "visible": True, "size": 1.4,
                   "smoothing": 0.4, "style": "high-contrast"},
        "marks": [{"t": 1.0, "label": "hook"}],
    }
    plan = draft.plan_from_payload(payload)
    assert plan["camera"]["transition"] == 1.4
    assert plan["camera"]["easing"] == "smoother"
    assert plan["camera"]["regions"][0]["id"].startswith("zoom-")
    assert plan["cursor"]["version"] == 1
    assert plan["cursor"]["visible"] is True
    assert plan["cursor"]["size"] == 1.4
    assert plan["cursor"]["style"] == "high-contrast"
    assert plan["marks"] == [{"t": 1.0, "label": "hook"}]
    assert plan["planned_duration_seconds"] == 2.0


def test_plan_from_payload_keeps_legacy_cursor_block_working():
    # A plan written before the versioned contract must still open: ``enabled``
    # maps to ``visible`` and a pixel ``size`` becomes a scale.
    plan = draft.plan_from_payload({
        "items": [{"source_start": 0.0, "source_end": 2.0}],
        "cursor": {"enabled": True, "size": 24},
    })
    assert plan["cursor"]["visible"] is True
    assert plan["cursor"]["size"] == pytest.approx(24 / 28.0, abs=0.01)


def test_preview_tracks_honour_the_plans_transition():
    plan = {"planned_duration_seconds": 6.0,
            "camera": {"transition": 2.0, "easing": "linear",
                       "regions": [{"start": 1.0, "end": 5.0, "focus_x": 0.5,
                                    "focus_y": 0.5, "zoom": 2.0}]}}
    model = draft.preview_tracks(plan, studio_core.track_from_dict(None), rate=30.0)
    # At 2 s the linear transition is halfway through its 2 s fade-in.
    frame = model["camera"][60]
    assert frame[2] == pytest.approx(1.5, abs=0.05)


def test_assemble_missing_source_raises(tmp_path):
    with pytest.raises(draft.DraftError):
        draft.assemble({"items": [{"source_start": 0, "source_end": 1}]},
                       str(tmp_path / "nope.mp4"), str(tmp_path / "out"))


def test_assemble_applies_speed(tmp_path):
    src = tmp_path / "take.mp4"
    _make_video(src, 4.0)
    plan = {"items": [{"index": 1, "scene": "A", "source_start": 0.0,
                       "source_end": 4.0, "timeline_start": 0.0,
                       "timeline_end": 2.0, "caption": "", "speed": 2.0}]}
    meta = draft.assemble(plan, str(src), str(tmp_path / "out"))
    assert 1.8 <= meta["duration_seconds"] <= 2.2


def test_voiceover_mix_does_not_deadlock_on_silent_source(tmp_path):
    """A silent recording gets anullsrc; the ducking graph used to hang forever."""
    import threading

    src = tmp_path / "src.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", "color=c=0x101820:s=320x240:r=30:d=3", "-f", "lavfi",
         "-i", "anullsrc=r=44100:cl=mono", "-t", "3", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)],
        check=True)
    wav = tmp_path / "voice.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", "sine=frequency=440:duration=2", "-ac", "1", "-ar", "44100", str(wav)],
        check=True)
    out = {}

    def run():
        try:
            draft._mix_voiceovers(str(src), [(0.0, str(wav), 1.0)], str(tmp_path / "out.mp4"))
            out["ok"] = True
        except Exception as exc:  # noqa: BLE001
            out["err"] = str(exc)[:200]

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout=30)
    assert not thread.is_alive(), "the voice-over mix deadlocked on a silent source"
    assert out.get("ok"), out


# --- Mission 024: undo must skip a duplicate version, not restore it ----------

def test_plan_signature_ignores_revision_but_sees_a_trim():
    from app import draft

    base = {"items": [{"source_start": 0.0, "source_end": 6.0, "speed": 1.0,
                       "caption": "a", "narration": ""}],
            "style": None, "camera": None, "graphics": None,
            "cursor": None, "webcam": None, "revision": 1}
    same = {**base, "revision": 2}
    trimmed = {**base, "items": [{**base["items"][0], "source_start": 0.4}]}
    assert draft._plan_signature(base) == draft._plan_signature(same)
    assert draft._plan_signature(base) != draft._plan_signature(trimmed)


def test_distinct_target_skips_a_duplicate_and_finds_the_real_edit():
    from app import draft

    edited = {"items": [{"source_start": 0.4, "source_end": 5.6}], "revision": 1}
    duplicate = {"items": [{"source_start": 0.4, "source_end": 5.6}], "revision": None}
    original = {"items": [{"source_start": 0.0, "source_end": 6.0}], "revision": None}
    history = [{"plan": edited}, {"plan": duplicate}, {"plan": original}]
    target = draft._distinct_target(history)
    assert target is not None and target["plan"] == original


def test_plan_falls_back_to_the_whole_take_without_scenes():
    plan = draft.plan_from_idea({"id": "i-1", "title": "Imported take", "script": {}},
                                source={"recording_id": "r", "filename": "take.mp4",
                                        "duration_seconds": 6.1})
    assert len(plan["items"]) == 1
    assert plan["items"][0]["baseline"] is True
    assert plan["items"][0]["source_start"] == 0.0
    assert plan["items"][0]["source_end"] == 6.1
    assert plan["planned_duration_seconds"] == 6.1
    assert plan["basis"] == "whole take (no script scenes)"


def test_plan_without_a_recording_has_no_baseline_item():
    plan = draft.plan_from_idea({"id": "i-1", "title": "Nothing yet", "script": {}})
    assert plan["source"] is None
    assert plan["items"] == []
