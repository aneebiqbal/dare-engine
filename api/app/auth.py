"""Email/password accounts: sign-up, sign-in, sessions, CSRF, reset, lockout.

Passwords are hashed with Argon2id (argon2-cffi). Sessions live in Postgres.
Cookies are HttpOnly, Secure in production and SameSite=Lax. State-changing
routes require a double-submit CSRF token.
"""
from __future__ import annotations

import datetime
import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import db, orgs
from .config import settings
from .ratelimit import SlidingWindow, client_ip
from .users import audit, current_user, hash_token

router = APIRouter()

ph = PasswordHasher()
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSION_DAYS = 30
MAX_FAILURES = 10
LOCK_MINUTES = 15
RATE_LIMIT = 20
IP_RATE_LIMIT = 50
RATE_WINDOW_MINUTES = 15
VERIFY_HOURS = 24
RESET_MINUTES = 60
# Self-service email requests (forgot password, resend verification): per
# client address and per target address, on top of the strict /auth/ budget.
EMAIL_REQUESTS_PER_IP_HOUR = 10
EMAIL_REQUESTS_PER_ADDRESS_HOUR = 3
_email_ip_window = SlidingWindow(EMAIL_REQUESTS_PER_IP_HOUR, 3600)
_email_addr_window = SlidingWindow(EMAIL_REQUESTS_PER_ADDRESS_HOUR, 3600)


class SignUp(BaseModel):
    email: str
    password: str = Field(min_length=10)
    display_name: str = Field(min_length=1, max_length=80)
    invite_code: str | None = None


class SignIn(BaseModel):
    email: str
    password: str


class ChangePassword(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10)


class ResetPassword(BaseModel):
    token: str
    new_password: str = Field(min_length=10)


class DevSignIn(BaseModel):
    display_name: str


class ForgotPassword(BaseModel):
    email: str = Field(max_length=320)


class TokenBody(BaseModel):
    token: str = Field(min_length=10, max_length=200)


def _token_hash(token: str) -> str:
    """One-time email tokens are 256-bit random values; a SHA-256 is enough
    and does not tie them to SESSION_SECRET."""
    return hashlib.sha256(token.encode()).hexdigest()


def coarse_ip(ip: str | None) -> str | None:
    """Truncate an address to its network (IPv4 /24, IPv6 /48) before storing
    it with a session: enough to recognise "home" or "office", not a person."""
    import ipaddress

    if not ip or ip == "unknown":
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def _session_meta(request: Request | None) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    agent = (request.headers.get("user-agent") or "").strip()
    agent = "".join(ch for ch in agent if ch.isprintable())[:200] or None
    return agent, coarse_ip(client_ip(request))


def _hash(password: str) -> str:
    return ph.hash(password)


def _verify(user_hash: str | None, password: str) -> bool:
    if not user_hash:
        return False
    try:
        return ph.verify(user_hash, password)
    except VerifyMismatchError:
        return False


def _set_session(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie,
        value=token,
        httponly=True,
        secure=settings.cookies_secure,
        samesite="lax",
        path="/",
        max_age=60 * 60 * 24 * SESSION_DAYS,
    )


def _set_csrf(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.csrf_cookie,
        value=token,
        httponly=False,
        secure=settings.cookies_secure,
        samesite="lax",
        path="/",
        max_age=60 * 60 * 24 * SESSION_DAYS,
    )


def _new_session(cur, user_id: str, request: Request | None = None) -> str:
    token = secrets.token_urlsafe(32)
    agent, ip = _session_meta(request)
    cur.execute(
        "INSERT INTO sessions (token, user_id, user_agent, ip, last_seen_at) "
        "VALUES (%s, %s, %s, %s, now())",
        (hash_token(token), user_id, agent, ip),
    )
    return token


def _guard_dev() -> None:
    if not settings.dev_auth_enabled:
        raise HTTPException(status_code=404, detail="not found")


@router.get("/auth/csrf")
def csrf(response: Response):
    token = secrets.token_urlsafe(32)
    _set_csrf(response, token)
    return {"csrf": token}


def _has_any_user() -> bool:
    return bool(db.read("SELECT 1 FROM users LIMIT 1"))


@router.get("/auth/policy")
def auth_policy():
    """What a visitor may do before they have an account.

    `signup_open` is true only on a desktop install that has no account yet —
    the machine's owner creating their workspace. Hosted Clipdesk always
    reports the administrator's invite policy.
    """
    return {
        "signup_open": bool(settings.local_onboarding_open and not _has_any_user()),
        "invite_required": bool(settings.invite_required),
    }


@router.post("/auth/sign-up")
def sign_up(payload: SignUp, response: Response, request: Request = None):
    email = payload.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "a valid email is required")
    if len(payload.password) < 10:
        raise HTTPException(422, "password must be at least 10 characters")

    # A brand-new desktop install has no users; its first account is the
    # machine's owner and needs no remote invitation. Hosted signup keeps the
    # administrator's invite policy untouched.
    local_owner = bool(settings.local_onboarding_open) and not _has_any_user()
    invite = None
    if (settings.invite_required and not local_owner) or payload.invite_code:
        if not payload.invite_code:
            raise HTTPException(403, "an invite code is required")
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, email, used_by, revoked_at, expires_at FROM invites "
                    "WHERE code = %s",
                    (payload.invite_code.strip(),),
                )
                invite = cur.fetchone()
        if invite is None:
            raise HTTPException(403, "invite code is not valid")
        if invite[2] or invite[3] or invite[4] < datetime.datetime.now(datetime.timezone.utc):
            raise HTTPException(403, "invite code has been used or expired")
        if invite[1] and invite[1].lower() != email:
            raise HTTPException(403, "invite code is for a different email")

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE lower(email) = %s", (email,))
            if cur.fetchone() is not None:
                raise HTTPException(409, "an account with that email already exists")
            cur.execute(
                "INSERT INTO users (email, display_name, password_hash, role) "
                "VALUES (%s, %s, %s, 'creator') RETURNING id",
                (email, payload.display_name.strip(), _hash(payload.password)),
            )
            user_id = cur.fetchone()[0]
            if invite is not None:
                cur.execute(
                    "UPDATE invites SET used_by = %s, used_at = now() WHERE id = %s",
                    (user_id, invite[0]),
                )
            # Every account starts in its own organization (the tenant
            # boundary), created in the same transaction as the user.
            org_id = orgs.create_personal(cur, str(user_id), payload.display_name, email)
            token = _new_session(cur, user_id, request)
            # The address is unverified until the emailed link is followed.
            verify_token = _issue_verification(cur, str(user_id), email, request)
    _send_verification(email, str(user_id), verify_token)
    _set_session(response, token)
    _set_csrf(response, secrets.token_urlsafe(32))
    return {"user": {"id": str(user_id), "email": email,
                     "display_name": payload.display_name.strip(), "role": "creator",
                     "email_verified": False, "organization_id": org_id}}


@router.post("/auth/sign-in")
def sign_in(request: Request, payload: SignIn, response: Response):
    email = payload.email.strip().lower()
    # The client address, not the proxy's: keyed on the peer, every browser
    # behind the same-origin web proxy shared one failed-login budget, so
    # anyone could lock every account out of sign-in (see ratelimit.client_ip).
    ip = client_ip(request)
    if ip == "unknown":
        ip = None
    now = datetime.datetime.now(datetime.timezone.utc)
    token: str | None = None
    error: tuple[int, str] | None = None
    with db.session() as conn:
        with conn.cursor() as cur:
            window = now - datetime.timedelta(minutes=RATE_WINDOW_MINUTES)
            cur.execute(
                "SELECT count(*) FROM login_attempts WHERE email = %s AND created_at > %s",
                (email, window),
            )
            email_attempts = cur.fetchone()[0]
            cur.execute(
                "SELECT count(*) FROM login_attempts "
                "WHERE ip = %s AND ok = false AND created_at > %s",
                (ip, window),
            )
            ip_attempts = cur.fetchone()[0]
            if email_attempts >= RATE_LIMIT or ip_attempts >= IP_RATE_LIMIT:
                error = (429, "too many attempts; try again later")

            if error is None:
                cur.execute(
                    "SELECT id, password_hash, failed_logins, locked_until FROM users "
                    "WHERE lower(email) = %s",
                    (email,),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "INSERT INTO login_attempts (email, ip, ok) VALUES (%s, %s, false)",
                        (email, ip),
                    )
                    error = (401, "invalid email or password")
                else:
                    user_id, user_hash, failures, locked_until = row
                    if locked_until and locked_until > now:
                        cur.execute(
                            "INSERT INTO login_attempts (email, ip, ok) VALUES (%s, %s, false)",
                            (email, ip),
                        )
                        error = (423, "account locked; try again later")
                    elif not _verify(user_hash, payload.password):
                        failures = (failures or 0) + 1
                        lock = None
                        if failures >= MAX_FAILURES:
                            lock = now + datetime.timedelta(minutes=LOCK_MINUTES)
                        cur.execute(
                            "UPDATE users SET failed_logins = %s, locked_until = %s WHERE id = %s",
                            (failures, lock, user_id),
                        )
                        cur.execute(
                            "INSERT INTO login_attempts (email, ip, ok) VALUES (%s, %s, false)",
                            (email, ip),
                        )
                        error = (401, "invalid email or password")
                    else:
                        cur.execute(
                            "UPDATE users SET failed_logins = 0, locked_until = NULL, "
                            "last_login_at = now() WHERE id = %s",
                            (user_id,),
                        )
                        cur.execute(
                            "INSERT INTO login_attempts (email, ip, ok) VALUES (%s, %s, true)",
                            (email, ip),
                        )
                        token = _new_session(cur, user_id, request)
    if error is not None:
        raise HTTPException(error[0], error[1])
    _set_session(response, token)
    _set_csrf(response, secrets.token_urlsafe(32))
    return {"ok": True}


@router.post("/auth/sign-out")
def sign_out(request: Request, response: Response):
    token = request.cookies.get(settings.session_cookie)
    if token:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM sessions WHERE token = %s", (hash_token(token),))
    response.delete_cookie(settings.session_cookie, path="/")
    return {"ok": True}


@router.post("/auth/sign-out-all")
def sign_out_all(request: Request, response: Response):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE user_id = %s", (user["id"],))
    audit(user["id"], "sign_out_all", "user", user["id"])
    response.delete_cookie(settings.session_cookie, path="/")
    return {"ok": True}


@router.post("/auth/change-password")
def change_password(request: Request, payload: ChangePassword, response: Response):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id = %s", (user["id"],))
            row = cur.fetchone()
            if not _verify(row[0] if row else None, payload.current_password):
                raise HTTPException(401, "current password is incorrect")
            cur.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (_hash(payload.new_password), user["id"]),
            )
            # Every other device must sign in again with the new password.
            cur.execute(
                "DELETE FROM sessions WHERE user_id = %s", (user["id"],)
            )
            token = _new_session(cur, user["id"], request)
    audit(user["id"], "change_password", "user", user["id"])
    _set_session(response, token)
    return {"ok": True}


@router.post("/auth/reset-password")
def reset_password(payload: ResetPassword, response: Response):
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    if len(payload.new_password) < 10:
        raise HTTPException(422, "password must be at least 10 characters")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT token_hash, user_id, used_at, expires_at, created_by "
                "FROM password_resets WHERE token_hash = %s FOR UPDATE",
                (token_hash,),
            )
            row = cur.fetchone()
            now = datetime.datetime.now(datetime.timezone.utc)
            if row is None or row[2] or row[3] < now:
                raise HTTPException(400, "reset link is not valid or has expired")
            # Every other outstanding link for this account dies with this one.
            cur.execute(
                "UPDATE password_resets SET used_at = now() WHERE user_id = %s "
                "AND used_at IS NULL AND token_hash <> %s",
                (row[1], row[0]),
            )
            if row[4] is None:
                # A self-service link was delivered to the account's address,
                # so following it proves the address.
                cur.execute(
                    "UPDATE users SET email_verified_at = now(), "
                    "email_verified_via = 'reset_link' "
                    "WHERE id = %s AND email_verified_at IS NULL",
                    (row[1],),
                )
            cur.execute(
                "UPDATE users SET password_hash = %s, failed_logins = 0, "
                "locked_until = NULL WHERE id = %s",
                (_hash(payload.new_password), row[1]),
            )
            cur.execute(
                "UPDATE password_resets SET used_at = now() WHERE token_hash = %s",
                (row[0],),
            )
            cur.execute("DELETE FROM sessions WHERE user_id = %s", (row[1],))
    response.delete_cookie(settings.session_cookie, path="/")
    return {"ok": True}


@router.post("/auth/dev/sign-in")
def dev_sign_in(payload: DevSignIn, response: Response, request: Request = None):
    """Test-only identity provider. Off unless DEV_AUTH_ENABLED=true."""
    _guard_dev()
    name = payload.display_name.strip()
    if not name:
        raise HTTPException(422, "display name required")
    subject = f"dev:{name.lower().replace(' ', '-')}"
    role = "admin" if name.strip().lower() == "admin" else "creator"
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (google_subject, display_name, role) "
                "VALUES (%s, %s, %s) "
                "ON CONFLICT (google_subject) DO UPDATE SET "
                "display_name = EXCLUDED.display_name, role = EXCLUDED.role "
                "RETURNING id",
                (subject, name, role),
            )
            user_id = cur.fetchone()[0]
            orgs.create_personal(cur, str(user_id), name, None)
            token = _new_session(cur, str(user_id), request)
    _set_session(response, token)
    _set_csrf(response, secrets.token_urlsafe(32))
    return {"user": {"id": str(user_id), "display_name": name, "role": "creator"}, "token": token}


@router.post("/auth/dev/sign-out")
def dev_sign_out(response: Response):
    response.delete_cookie(settings.session_cookie, path="/")
    return {"ok": True}


# --- email verification ------------------------------------------------------

def _issue_verification(cur, user_id: str, email: str, request: Request | None) -> str:
    """Create a one-time verification token (stored hashed) and return it."""
    token = secrets.token_urlsafe(32)
    _, ip = _session_meta(request)
    cur.execute(
        "INSERT INTO email_verifications (token_hash, user_id, email, expires_at, request_ip) "
        "VALUES (%s, %s, %s, now() + make_interval(hours => %s), %s)",
        (_token_hash(token), user_id, email, VERIFY_HOURS, ip),
    )
    return token


def _send_verification(email: str, user_id: str, token: str) -> None:
    from . import email_outbox

    url = f"{settings.web_origin}/verify?token={token}"
    email_outbox.queue(
        email, "verify_email", "Confirm your ClipDesk email address",
        "Confirm this address for your ClipDesk account by opening:\n"
        f"{url}\n\nThe link works once and expires in {VERIFY_HOURS} hours. "
        "If you did not create an account, ignore this message.",
        user_id=user_id, expires_hours=VERIFY_HOURS,
    )


def _email_request_allowed(request: Request, address: str) -> bool:
    """Per-IP and per-address budgets for requests that send email. A refused
    request gets the same answer as an accepted one (no enumeration)."""
    ip = client_ip(request) if request is not None else "unknown"
    return _email_ip_window.allow(f"ip:{ip}") and _email_addr_window.allow(f"to:{address}")


@router.get("/auth/verification")
def verification_status(request: Request):
    user = current_user(request)
    rows = db.read(
        "SELECT email, email_verified_at, email_verified_via FROM users WHERE id = %s",
        (user["id"],),
    )
    email, at, via = rows[0] if rows else (None, None, None)
    return {"email": email, "verified": at is not None,
            "verified_at": at.isoformat() if at else None, "via": via}


@router.post("/auth/verify-email/request")
def request_verification(request: Request):
    """Send (to the outbox) a fresh verification link for the signed-in user."""
    user = current_user(request)
    rows = db.read("SELECT email, email_verified_at FROM users WHERE id = %s", (user["id"],))
    if not rows or not rows[0][0]:
        raise HTTPException(409, "this account has no email address")
    email, verified = rows[0]
    if verified is not None:
        return {"ok": True, "verified": True}
    if not _email_request_allowed(request, email.lower()):
        raise HTTPException(429, "too many verification emails; try again later")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM email_verifications WHERE user_id = %s "
                "AND created_at > now() - interval '1 hour'",
                (user["id"],),
            )
            if cur.fetchone()[0] >= EMAIL_REQUESTS_PER_ADDRESS_HOUR:
                raise HTTPException(429, "too many verification emails; try again later")
            token = _issue_verification(cur, user["id"], email, request)
    _send_verification(email, user["id"], token)
    audit(user["id"], "auth.verify.request", "user", user["id"])
    return {"ok": True, "verified": False, "delivery": "outbox"}


@router.post("/auth/verify-email/confirm")
def confirm_verification(payload: TokenBody):
    """Redeem a verification link. Needs no session: the token is the proof.
    Single use; only valid while the account's address is still the one the
    link was sent to."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT v.token_hash, v.user_id, v.email, v.used_at, v.expires_at, u.email "
                "FROM email_verifications v JOIN users u ON u.id = v.user_id "
                "WHERE v.token_hash = %s FOR UPDATE OF v",
                (_token_hash(payload.token.strip()),),
            )
            row = cur.fetchone()
            now = datetime.datetime.now(datetime.timezone.utc)
            if (row is None or row[3] is not None or row[4] < now
                    or (row[5] or "").lower() != (row[2] or "").lower()):
                raise HTTPException(400, "verification link is not valid or has expired")
            cur.execute("UPDATE email_verifications SET used_at = now() WHERE token_hash = %s",
                        (row[0],))
            cur.execute(
                "UPDATE users SET email_verified_at = COALESCE(email_verified_at, now()), "
                "email_verified_via = COALESCE(email_verified_via, 'link') WHERE id = %s",
                (row[1],),
            )
    audit(str(row[1]), "auth.verify.confirm", "user", str(row[1]))
    return {"ok": True, "verified": True}


# --- self-service password reset ------------------------------------------------

FORGOT_ANSWER = {
    "ok": True,
    "message": "If an account uses that address, a reset link has been sent to it.",
}


@router.post("/auth/forgot-password")
def forgot_password(request: Request, payload: ForgotPassword):
    """Start a self-service reset. The answer never says whether the address
    has an account. The link goes to the email outbox (no delivery provider is
    configured), is stored hashed, works once and expires in an hour."""
    email = payload.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "a valid email is required")
    if not _email_request_allowed(request, email):
        return FORGOT_ANSWER
    token = secrets.token_urlsafe(32)
    _, ip = _session_meta(request)
    user_id = None
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, password_hash IS NOT NULL FROM users WHERE lower(email) = %s",
                (email,),
            )
            row = cur.fetchone()
            if row is not None and row[1]:
                cur.execute(
                    "SELECT count(*) FROM password_resets WHERE user_id = %s "
                    "AND created_by IS NULL AND created_at > now() - interval '1 hour'",
                    (row[0],),
                )
                if cur.fetchone()[0] < EMAIL_REQUESTS_PER_ADDRESS_HOUR:
                    cur.execute(
                        "INSERT INTO password_resets (token_hash, user_id, created_by, "
                        "expires_at, request_ip) VALUES (%s, %s, NULL, "
                        "now() + make_interval(mins => %s), %s)",
                        (_token_hash(token), row[0], RESET_MINUTES, ip),
                    )
                    user_id = str(row[0])
    if user_id is not None:
        from . import email_outbox

        url = f"{settings.web_origin}/reset?token={token}"
        email_outbox.queue(
            email, "password_reset", "Reset your ClipDesk password",
            f"Someone asked to reset the password for this ClipDesk account.\n\n{url}\n\n"
            f"The link works once and expires in {RESET_MINUTES} minutes. If it was not "
            "you, ignore this message; your password has not changed.",
            user_id=user_id, expires_hours=1,
        )
        audit(user_id, "auth.reset.request", "user", user_id)
    return FORGOT_ANSWER


# --- sessions -------------------------------------------------------------------

@router.get("/auth/sessions")
def list_sessions(request: Request):
    """The signed-in user's active sessions. Never returns a token or its hash."""
    user = current_user(request)
    rows = db.read(
        "SELECT id, created_at, last_seen_at, expires_at, user_agent, ip FROM sessions "
        "WHERE user_id = %s AND expires_at > now() "
        "ORDER BY COALESCE(last_seen_at, created_at) DESC LIMIT 100",
        (user["id"],),
    )
    return {"items": [
        {"id": str(r[0]) if r[0] else None,
         "created_at": r[1].isoformat() if r[1] else None,
         "last_seen_at": r[2].isoformat() if r[2] else None,
         "expires_at": r[3].isoformat() if r[3] else None,
         "user_agent": r[4], "network": r[5],
         "current": bool(r[0]) and str(r[0]) == user.get("session_id")}
        for r in rows
    ]}


@router.post("/auth/sessions/{session_id}/revoke")
def revoke_session(session_id: str, request: Request, response: Response):
    import uuid as _uuid

    user = current_user(request)
    try:
        sid = str(_uuid.UUID(session_id))
    except (ValueError, TypeError):
        raise HTTPException(404, "session not found")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE id = %s AND user_id = %s RETURNING id",
                        (sid, user["id"]))
            if cur.fetchone() is None:
                raise HTTPException(404, "session not found")
    audit(user["id"], "auth.session.revoke", "session", sid)
    current = sid == user.get("session_id")
    if current:
        response.delete_cookie(settings.session_cookie, path="/")
    return {"revoked": True, "current": current}


@router.post("/auth/sessions/revoke-others")
def revoke_other_sessions(request: Request):
    user = current_user(request)
    token = request.cookies.get(settings.session_cookie) or ""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE user_id = %s AND token <> %s",
                        (user["id"], hash_token(token)))
            count = cur.rowcount
    audit(user["id"], "auth.session.revoke_others", "user", user["id"], {"count": count})
    return {"revoked": count}


# --- routers mounted through this one ---------------------------------------
# Mounted here (not in main.py) so the auth owner can add them without editing
# the shared app module; they get the same CSRF dependency as this router.
# /hooks/* paths stay CSRF-exempt by csrf_protect's path rule.
from . import billing as _billing  # noqa: E402
from . import email_outbox as _email_outbox  # noqa: E402
from . import orgs as _orgs  # noqa: E402
from . import user_limits as _user_limits  # noqa: E402

router.include_router(_orgs.router)
router.include_router(_billing.router)
router.include_router(_email_outbox.router)
router.include_router(_user_limits.router)
