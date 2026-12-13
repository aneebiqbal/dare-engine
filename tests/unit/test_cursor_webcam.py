"""Mission 018.6 cursor/webcam contracts and the camera rectangle evaluator."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import camera, cursor, webcam  # noqa: E402


def test_cursor_block_defaults_and_legacy():
    assert cursor.cursor_block(None) is None
    assert cursor.cursor_block({}) is None
    block = cursor.cursor_block({"visible": False, "size": 2.0, "style": "minimal"})
    assert block["version"] == 1
    assert block["visible"] is False
    assert block["size"] == 2.0
    assert block["click_ripple"] is True
    # A pre-018.6 plan with ``enabled`` and a pixel size keeps working.
    legacy = cursor.cursor_block({"enabled": True, "size": 24})
    assert legacy["visible"] is True
    assert legacy["size"] == pytest.approx(24 / 28.0, abs=0.01)


def test_cursor_block_rejects_bad_values():
    with pytest.raises(cursor.CursorError):
        cursor.cursor_block({"size": 99})
    with pytest.raises(cursor.CursorError):
        cursor.cursor_block({"recording_id": "not-a-uuid"})
    with pytest.raises(cursor.CursorError):
        cursor.cursor_block({"style": "neon"})


def test_telemetry_validation_is_monotone_and_bounded():
    ok = cursor.telemetry_from_payload({
        "source_width": 1280, "source_height": 720,
        "samples": [{"t": 0, "x": 0.1, "y": 0.2}, {"t": 1, "x": 0.3, "y": 0.4}],
        "clicks": [{"t": 1, "x": 0.3, "y": 0.4}],
    })
    assert len(ok["samples"]) == 2
    with pytest.raises(cursor.CursorError):
        cursor.telemetry_from_payload({
            "source_width": 1280, "source_height": 720,
            "samples": [{"t": 2, "x": 0, "y": 0}, {"t": 1, "x": 0, "y": 0}],
            "clicks": [],
        })
    with pytest.raises(cursor.CursorError):
        cursor.telemetry_from_payload({
            "source_width": 1280, "source_height": 720,
            "samples": [{"t": 0, "x": float("nan"), "y": 0}], "clicks": [],
        })


def test_webcam_block_defaults_and_validation():
    block = webcam.webcam_block({
        "recording_id": "19b96ceb-4eba-4b2c-a0b1-7c7971ae379c",
        "source_start": 0, "source_end": 6, "size": 0.24, "shape": "circle",
    })
    assert block["version"] == 1
    assert block["mirror"] is True
    assert block["margin"] == pytest.approx(0.04)
    with pytest.raises(webcam.WebcamError):
        webcam.webcam_block({"source_start": 4, "source_end": 2})
    with pytest.raises(webcam.WebcamError):
        webcam.webcam_block({"shape": "hexagon"})


def test_camera_path_matches_the_export_model():
    """The authoritative evaluator used by overlays must match zoom_filtergraph.

    Off-centre (0.35, 0.40), smoother easing, 1.5 s transition, zoom 2.0.
    """
    regions = [{"id": "z", "start": 0.0, "end": 4.0, "focus_x": 0.35,
                "focus_y": 0.40, "zoom": 2.0}]
    args = (regions, 1280.0, 720.0, 1747, 907, 30, 1.5, "smoother")
    hold = camera.camera_path_at(*args, 2.0)
    assert hold["zoom"] == pytest.approx(2.0, abs=1e-6)
    assert hold["x"] == pytest.approx(0.35, abs=1e-3)
    assert hold["y"] == pytest.approx(0.40, abs=1e-3)
    mid = camera.camera_path_at(*args, 0.6)
    assert mid["zoom"] == pytest.approx(1.31744, abs=1e-3)
    assert mid["x"] == pytest.approx(0.4524, abs=1e-3)
    assert mid["y"] == pytest.approx(0.4683, abs=1e-3)
    # The exit retraces the entry: at 3.3 s the pan is on its way back.
    out = camera.camera_path_at(*args, 3.3)
    assert out["x"] == pytest.approx(0.4343, abs=1e-3)
    assert out["y"] == pytest.approx(0.4562, abs=1e-3)


def test_centered_focus_is_centered_for_every_aspect():
    for aspect, (w, h) in {"16:9": (1747, 907), "9:16": (734, 1574),
                          "1:1": (908, 908)}.items():
        mapped = camera.regions_for_content(
            [{"focus_x": 0.5, "focus_y": 0.5, "zoom": 2.0}], 1280, 720, w, h)
        assert mapped[0]["focus_x"] == pytest.approx(0.5, abs=1e-3), aspect
        assert mapped[0]["focus_y"] == pytest.approx(0.5, abs=1e-3), aspect
