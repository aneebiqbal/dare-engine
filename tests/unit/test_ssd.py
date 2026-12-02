"""The SSD bridge: list/probe a mounted volume, import locally, refuse escapes."""
import os
import pathlib
import shutil
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "local"))

import ssd_bridge  # noqa: E402
from app import ssd  # noqa: E402

FIXTURE = ROOT / "fixtures" / "gameplay_4min.mp4"


def _video(path: pathlib.Path) -> None:
    path.write_bytes(FIXTURE.read_bytes())


def test_lists_and_probes_a_mounted_volume(tmp_path, monkeypatch):
    volume = tmp_path / "TestSSD"
    volume.mkdir()
    _video(volume / "gameplay.mp4")
    monkeypatch.setattr(ssd_bridge, "MOUNT", tmp_path)
    drives = ssd_bridge.drives()
    assert len(drives) == 1
    video = drives[0]["videos"][0]
    assert video["name"] == "gameplay.mp4"
    assert video["width"] == 1280 and video["height"] == 720
    assert video["duration_seconds"] > 200


def test_import_copies_into_the_shared_inbox(tmp_path, monkeypatch):
    source = tmp_path / "drive" / "clip.mp4"
    source.parent.mkdir()
    _video(source)
    monkeypatch.setattr(ssd_bridge, "MOUNT", tmp_path / "drive")
    inbox = tmp_path / "inbox"
    monkeypatch.setattr(ssd_bridge, "INBOX", inbox)
    out = ssd_bridge.import_file(str(source))
    copied = inbox / out["filename"]
    assert copied.exists() and copied.stat().st_size == FIXTURE.stat().st_size
    assert out["name"] == "clip.mp4"


def test_flags_inprogress_files_and_duplicate_fingerprints(tmp_path, monkeypatch):
    volume = tmp_path / "TestSSD"
    volume.mkdir()
    _video(volume / "a.mp4")
    shutil.copy2(volume / "a.mp4", volume / "b.mp4")
    recent = volume / "c.mp4"
    _video(recent)
    os.utime(recent, None)
    monkeypatch.setattr(ssd_bridge, "MOUNT", tmp_path)
    drives = ssd_bridge.drives()
    videos = {v["name"]: v for v in drives[0]["videos"]}
    assert videos["c.mp4"]["incomplete"] is True
    assert videos["a.mp4"]["fingerprint"]
    assert drives[0]["duplicates"], "identical size+mtime files must be reported"


def test_import_refuses_a_path_outside_the_mount(tmp_path, monkeypatch):
    outside = tmp_path / "outside.mp4"
    _video(outside)
    monkeypatch.setattr(ssd_bridge, "MOUNT", tmp_path / "drive")
    with pytest.raises(ValueError):
        ssd_bridge.import_file(str(outside))


def test_import_refuses_a_symlink_that_escapes_the_mount(tmp_path, monkeypatch):
    outside = tmp_path / "secret.mp4"
    _video(outside)
    volume = tmp_path / "drive"
    volume.mkdir()
    (volume / "link.mp4").symlink_to(outside)
    monkeypatch.setattr(ssd_bridge, "MOUNT", volume)
    with pytest.raises(ValueError):
        ssd_bridge.import_file(str(volume / "link.mp4"))


def test_missing_mount_reports_an_error_instead_of_crashing(tmp_path, monkeypatch):
    monkeypatch.setattr(ssd_bridge, "MOUNT", tmp_path / "gone")
    drives = ssd_bridge.drives()
    assert len(drives) == 1 and drives[0]["error"]
    assert drives[0]["videos"] == []


def test_api_reports_a_clear_error_when_the_bridge_is_down(monkeypatch):
    monkeypatch.setattr(ssd.settings, "ssd_bridge_url", "http://localhost:1")
    monkeypatch.setattr(ssd, "current_user", lambda request: {"id": "u", "role": "admin"})
    out = ssd.ssd_drives(None)
    assert out["enabled"] is True
    assert out["error"]
    assert out["how_to"]


def test_inbox_file_refuses_a_bridge_name_that_escapes(tmp_path, monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setattr(ssd.settings, "ssd_inbox_dir", str(tmp_path / "inbox"))
    for bad in ("../secret.mp4", "/etc/passwd", "a/../../b.mp4"):
        with pytest.raises(HTTPException) as exc:
            ssd._inbox_file(bad)
        assert exc.value.status_code == 400
    ok = ssd._inbox_file("clip.mp4")
    assert ok == (tmp_path / "inbox" / "clip.mp4").resolve()
