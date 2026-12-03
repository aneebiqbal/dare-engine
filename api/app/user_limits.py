"""Per-user daily limits on the expensive actions.

Every one of these actions queues model work on a computer or spends shared
provider quota. Without a cap, one account could keep the owner's Mac busy
all day or spend the day's paid-provider budget for everyone. Counts come from
the audit log (each action is already audited), in one indexed query.
Admins are exempt. Limits are settings, so an owner can raise them.
"""
from __future__ import annotations

from fastapi import HTTPException

from . import db
from .config import settings

# kind -> (audit actions counted (SQL LIKE patterns), settings field, label)
LIMITS = {
    "research": (("channel.research.start", "channel.research.batch", "research.resume"),
                 "user_daily_research_requests", "research requests"),
    "script": (("idea.regenerate",), "user_daily_script_writes", "script writes"),
    "studio": (("idea.studio.%",), "user_daily_studio_actions", "Script Studio actions"),
    "audit": (("channel.context.refresh",), "user_daily_channel_audits", "channel audits"),
}


def used_today(user_id: str, kind: str) -> int:
    patterns, _, _ = LIMITS[kind]
    rows = db.read(
        "SELECT count(*) FROM audit_log WHERE actor_id = %s "
        "AND created_at >= date_trunc('day', now()) AND action LIKE ANY(%s)",
        (user_id, list(patterns)),
    )
    return int(rows[0][0]) if rows else 0


def enforce(user: dict, kind: str) -> None:
    """Raise 429 when the user has used today's allowance of ``kind``."""
    if (user or {}).get("role") == "admin":
        return
    _, field, label = LIMITS[kind]
    limit = int(getattr(settings, field, 0) or 0)
    if limit <= 0:
        return
    try:
        used = used_today(user["id"], kind)
    except Exception:  # noqa: BLE001 - a limit check never takes the product down
        return
    if used >= limit:
        raise HTTPException(
            429, f"daily limit of {limit} {label} reached; it resets at midnight UTC")
