"""Device storage maintenance: only abandoned/regenerable files are removed."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import runtime_maintenance as rm  # noqa: E402


def test_incomplete_hf_repo_is_found(tmp_path, monkeypatch):
    hub = tmp_path / "hub"
    (hub / "models--acme--broken" / "refs").mkdir(parents=True)
    (hub / "models--acme--broken" / "blobs").mkdir()
    (hub / "models--acme--ok" / "blobs").mkdir(parents=True)
    (hub / "models--acme--ok" / "blobs" / "weights").write_text("x")
    monkeypatch.setattr(rm, "HF_HUB", hub)
    found = rm._incomplete_hf_repos()
    assert [p.name for p in found] == ["models--acme--broken"]


def test_sweep_removes_only_what_it_should(tmp_path, monkeypatch):
    hub = tmp_path / "hub"
    broken = hub / "models--acme--broken"
    (broken / "blobs").mkdir(parents=True)
    monkeypatch.setattr(rm, "HF_HUB", hub)
    monkeypatch.setattr(rm, "ROOT", tmp_path)
    monkeypatch.setattr(rm, "LOG_DIR", tmp_path / "logs")
    report = rm.sweep(apply=False, render_age=7, log_age=30)
    assert report["mode"] == "dry-run" and broken.exists()
    report = rm.sweep(apply=True, render_age=7, log_age=30)
    assert not broken.exists()
    assert str(broken) in report["removed"] and report["reclaimed_bytes"] >= 0
