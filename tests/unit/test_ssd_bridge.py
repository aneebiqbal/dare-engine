"""SSD bridge containment: only authorized roots, no symlink escape."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local"))

import ssd_bridge  # noqa: E402


@pytest.fixture(autouse=True)
def _no_env_roots(monkeypatch):
    monkeypatch.delenv("SSD_ROOTS", raising=False)


def test_authorized_root_accepts_children(tmp_path, monkeypatch):
    root = tmp_path / "ssd"
    root.mkdir()
    monkeypatch.setattr(ssd_bridge, "MOUNT", root)
    assert ssd_bridge._authorized_root(root / "a.mp4") == root


def test_authorized_root_rejects_outside_paths(tmp_path, monkeypatch):
    root = tmp_path / "ssd"
    root.mkdir()
    monkeypatch.setattr(ssd_bridge, "MOUNT", root)
    assert ssd_bridge._authorized_root(tmp_path / "secret.mp4") is None


def test_symlink_escape_is_rejected(tmp_path, monkeypatch):
    root = tmp_path / "ssd"
    root.mkdir()
    outside = tmp_path / "outside.mp4"
    outside.write_text("x")
    link = root / "link.mp4"
    link.symlink_to(outside)
    monkeypatch.setattr(ssd_bridge, "MOUNT", root)
    assert not ssd_bridge._within(root, link)
    assert ssd_bridge._authorized_root(link) is None


def test_import_refuses_outside_root(tmp_path, monkeypatch):
    root = tmp_path / "ssd"
    root.mkdir()
    outside = tmp_path / "secret.mp4"
    outside.write_text("x")
    monkeypatch.setattr(ssd_bridge, "MOUNT", root)
    with pytest.raises(ValueError):
        ssd_bridge.import_file(str(outside))


def test_scan_filters_by_query_and_drive(tmp_path, monkeypatch):
    root = tmp_path / "ssd"
    root.mkdir()
    (root / "Python talk.mp4").write_text("x")
    (root / "cooking.mp4").write_text("y")
    monkeypatch.setattr(ssd_bridge, "MOUNT", root)
    monkeypatch.setattr(ssd_bridge, "probe", lambda p: {})
    out = ssd_bridge.scan(q="python")
    names = [v["name"] for d in out["drives"] for v in d["videos"]]
    assert names == ["Python talk.mp4"]
