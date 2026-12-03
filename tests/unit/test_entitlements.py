"""Plan entitlements (user_limits) and test-mode billing (billing.py).

Hermetic: every database read/write is a stub. The same rules run for real over
HTTP in tests/acceptance/test_org_isolation.py on an isolated database.
"""
import contextlib
import hashlib
import hmac
import json
import pathlib
import sys
import time

import pytest
import asyncio

from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import billing, user_limits  # noqa: E402

UID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ORG = "11111111-1111-1111-1111-111111111111"
FREE = {"channels": 1, "devices": 1, "research_requests_daily": 10, "members": 1,
        "paid_credits_daily": 5}
PRO = {"channels": 5, "devices": 2, "research_requests_daily": 40}


def _status(call) -> int:
    with pytest.raises(HTTPException) as caught:
        call()
    return caught.value.status_code


def _state(limits=None, role="creator", verified=True, org=ORG):
    return {"role": role, "email_verified": verified, "organization_id": org,
            "plan": "x", "status": "active", "source": "plan", "limits": limits or {}}


# --- resolution order ------------------------------------------------------------

def test_a_live_plan_applies_with_its_overrides():
    for status in ("trialing", "active", "past_due"):
        limits, source, code, st = user_limits.resolve_limits(
            ("pro", status, PRO, {"channels": 9}, FREE, None, None))
        assert source == "plan" and code == "pro" and st == status
        assert limits["channels"] == 9 and limits["devices"] == 2


def test_a_canceled_subscription_falls_back_to_the_free_plan():
    limits, source, code, _ = user_limits.resolve_limits(
        ("pro", "canceled", PRO, {"channels": 99}, FREE, None, None))
    assert (source, code) == ("plan", "free") and limits == FREE


def test_no_plan_uses_default_plan_then_settings():
    limits, source, code, _ = user_limits.resolve_limits(
        (None, None, None, None, FREE, "free", FREE))
    assert (source, code, limits) == ("default_plan", "free", FREE)
    assert user_limits.resolve_limits((None, None, None, None, FREE, None, None)) == (
        {}, "settings", None, None)


def test_limit_values_null_is_unlimited_and_missing_falls_back_to_settings(monkeypatch):
    monkeypatch.setattr(user_limits.settings, "user_daily_research_requests", 40)
    state = _state({"channels": None, "devices": 3, "research_requests_daily": "7"})
    assert user_limits.limit_value(state, "channels") is None
    assert user_limits.limit_value(state, "devices") == 3
    assert user_limits.limit_value(state, "research_requests_daily") == 7
    assert user_limits.limit_value(_state({}), "research_requests_daily",
                                   "user_daily_research_requests") == 40
    assert user_limits.limit_value(_state({}), "members") is None
    monkeypatch.setattr(user_limits.settings, "user_daily_research_requests", 0)
    assert user_limits.limit_value(_state({}), "research_requests_daily",
                                   "user_daily_research_requests") is None


def test_plan_state_reads_nothing_for_a_malformed_id(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no query for a malformed id")

    monkeypatch.setattr(user_limits.db, "read", boom)
    with pytest.raises(ValueError):
        user_limits.plan_state("not-a-uuid")


def test_plan_state_resolves_the_active_organizations_plan_in_one_read(monkeypatch):
    calls = []

    def read(sql, params):
        calls.append((sql, params))
        return [("creator", True, ORG, "pro", "active", PRO, {}, FREE, None, None)]

    monkeypatch.setattr(user_limits.db, "read", read)
    state = user_limits.plan_state(UID)
    assert len(calls) == 1 and "active_organization_id" in calls[0][0]
    assert state["plan"] == "pro" and state["organization_id"] == ORG
    assert state["limits"]["devices"] == 2


# --- enforcement ----------------------------------------------------------------

def test_daily_actions_are_capped_by_the_plan(monkeypatch):
    monkeypatch.setattr(user_limits, "plan_state",
                        lambda uid: _state({"research_requests_daily": 2}))
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 2)
    assert _status(lambda: user_limits.enforce({"id": UID, "role": "creator"}, "research")) == 429
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 1)
    user_limits.enforce({"id": UID, "role": "creator"}, "research")
    # The platform admin is exempt.
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 999)
    user_limits.enforce({"id": UID, "role": "admin"}, "research")


def test_a_zero_cap_refuses_without_counting(monkeypatch):
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({"studio_actions_daily": 0}))
    monkeypatch.setattr(user_limits, "used_today",
                        lambda uid, kind: (_ for _ in ()).throw(AssertionError("no count")))
    assert _status(lambda: user_limits.enforce({"id": UID, "role": "creator"}, "studio")) == 429


def test_unverified_accounts_are_refused_when_verification_is_required(monkeypatch):
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({}, verified=False))
    monkeypatch.setattr(user_limits, "used_today", lambda uid, kind: 0)
    monkeypatch.delenv("EMAIL_VERIFICATION_REQUIRED", raising=False)
    user_limits.enforce({"id": UID, "role": "creator"}, "script")
    monkeypatch.setenv("EMAIL_VERIFICATION_REQUIRED", "true")
    assert _status(lambda: user_limits.enforce({"id": UID, "role": "creator"}, "script")) == 403


def test_a_new_channel_beyond_the_cap_is_refused_but_reattaching_is_not(monkeypatch):
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({"channels": 1}))
    monkeypatch.setattr(user_limits.db, "read", lambda sql, p: [(1, False)])
    assert _status(lambda: user_limits.enforce_channels(UID, "@new")) == 403
    monkeypatch.setattr(user_limits.db, "read", lambda sql, p: [(1, True)])
    user_limits.enforce_channels(UID, "@existing")
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({"channels": 1}, role="admin"))
    monkeypatch.setattr(user_limits.db, "read", lambda sql, p: [(50, False)])
    user_limits.enforce_channels(UID, "@admin")


def test_device_cap_counts_paired_computers(monkeypatch):
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({"devices": 1}))
    seen = []
    monkeypatch.setattr(user_limits.db, "read",
                        lambda sql, p: seen.append(sql) or [(1,)])
    assert _status(lambda: user_limits.enforce_devices(UID)) == 403
    assert "status = 'paired'" in seen[0]
    monkeypatch.setattr(user_limits.db, "read", lambda sql, p: [(0,)])
    user_limits.enforce_devices(UID)


def test_member_cap_counts_open_invites(monkeypatch):
    monkeypatch.setattr(user_limits, "org_limits", lambda org: {"limits": {"members": 3}})
    monkeypatch.setattr(user_limits.db, "read", lambda sql, p: [(3,)])
    assert _status(lambda: user_limits.enforce_members({"id": UID, "role": "creator"}, ORG)) == 403
    monkeypatch.setattr(user_limits.db, "read", lambda sql, p: [(2,)])
    user_limits.enforce_members({"id": UID, "role": "creator"}, ORG)


class _Ledger:
    """A fake session whose conditional upsert succeeds while under ``cap``."""

    def __init__(self, used=0, fail=False):
        self.used, self.fail = used, fail

    @contextlib.contextmanager
    def session(self):
        ledger = self

        class Cur:
            row = None

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params):
                if ledger.fail:
                    raise RuntimeError("ledger down")
                _, units, cap = params
                if ledger.used + units <= cap:
                    ledger.used += units
                    self.row = (ledger.used,)
                else:
                    self.row = None

            def fetchone(self):
                return self.row

        class Conn:
            def cursor(self):
                return Cur()

        yield Conn()


def test_paid_credits_are_reserved_per_organization_and_fail_closed(monkeypatch):
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({"paid_credits_daily": 5}))
    ledger = _Ledger(used=3)
    monkeypatch.setattr(user_limits, "db", ledger)
    assert user_limits.reserve_paid_credits(UID, 2) == ORG
    with pytest.raises(user_limits.CreditsExhausted):
        user_limits.reserve_paid_credits(UID, 1)
    with pytest.raises(user_limits.CreditsExhausted):
        user_limits.reserve_paid_credits(UID, 6)
    monkeypatch.setattr(user_limits, "db", _Ledger(fail=True))
    with pytest.raises(user_limits.CreditsExhausted):
        user_limits.reserve_paid_credits(UID, 1)
    # No cap configured: nothing is reserved.
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({}))
    assert user_limits.reserve_paid_credits(UID, 1) is None


def test_paid_credit_cap_helper(monkeypatch):
    monkeypatch.setattr(user_limits, "plan_state", lambda uid: _state({"paid_credits_daily": 7}))
    assert user_limits.paid_credit_cap(UID) == 7
    monkeypatch.setattr(user_limits, "plan_state",
                        lambda uid: _state({"paid_credits_daily": 7}, role="admin"))
    assert user_limits.paid_credit_cap(UID) is None


def test_seeded_plans_cover_every_metered_limit():
    sql = (ROOT / "api/app/migrations/0073_plans_billing.sql").read_text()
    for key in ("channels", "research_requests_daily", "script_writes_daily",
                "studio_actions_daily", "channel_audits_daily", "devices",
                "paid_credits_daily", "members"):
        assert sql.count(f'"{key}"') == 3, key
    # Every daily kind user_limits enforces has a key in the seeded plans.
    for _, key, _, _ in user_limits.LIMITS.values():
        assert f'"{key}"' in sql


# --- billing lifecycle ----------------------------------------------------------

def test_subscription_lifecycle_transitions():
    ok = billing.can_transition
    assert ok(None, "trialing") and ok(None, "active")
    assert not ok(None, "past_due") and not ok(None, "canceled")
    assert ok("trialing", "active") and ok("active", "past_due")
    assert ok("past_due", "active") and ok("past_due", "canceled")
    assert not ok("active", "trialing") and not ok("canceled", "past_due")


def test_signature_verification():
    secret, body, t = "test-secret", b'{"id":"evt_1"}', int(time.time())
    good = billing.sign(secret, t, body)
    assert billing.verify_signature(secret, good, body)
    assert not billing.verify_signature(secret, good, body + b" ")
    assert not billing.verify_signature("other", good, body)
    assert not billing.verify_signature("", good, body)
    assert not billing.verify_signature(secret, None, body)
    assert not billing.verify_signature(secret, "garbage", body)
    old = billing.sign(secret, t - 3600, body)
    assert not billing.verify_signature(secret, old, body)
    mac = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    assert good == f"t={t},v1={mac}"


class _Req:
    def __init__(self, body: bytes, sig: str | None = None):
        self._body, self.headers = body, ({"x-billing-signature": sig} if sig else {})

    async def body(self):
        return self._body


def _hook(body: bytes, sig: str | None = None) -> int:
    try:
        asyncio.run(billing.billing_webhook(_Req(body, sig)))
    except HTTPException as exc:
        return exc.status_code
    return 200


def test_webhook_is_refused_when_not_configured(monkeypatch):
    monkeypatch.delenv("BILLING_WEBHOOK_SECRET", raising=False)
    assert _hook(b"{}", "t=1,v1=00") == 503


def test_webhook_rejects_bad_signatures_and_live_events(monkeypatch):
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setattr(billing, "db", None)       # nothing may reach the database
    body = json.dumps({"id": "evt_1", "type": "subscription.activated", "livemode": True,
                       "data": {"organization_id": ORG}}).encode()
    assert _hook(body, "t=1,v1=00") == 401
    assert _hook(body, None) == 401
    assert _hook(body, billing.sign("test-secret", int(time.time()), body)) == 422  # live
    body = json.dumps({"id": "evt_2", "type": "invoice.paid", "livemode": False}).encode()
    assert _hook(body, billing.sign("test-secret", int(time.time()), body)) == 422  # unknown
    body = json.dumps({"id": "evt_3", "type": "subscription.activated", "livemode": False,
                       "data": {"organization_id": "nope"}}).encode()
    assert _hook(body, billing.sign("test-secret", int(time.time()), body)) == 422


class _PlanCursor:
    def __init__(self, current=None, plans=("free", "pro", "team")):
        self.current, self.plans, self.row, self.written = current, plans, None, None

    def execute(self, sql, params=()):
        if sql.startswith("SELECT 1 FROM organizations"):
            self.row = (1,)
        elif sql.startswith("SELECT plan_code, status FROM organization_plans"):
            self.row = self.current
        elif sql.startswith("SELECT 1 FROM plans"):
            self.row = (1,) if params[0] in self.plans else None
        elif sql.startswith("INSERT INTO organization_plans"):
            self.written = params
        else:
            raise AssertionError(sql)

    def fetchone(self):
        return self.row


def test_apply_transition_enforces_the_table_and_known_plans():
    cur = _PlanCursor(current=("pro", "active"))
    assert _status(lambda: billing.apply_transition(cur, ORG, "trialing", None, "t")) == 409
    assert _status(lambda: billing.apply_transition(cur, ORG, "bogus", None, "t")) == 422
    assert _status(lambda: billing.apply_transition(cur, ORG, "past_due", "gold", "t")) == 422
    out = billing.apply_transition(cur, ORG, "past_due", None, "t")
    assert out == {"organization_id": ORG, "from": "active", "status": "past_due", "plan": "pro"}
    # Same status, different plan: a plan change, allowed.
    cur = _PlanCursor(current=("pro", "active"))
    assert billing.apply_transition(cur, ORG, "active", "team", "t")["plan"] == "team"
    assert _status(lambda: billing.apply_transition(cur, ORG, "active", None, "t")) == 409
    cur = _PlanCursor(current=None)
    assert billing.apply_transition(cur, ORG, "trialing", None, "t")["plan"] == "free"
    assert cur.written[2] == "trialing"
