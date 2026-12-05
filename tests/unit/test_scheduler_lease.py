"""One scheduler per deployment, and a stale worker cannot take another's jobs.

The measured failure: two API processes shared a database and both derived the
same database-backed ``deployment_id``, so the stale one claimed and executed
the other's enqueued jobs. These tests pin the lease and the namespace fence.
"""
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import db, research_worker, scheduler_lease  # noqa: E402


def _clear_lease():
    """The lease row is global; tests must not inherit a previous run's."""
    db.write_one("DELETE FROM global_settings WHERE key = %s",
                 (scheduler_lease.KEY,))


def test_two_schedulers_one_lease_winner():
    _clear_lease()
    a = "dep-a:1-aaaa"
    b = "dep-b:2-bbbb"
    assert scheduler_lease.acquire(a, seconds=60) is True
    assert scheduler_lease.acquire(b, seconds=60) is False
    assert scheduler_lease.holder()["identity"] == a
    # the holder renews; a rival still cannot take it
    assert scheduler_lease.acquire(a, seconds=60) is True
    assert scheduler_lease.acquire(b, seconds=60) is False
    scheduler_lease.release(a)
    assert scheduler_lease.holder() is None
    assert scheduler_lease.acquire(b, seconds=60) is True
    scheduler_lease.release(b)


def test_an_expired_lease_can_be_taken():
    _clear_lease()
    a = "dep-a:1-aaaa"
    b = "dep-b:2-bbbb"
    assert scheduler_lease.acquire(a, seconds=-1) is True
    assert scheduler_lease.holder() is None
    assert scheduler_lease.acquire(b, seconds=60) is True
    scheduler_lease.release(b)


def test_identity_is_per_process_not_per_deployment():
    # The deployment part is shared by replicas; the process part is not.
    first = scheduler_lease.process_identity("dep-x")
    assert first.startswith("dep-x:")
    assert first == scheduler_lease.process_identity("dep-x")
    assert scheduler_lease.process_identity("dep-y") != first


def test_a_job_from_another_deployment_is_not_owned():
    mine = research_worker.deployment_id()
    body = research_worker.stamp({"topic_id": "t"})
    assert body["deployment_id"] == mine
    assert research_worker.owns(body) is True
    stale = {**body, "deployment_id": "development-deadbeef"}
    assert research_worker.owns(stale) is False


def test_a_stale_contract_is_not_owned():
    body = research_worker.stamp({"topic_id": "t"})
    assert research_worker.owns({**body, "contract": "v0"}) is False


def test_dev_stack_gives_every_stack_its_own_identity():
    """Two stacks on one database must not share a job namespace.

    Without an explicit id both derive `development-<db hash>`, which is how the
    :8010 worktree process came to execute :8012's jobs.
    """
    text = (ROOT / "scripts" / "dev_stack.sh").read_text()
    assert "DEPLOYMENT_ID=" in text
    assert "DEV_DEPLOYMENT_ID" in text


def test_doctor_flags_a_production_namespace_in_a_dev_environment(monkeypatch):
    """The measured interference: `.env` carried a production DEPLOYMENT_ID, so
    every dev stack shared one job namespace."""
    from app import doctor
    from app.config import settings

    monkeypatch.setattr(settings, "deployment_id", "production-6d20f83f")
    monkeypatch.setattr(settings, "app_env", "development")
    checks = doctor.run_checks()
    entry = next(c for c in checks if c["name"] == "deployment id")
    assert entry["ok"] is False
    assert "shares one job namespace" in entry["detail"]


def test_doctor_accepts_a_dev_stack_identity(monkeypatch):
    from app import doctor
    from app.config import settings

    monkeypatch.setattr(settings, "deployment_id", "dev-8013-clipdesk_ctx")
    monkeypatch.setattr(settings, "app_env", "development")
    entry = next(c for c in doctor.run_checks() if c["name"].startswith("deployment id"))
    assert entry["ok"] is True
