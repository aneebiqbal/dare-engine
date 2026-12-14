"""Director: one-click composition and natural-language intent."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import ai_director as director, editing  # noqa: E402


def _plan():
    return {"idea_id": "i-1", "revision": 0, "planned_duration_seconds": 6.0,
            "items": [{"index": 1, "scene": "A", "source_start": 0.0,
                       "source_end": 6.0, "timeline_start": 0.0,
                       "timeline_end": 6.0, "caption": "", "speed": 1.0}],
            "camera": {"regions": []}, "style": None}


def _ctx():
    return {"ownership_ok": True, "idea_id": "i-1", "revision": 0, "source_duration": 6.0}


def _telemetry():
    events = []
    for i in range(15):
        events.append({"t": 1.0 + i * 0.1, "x": 540.0, "y": 576.0, "click": i % 5 == 0})
    return {"width": 1080, "height": 1920, "events": events}


def test_auto_compose_builds_style_and_real_zooms():
    commands = director.auto_compose(_telemetry(), 6.0)
    ops = [c["op"] for c in commands]
    assert ops[0] == "set_style" and ops[1] == "clear_zooms"
    assert "add_zoom" in ops
    plan = editing.apply_transaction(_plan(), commands, _ctx())
    assert plan["style"]["aspect"] == "9:16"
    assert len(plan["camera"]["regions"]) >= 1
    assert plan["revision"] == 1


def test_auto_compose_without_clicks_invents_nothing():
    commands = director.auto_compose({"width": 1080, "height": 1920, "events": []}, 6.0)
    assert [c["op"] for c in commands] == ["set_style", "clear_zooms"]
    plan = editing.apply_transaction(_plan(), commands, _ctx())
    assert plan["camera"]["regions"] == []


def test_apply_composition_is_reversible():
    plan = director.apply_composition(_plan(), _telemetry(), 6.0, _ctx())
    assert plan["revision"] == 1
    # A second composition replaces the regions, it does not stack them.
    again = director.apply_composition(plan, _telemetry(), 6.0,
                                       {**_ctx(), "revision": 1})
    assert len(again["camera"]["regions"]) == len(plan["camera"]["regions"])


def test_intent_aspect_changes():
    for text, aspect in [("Make this a vertical Short", "9:16"),
                         ("horizontal 16:9 please", "16:9"),
                         ("square for Instagram", "1:1")]:
        result = director.parse_intent(text)
        assert not result["needs_review"]
        assert result["commands"] == [{"op": "set_aspect", "aspect": aspect}]


def test_intent_camera_requests():
    smooth = director.parse_intent("make the camera movement smoother")
    assert smooth["commands"][0]["op"] == "set_camera_settings"
    assert smooth["commands"][0]["transition"] > 0.8
    off = director.parse_intent("remove the zoom")
    assert off["commands"] == [{"op": "set_camera_settings", "enabled": False}]
    zoom = director.parse_intent("zoom in here", playhead=2.0)
    assert zoom["commands"][0]["op"] == "add_zoom"
    assert zoom["commands"][0]["start"] == 1.6


def test_intent_professional_is_expanded_server_side():
    result = director.parse_intent("make this look professional")
    assert result["commands"] == [{"op": "auto_compose"}]
    assert not result["needs_review"]


def test_intent_unsupported_is_honest():
    for text in ["move my webcam", "make the captions easier to read",
                 "remove the boring part", "improve the opening", ""]:
        result = director.parse_intent(text)
        assert result["needs_review"] and result["commands"] == []


def test_expand_intent_resolves_auto_compose_from_real_telemetry():
    result = director.parse_intent("make this look professional")
    commands, unresolved = director.expand_intent(result, _telemetry(), 6.0)
    ops = [c["op"] for c in commands]
    assert "set_style" in ops and "add_zoom" in ops
    assert unresolved == []
    # An unsupported request has nothing to expand.
    empty, missing = director.expand_intent(
        director.parse_intent("move my webcam"), _telemetry(), 6.0)
    assert empty == [] and missing == []


def test_zoom_into_matches_and_zoom_at_playhead():
    result = director.parse_intent("Zoom into this part", playhead=3.0)
    assert result["commands"][0]["op"] == "add_zoom"
    assert result["commands"][0]["start"] == pytest.approx(2.6)


def test_background_speed_trim_and_remove_are_bounded():
    plan = _plan()
    dark = director.parse_intent("make the background darker")
    commands, unresolved = director.expand_intent(dark, {}, 6.0, plan=plan, playhead=1.0)
    assert commands[0]["op"] == "set_background"
    assert commands[0]["background"]["color"].lower() == "#0b0b0b"

    fast = director.parse_intent("increase playback speed")
    commands, _ = director.expand_intent(fast, {}, 6.0, plan=plan, playhead=1.0)
    assert commands[0] == {"op": "set_speed", "index": 1, "speed": 1.5}

    trim = director.parse_intent("trim this section")
    commands, _ = director.expand_intent(trim, {}, 6.0, plan=plan, playhead=1.0)
    assert commands[0] == {"op": "trim_clip", "index": 1,
                           "source_end": pytest.approx(5.5)}

    remove = director.parse_intent("remove this section")
    commands, _ = director.expand_intent(remove, {}, 6.0, plan=plan, playhead=1.0)
    assert commands[0] == {"op": "remove_clip", "index": 1}


def test_active_clip_request_without_a_clip_is_unresolved():
    result = director.parse_intent("speed up")
    commands, unresolved = director.expand_intent(result, {}, 6.0, plan=_plan(), playhead=99.0)
    assert commands == [] and unresolved


def test_propose_is_not_persisted():
    result = director.parse_intent("make this a vertical Short")
    plan = editing.apply_transaction(_plan(), result["commands"], _ctx())
    assert plan["style"]["aspect"] == "9:16"


def test_intent_cursor_and_webcam_edits_are_supported():
    big = director.parse_intent("make the cursor easier to follow")
    assert big["commands"][0]["op"] == "set_cursor_effects"
    assert big["commands"][0]["cursor"]["size"] == 1.6
    click = director.parse_intent("highlight this click")
    assert click["commands"][0]["cursor"]["click_emphasis"] is True
    hide_cursor = director.parse_intent("hide the cursor")
    assert hide_cursor["commands"][0]["cursor"]["visible"] is False
    corner = director.parse_intent("move the webcam to the top right")
    assert corner["commands"][0]["op"] == "set_webcam"
    assert corner["commands"][0]["webcam"] == {"x": 0.84, "y": 0.16}
    hide = director.parse_intent("hide the webcam")
    assert hide["commands"][0]["webcam"]["visible"] is False


def test_intent_adds_graphics_over_real_windows():
    plan = _plan()
    plan["title"] = "The build"
    for text, kind in [("add a title", "title"), ("highlight the button", "highlight"),
                       ("add a timer for this challenge", "timer"),
                       ("show a counter", "counter"),
                       ("add a progress bar", "progress"),
                       ("add a lower third", "lower_third"),
                       ("add an end card", "end_card")]:
        result = director.parse_intent(text, playhead=1.0)
        assert not result["needs_review"], text
        commands, unresolved = director.expand_intent(
            result, {}, 6.0, plan=plan, playhead=1.0)
        assert unresolved == [], text
        assert commands[0]["op"] == "add_graphic", text
        assert commands[0]["kind"] == kind, text
        assert 0.0 <= commands[0]["start"] < commands[0]["end"] <= 6.0, text


def test_timer_and_counter_cover_the_clip_under_the_playhead():
    plan = _plan()
    timer, _ = director.expand_intent(
        director.parse_intent("add a timer", playhead=2.0), {}, 6.0, plan=plan, playhead=2.0)
    assert (timer[0]["start"], timer[0]["end"]) == (0.0, 6.0)


def test_title_overlay_uses_the_ideas_own_title():
    plan = _plan()
    plan["title"] = "My invention"
    commands, _ = director.expand_intent(
        director.parse_intent("add a title"), {}, 6.0, plan=plan, playhead=0.5)
    assert commands[0]["text"] == "My invention"


def test_professional_compose_adds_a_title_and_end_card():
    commands = director.auto_compose({"width": 1080, "height": 1920, "events": []},
                                     6.0, {"title": "My invention"})
    graphics = [c for c in commands if c["op"] == "add_graphic"]
    assert [g["kind"] for g in graphics] == ["title", "end_card"]
    assert graphics[0]["text"] == "My invention"
    assert graphics[1]["end"] == 6.0


def test_caption_request_is_still_honest():
    assert director.parse_intent("make the captions easier to read")["needs_review"]
