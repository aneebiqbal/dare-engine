"""Transactional email without delivery: an outbox table and a viewer.

No SMTP server or email provider is configured, and nothing here opens a
network connection. A message is written to ``email_outbox`` (migration 0074)
and stays there until it expires. Two readers exist:

- ``GET /auth/dev/outbox``: development only (``DEV_AUTH_ENABLED``, which the
  API refuses to start with in production). It lets a tester follow a
  verification or reset link on a local stack.
- ``GET /admin/email-outbox``: the platform admin, any environment. An admin
  can already issue reset links, so this grants nothing new.

Bodies may contain one-time links, so expired rows are purged on every write
and the dev viewer never lists anything past ``expires_at``. Wiring a real
provider later means replacing ``queue`` with a send (and keeping the row as
the delivery record); see docs/billing.md "Not activated".
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from . import db
from .config import settings
from .users import require_admin

router = APIRouter()

MAX_BODY = 8000


def queue(to_email: str, template: str, subject: str, body: str,
          user_id: str | None = None, expires_hours: int = 24) -> None:
    """Record one message for the outbox. Best effort: never raises, because
    a request must not fail (or reveal anything) because mail is not set up."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM email_outbox WHERE expires_at < now()")
                cur.execute(
                    "INSERT INTO email_outbox (to_email, user_id, template, subject, "
                    "body_text, expires_at) VALUES (%s, %s, %s, %s, %s, "
                    "now() + make_interval(hours => %s))",
                    (to_email.strip().lower()[:320], user_id, template[:40],
                     subject[:200], body[:MAX_BODY], max(1, int(expires_hours))),
                )
    except Exception:  # noqa: BLE001 - mail is optional; the caller's answer is not
        pass


def _rows(where: str, params: tuple, limit: int) -> list[dict]:
    rows = db.read(
        "SELECT id, to_email, template, subject, body_text, status, created_at, expires_at "
        f"FROM email_outbox WHERE expires_at > now() {where} "
        "ORDER BY created_at DESC LIMIT %s",
        (*params, limit),
    )
    return [
        {"id": str(r[0]), "to": r[1], "template": r[2], "subject": r[3], "body": r[4],
         "status": r[5], "created_at": r[6].isoformat(), "expires_at": r[7].isoformat()}
        for r in rows
    ]


@router.get("/auth/dev/outbox")
def dev_outbox(request: Request):
    """Development viewer. 404 unless DEV_AUTH_ENABLED (never in production)."""
    if not settings.dev_auth_enabled or settings.app_env == "production":
        raise HTTPException(404, "not found")
    email = (request.query_params.get("email") or "").strip().lower()
    if email:
        return {"items": _rows("AND lower(to_email) = %s", (email,), 50),
                "delivery": "none (development outbox)"}
    return {"items": _rows("", (), 50), "delivery": "none (development outbox)"}


@router.get("/admin/email-outbox")
def admin_outbox(request: Request):
    require_admin(request)
    return {"items": _rows("", (), 100), "delivery": "none (outbox only)"}
