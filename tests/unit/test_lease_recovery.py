"""A dead worker's leases must not block its pool forever.

Reaping ran only inside a claiming device, so when that device died its jobs
stayed `running`. Measured 2026-12-07: two `lab_invent.v1` leases with heartbeats
16 and 31 minutes old, blocking the lab pool, while the rest of the system was
idle.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence, worker_protocol  # noqa: E402


def test_the_sweep_reaps_every_device_not_just_the_caller(monkeypatch):
    seen = []
    monkeypatch.setattr(worker_protocol, "_reap_expired_leases",
                        lambda device_id=None: seen.append(device_id) or 2)
    assert intelligence.reap_stale_device_leases() == 2
    assert seen == [None]          # no device filter: a dead worker is included


def test_a_failing_reap_never_blocks_the_sweep(monkeypatch):
    def boom(device_id=None):
        raise RuntimeError("db down")

    monkeypatch.setattr(worker_protocol, "_reap_expired_leases", boom)
    assert intelligence.reap_stale_device_leases() == 0
