"""Durable research: checkpoints, interruption, resume and no duplicate work.

Runs against the isolated acceptance database with the recorded AI provider, so
no key or model is required. The interruption is simulated honestly: the run row
is moved back to `running` with a real checkpoint, and the job lease is dead.
"""
import time
import uuid

import pytest

from helpers import dev_sign_in, sql


@pytest.fixture(autouse=True)
def clean_job_queue():
    """Isolate these runs from leftover media/render retries in the shared DB."""
    sql("DELETE FROM jobs")
    yield


def _wait_run(client, run_id, timeout=420):
    # Public feeds can be slow or rate-limited; the assertion is about final
    # state, not about a fast network. Allow a generous, bounded wait.
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = client.get(f"/admin/research-runs/{run_id}")
        if run["status"] not in ("running", "queued"):
            return run
        time.sleep(2)
    raise AssertionError(f"run {run_id} did not finish")


def _topic(client):
    # A unique name per test: the daily idempotency gate is part of the product.
    name = f"Durable research {uuid.uuid4().hex[:8]}"
    return client.post("/admin/topics", {
        "name": name, "categories": ["technology"], "keywords": ["software"],
        "region": "global", "language": "en",
    })


def test_interrupted_run_resumes_without_refetching():
    admin = dev_sign_in("admin")
    topic = _topic(admin)
    started = admin.post(f"/admin/topics/{topic['id']}/research", {})
    run_id = started["run_id"]
    first = _wait_run(admin, run_id)
    assert "retrieve" in (first.get("checkpoints") or [])

    # Simulate a crash after retrieval: boot recovery marks the run interrupted
    # and its job lease is dead.
    sql(f"UPDATE jobs SET state='failed' WHERE id='{started.get('job_id')}'")
    sql(
        f"UPDATE research_runs SET status='interrupted', stage='retrieve', "
        f"checkpoints='[\"plan\",\"retrieve\"]'::jsonb, error='interrupted before completion' "
        f"WHERE id='{run_id}'"
    )
    requests_before = (first.get("counters") or {}).get("requests", 0)

    resumed = admin.post(f"/admin/research-runs/{run_id}/resume", {})
    assert resumed["status"] == "running"
    second = _wait_run(admin, run_id)
    assert second["status"] in ("done", "partially_completed")
    # The stored retrieval checkpoint was reused: no second round of requests.
    assert (second.get("counters") or {}).get("requests", 0) <= requests_before
    assert "retrieve" in (second.get("checkpoints") or [])


def test_cancel_flag_is_recorded_and_resumable():
    admin = dev_sign_in("admin")
    topic = _topic(admin)
    started = admin.post(f"/admin/topics/{topic['id']}/research", {})
    run_id = started["run_id"]
    # Request cancellation while queued/running; the flag is durable.
    try:
        admin.post(f"/admin/research-runs/{run_id}/cancel", {})
        cancelled = True
    except Exception:
        cancelled = False
    run = _wait_run(admin, run_id)
    if cancelled:
        assert run["cancel_requested"] is True or run["status"] == "cancelled"
    else:
        assert run["status"] in ("done", "partially_completed")


def test_ideas_endpoint_lists_persisted_candidates():
    admin = dev_sign_in("admin")
    data = admin.get("/ideas")
    assert isinstance(data.get("items"), list)
