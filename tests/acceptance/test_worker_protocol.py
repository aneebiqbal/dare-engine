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


# --- self-service pairing (real SQL for the owner-scoped endpoints) ----------

def _self_paired(client: Client, fingerprint: str, name: str = "My Mac"):
    ticket = client.post("/me/worker-devices", {"name": name})
    status, paired = _worker(admin_api(), "POST", "/worker/connect", {
        "code": ticket["pairing_code"], "fingerprint": fingerprint,
        "capabilities": ["TEXT_INFERENCE", "VIDEO_RENDER"],
    })
    assert status == 200, paired
    return ticket, paired


def test_creator_connects_with_one_code_and_devices_stay_private():
    from helpers import create_user_with_invite

    admin = make_admin()
    alice = create_user_with_invite(admin, "alice@example.com", name="Alice")
    bob = create_user_with_invite(admin, "bob@example.com", name="Bob")
    ticket, paired = _self_paired(alice, "alice-fp")
    assert "connect --api" in ticket["command"] and ticket["pairing_code"] in ticket["command"]
    assert paired["capabilities"] == ["TEXT_INFERENCE"]
    # Single use.
    status, _ = _worker(admin_api(), "POST", "/worker/connect", {
        "code": ticket["pairing_code"], "fingerprint": "other-fp",
        "capabilities": ["TEXT_INFERENCE"]})
    assert status == 403
    # Only a hash of the code was ever stored.
    assert ticket["pairing_code"] not in sql("SELECT coalesce(pairing_code,'') || "
                                             "coalesce(connect_code_hash,'') FROM worker_devices")
    status, _ = _worker(admin_api(), "POST", "/worker/heartbeat", {}, paired["token"])
    assert status == 200
    mine = alice.get("/me/worker-devices")["items"]
    assert [d["name"] for d in mine] == ["My Mac"] and mine[0]["online"] is True
    assert bob.get("/me/worker-devices")["items"] == []
    with pytest.raises(Exception):
        bob.post(f"/me/worker-devices/{paired['device_id']}/revoke", {})
    with pytest.raises(Exception):
        bob.post(f"/me/worker-devices/{paired['device_id']}/share", {"shared": True})

    # Bob's job is invisible to Alice's private device ...
    bob_id = sql("SELECT id FROM users WHERE email = 'bob@example.com'").strip()
    admin.post("/admin/local-jobs", {
        "capability": "TEXT_INFERENCE", "user_id": bob_id,
        "payload": {"system": "s", "prompt": "p"}})
    status, claimed = _worker(admin_api(), "POST", "/worker/jobs/claim", {}, paired["token"])
    assert status == 200 and claimed["items"] == []
    # Sharing serves ONE organization (migration 0072). Shared with Alice's
    # personal organization, Bob's job is still not hers to run ...
    alice.post(f"/me/worker-devices/{paired['device_id']}/share", {"shared": True})
    status, claimed = _worker(admin_api(), "POST", "/worker/jobs/claim", {}, paired["token"])
    assert status == 200 and claimed["items"] == []
    # ... until Bob joins Alice's team organization (by consent: an invite to
    # his verified address) and the device is shared with that team.
    team = alice.post("/me/organizations", {"name": "Alice team"})["id"]
    invite = alice.post(f"/organizations/{team}/invites", {"email": "bob@example.com"})
    admin.post(f"/admin/users/{bob_id}/verify-email", {})
    bob.post("/organizations/invites/accept", {"token": invite["url"].split("invite=", 1)[1]})
    alice.post(f"/me/worker-devices/{paired['device_id']}/share",
               {"shared": True, "organization_id": team})
    status, claimed = _worker(admin_api(), "POST", "/worker/jobs/claim", {}, paired["token"])
    assert status == 200 and len(claimed["items"]) == 1
    job = claimed["items"][0]
    status, done = _worker(admin_api(), "POST", f"/worker/jobs/{job['id']}/complete", {
        "idempotency_key": "k", "attempt_id": job["attempt_id"],
        "result": {"output": "{}", "model": "m"}}, paired["token"])
    assert status == 200 and done["status"] == "done"
    assert sql(f"SELECT user_id FROM jobs WHERE id = '{job['id']}'").strip() == bob_id

    alice.post(f"/me/worker-devices/{paired['device_id']}/revoke", {})
    status, _ = _worker(admin_api(), "POST", "/worker/heartbeat", {}, paired["token"])
    assert status == 401
