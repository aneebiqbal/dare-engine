"""Editing assembly decisions (worker/clip/assembly.py). Agent I, round 4.

Pure logic on hand-made transcripts; rendering is exercised end to end
against real ffmpeg in the last test (skipped when ffmpeg is missing).
"""
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))

from clip import assembly  # noqa: E402
from clip.transcribe import Word  # noqa: E402

SCENES = [
    {"n": 1, "purpose": "Cold open", "say": ["I gave an AI editor my raw footage.", "Make it funny."],
     "broll": ["sticky note close-up"], "sound_cue": "record scratch", "transition": "smash cut",
     "on_screen": "", "duration_s": 12, "aliases": ["Cold open beat"]},
    {"n": 2, "purpose": "Rules", "say": ["Same ten minutes of footage.", "Same music library."],
     "broll": [], "sound_cue": "", "transition": "", "on_screen": "RULES", "duration_s": 20, "aliases": []},
    {"n": 3, "purpose": "Verdict", "say": ["Here is which cut got more laughs."],
     "broll": [], "sound_cue": "", "transition": "", "on_screen": "", "duration_s": 10, "aliases": []},
]


def words(text: str, start: float = 0.5, step: float = 0.4) -> list[Word]:
    out, t = [], start
    for w in text.split():
        out.append(Word(round(t, 2), round(t + step * 0.8, 2), w))
        t += step
    return out


def test_alignment_scores_the_right_scene_highest():
    spoken = "okay take two I gave an AI editor my raw footage make it funny"
    s1 = assembly.alignment_score(spoken, SCENES[0]["say"])
    s2 = assembly.alignment_score(spoken, SCENES[1]["say"])
    assert s1 > 0.8 > 0.3 > s2
    assert assembly.alignment_score("", SCENES[0]["say"]) == 0.0
    assert assembly.alignment_score("میں نے AI کو footage دی", ["میں نے AI کو footage دی۔"]) == 1.0


def test_a_take_attached_to_the_wrong_scene_is_reported():
    takes = [{"id": "a", "scene_n": 2, "filename": "oops.mp4"}]
    rows = assembly.align_takes(SCENES, takes, {"a": words("Here is which cut got more laughs")})
    assert rows[0]["mismatch"] is True and rows[0]["best_scene"] == 3 and rows[0]["low"] is True


def test_choose_prefers_the_creators_choice_then_the_best_match_and_skips():
    alignment = [
        {"take_id": "1a", "scene_n": 1, "score": 0.9},
        {"take_id": "1b", "scene_n": 1, "score": 0.95},
        {"take_id": "2a", "scene_n": 2, "score": 0.8},
        {"take_id": "3a", "scene_n": 3, "score": 0.9},
    ]
    order = {"1a": 0, "1b": 1, "2a": 2, "3a": 3}
    chosen = assembly.choose_takes(SCENES, alignment, {}, [3], order)
    assert chosen[1]["take_id"] == "1b" and 3 not in chosen
    chosen = assembly.choose_takes(SCENES, alignment, {"1": "1a"}, [], order)
    assert chosen[1]["take_id"] == "1a"


def test_decisions_trim_to_speech_and_place_cues_on_the_timeline():
    transcripts = {"t1": words("I gave an AI editor my raw footage. Make it funny.", start=1.0),
                   "t2": words("Same ten minutes of footage. Same music library.", start=0.4)}
    probes = {"t1": {"duration": 8.0}, "t2": {"duration": 6.0}}
    chosen = {1: {"take_id": "t1", "score": 1.0, "filename": "one.mp4"},
              2: {"take_id": "t2", "score": 0.9, "filename": "two.mp4"}}
    d = assembly.decide(SCENES, chosen, transcripts, probes)
    c1, c2 = d["cuts"]
    assert c1["in_s"] == pytest.approx(0.85) and c1["timeline_start_s"] == 0.0
    assert c2["timeline_start_s"] == pytest.approx(c1["out_s"] - c1["in_s"], abs=0.01)
    assert d["missing_scenes"] == [3]
    assert d["sound_cues"] == [{"scene_n": 1, "cue": "record scratch", "at_s": 0.0}]
    assert d["broll_slots"][0]["item"] == "sticky note close-up"
    assert d["overlays"][0]["text"] == "RULES" and d["transitions"][0]["kind"] == "smash cut"
    blocks = assembly.caption_blocks(d["cuts"], transcripts)
    # Captions never span a cut and break after a sentence end.
    assert [b.text for b in blocks[:3]] == ["I gave an AI editor my", "raw footage.", "Make it funny."]
    assert all(b.end <= c1["timeline_end_s"] + 0.01 or b.start >= c2["timeline_start_s"] - 0.01 for b in blocks)


def test_saved_shorts_land_on_the_scene_they_cite_by_beat_alias():
    cuts = [{"scene_n": 1, "timeline_start_s": 0.0, "timeline_end_s": 4.0}]
    out = assembly.shorts(cuts, [], [{"title": "S", "from_beat": "Cold open beat"},
                                     {"title": "T", "from_beat": "Verdict"}], SCENES)
    assert out[0]["placed"] is True and out[0]["start_s"] == 0.0
    assert out[1]["placed"] is False and out[1]["note"]


def test_srt_is_written_with_millisecond_timestamps(tmp_path):
    path = tmp_path / "c.srt"
    assembly.write_srt(str(path), [Word(0.0, 1.2345, "hello"), Word(61.5, 62.0, "سلام")])
    text = path.read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:01,234" in text or "00:00:00,000 --> 00:00:01,235" in text
    assert "00:01:01,500 --> 00:01:02,000\nسلام" in text


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_render_segments_and_concat_with_real_ffmpeg(tmp_path):
    src = tmp_path / "take.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "3",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    info = assembly.probe(str(src))
    assert info["has_video"] and info["has_audio"] and info["duration"] > 2.5
    segs = []
    for i, (a, b) in enumerate(((0.2, 1.2), (1.5, 2.5))):
        out = tmp_path / f"s{i}.mp4"
        assembly.render_segment(str(src), info, {"in_s": a, "out_s": b}, str(out), width=640, height=360,
                                encode=["-c:v", "libx264", "-preset", "ultrafast"])
        segs.append(str(out))
    master = tmp_path / "master.mp4"
    assembly.concat(segs, str(master), str(tmp_path / "list.txt"))
    final = assembly.probe(str(master))
    assert final["width"] == 640 and final["height"] == 360
    assert 1.8 < final["duration"] < 2.4
