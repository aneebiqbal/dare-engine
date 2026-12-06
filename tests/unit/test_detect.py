"""Part A: the detector returns ranked windows and reports its compute path."""
import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))

from clip.detect import (  # noqa: E402
    _frame_stats,
    _marker_seconds,
    _strike,
    detect_compute_path,
    detect_moments,
)
from clip.transcribe import Word, whisper_compute  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "standin_speech_45s.mp4"


def test_compute_path_is_explicit():
    cp = detect_compute_path()
    assert cp.whisper_device in ("cpu", "cuda", "mlx")
    assert cp.whisper_compute_type
    assert cp.encoder


def test_whisper_compute_uses_cuda_when_a_gpu_is_present(monkeypatch):
    from worker_app.config import settings

    monkeypatch.setattr(settings, "whisper_device", "cpu")
    monkeypatch.setattr(settings, "whisper_compute_type", "int8")
    fake = types.SimpleNamespace(get_cuda_device_count=lambda: 1)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    assert whisper_compute() == ("cuda", "float16")


def test_whisper_compute_falls_back_to_cpu_int8(monkeypatch):
    from worker_app.config import settings

    monkeypatch.setattr(settings, "whisper_device", "cpu")
    monkeypatch.setattr(settings, "whisper_compute_type", "int8")
    fake = types.SimpleNamespace(get_cuda_device_count=lambda: 0)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    assert whisper_compute() == ("cpu", "int8")


def test_compute_path_agrees_with_the_whisper_path(monkeypatch):
    from worker_app.config import settings

    monkeypatch.setattr(settings, "whisper_device", "cpu")
    monkeypatch.setattr(settings, "whisper_compute_type", "int8")
    fake = types.SimpleNamespace(get_cuda_device_count=lambda: 1)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    # Before any transcription: an earlier test that really transcribed leaves
    # the path it ran on in `_last_compute`, which would otherwise win.
    import clip.transcribe as transcribe_mod
    monkeypatch.setattr(transcribe_mod, "_last_compute", None)
    cp = detect_compute_path()
    assert (cp.whisper_device, cp.whisper_compute_type) == whisper_compute()


def test_strike_rejects_dark_and_blown_out_frames():
    assert _strike(5, 30) == 0.0       # too dark
    assert _strike(250, 30) == 0.0     # blown out
    assert 0.0 < _strike(120, 40) <= 1.0  # visible and contrasty


def test_frame_stats_are_per_second():
    frames = _frame_stats(str(FIXTURE))
    assert len(frames) >= 40
    assert all(0.0 <= mean <= 255.0 for mean, _ in frames)


def test_marker_seconds():
    words = [
        Word(0.0, 0.5, "oh"),
        Word(0.5, 1.0, "my"),
        Word(1.0, 1.5, "god"),
        Word(2.0, 2.5, "wow"),
    ]
    assert _marker_seconds(words) == {0, 2}


def test_detect_moments_returns_ranked_non_overlapping_windows():
    # Transcribes the fixture for real: needs the optional faster-whisper runtime.
    pytest.importorskip("faster_whisper")
    candidates, compute = detect_moments(str(FIXTURE), top_n=3)
    assert candidates
    assert all(c.start < c.end for c in candidates)
    assert all(c.score > 0 for c in candidates)
    assert all(c.reasons for c in candidates)
    for a, b in zip(candidates, candidates[1:]):
        assert a.end <= b.start
    # No cross-run score comparison: the transcript comes from CPU float
    # inference, and CI Linux has produced a different word alignment than the
    # Mac (measured 2026-12-06: the same file gave 0 words vs 12 words in the
    # top window, a whole-point score shift). That is an inference-stability
    # property of the runtime, not of the detector's ranking, so it is not
    # asserted here; the structural contract above is.
    assert candidates[0].end - candidates[0].start > 0
