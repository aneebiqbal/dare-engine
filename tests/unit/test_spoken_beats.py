"""Spoken beats stay short, and recording directions do not repeat them."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import dossier, pdf, production, scripts  # noqa: E402


def test_a_paragraph_is_split_into_short_lines():
    giant = " ".join(["word"] * 90) + "."
    spoken = scripts.shape_spoken(giant)
    lines = [line for line in spoken.splitlines() if line.strip()]
    assert len(lines) > 1
    assert all(len(line.split()) <= scripts.MAX_LINE_WORDS for line in lines)
    assert len(spoken.split()) <= scripts.MAX_BEAT_WORDS
    again = scripts.shape_spoken(spoken)
    assert again == spoken


def test_a_paragraph_beat_is_not_a_complete_script():
    giant = " ".join(["word"] * 80)
    beats = []
    for i in range(4):
        narration = giant if i == 0 else " ".join(["step"] * 30)
        beats.append({"beat": f"Beat {i}", "narration": narration})
    script = {"hook": "What changes if you time it?", "narrative": beats}
    assert scripts.word_count(script) >= scripts.SCRIPT_MIN_WORDS
    ok, reason = scripts.completeness(script)
    assert ok is False
    assert "Beat 0" in reason
    assert str(scripts.MAX_LINE_WORDS) in reason


def test_scene_directions_do_not_repeat_the_spoken_line():
    spoken = "I will time the export and tell you what the clock does."
    beat = {
        "beat": "The clock",
        "point": "Show the timer before the export.",
        "narration": spoken,
        "visual": "A timer beside the export button",
    }
    card = scripts.scene_direction(beat, 2, 6)
    assert card["role"] == "discovery"
    assert card["purpose"] == "Show the timer before the export."
    assert card["show"] == "A timer beside the export button"
    for key in ("action", "camera", "broll", "editing", "sound", "transition", "visual"):
        assert spoken not in card[key]
    assert "narration" not in card


def test_the_on_screen_overlay_is_recovered_from_the_show_note():
    """A treatment that folds the overlay into the show note still fills the
    "On screen" column; otherwise every scene reads as an em dash."""
    beat = {
        "beat": "The question",
        "show": "Creator speaks to camera, text overlay: 'Free = ?'",
        "narration": "Who pays when the product is free?",
    }
    card = scripts.scene_direction(beat, 0, 6)
    assert card["on_screen"] == "'Free = ?'"
    # A dedicated field still wins.
    dedicated = scripts.scene_direction({**beat, "on_screen": "A price table"}, 0, 6)
    assert dedicated["on_screen"] == "A price table"


def test_progression_adapts_and_does_not_force_humor():
    assert scripts.scene_roles(6) == [
        "curiosity", "setup", "discovery", "escalation", "twist", "payoff",
    ]
    assert "humor" not in scripts.scene_roles(4)
    assert scripts.scene_roles(7)[-3:] == ["humor", "twist", "payoff"]


def test_dossier_keeps_speech_off_the_recording_card():
    spoken = "I will break one migration and read the error."
    idea = {
        "id": "idea-1", "current_version": 1, "title": "Time one migration",
        "platform": "youtube_long", "sources": [],
        "concept": {"experiment_status": "PROPOSED_EXPERIMENT", "premise": "Time it"},
        "script": {
            "hook": "What does one bad migration actually print?",
            "payoff": "You can read the error.",
            "narrative": [{
                "beat": "Cold open",
                "narration": spoken,
                "visual": "The terminal with the error",
                "duration_seconds": 20,
                "on_screen": "migrate",
            }],
        },
        "claims": [],
    }
    doc = dossier.build(idea)
    line = doc["spoken_script"]["lines"][0]
    scene = doc["recording_directions"]["scenes"][0]
    assert set(line) == {"beat", "narration", "duration_seconds"}
    assert line["narration"] == spoken
    assert "narration" not in scene
    assert spoken not in scene["action"]
    assert scene["visual"] == "The terminal with the error"
    assert scene["on_screen"] == "migrate"
    assert scene["purpose"] == "Cold open"
    assert doc["spoken_script"]["experiment_status"] == "PROPOSED_EXPERIMENT"
    assert doc["recording_directions"]["experiment_status"] == "PROPOSED_EXPERIMENT"
    assert "narration" not in pdf.direction_scenes(doc)[0]
    assert pdf.spoken_lines(doc)[0]["narration"] == spoken

    plan = production.recording_plan(idea)
    assert plan["experiment_status"] == "PROPOSED_EXPERIMENT"
    assert plan["scenes"][0]["narration"] == spoken
    assert spoken not in plan["scenes"][0]["camera"]
    assert plan["scenes"][0]["role"] == "payoff"
