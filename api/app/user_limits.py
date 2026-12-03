"""Plan entitlements: server-enforced limits per account and organization.

Where a limit comes from (first match wins), for the user's ACTIVE organization:

1. ``organization_plans`` row with status trialing / active / past_due:
   the plan's ``limits`` merged with the row's ``limits_override``.
   (past_due keeps the plan during the payment grace period.)
2. ``organization_plans`` row with status canceled: the ``free`` plan.
3. No row: the plan named by the ``DEFAULT_PLAN`` environment variable, if set
   (a commercial deployment sets ``DEFAULT_PLAN=free``).
4. Otherwise the deployment settings, exactly as before plans existed
   (``user_daily_*``), and no cap for limits that had no setting.

Within a plan's ``limits``: a missing key falls through to step 4, JSON null
means unlimited and an integer is the cap.

What each limit counts:

- daily actions (research requests, script writes, Script Studio actions,
  channel audits): per user per UTC day, from the audit log (every action is
  already audited), in one indexed query;
- ``channels`` and ``devices``: per user, current count;
- ``members``: per organization (open invites count toward it);
- ``paid_credits_daily``: per organization per UTC day, in
  ``organization_usage`` (reserved atomically, fail closed).

The platform admin (``users.role = 'admin'``) is exempt, as before.

When ``EMAIL_VERIFICATION_REQUIRED=true``, an account whose email is not
verified is refused every metered action (403).
"""
from __future__ import annotations

import contextvars
import json
import os

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from . import db
from .config import settings

router = APIRouter()

# kind -> (audit actions counted (SQL LIKE patterns), plan key, settings field, label)
LIMITS = {
    "research": (("channel.research.start", "channel.research.batch", "research.resume"),
                 "research_requests_daily", "user_daily_research_requests", "research requests"),
    "script": (("idea.regenerate",), "script_writes_daily", "user_daily_script_writes",
               "script writes"),
    "studio": (("idea.studio.%",), "studio_actions_daily", "user_daily_studio_actions",
               "Script Studio actions"),
    "audit": (("channel.context.refresh",), "channel_audits_daily",
              "user_daily_channel_audits", "channel audits"),
}
COUNTED = ("channels", "devices", "members", "paid_credits_daily")
LIVE_STATUSES = ("trialing", "active", "past_due")


class CreditsExhausted(Exception):
    """The organization's paid-provider credits for today are used up."""


def _verification_required() -> bool:
    return os.environ.get("EMAIL_VERIFICATION_REQUIRED", "").strip().lower() in ("1", "true", "yes")


def _default_plan() -> str:
    return os.environ.get("DEFAULT_PLAN", "").strip().lower()


def _as_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}
    return {}


def resolve_limits(row) -> tuple[dict, str, str | None, str | None]:
    """(limits, source, plan_code, status) from one plan_state row.

    Pure, so the resolution order is unit-tested without a database. ``row``:
    (plan_code, status, plan_limits, override, free_limits, default_code,
    default_limits).
    """
    plan_code, status, plan_limits, override, free_limits, default_code, default_limits = row
    if plan_code and status in LIVE_STATUSES:
        return ({**_as_dict(plan_limits), **_as_dict(override)}, "plan", plan_code, status)
    if plan_code and status == "canceled":
        return (_as_dict(free_limits), "plan", "free", status)
    if default_code and default_limits is not None:
        return (_as_dict(default_limits), "default_plan", default_code, None)
    return ({}, "settings", None, None)


def plan_state(user_id: str) -> dict:
    """One read: the user's role, verification, active organization and the
    limits that apply to them."""
    import uuid

    uuid.UUID(str(user_id))  # ValueError before any query for a malformed id
    default = _default_plan() or None
    rows = db.read(
        "SELECT u.role, u.email_verified_at IS NOT NULL, u.active_organization_id, "
        "op.plan_code, op.status, p.limits, op.limits_override, "
        "(SELECT limits FROM plans WHERE code = 'free'), "
        "(SELECT code FROM plans WHERE code = %s AND active), "
        "(SELECT limits FROM plans WHERE code = %s AND active) "
        "FROM users u "
        "LEFT JOIN organization_plans op ON op.organization_id = u.active_organization_id "
        "LEFT JOIN plans p ON p.code = op.plan_code "
        "WHERE u.id = %s",
        (default, default, user_id),
    )
    if not rows:
        # Unknown account: no plan applies (the session check is elsewhere).
        return {"role": None, "email_verified": False, "organization_id": None,
                "plan": None, "status": None, "source": "settings", "limits": {}}
    r = rows[0]
    limits, source, code, status = resolve_limits((r[3], r[4], r[5], r[6], r[7], r[8], r[9]))
    return {
        "role": r[0], "email_verified": bool(r[1]),
        "organization_id": str(r[2]) if r[2] else None,
        "plan": code, "status": status, "source": source, "limits": limits,
    }


def limit_value(state: dict, key: str, settings_field: str | None = None) -> int | None:
    """The cap for ``key``: an int, or None for no cap."""
    limits = state.get("limits") or {}
    if key in limits:
        value = limits[key]
        if value is None:
            return None
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return None
    if settings_field:
        value = int(getattr(settings, settings_field, 0) or 0)
        return value if value > 0 else None
    return None


def _check_verified(state: dict) -> None:
    if _verification_required() and not state.get("email_verified"):
        raise HTTPException(403, "verify your email address to use this feature")


def used_today(user_id: str, kind: str) -> int:
    patterns = LIMITS[kind][0]
    rows = db.read(
        "SELECT count(*) FROM audit_log WHERE actor_id = %s "
        "AND created_at >= date_trunc('day', now()) AND action LIKE ANY(%s)",
        (user_id, list(patterns)),
    )
    return int(rows[0][0]) if rows else 0


# D7 (Agent A): enforce() used to count today's audit rows and let the action
# proceed; the audit row is written at the end of the request, so a burst of
# 50 concurrent requests all read the same count and all passed a cap of 40.
# A unit is now RESERVED before the action, in one transaction under a
# transaction-scoped advisory lock per (user, kind), in `user_daily_usage`
# (migration 0076). The count is the larger of that ledger and the audit rows,
# so actions taken by older code on the same database (which writes only the
# audit row) still count. A request that then fails (status >= 400 or an
# exception) gives its unit back (LimitRefundMiddleware), matching the old
# rule that only completed actions count.
RESERVE_SQL = """
    WITH used AS (
      SELECT count(*)::int AS n FROM audit_log
       WHERE actor_id = %s AND created_at >= date_trunc('day', now())
         AND action LIKE ANY(%s)
    )
    INSERT INTO user_daily_usage AS u (user_id, day, kind, units)
    SELECT %s, current_date, %s, (SELECT n FROM used) + 1
     WHERE (SELECT n FROM used) < %s
    ON CONFLICT (user_id, day, kind) DO UPDATE
       SET units = GREATEST(u.units, (SELECT n FROM used)) + 1, updated_at = now()
     WHERE GREATEST(u.units, (SELECT n FROM used)) < %s
    RETURNING units
"""
REFUND_SQL = (
    "UPDATE user_daily_usage SET units = GREATEST(0, units - 1), updated_at = now() "
    "WHERE user_id = %s AND day = current_date AND kind = %s"
)


USED_SQL = """
    SELECT GREATEST(
      COALESCE((SELECT units FROM user_daily_usage
                 WHERE user_id = %s AND day = current_date AND kind = %s), 0),
      (SELECT count(*)::int FROM audit_log
        WHERE actor_id = %s AND created_at >= date_trunc('day', now())
          AND action LIKE ANY(%s)))
"""


def reserve(user_id: str, kind: str, limit: int) -> bool:
    """Atomically take one unit of today's ``kind`` allowance. False = cap.

    A refusal is only returned when the same transaction proves the cap is
    used up; anything it cannot prove raises (and enforce falls back)."""
    patterns = list(LIMITS[kind][0])
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (f"user-limit:{user_id}:{kind}",))
            cur.execute(RESERVE_SQL, (user_id, patterns, user_id, kind, limit, limit))
            if cur.fetchone() is not None:
                return True
            cur.execute(USED_SQL, (user_id, kind, user_id, patterns))
            row = cur.fetchone()
    if not row or not isinstance(row[0], int) or row[0] < limit:
        raise LookupError("the usage ledger did not answer consistently")
    return False


def refund(user_id: str, kind: str) -> None:
    try:
        db.write_one(REFUND_SQL, (user_id, kind))
    except Exception:  # noqa: BLE001 - a refund never fails a response
        pass


_reservations: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_limit_reservations", default=None)


def enforce(user: dict, kind: str) -> None:
    """Raise 429 when the user has used today's allowance of ``kind``;
    otherwise reserve one unit of it (atomic, see RESERVE_SQL)."""
    if (user or {}).get("role") == "admin":
        return
    _, key, field, label = LIMITS[kind]
    try:
        state = plan_state(user["id"])
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - a limit check never takes the product down
        state = {"limits": {}, "email_verified": True}
    _check_verified(state)
    limit = limit_value(state, key, field)
    if limit is None:
        return
    try:
        allowed = reserve(user["id"], kind, limit) if limit > 0 else False
    except Exception:  # noqa: BLE001 - no ledger yet (migration 0076): the old count
        try:
            allowed = (used_today(user["id"], kind) if limit > 0 else 0) < limit
        except Exception:  # noqa: BLE001
            return
    else:
        box = _reservations.get()
        if allowed and box is not None:
            box.append((user["id"], kind))
    if not allowed:
        raise HTTPException(
            429, f"daily limit of {limit} {label} reached on your plan; "
                 "it resets at midnight UTC")


class LimitRefundMiddleware(BaseHTTPMiddleware):
    """Give back the units reserved by a request that did not succeed."""

    async def dispatch(self, request, call_next):
        box: list = []
        token = _reservations.set(box)
        try:
            response = await call_next(request)
        except Exception:
            await run_in_threadpool(_refund_all, box)
            raise
        finally:
            _reservations.reset(token)
        if box and response.status_code >= 400:
            await run_in_threadpool(_refund_all, box)
        return response


def _refund_all(box: list) -> None:
    for user_id, kind in box:
        refund(user_id, kind)
    box.clear()


def _count_limit(user_id: str, key: str, role: str | None = None) -> tuple[int | None, dict]:
    state = plan_state(user_id)
    if (role or state.get("role")) == "admin":
        return None, state
    _check_verified(state)
    return limit_value(state, key), state


def enforce_channels(user_id: str, channel_ref: str | None = None) -> None:
    """Refuse a NEW channel beyond the plan's ``channels`` cap. Re-attaching a
    channel the user already has is always allowed."""
    try:
        limit, _ = _count_limit(user_id, "channels")
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        return
    if limit is None:
        return
    rows = db.read(
        "SELECT count(*), bool_or(c.channel_ref = %s) FROM creator_channels c "
        "JOIN creator_profiles p ON p.id = c.profile_id WHERE p.user_id = %s",
        (channel_ref or "", user_id),
    )
    count, existing = (int(rows[0][0]), bool(rows[0][1])) if rows else (0, False)
    if count >= limit and not existing:
        raise HTTPException(403, f"your plan allows {limit} channel{'s' if limit != 1 else ''}")


def enforce_devices(user_id: str) -> None:
    """Refuse pairing another computer beyond the plan's ``devices`` cap."""
    try:
        limit, _ = _count_limit(user_id, "devices")
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        return
    if limit is None:
        return
    rows = db.read(
        "SELECT count(*) FROM worker_devices WHERE user_id = %s AND status = 'paired'",
        (user_id,),
    )
    if rows and int(rows[0][0]) >= limit:
        raise HTTPException(
            403, f"your plan allows {limit} connected computer{'s' if limit != 1 else ''}; "
                 "disconnect one first")


def org_limits(org_id: str) -> dict:
    """The limits of one organization's plan (not a user's active one)."""
    default = _default_plan() or None
    rows = db.read(
        "SELECT op.plan_code, op.status, p.limits, op.limits_override, "
        "(SELECT limits FROM plans WHERE code = 'free'), "
        "(SELECT code FROM plans WHERE code = %s AND active), "
        "(SELECT limits FROM plans WHERE code = %s AND active) "
        "FROM organizations o LEFT JOIN organization_plans op ON op.organization_id = o.id "
        "LEFT JOIN plans p ON p.code = op.plan_code WHERE o.id = %s",
        (default, default, org_id),
    )
    if not rows:
        return {"limits": {}}
    limits, source, code, status = resolve_limits(rows[0])
    return {"limits": limits, "source": source, "plan": code, "status": status}


def enforce_members(user: dict, org_id: str) -> None:
    """Refuse an invite that would take the organization past ``members``."""
    if (user or {}).get("role") == "admin":
        return
    limit = limit_value(org_limits(org_id), "members")
    if limit is None:
        return
    rows = db.read(
        "SELECT (SELECT count(*) FROM organization_members WHERE organization_id = %s) + "
        "(SELECT count(*) FROM organization_invites WHERE organization_id = %s "
        " AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now())",
        (org_id, org_id),
    )
    if rows and int(rows[0][0]) >= limit:
        raise HTTPException(403, f"this organization's plan allows {limit} member"
                                 f"{'s' if limit != 1 else ''}")


def reserve_paid_credits(user_id: str, units: int) -> str | None:
    """Reserve ``units`` of today's paid-provider credits for the user's
    active organization. Atomic conditional upsert; fails CLOSED (raises
    CreditsExhausted) when the ledger cannot be reached. Returns the
    organization id charged, or None when no cap applies.

    Call before any paid provider request and ``release_paid_credits`` when the
    provider certainly did not bill. (Integration point for web_research's
    per-deployment ``reserve_daily``; see docs/billing.md.)
    """
    units = max(0, int(units))
    try:
        state = plan_state(user_id)
    except Exception as exc:  # noqa: BLE001 - fail closed
        raise CreditsExhausted(f"plan state unavailable ({type(exc).__name__})") from exc
    if state.get("role") == "admin":
        return None
    limit = limit_value(state, "paid_credits_daily")
    org_id = state.get("organization_id")
    if limit is None or not org_id:
        return None
    if units > limit:
        raise CreditsExhausted(f"daily paid-provider credit cap is {limit}")
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO organization_usage (organization_id, day, kind, units) "
                    "VALUES (%s, current_date, 'paid_credits', %s) "
                    "ON CONFLICT (organization_id, day, kind) DO UPDATE SET "
                    "units = organization_usage.units + EXCLUDED.units "
                    "WHERE organization_usage.units + EXCLUDED.units <= %s RETURNING units",
                    (org_id, units, limit),
                )
                row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001 - fail closed
        raise CreditsExhausted(f"usage ledger unavailable ({type(exc).__name__})") from exc
    if row is None:
        raise CreditsExhausted(f"daily paid-provider credit cap of {limit} reached")
    return org_id


def paid_credit_cap(user_id: str) -> int | None:
    """The plan's daily paid-provider credit cap for this user's active
    organization, or None when no plan cap applies (platform admin, no plan
    and no DEFAULT_PLAN). For callers that keep their own ledger, such as
    web_research's per-user shares."""
    try:
        state = plan_state(user_id)
    except Exception:  # noqa: BLE001 - no plan information, no plan cap
        return None
    if state.get("role") == "admin":
        return None
    return limit_value(state, "paid_credits_daily")


def release_paid_credits(org_id: str | None, units: int) -> None:
    if not org_id or units <= 0:
        return
    try:
        db.write_one(
            "UPDATE organization_usage SET units = GREATEST(0, units - %s) "
            "WHERE organization_id = %s AND day = current_date AND kind = 'paid_credits'",
            (int(units), org_id),
        )
    except Exception:  # noqa: BLE001 - a release is reconciliation, never fatal
        pass


def entitlements(user: dict) -> dict:
    """Limits and today's use, for the settings page."""
    state = plan_state(user["id"])
    if not state.get("organization_id"):
        # An account created outside the app (create_admin, raw SQL) gets its
        # personal organization on first use, as /me/organizations does.
        from . import orgs

        if orgs.ensure_personal(user):
            state = plan_state(user["id"])
    out = {
        "organization_id": state["organization_id"], "plan": state["plan"],
        "status": state["status"], "source": state["source"],
        "exempt": state.get("role") == "admin",
        "email_verified": state["email_verified"],
        "verification_required": _verification_required(),
        "limits": {},
    }
    for kind, (_, key, field, label) in LIMITS.items():
        limit = limit_value(state, key, field)
        try:
            used = used_today(user["id"], kind)
        except Exception:  # noqa: BLE001
            used = None
        out["limits"][key] = {"label": label, "limit": limit, "used": used, "period": "day"}
    counts = db.read(
        "SELECT (SELECT count(*) FROM creator_channels c JOIN creator_profiles p "
        "ON p.id = c.profile_id WHERE p.user_id = %s), "
        "(SELECT count(*) FROM worker_devices WHERE user_id = %s AND status = 'paired'), "
        "(SELECT count(*) FROM organization_members WHERE organization_id = %s::uuid), "
        "(SELECT units FROM organization_usage WHERE organization_id = %s::uuid "
        " AND day = current_date AND kind = 'paid_credits')",
        (user["id"], user["id"], state["organization_id"], state["organization_id"]),
    )
    c = counts[0] if counts else (None, None, None, None)
    for key, label, used, period in (
        ("channels", "channels", c[0], None),
        ("devices", "connected computers", c[1], None),
        ("members", "organization members", c[2], None),
        ("paid_credits_daily", "paid research credits", c[3] or 0, "day"),
    ):
        out["limits"][key] = {"label": label, "limit": limit_value(state, key),
                              "used": int(used) if used is not None else None,
                              "period": period}
    return out


@router.get("/me/entitlements")
def my_entitlements(request: Request):
    from .users import current_user

    return entitlements(current_user(request))
