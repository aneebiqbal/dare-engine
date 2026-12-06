"""One autonomous research mission per deployment on a single-device setup."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import research_worker  # noqa: E402

ALL = [research_worker.KIND_TOPIC, research_worker.KIND_DEEPEN,
       research_worker.KIND_SCRIPT]


def test_a_second_autonomous_mission_is_not_claimed(monkeypatch):
    """Six concurrent runs each burned their budget queued and produced no
    ideas (measured 2026-12-06); the second mission must wait durably."""
    monkeypatch.setattr(research_worker, "deployment_id", lambda: "dep")
    monkeypatch.setattr(research_worker, "JOB_CONTRACT_VERSION", 2, raising=False)

    class _DB:
        @staticmethod
        def read(sql, params):
            return [(1,)]  # an autonomous mission is already running

    import app as app_pkg
    monkeypatch.setattr(app_pkg, "db", _DB, raising=False)
    monkeypatch.setattr("app.db", _DB, raising=False)

    allowed = research_worker._without_active_autonomous("dep", "2", list(ALL))
    assert research_worker.KIND_TOPIC not in allowed
    assert research_worker.KIND_DEEPEN not in allowed
    # A creator-requested script still runs; it is not an autonomous mission.
    assert research_worker.KIND_SCRIPT in allowed


def test_with_no_active_mission_every_kind_is_claimable(monkeypatch):
    monkeypatch.setattr(research_worker, "deployment_id", lambda: "dep")

    class _DB:
        @staticmethod
        def read(sql, params):
            return []

    monkeypatch.setattr("app.db", _DB, raising=False)
    assert research_worker._without_active_autonomous("dep", "2", list(ALL)) == ALL
