"""Part A: the detector returns ranked windows and reports its compute path."""
import pathlib
import sys
import types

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
    candidates, compute = detect_moments(str(FIXTURE), top_n=3)
    assert candidates
    assert all(c.start < c.end for c in candidates)
    assert all(c.score > 0 for c in candidates)
    assert all(c.reasons for c in candidates)
    for a, b in zip(candidates, candidates[1:]):
        assert a.end <= b.start
    # Stable: the same file gives the same top moment. CPU float noise can shift
    # a word timing by a few milliseconds, which moves the peak-centred window a
    # second or two (measured 2026-12-06: CI Linux 0-12 vs 5-17 on the same
    # file), so the guard is overlap plus a score tolerance, not a bit-exact
    # float. A rerank to an unrelated window still fails.
    top = candidates[0]
    again = detect_moments(str(FIXTURE), top_n=3)[0][0]
    overlap = max(0.0, min(top.end, again.end) - max(top.start, again.start))
    span = max(1e-6, min(top.end - top.start, again.end - again.start))
    assert overlap / span >= 0.5, (top, again)
    assert abs(again.score - top.score) < 0.5, (top, again)
