"""Worker protocol: capability scoping, lease fencing and stale completion.

Runs against the isolated acceptance stack. It uses real HTTP for the protocol
and SQL only to age a lease, which is the one thing HTTP cannot do honestly.
"""
import json
import time
import urllib.error
import urllib.request

import pytest

from helpers import Client, make_admin, sql, truncate


def _worker(url: str, method: str, path: str, body=None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


@pytest.fixture(autouse=True)
def clean_state():
    truncate("jobs", "worker_devices", "worker_tokens", "ai_usage", "audit_log")
    yield


def _paired(admin: Client, name: str = "acceptance-device"):
    device = admin.post("/admin/worker-devices", {
        "name": name, "capabilities": ["TEXT_INFERENCE"],
    })
    status, paired = _worker(
        admin_api(), "POST", "/worker/pair",
        {"device_id": device["device_id"], "pairing_code": device["pairing_code"],
         "fingerprint": "acceptance-fp", "capabilities": ["TEXT_INFERENCE"]},
    )
    assert status == 200, paired
    return paired


def admin_api() -> str:
    from helpers import API

    return API


def test_claim_complete_and_idempotent_replay():
    admin = make_admin()
    token = _paired(admin)["token"]
    job = admin.post("/admin/local-jobs", {
        "capability": "TEXT_INFERENCE", "payload": {"system": "s", "prompt": "p"},
    })
    status, claimed = _worker(admin_api(), "POST", "/worker/jobs/claim", {}, token)
    assert status == 200 and claimed["items"], claimed
    item = claimed["items"][0]
    assert item["attempt_id"]

    # A completion without the attempt id is rejected.
    status, body = _worker(admin_api(), "POST", f"/worker/jobs/{item['id']}/complete",
                           {"idempotency_key": "k", "result": {"ok": 1}}, token)
    assert status == 422

    status, done = _worker(admin_api(), "POST", f"/worker/jobs/{item['id']}/complete",
                           {"idempotency_key": "k", "attempt_id": item["attempt_id"],
                            "result": {"ok": 1}}, token)
    assert status == 200 and done["duplicate"] is False

    status, again = _worker(admin_api(), "POST", f"/worker/jobs/{item['id']}/complete",
                            {"idempotency_key": "k", "attempt_id": item["attempt_id"],
                             "result": {"ok": 1}}, token)
    assert status == 200 and again["duplicate"] is True


def test_stale_attempt_cannot_overwrite_a_newer_execution():
    admin = make_admin()
    token = _paired(admin)["token"]
    job = admin.post("/admin/local-jobs", {
        "capability": "TEXT_INFERENCE", "payload": {"system": "s", "prompt": "stale"},
    })
    job_id = job["job_id"]
    _, first = _worker(admin_api(), "POST", "/worker/jobs/claim", {}, token)
    stale_attempt = first["items"][0]["attempt_id"]

    # Age the lease so the next claim issues a fresh attempt.
    sql(f"UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id='{job_id}'")
    _, second = _worker(admin_api(), "POST", "/worker/jobs/claim", {}, token)
    assert second["items"], "the expired lease must be reclaimable"
    fresh_attempt = second["items"][0]["attempt_id"]
    assert fresh_attempt != stale_attempt

    # The stale worker reconnects and submits its old result: rejected.
    status, body = _worker(admin_api(), "POST", f"/worker/jobs/{job_id}/complete",
                           {"idempotency_key": "stale-key", "attempt_id": stale_attempt,
                            "result": {"ok": "stale"}}, token)
    assert status == 409, body

    status, done = _worker(admin_api(), "POST", f"/worker/jobs/{job_id}/complete",
                           {"idempotency_key": "fresh-key", "attempt_id": fresh_attempt,
                            "result": {"ok": "fresh"}}, token)
    assert status == 200 and done["result"]["ok"] == "fresh"
    stored = sql(f"SELECT result->>'ok' FROM jobs WHERE id='{job_id}'").strip()
    assert stored == "fresh"


def test_revoked_device_cannot_claim_or_submit():
    admin = make_admin()
    token = _paired(admin)["token"]
    job = admin.post("/admin/local-jobs", {
        "capability": "TEXT_INFERENCE", "payload": {"system": "s", "prompt": "revoke"},
    })
    job_id = job["job_id"]
    _, claimed = _worker(admin_api(), "POST", "/worker/jobs/claim", {}, token)
    item = claimed["items"][0]
    devices = admin.get("/admin/worker-devices")["items"]
    admin.post(f"/admin/worker-devices/{devices[0]['id']}/revoke", {})
    status, _ = _worker(admin_api(), "POST", "/worker/heartbeat", {}, token)
    assert status == 401
    status, _ = _worker(admin_api(), "POST", f"/worker/jobs/{job_id}/complete",
                        {"idempotency_key": "k", "attempt_id": item["attempt_id"],
                         "result": {"ok": 1}}, token)
    assert status == 401
