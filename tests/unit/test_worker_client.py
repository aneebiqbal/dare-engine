"""The device client advertises only runtimes that are actually present."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local"))

import worker_client  # noqa: E402


def test_no_runtimes_advertises_nothing(monkeypatch):
    monkeypatch.setattr(worker_client, "_ollama_models", lambda: [])
    monkeypatch.setattr(worker_client, "_reachable", lambda url: False)
    monkeypatch.setattr(worker_client, "_which", lambda name: False)
    monkeypatch.setattr(worker_client, "_whisper_available", lambda: False)
    assert worker_client.detect_capabilities() == []


def test_ollama_without_vision_or_ffmpeg(monkeypatch):
    monkeypatch.setattr(worker_client, "_ollama_models", lambda: ["qwen2.5-coder:14b"])
    monkeypatch.setattr(worker_client, "_reachable", lambda url: False)
    monkeypatch.setattr(worker_client, "_which", lambda name: False)
    monkeypatch.setattr(worker_client, "_whisper_available", lambda: False)
    caps = worker_client.detect_capabilities()
    assert "TEXT_INFERENCE" in caps
    assert "CREATIVE_INFERENCE" in caps
    assert "VISION_INFERENCE" not in caps
    assert "VIDEO_RENDER" not in caps


def test_vision_model_is_detected(monkeypatch):
    monkeypatch.setattr(
        worker_client, "_ollama_models",
        lambda: ["qwen2.5-coder:14b", "qwen2.5vl:7b"],
    )
    monkeypatch.setattr(worker_client, "_reachable", lambda url: False)
    monkeypatch.setattr(worker_client, "_which", lambda name: True)
    monkeypatch.setattr(worker_client, "_whisper_available", lambda: True)
    caps = worker_client.detect_capabilities()
    assert "VISION_INFERENCE" in caps
    assert "TRANSCRIPTION" in caps
    assert "MEDIA_ANALYSIS" in caps
    assert "VIDEO_RENDER" in caps
