"""Current user from a real session cookie, role checks, CSRF and audit."""
from __future__ import annotations

import hashlib
import hmac

from fastapi import HTTPException, Request

from . import db
from .config import settings


def hash_token(token: str) -> str:
    """Sessions store only an HMAC of the token, keyed by SESSION_SECRET.

    A database dump therefore does not contain usable session tokens.
    """
    return hmac.new(
        settings.session_secret.encode(), token.encode(), hashlib.sha256
    ).hexdigest()


def session_token_hash(request: Request) -> str:
    """The stored form of this request's session token, or 401 without one.

    For endpoints that resolve the session and their own data in one statement
    (see `ideas.load_for_viewer`) instead of paying a separate round trip.
    """
    token = request.cookies.get(settings.session_cookie)
    if not token:
        raise HTTPException(status_code=401, detail="not signed in")
    return hash_token(token)


# A session's last_seen_at is refreshed at most this often, inside the same
# statement that resolves the session, so "last active" in the sessions list
# costs no extra round trip.
SESSION_TOUCH_MINUTES = 5

_CURRENT_USER_SQL = (
    "WITH s AS ("
    " SELECT s.token, s.id AS sid, u.id, u.email, u.display_name, u.role,"
    " u.email_verified_at, u.active_organization_id"
    " FROM sessions s JOIN users u ON u.id = s.user_id"
    " WHERE s.token = %s AND s.expires_at > now()"
    "), touch AS ("
    " UPDATE sessions SET last_seen_at = now()"
    " WHERE token = (SELECT token FROM s)"
    " AND (last_seen_at IS NULL OR last_seen_at < now() - make_interval(mins => %s))"
    " RETURNING 1"
    ") SELECT id, email, display_name, role, email_verified_at IS NOT NULL,"
    " active_organization_id, sid FROM s"
)


def current_user(request: Request) -> dict:
    token = request.cookies.get(settings.session_cookie)
    if not token:
        raise HTTPException(status_code=401, detail="not signed in")
    # One statement needs no transaction. In autocommit it is a single round
    # trip instead of BEGIN + SELECT + COMMIT, which on a remote database was
    # most of the latency of every authenticated request. The data-modifying
    # CTE refreshes last_seen_at (throttled) in that same round trip.
    with db.session() as conn:
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(_CURRENT_USER_SQL, (hash_token(token), SESSION_TOUCH_MINUTES))
                row = cur.fetchone()
        finally:
            conn.autocommit = False
    if row is None:
        raise HTTPException(status_code=401, detail="session expired")
    return {
        "id": str(row[0]),
        "email": row[1],
        "display_name": row[2],
        "role": row[3],
        "email_verified": bool(row[4]),
        "organization_id": str(row[5]) if row[5] else None,
        "session_id": str(row[6]) if row[6] else None,
    }


def require_admin(request: Request) -> dict:
    """The PLATFORM superadmin (users.role = 'admin'). Global by design: it
    operates the whole deployment and is not an organization role. Organization
    owners/admins are checked per organization in orgs.require_manager."""
    user = current_user(request)
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    return user


def require_role(*roles: str):
    """Dependency: the current user must hold one of these roles.

    `admin` always passes, so an owner can act as director or editor without a
    second account.
    """
    from fastapi import Depends

    def check(request: Request) -> dict:
        user = current_user(request)
        if user["role"] != "admin" and user["role"] not in roles:
            raise HTTPException(
                status_code=403,
                detail=f"requires one of: {', '.join(roles)}",
            )
        return user

    return Depends(check)


def csrf_protect(request: Request) -> None:
    """Double-submit cookie CSRF check on every state-changing route.

    The client reads the non-HttpOnly `clipdesk_csrf` cookie and sends it back
    in `X-CSRF-Token`. Relay hooks are exempt: they authenticate with a shared
    secret instead.
    """
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    # Relay hooks use a shared secret; local workers use short-lived bearer
    # tokens. Neither has the double-submit cookie.
    if request.url.path.startswith("/hooks/") or request.url.path.startswith("/worker/"):
        return
    sent = request.headers.get("x-csrf-token")
    cookie = request.cookies.get(settings.csrf_cookie)
    if not sent or not cookie or not hmac.compare_digest(sent, cookie):
        raise HTTPException(status_code=403, detail="csrf token missing or invalid")


def audit(actor_id: str | None, action: str, target_type: str = "", target_id: str = "", meta: dict | None = None) -> None:
    # One self-contained INSERT: atomic without a transaction, so one round
    # trip instead of BEGIN + INSERT + COMMIT on every audited action.
    db.write_one(
        "INSERT INTO audit_log (actor_id, action, target_type, target_id, meta) "
        "VALUES (%s, %s, %s, %s, %s)",
        (actor_id, action, target_type, target_id, __import__("json").dumps(meta or {})),
    )
