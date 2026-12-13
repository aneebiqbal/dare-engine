"""Mission 016 DaVinci interchange: the EDL is real and inspectable."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import interchange  # noqa: E402


def test_edl_names_every_clip_and_its_real_source_window():
    plan = {
        "title": "The test video",
        "source": {"filename": "take.mp4"},
        "items": [
            {"index": 1, "scene": "A", "source_start": 0.0, "source_end": 2.0,
             "timeline_start": 0.0, "timeline_end": 2.0, "caption": "First line"},
            {"index": 2, "scene": "B", "source_start": 4.0, "source_end": 7.0,
             "timeline_start": 2.0, "timeline_end": 5.0, "caption": "Second line"},
        ],
    }
    text = interchange.edl(plan)
    assert "TITLE: The test video" in text
    assert "FCM: NON-DROP FRAME" in text
    assert "001  take.mp4 V     C" in text
    assert "001 00:00:00:00 00:00:02:00 00:00:00:00 00:00:02:00" in text
    assert "002 00:00:04:00 00:00:07:00 00:00:02:00 00:00:05:00" in text
    assert "FROM CLIP NAME: First line" in text


def test_edl_is_plain_text_any_editor_can_read():
    plan = {"title": "x", "source": {"filename": "s.mp4"},
            "items": [{"index": 1, "source_start": 0, "source_end": 1,
                       "timeline_start": 0, "timeline_end": 1}]}
    assert isinstance(interchange.edl(plan), str)
    assert "" not in interchange.edl(plan)
