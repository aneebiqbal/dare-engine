"""Maintenance must survive a disabled autonomy switch.

`RESEARCH_ENABLED` is the owner's "no new autonomous missions" switch. It used to
gate `research.start_scheduler()` and `research_worker.start()` whole, so turning
it off also stopped stale-lease reaping, checkpoint recovery, device-stop resume,
job reconciliation, interrupted package recovery — and script claiming. A
creator's own script deliverables depend on the script pool, so the switch now
gates new research/audit missions only; the script pool and the reaper stay up.
"""
from __future__ import annotations

import pathlib
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import research, research_worker  # noqa: E402


class _Thread:
    def __init__(self, target=None, args=(), name=None, daemon=None, **kwargs):
        self.target, self.args, self.name = target, args, name
        self.daemon = daemon

    def start(self):
        pass

    def join(self, timeout=None):
        pass


class _Recorder:
    """Stands in for ``threading.Thread`` and records what would be started."""

    def __init__(self):
        self.names: list[str] = []

    def __call__(self, *args, **kwargs):
        thread = _Thread(*args, **kwargs)
        self.names.append(thread.name)
        return thread


def _started(monkeypatch, func, *args, **kwargs):
    recorder = _Recorder()
    monkeypatch.setattr(threading, "Thread", recorder)
    func(*args, **kwargs)
    return recorder.names


def test_the_minute_sweep_runs_while_autonomy_is_off(monkeypatch):
    names = _started(monkeypatch, research.start_scheduler, autonomous=False)
    assert "research-sweeper" in names
    assert "research-scheduler" not in names


def test_autonomy_on_also_starts_the_daily_mission_loop(monkeypatch):
    names = _started(monkeypatch, research.start_scheduler, autonomous=True)
    assert "research-sweeper" in names
    assert "research-scheduler" in names


def test_script_claiming_and_the_reaper_run_while_autonomy_is_off(monkeypatch):
    monkeypatch.setattr(research_worker, "_started", False)
    names = _started(monkeypatch, research_worker.start, autonomous=False)
    assert "research-reaper" in names
    assert any(n == "research-worker-script-0" for n in names)
    assert not any(n and n.startswith("research-worker-research-") for n in names)
    assert not any(n and n.startswith("research-worker-audit-") for n in names)


def test_autonomy_on_also_starts_the_claiming_loops(monkeypatch):
    monkeypatch.setattr(research_worker, "_started", False)
    names = _started(monkeypatch, research_worker.start, autonomous=True)
    assert "research-reaper" in names
    assert any(n and n.startswith("research-worker-") for n in names)
