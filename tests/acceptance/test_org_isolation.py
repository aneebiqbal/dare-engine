"""Tenant isolation, entitlements, billing, email tokens and sessions over real
HTTP against an isolated stack (never the shared database).

Run against a throwaway database, e.g.:

    DATABASE_URL_DIRECT=postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_cf_stack \
    CLIPDESK_API_URL=http://127.0.0.1:18300 \
    BILLING_WEBHOOK_SECRET=<same test value the API was started with> \
    .venv/bin/python -m pytest tests/acceptance/test_org_isolation.py -v

The API must run with DEV_AUTH_ENABLED=true (the dev outbox viewer is how the
test reads verification and reset links; nothing is delivered).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import pytest

from helpers import API, Client, make_admin, sql

pytestmark = pytest.mark.skipif(
    "neon.tech" in (os.environ.get("DATABASE_URL_DIRECT") or os.environ.get("DATABASE_URL") or ""),
    reason="isolation tests write users and jobs; run them on a throwaway database",
)

PASSWORD = "isolation-password-123"


def status(call) -> int:
    try:
        call()
    except urllib.error.HTTPError as exc:
        return exc.code
    return 200


def user_id(email: str) -> str:
    return sql(f"select id from users where lower(email) = lower('{email}')").strip()


def outbox_link(email: str, marker: str) -> str:
    """The newest link containing ``marker`` in the dev outbox for ``email``."""
    q = urllib.parse.quote(email)
    with urllib.request.urlopen(f"{API}/auth/dev/outbox?email={q}", timeout=30) as resp:
        items = json.loads(resp.read())["items"]
    for item in items:
        for word in item["body"].split():
            if marker in word:
                return word
    raise AssertionError(f"no {marker} link for {email}")


def token_of(link: str) -> str:
    return urllib.parse.parse_qs(urllib.parse.urlparse(link).query)[
        "token" if "token=" in link else "invite"][0]


def new_user(admin: Client, tag: str, role: str = "creator") -> tuple[Client, str, str]:
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    admin.post("/admin/users", {"email": email, "password": PASSWORD,
                                "display_name": tag.title(), "role": role})
    client = Client()
    client.post("/auth/sign-in", {"email": email, "password": PASSWORD})
    return client, email, user_id(email)


def pair_device(client: Client, fingerprint: str) -> tuple[str, str]:
    ticket = client.post("/me/worker-devices", {"name": fingerprint})
    req = urllib.request.Request(
        f"{API}/worker/connect", method="POST",
        data=json.dumps({"code": ticket["pairing_code"], "fingerprint": fingerprint,
                         "capabilities": ["TEXT_INFERENCE"]}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        out = json.loads(resp.read())
    return out["device_id"], out["token"]


def claim(token: str) -> list[str]:
    req = urllib.request.Request(
        f"{API}/worker/jobs/claim", method="POST", data=b'{"limit": 1}',
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return [j["id"] for j in json.loads(resp.read())["items"]]


def queue_job(owner: str | None) -> str:
    job_id = str(uuid.uuid4())
    owner_sql = f"'{owner}'" if owner else "NULL"
    sql("INSERT INTO jobs (id, kind, capability, payload, user_id, state, available_at, "
        f"idempotency_key) VALUES ('{job_id}', 'TEXT_INFERENCE', 'TEXT_INFERENCE', "
        f"'{{}}'::jsonb, {owner_sql}, 'queued', now(), 'iso-{job_id}')")
    return job_id


def finish(job_id: str) -> None:
    sql(f"UPDATE jobs SET state = 'done', lease_expires_at = NULL WHERE id = '{job_id}'")


@pytest.fixture(scope="module")
def world():
    admin = make_admin(f"iso-admin-{uuid.uuid4().hex[:6]}@example.com")
    a, a_email, a_id = new_user(admin, "alice")
    b, b_email, b_id = new_user(admin, "bob")
    c, c_email, c_id = new_user(admin, "carol")
    # Nothing is queued for anyone else while these run.
    sql("UPDATE jobs SET state = 'failed' WHERE state IN ('queued', 'running')")
    return {"admin": admin, "a": a, "b": b, "c": c, "a_email": a_email,
            "b_email": b_email, "c_email": c_email, "a_id": a_id, "b_id": b_id, "c_id": c_id}


def test_every_account_starts_in_its_own_personal_organization(world):
    for who in ("a", "b", "c"):
        items = world[who].get("/me/organizations")["items"]
        assert len(items) == 1 and items[0]["personal"] and items[0]["role"] == "owner"
        assert items[0]["active"]
    ids = {world[w].get("/me/organizations")["items"][0]["id"] for w in ("a", "b", "c")}
    assert len(ids) == 3


def test_membership_is_by_consent_and_org_roles_stay_inside_the_org(world):
    a, b, c = world["a"], world["b"], world["c"]
    team = a.post("/me/organizations", {"name": "Team Alice"})["id"]
    world["team"] = team
    # Carol is not a member: the organization does not exist for her.
    assert status(lambda: c.get(f"/organizations/{team}")) == 404
    assert status(lambda: c.post(f"/organizations/{team}/invites",
                                 {"email": world["c_email"]})) == 404
    # A member cannot invite; Carol cannot accept Bob's invite.
    invite = a.post(f"/organizations/{team}/invites", {"email": world["b_email"]})
    token = token_of(invite["url"])
    assert status(lambda: c.post("/organizations/invites/accept", {"token": token})) == 400
    # Bob's address is verified (admin-created accounts start unverified; use
    # the real verification flow through the dev outbox).
    assert b.get("/auth/verification")["verified"] is False
    assert status(lambda: b.post("/organizations/invites/accept", {"token": token})) == 403
    b.post("/auth/verify-email/request", {})
    verify = token_of(outbox_link(world["b_email"], "/verify?token="))
    Client().post("/auth/verify-email/confirm", {"token": verify})
    assert status(lambda: Client().post("/auth/verify-email/confirm", {"token": verify})) == 400
    assert b.get("/auth/verification")["verified"] is True
    assert b.post("/organizations/invites/accept", {"token": token})["role"] == "member"
    assert status(lambda: b.post("/organizations/invites/accept", {"token": token})) == 400
    assert status(lambda: b.post(f"/organizations/{team}/invites",
                                 {"email": world["c_email"]})) == 403
    members = {m["user_id"]: m["role"] for m in a.get(f"/organizations/{team}")["members"]}
    assert members == {world["a_id"]: "owner", world["b_id"]: "member"}
    # Bob cannot administer Alice's personal org, or remove Alice.
    a_personal = next(o["id"] for o in a.get("/me/organizations")["items"] if o["personal"])
    assert status(lambda: b.get(f"/organizations/{a_personal}")) == 404
    assert status(lambda: b.call("DELETE", f"/organizations/{team}/members/{world['a_id']}")) == 403


def test_a_shared_device_claims_only_its_organizations_jobs(world):
    a, b, c, team = world["a"], world["b"], world["c"], world["team"]
    a.post(f"/me/organizations/{team}/activate", {})
    device, token = pair_device(a, f"iso-mac-{uuid.uuid4().hex[:6]}")
    world["a_device"] = device
    # Carol cannot share Alice's device; Bob (member) cannot share into the team.
    assert status(lambda: c.post(f"/me/worker-devices/{device}/share", {"shared": True})) == 404
    b_device, _ = pair_device(b, f"iso-bob-{uuid.uuid4().hex[:6]}")
    assert status(lambda: b.post(f"/me/worker-devices/{b_device}/share",
                                 {"shared": True, "organization_id": team})) == 403
    shared = a.post(f"/me/worker-devices/{device}/share", {"shared": True})
    assert shared["organization_id"] == team

    carol_job = queue_job(world["c_id"])
    orphan_job = queue_job(None)
    bob_job = queue_job(world["b_id"])
    assert claim(token) == [bob_job]           # teammate: yes
    finish(bob_job)
    assert claim(token) == []                  # other tenant / account-less: never
    # Bob leaves the team: his next job is private to him again.
    b.call("DELETE", f"/organizations/{team}/members/{world['b_id']}")
    bob_job2 = queue_job(world["b_id"])
    assert claim(token) == []
    for job in (carol_job, orphan_job, bob_job2):
        finish(job)


def test_platform_admin_is_global_but_org_admin_is_not(world):
    admin, a, c, team = world["admin"], world["a"], world["c"], world["team"]
    assert admin.get(f"/organizations/{team}")["id"] == team
    assert any(o["id"] == team for o in admin.get("/admin/organizations")["items"])
    assert status(lambda: a.get("/admin/organizations")) == 403
    assert status(lambda: c.get("/admin/worker-devices")) == 403
    assert status(lambda: a.post("/admin/billing/test-transition",
                                 {"organization_id": team, "status": "active"})) == 403


def test_directors_see_and_assign_only_inside_their_organizations(world):
    admin = world["admin"]
    director, d_email, d_id = new_user(admin, "dina", role="director")
    outsider, o_email, o_id = new_user(admin, "omar")
    team_members = {m["id"] for m in director.get("/director/team")["items"]}
    assert world["c_id"] not in team_members and o_id not in team_members
    idea_id = str(uuid.uuid4())
    sql("insert into video_ideas (id, topic_id, fingerprint, title, angle, audience, why_now, "
        "hook, promise, status, current_version, owner_id, script) values "
        f"('{idea_id}', null, 'iso-{idea_id}', 'Other tenant', 'a', 'a', 'w', 'h', 'p', "
        f"'approved', 1, '{o_id}', '{{}}'::jsonb)")
    assert status(lambda: director.post(f"/ideas/{idea_id}/assign",
                                        {"assignee_id": o_id})) == 404
    today = director.get("/director/today")
    assert idea_id not in json.dumps(today)


def test_plan_entitlements_are_enforced_server_side(world):
    admin, a, team = world["admin"], world["a"], world["team"]
    assert a.get("/me/entitlements")["source"] in ("settings", "default_plan")
    out = admin.post("/admin/billing/test-transition",
                     {"organization_id": team, "status": "active", "plan": "free"})
    assert out["status"] == "active" and out["plan"] == "free"
    ent = a.get("/me/entitlements")
    assert ent["plan"] == "free" and ent["limits"]["devices"]["limit"] == 1
    assert ent["limits"]["devices"]["used"] == 1
    # The free plan allows one computer: Alice already has one.
    assert status(lambda: a.post("/me/worker-devices", {"name": "second"})) == 403
    # Illegal lifecycle move is refused; canceled falls back to free limits.
    assert status(lambda: admin.post("/admin/billing/test-transition",
                                     {"organization_id": team, "status": "trialing"})) == 409
    admin.post("/admin/billing/test-transition",
               {"organization_id": team, "status": "active", "plan": "team"})
    assert a.get("/me/entitlements")["limits"]["devices"]["limit"] == 10
    admin.post("/admin/billing/test-transition", {"organization_id": team, "status": "canceled"})
    assert a.get("/me/entitlements")["limits"]["devices"]["limit"] == 1


def test_billing_webhook_needs_a_valid_signature_and_test_mode(world):
    import hashlib
    import hmac

    secret = os.environ.get("BILLING_WEBHOOK_SECRET")
    if not secret:
        pytest.skip("BILLING_WEBHOOK_SECRET not given to this test run")
    team = world["team"]

    def post(event: dict, sig: str | None = None) -> tuple[int, dict]:
        body = json.dumps(event).encode()
        if sig is None:
            t = int(time.time())
            mac = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
            sig = f"t={t},v1={mac}"
        req = urllib.request.Request(f"{API}/hooks/billing/webhook", data=body, method="POST",
                                     headers={"Content-Type": "application/json",
                                              "X-Billing-Signature": sig})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, {}

    event = {"id": f"evt_{uuid.uuid4().hex}", "type": "subscription.activated",
             "livemode": False, "data": {"organization_id": team, "plan": "pro"}}
    assert post(event, sig="t=1,v1=deadbeef")[0] == 401
    assert post({**event, "livemode": True})[0] == 422
    code, body = post(event)
    assert code == 200 and body["status"] == "active" and body["plan"] == "pro"
    assert post(event)[1].get("duplicate") is True
    assert world["a"].get("/me/entitlements")["plan"] == "pro"


def test_forgot_password_is_generic_single_use_and_rate_limited(world):
    anon = Client()
    unknown = anon.post("/auth/forgot-password", {"email": "nobody-here@example.com"})
    known = anon.post("/auth/forgot-password", {"email": world["c_email"]})
    assert unknown == known
    token = token_of(outbox_link(world["c_email"], "/reset?token="))
    new_password = "brand-new-password-456"
    anon.post("/auth/reset-password", {"token": token, "new_password": new_password})
    assert status(lambda: anon.post("/auth/reset-password",
                                    {"token": token, "new_password": "another-one-789"})) == 400
    fresh = Client()
    fresh.post("/auth/sign-in", {"email": world["c_email"], "password": new_password})
    world["c"] = fresh
    world["c_password"] = new_password
    # Following an emailed reset link proves the address.
    assert fresh.get("/auth/verification")["verified"] is True


def test_sessions_can_be_listed_and_revoked(world):
    email, password = world["c_email"], world["c_password"]
    second = Client()
    second.post("/auth/sign-in", {"email": email, "password": password})
    first = world["c"]
    items = first.get("/auth/sessions")["items"]
    assert len(items) >= 2 and sum(1 for s in items if s["current"]) == 1
    assert all("token" not in s for s in items)
    other = next(s["id"] for s in second.get("/auth/sessions")["items"] if s["current"])
    first.post(f"/auth/sessions/{other}/revoke", {})
    assert status(lambda: second.get("/auth/sessions")) == 401
    third = Client()
    third.post("/auth/sign-in", {"email": email, "password": password})
    assert first.post("/auth/sessions/revoke-others", {})["revoked"] >= 1
    assert status(lambda: third.get("/auth/sessions")) == 401
    assert first.get("/auth/sessions")["items"][0]["current"] is True
    # Another user cannot revoke this session.
    mine = first.get("/auth/sessions")["items"][0]["id"]
    assert status(lambda: world["a"].post(f"/auth/sessions/{mine}/revoke", {})) == 404


def test_account_deletion_needs_the_password_again(world):
    c = world["c"]
    assert status(lambda: c.call("DELETE", "/account")) == 401
    assert status(lambda: c.post("/account/delete", {"password": "wrong-password-000"})) == 401
    c.post("/account/delete", {"password": world["c_password"]})
    assert sql(f"select count(*) from users where id = '{world['c_id']}'").strip() == "0"
    assert sql("select count(*) from organizations where personal_owner_id = "
               f"'{world['c_id']}'").strip() == "0"
