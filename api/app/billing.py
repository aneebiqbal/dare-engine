"""Billing scaffolding: provider-agnostic, TEST MODE ONLY, nothing activated.

There is no payment provider integration and no live key anywhere. This module
holds the parts that do not depend on a provider:

- the subscription lifecycle (``trialing`` -> ``active`` -> ``past_due`` ->
  ``canceled``) as an explicit transition table, stored on
  ``organization_plans`` (migration 0073);
- ``POST /hooks/billing/webhook``: verifies an HMAC-SHA256 signature with
  ``BILLING_WEBHOOK_SECRET`` and refuses with 503 when that is not configured.
  Events marked ``livemode: true`` are refused: test mode only. Each event id
  is recorded once in ``billing_events``; a replay is acknowledged and ignored;
- ``POST /admin/billing/test-transition``: platform-admin-only manual
  transition, for exercising entitlements without any provider.

See docs/billing.md for the signature format, the event shape and what must
happen before anything is activated.
"""
from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import os
import time
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import db
from .users import audit, require_admin

router = APIRouter()

STATUSES = ("trialing", "active", "past_due", "canceled")
# from-state (None = no subscription yet) -> allowed next states
TRANSITIONS: dict[str | None, tuple[str, ...]] = {
    None: ("trialing", "active"),
    "trialing": ("active", "past_due", "canceled"),
    "active": ("past_due", "canceled"),
    "past_due": ("active", "canceled"),
    "canceled": ("trialing", "active"),
}
SIGNATURE_HEADER = "x-billing-signature"
TOLERANCE_SECONDS = 300
MAX_BODY_BYTES = 64 * 1024
PROVIDER = "generic"

# event type -> target status (plan changes ride on subscription.updated)
EVENT_STATUS = {
    "subscription.trialing": "trialing",
    "subscription.activated": "active",
    "subscription.updated": None,          # status taken from the event body
    "subscription.past_due": "past_due",
    "subscription.canceled": "canceled",
}


class TestTransition(BaseModel):
    organization_id: str
    status: str
    plan: str | None = None


def can_transition(current: str | None, target: str) -> bool:
    return target in TRANSITIONS.get(current, ())


def webhook_secret() -> str:
    return os.environ.get("BILLING_WEBHOOK_SECRET", "")


def sign(secret: str, timestamp: int, body: bytes) -> str:
    """The signature a sender puts in X-Billing-Signature: ``t=<unix>,v1=<hex>``
    where hex = HMAC-SHA256(secret, f"{t}." + raw body)."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"


def verify_signature(secret: str, header: str | None, body: bytes,
                     now: float | None = None) -> bool:
    """Constant-time check of the header against the raw body. Refuses a
    missing/garbled header and a timestamp outside the replay window."""
    if not secret or not header:
        return False
    parts: dict[str, list[str]] = {}
    for item in header.split(","):
        key, _, value = item.strip().partition("=")
        if key and value:
            parts.setdefault(key, []).append(value)
    try:
        timestamp = int(parts.get("t", [""])[0])
    except ValueError:
        return False
    now = time.time() if now is None else now
    if abs(now - timestamp) > TOLERANCE_SECONDS:
        return False
    expected = sign(secret, timestamp, body).split("v1=", 1)[1]
    return any(hmac.compare_digest(expected, got) for got in parts.get("v1", []))


def _plan_exists(cur, plan: str) -> bool:
    cur.execute("SELECT 1 FROM plans WHERE code = %s AND active", (plan,))
    return cur.fetchone() is not None


def apply_transition(cur, org_id: str, status: str, plan: str | None,
                     provider: str, extra: dict | None = None) -> dict:
    """Move one organization's subscription to ``status`` (and optionally
    ``plan``) inside the caller's transaction. Raises 409 on an illegal move,
    404 for an unknown organization, 422 for an unknown plan."""
    if status not in STATUSES:
        raise HTTPException(422, f"status must be one of: {', '.join(STATUSES)}")
    cur.execute("SELECT 1 FROM organizations WHERE id = %s", (org_id,))
    if cur.fetchone() is None:
        raise HTTPException(404, "organization not found")
    cur.execute(
        "SELECT plan_code, status FROM organization_plans WHERE organization_id = %s FOR UPDATE",
        (org_id,),
    )
    row = cur.fetchone()
    current_plan, current_status = (row[0], row[1]) if row else (None, None)
    if not can_transition(current_status, status) and not (
            current_status == status and plan and plan != current_plan):
        raise HTTPException(409, f"cannot move a subscription from {current_status or 'none'} "
                                 f"to {status}")
    plan = plan or current_plan or "free"
    if not _plan_exists(cur, plan):
        raise HTTPException(422, "unknown plan")
    extra = extra or {}
    period_end = extra.get("current_period_end")
    trial_end = extra.get("trial_ends_at")
    cur.execute(
        "INSERT INTO organization_plans (organization_id, plan_code, status, provider, "
        "provider_customer_id, provider_subscription_id, trial_ends_at, current_period_end, "
        "canceled_at, test_mode, updated_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, "
        "CASE WHEN %s = 'canceled' THEN now() END, true, now()) "
        "ON CONFLICT (organization_id) DO UPDATE SET plan_code = EXCLUDED.plan_code, "
        "status = EXCLUDED.status, provider = EXCLUDED.provider, "
        "provider_customer_id = COALESCE(EXCLUDED.provider_customer_id, "
        "organization_plans.provider_customer_id), "
        "provider_subscription_id = COALESCE(EXCLUDED.provider_subscription_id, "
        "organization_plans.provider_subscription_id), "
        "trial_ends_at = COALESCE(EXCLUDED.trial_ends_at, organization_plans.trial_ends_at), "
        "current_period_end = COALESCE(EXCLUDED.current_period_end, "
        "organization_plans.current_period_end), "
        "canceled_at = CASE WHEN EXCLUDED.status = 'canceled' THEN now() ELSE NULL END, "
        "test_mode = true, updated_at = now()",
        (org_id, plan, status, provider, _short(extra.get("customer_id")),
         _short(extra.get("subscription_id")), trial_end, period_end, status),
    )
    return {"organization_id": org_id, "from": current_status, "status": status,
            "plan": plan}


def _short(value) -> str | None:
    return str(value)[:200] if value else None


def _ts(value) -> str | None:
    """An ISO timestamp or unix seconds from an event, as ISO; else None."""
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.datetime.fromtimestamp(value, datetime.timezone.utc).isoformat()
        return datetime.datetime.fromisoformat(str(value)).isoformat()
    except (ValueError, OSError, OverflowError):
        return None


@router.post("/hooks/billing/webhook")
async def billing_webhook(request: Request):
    """Signed, test-mode-only subscription events from a billing provider."""
    secret = webhook_secret()
    if not secret:
        raise HTTPException(503, "billing webhooks are not configured")
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(413, "payload too large")
    if not verify_signature(secret, request.headers.get(SIGNATURE_HEADER), body):
        raise HTTPException(401, "invalid signature")
    try:
        event = json.loads(body)
    except ValueError:
        raise HTTPException(400, "body is not JSON")
    if not isinstance(event, dict):
        raise HTTPException(400, "event must be an object")
    if event.get("livemode") is not False:
        # Explicit `livemode: false` is required: nothing live is accepted.
        raise HTTPException(422, "only test-mode events are accepted")
    event_id = str(event.get("id") or "")[:200]
    etype = str(event.get("type") or "")[:80]
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    if not event_id or etype not in EVENT_STATUS:
        raise HTTPException(422, "unknown or incomplete event")
    try:
        org_id = str(uuid.UUID(str(data.get("organization_id"))))
    except (ValueError, TypeError):
        raise HTTPException(422, "event has no valid organization_id")
    status = EVENT_STATUS[etype] or str(data.get("status") or "")
    outcome: dict
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO billing_events (provider, event_id, type, organization_id, payload) "
                "VALUES (%s, %s, %s, NULL, %s) ON CONFLICT (provider, event_id) DO NOTHING "
                "RETURNING id",
                (PROVIDER, event_id, etype, json.dumps(event)[:MAX_BODY_BYTES]),
            )
            row = cur.fetchone()
            if row is None:
                return {"received": True, "duplicate": True}
            cur.execute("SAVEPOINT billing_apply")
            try:
                outcome = apply_transition(
                    cur, org_id, status, data.get("plan"), PROVIDER,
                    {"customer_id": data.get("customer_id"),
                     "subscription_id": data.get("subscription_id"),
                     "current_period_end": _ts(data.get("current_period_end")),
                     "trial_ends_at": _ts(data.get("trial_ends_at"))},
                )
                result = "applied"
            except HTTPException as exc:
                cur.execute("ROLLBACK TO SAVEPOINT billing_apply")
                outcome = {"error": exc.detail}
                result = f"rejected: {exc.detail}"[:200]
            cur.execute(
                "UPDATE billing_events SET outcome = %s, organization_id = "
                "(SELECT id FROM organizations WHERE id = %s) WHERE id = %s",
                (result, org_id, row[0]),
            )
    audit(None, "billing.webhook", "organization", org_id, {"type": etype, "result": result})
    # 200 for a rejected transition too: the event is recorded and a retry
    # would be rejected the same way.
    return {"received": True, **outcome}


@router.post("/admin/billing/test-transition")
def test_transition(request: Request, payload: TestTransition):
    """Platform admin only: move an organization's subscription by hand, with
    the same transition rules as the webhook. Test mode; touches no provider."""
    admin = require_admin(request)
    try:
        org_id = str(uuid.UUID(payload.organization_id))
    except (ValueError, TypeError):
        raise HTTPException(404, "organization not found")
    with db.session() as conn:
        with conn.cursor() as cur:
            outcome = apply_transition(cur, org_id, payload.status, payload.plan, "manual-test")
    audit(admin["id"], "billing.test_transition", "organization", org_id, outcome)
    return outcome


@router.get("/admin/billing/plans")
def list_plans(request: Request):
    require_admin(request)
    rows = db.read("SELECT code, name, limits, active FROM plans ORDER BY code")
    return {"items": [{"code": r[0], "name": r[1], "limits": r[2], "active": r[3]}
                      for r in rows],
            "webhook_configured": bool(webhook_secret()), "mode": "test"}
