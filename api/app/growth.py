"""Growth summary for the Clipdesk admin dashboard.

Reads only canonical tables that already exist:

* ``launch_signups``      — the public landing list (acquisition / conversion)
* ``users``               — account creation
* ``user_daily_usage``    — per-user daily activity (activation / retention)
* ``billing_events``      — payment provider events (revenue)
* ``launch_event_counts`` — anonymous landing click counters

No new collection, no identifiers, no estimates. A dash or zero means the data
has not been recorded, never that a number was modelled.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from . import db
from .users import require_admin

router = APIRouter()

WINDOW_DAYS = 30

_SIGNUPS_PER_DAY = (
    "SELECT (created_at AT TIME ZONE 'UTC')::date AS day, count(*) "
    "FROM launch_signups WHERE created_at > now() - interval '30 days' "
    "GROUP BY 1 ORDER BY 1"
)
_USERS_PER_DAY = (
    "SELECT (created_at AT TIME ZONE 'UTC')::date AS day, count(*) "
    "FROM users WHERE created_at > now() - interval '30 days' "
    "GROUP BY 1 ORDER BY 1"
)
_ACTIVE_PER_DAY = (
    "SELECT day, count(DISTINCT user_id) FROM user_daily_usage "
    "WHERE day > current_date - 30 GROUP BY day ORDER BY day"
)
_ACTIVATION = (
    "SELECT (SELECT count(*) FROM users), "
    "(SELECT count(DISTINCT user_id) FROM user_daily_usage)"
)
_BILLING = (
    "SELECT type, count(*) FROM billing_events "
    "WHERE received_at > now() - interval '30 days' GROUP BY type ORDER BY type"
)
_EVENTS = (
    "SELECT day, name, count FROM launch_event_counts "
    "WHERE day > current_date - 30 ORDER BY day DESC, name"
)


def _per_day(rows, key_name: str) -> list[dict]:
    return [{"day": str(r[0]), key_name: int(r[1])} for r in rows]


@router.get("/admin/growth/summary")
def summary(request: Request):
    """Counts only. Admin-gated, never cached by a shared proxy."""
    require_admin(request)

    activation = db.read(_ACTIVATION)
    users_total, active_total = (int(activation[0][0]), int(activation[0][1])) if activation else (0, 0)
    billing = db.read(_BILLING)

    return {
        "window_days": WINDOW_DAYS,
        "signups": {
            "total": int(db.read("SELECT count(*) FROM launch_signups")[0][0] or 0),
            "per_day": _per_day(db.read(_SIGNUPS_PER_DAY), "count"),
        },
        "users": {
            "total": users_total,
            "per_day": _per_day(db.read(_USERS_PER_DAY), "count"),
        },
        "activation": {
            "active_users": active_total,
            "rate": round(active_total / users_total * 100, 2) if users_total else None,
        },
        "retention": [
            {"day": str(r[0]), "active_users": int(r[1])} for r in db.read(_ACTIVE_PER_DAY)
        ],
        "revenue": {
            "billing_events": int(sum(int(r[1]) for r in billing)) if billing else 0,
            "by_type": {str(r[0]): int(r[1]) for r in billing},
        },
        "landing_events": [
            {"day": str(r[0]), "name": str(r[1]), "count": int(r[2])} for r in db.read(_EVENTS)
        ],
    }
