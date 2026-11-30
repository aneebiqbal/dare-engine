"""Voice-model downloads must be pinned and cryptographically verified."""
import hashlib
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))

from worker_app import voice  # noqa: E402


def _install_fake(monkeypatch, payload: bytes, recorded: dict):
    def fake(url, dest):
        recorded["url"] = url
        pathlib.Path(dest).write_bytes(payload)
    monkeypatch.setattr(voice.urllib.request, "urlretrieve", fake)


def test_download_verifies_sha_and_uses_pinned_revision(monkeypatch, tmp_path):
    payload = b"onnx-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(voice, "VOICES", {
        "fixture-voice": ("en/en_US/fixture/medium",
                          {"fixture-voice.onnx": digest}),
    })
    recorded: dict = {}
    _install_fake(monkeypatch, payload, recorded)
    written = voice.download("fixture-voice", str(tmp_path))
    assert pathlib.Path(written[0]).read_bytes() == payload
    assert voice.REVISION in recorded["url"]
    assert not list(tmp_path.glob("*.part"))


def test_tampered_download_is_rejected_and_leaves_no_model(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "VOICES", {
        "fixture-voice": ("en/en_US/fixture/medium",
                          {"fixture-voice.onnx": "0" * 64}),
    })
    _install_fake(monkeypatch, b"tampered", {})
    with pytest.raises(RuntimeError):
        voice.download("fixture-voice", str(tmp_path))
    assert not (tmp_path / "fixture-voice.onnx").exists()
    assert not list(tmp_path.glob("*.part"))


def test_unpinned_voice_is_refused(monkeypatch, tmp_path):
    _install_fake(monkeypatch, b"x", {})
    with pytest.raises(ValueError):
        voice.download("some-new-voice", str(tmp_path))
