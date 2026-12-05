"""One scheduler per deployment: a database lease with a row lock.

Two API processes that share a database — a stale worktree, a second dev stack,
an old replica — must not both run the background scheduler. Each would enqueue
its own daily jobs, so a topic gets researched twice and the queue fills with
duplicates. The claim path already fences by ``deployment_id``; this lease
fences the *enqueuer*.

The lease is one ``global_settings`` row holding the holder's identity and an
expiry. Taking it is a ``SELECT … FOR UPDATE`` followed by the upsert, so two
processes cannot both win; a holder renews, and an expired lease is free.
"""
from __future__ import annotations

import json
import os
import time
import uuid

from . import db

KEY = "scheduler_lease"
DEFAULT_SECONDS = 120.0


def process_identity(deployment: str | None = None) -> str:
    """This process, not this deployment: pid plus a per-boot token.

    A deployment identity is shared by every replica, so it cannot distinguish
    two processes; the pid and boot token can. Cached for the process.
    """
    from .config import settings

    token = getattr(process_identity, "_token", None)
    if token is None:
        token = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
        process_identity._token = token
    name = deployment or settings.resolved_deployment_id
    return f"{name}:{token}"


def _parse(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def holder() -> dict | None:
    """The current lease holder, or None when the lease is free or expired."""
    try:
        rows = db.read("SELECT value FROM global_settings WHERE key = %s",
                       (KEY,))
    except Exception:  # noqa: BLE001 - a lease is an optimisation, never a blocker
        return None
    if not rows:
        return None
    value = _parse(rows[0][0])
    if not value:
        return None
    if float(value.get("expires") or 0) <= time.time():
        return None
    return value


def acquire(identity: str, seconds: float = DEFAULT_SECONDS) -> bool:
    """Take or renew the lease. True when ``identity`` holds it afterwards."""
    now = time.time()
    payload = json.dumps({"identity": identity, "expires": now + float(seconds)})
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT value FROM global_settings WHERE key = %s FOR UPDATE",
                    (KEY,))
                current = _parse(cur.fetchone()[0] if cur.rowcount else None)
                if (current and current.get("identity") != identity
                        and float(current.get("expires") or 0) > now):
                    return False
                cur.execute(
                    "INSERT INTO global_settings (key, value) VALUES (%s, %s) "
                    "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                    (KEY, payload),
                )
            conn.commit()
        return True
    except Exception:  # noqa: BLE001 - losing a lease only delays a tick
        return False


def release(identity: str) -> None:
    """Give the lease up. Another process may take it on its next tick."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT value FROM global_settings WHERE key = %s FOR UPDATE",
                    (KEY,))
                current = _parse(cur.fetchone()[0] if cur.rowcount else None)
                if current and current.get("identity") == identity:
                    cur.execute("DELETE FROM global_settings WHERE key = %s", (KEY,))
            conn.commit()
    except Exception:  # noqa: BLE001
        pass


def guard(identity: str, seconds: float = DEFAULT_SECONDS) -> bool:
    """True when this process holds the lease, renewing it when it does."""
    return acquire(identity, seconds)
