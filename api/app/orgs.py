"""Organizations: the tenant boundary.

Model (migration 0072):

- Every user has exactly one *personal* organization (``personal_owner_id``),
  created at sign-up and backfilled for existing accounts. Team organizations
  are created by any user, who becomes their owner.
- ``organization_members.role`` is ``owner`` | ``admin`` | ``member``. Owners and
  admins administer only their own organization: members, invites and device
  sharing. An org role grants nothing outside that organization.
- Membership is by consent: an owner/admin invites an email address and only a
  signed-in, email-verified account with that address can accept. (Adding a
  user without consent would let the inviter's shared computer read that user's
  prompts.)
- ``users.role = 'admin'`` is the *platform superadmin*. It is global by design:
  it operates the deployment (keys, jobs, users, billing test transitions) and
  can act in any organization. It is not an organization role.

What is shared inside an organization, and nothing else:

- shared computers (``worker_devices.organization_id``): a shared device claims
  model jobs only from members of its one organization;
- production assignment and the director/editor views: a director or editor
  sees and assigns only work owned by people who share an organization with
  them.

Channels, ideas, research and scripts stay owned by one user, as before.
"""
from __future__ import annotations

import datetime
import hashlib
import secrets

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import db
from .config import settings
from .users import audit, current_user

router = APIRouter()

ORG_ROLES = ("owner", "admin", "member")
MANAGER_ROLES = ("owner", "admin")
INVITE_DAYS = 7
MAX_ORGS_PER_USER = 20


class NewOrg(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class NewInvite(BaseModel):
    email: str
    role: str = "member"


class AcceptInvite(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class MemberRole(BaseModel):
    role: str


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_platform_admin(user: dict | None) -> bool:
    return (user or {}).get("role") == "admin"


def personal_name(display_name: str | None, email: str | None) -> str:
    base = (display_name or "").strip() or (email or "").split("@", 1)[0].strip() or "Personal"
    return f"{base[:60]} (personal)"


# --- creation (called inside the caller's transaction) ---------------------

def create_personal(cur, user_id: str, display_name: str | None = None,
                    email: str | None = None) -> str:
    """Create (or find) the user's personal organization, make them its owner
    and their active organization. Idempotent; runs in the caller's
    transaction so a sign-up never leaves a user without an organization."""
    cur.execute(
        "INSERT INTO organizations (name, personal_owner_id, created_by) "
        "VALUES (%s, %s, %s) ON CONFLICT (personal_owner_id) DO NOTHING RETURNING id",
        (personal_name(display_name, email), user_id, user_id),
    )
    row = cur.fetchone()
    if row is None:
        cur.execute("SELECT id FROM organizations WHERE personal_owner_id = %s", (user_id,))
        row = cur.fetchone()
    org_id = str(row[0])
    cur.execute(
        "INSERT INTO organization_members (organization_id, user_id, role) "
        "VALUES (%s, %s, 'owner') ON CONFLICT (organization_id, user_id) DO NOTHING",
        (org_id, user_id),
    )
    cur.execute(
        "UPDATE users SET active_organization_id = %s "
        "WHERE id = %s AND active_organization_id IS NULL",
        (org_id, user_id),
    )
    return org_id


def ensure_personal(user: dict) -> str | None:
    """Make sure a user created by some other path (create_admin, an older
    client) has a personal organization. Best effort: never raises."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                return create_personal(cur, user["id"], user.get("display_name"),
                                       user.get("email"))
    except Exception:  # noqa: BLE001 - membership is repaired on the next call
        return None


# --- reads -------------------------------------------------------------------

def role_in(user_id: str, org_id: str) -> str | None:
    try:
        rows = db.read(
            "SELECT role FROM organization_members WHERE organization_id = %s::uuid "
            "AND user_id = %s::uuid",
            (org_id, user_id),
        )
    except Exception:  # noqa: BLE001 - a malformed id is simply not a member
        return None
    return rows[0][0] if rows else None


def memberships(user_id: str) -> list[dict]:
    rows = db.read(
        "SELECT o.id, o.name, m.role, o.personal_owner_id IS NOT NULL, "
        "(u.active_organization_id = o.id), "
        "(SELECT count(*) FROM organization_members x WHERE x.organization_id = o.id), "
        "COALESCE(op.plan_code, NULL), op.status "
        "FROM organization_members m JOIN organizations o ON o.id = m.organization_id "
        "JOIN users u ON u.id = m.user_id "
        "LEFT JOIN organization_plans op ON op.organization_id = o.id "
        "WHERE m.user_id = %s ORDER BY (o.personal_owner_id IS NOT NULL) DESC, o.name",
        (user_id,),
    )
    return [
        {"id": str(r[0]), "name": r[1], "role": r[2], "personal": bool(r[3]),
         "active": bool(r[4]), "members": int(r[5]), "plan": r[6], "plan_status": r[7]}
        for r in rows
    ]


def active_org(user: dict) -> dict | None:
    """The organization the user is working in, creating the personal one
    when a legacy account has none."""
    items = memberships(user["id"])
    if not items:
        ensure_personal(user)
        items = memberships(user["id"])
    active = next((o for o in items if o["active"]), None)
    return active or (items[0] if items else None)


def peer_user_ids(user: dict) -> list[str] | None:
    """Every user who shares at least one organization with ``user``
    (including the user). ``None`` means unrestricted (platform admin)."""
    if is_platform_admin(user):
        return None
    rows = db.read(
        "SELECT DISTINCT m2.user_id FROM organization_members m1 "
        "JOIN organization_members m2 ON m2.organization_id = m1.organization_id "
        "WHERE m1.user_id = %s",
        (user["id"],),
    )
    ids = {str(r[0]) for r in rows}
    ids.add(str(user["id"]))
    return sorted(ids)


def share_an_org(user_a: str, user_b: str) -> bool:
    if str(user_a) == str(user_b):
        return True
    try:
        rows = db.read(
            "SELECT 1 FROM organization_members m1 JOIN organization_members m2 "
            "ON m2.organization_id = m1.organization_id "
            "WHERE m1.user_id = %s::uuid AND m2.user_id = %s::uuid LIMIT 1",
            (user_a, user_b),
        )
    except Exception:  # noqa: BLE001 - a malformed id shares nothing
        return False
    return bool(rows)


def require_manager(user: dict, org_id: str) -> str:
    """The caller's role in ``org_id`` when it is owner/admin, else 404/403.

    A non-member gets 404 (the organization's existence is not disclosed); a
    plain member gets 403. The platform admin passes as ``owner``.
    """
    if is_platform_admin(user):
        if not db.read("SELECT 1 FROM organizations WHERE id = %s::uuid", (_uuid(org_id),)):
            raise HTTPException(404, "organization not found")
        return "owner"
    role = role_in(user["id"], _uuid(org_id))
    if role is None:
        raise HTTPException(404, "organization not found")
    if role not in MANAGER_ROLES:
        raise HTTPException(403, "only an organization owner or admin can do that")
    return role


def require_member(user: dict, org_id: str) -> str:
    if is_platform_admin(user):
        return "owner"
    role = role_in(user["id"], _uuid(org_id))
    if role is None:
        raise HTTPException(404, "organization not found")
    return role


def _uuid(value: str) -> str:
    import uuid

    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, "organization not found")


# --- endpoints: my organizations -------------------------------------------

@router.get("/me/organizations")
def my_organizations(request: Request):
    user = current_user(request)
    if not memberships(user["id"]):
        ensure_personal(user)
    return {"items": memberships(user["id"]),
            "platform_admin": is_platform_admin(user)}


@router.post("/me/organizations")
def create_organization(request: Request, payload: NewOrg):
    user = current_user(request)
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, "a name is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM organization_members WHERE user_id = %s AND role = 'owner'",
                (user["id"],),
            )
            if cur.fetchone()[0] >= MAX_ORGS_PER_USER:
                raise HTTPException(429, "you own too many organizations")
            cur.execute(
                "INSERT INTO organizations (name, created_by) VALUES (%s, %s) RETURNING id",
                (name, user["id"]),
            )
            org_id = str(cur.fetchone()[0])
            cur.execute(
                "INSERT INTO organization_members (organization_id, user_id, role) "
                "VALUES (%s, %s, 'owner')",
                (org_id, user["id"]),
            )
    audit(user["id"], "org.create", "organization", org_id, {"name": name})
    return {"id": org_id, "name": name, "role": "owner", "personal": False}


@router.post("/me/organizations/{org_id}/activate")
def activate_organization(org_id: str, request: Request):
    user = current_user(request)
    org_id = _uuid(org_id)
    if role_in(user["id"], org_id) is None:
        raise HTTPException(404, "organization not found")
    db.write_one("UPDATE users SET active_organization_id = %s WHERE id = %s",
                 (org_id, user["id"]))
    audit(user["id"], "org.activate", "organization", org_id)
    return {"id": org_id, "active": True}


# --- endpoints: one organization ---------------------------------------------

@router.get("/organizations/{org_id}")
def get_organization(org_id: str, request: Request):
    user = current_user(request)
    org_id = _uuid(org_id)
    role = require_member(user, org_id)
    rows = db.read(
        "SELECT o.id, o.name, o.personal_owner_id, o.created_at, op.plan_code, op.status "
        "FROM organizations o LEFT JOIN organization_plans op ON op.organization_id = o.id "
        "WHERE o.id = %s",
        (org_id,),
    )
    if not rows:
        raise HTTPException(404, "organization not found")
    org = rows[0]
    members = db.read(
        "SELECT u.id, u.email, u.display_name, m.role, m.created_at "
        "FROM organization_members m JOIN users u ON u.id = m.user_id "
        "WHERE m.organization_id = %s ORDER BY m.created_at",
        (org_id,),
    )
    devices = db.read(
        "SELECT d.id, d.name, d.user_id, d.last_seen_at FROM worker_devices d "
        "WHERE d.organization_id = %s AND d.shared AND d.status = 'paired'",
        (org_id,),
    )
    return {
        "id": str(org[0]), "name": org[1], "personal": org[2] is not None,
        "created_at": org[3].isoformat() if org[3] else None,
        "plan": org[4], "plan_status": org[5], "my_role": role,
        "members": [
            {"user_id": str(m[0]), "email": m[1], "display_name": m[2], "role": m[3],
             "joined_at": m[4].isoformat() if m[4] else None}
            for m in members
        ],
        "shared_devices": [
            {"id": str(d[0]), "name": d[1], "owner_id": str(d[2]),
             "last_seen_at": d[3].isoformat() if d[3] else None}
            for d in devices
        ],
    }


@router.patch("/organizations/{org_id}")
def rename_organization(org_id: str, request: Request, payload: Rename):
    user = current_user(request)
    org_id = _uuid(org_id)
    require_manager(user, org_id)
    db.write_one("UPDATE organizations SET name = %s WHERE id = %s",
                 (payload.name.strip(), org_id))
    audit(user["id"], "org.rename", "organization", org_id, {"name": payload.name.strip()})
    return {"id": org_id, "name": payload.name.strip()}


@router.post("/organizations/{org_id}/invites")
def invite_member(org_id: str, request: Request, payload: NewInvite):
    from .auth import EMAIL
    from . import email_outbox, user_limits

    user = current_user(request)
    org_id = _uuid(org_id)
    my_role = require_manager(user, org_id)
    email = payload.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "a valid email is required")
    if payload.role not in ORG_ROLES:
        raise HTTPException(422, f"role must be one of: {', '.join(ORG_ROLES)}")
    if payload.role in MANAGER_ROLES and my_role != "owner":
        raise HTTPException(403, "only an owner can invite an owner or admin")
    user_limits.enforce_members(user, org_id)
    token = secrets.token_urlsafe(32)
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=INVITE_DAYS)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM organization_members m JOIN users u ON u.id = m.user_id "
                "WHERE m.organization_id = %s AND lower(u.email) = %s",
                (org_id, email),
            )
            if cur.fetchone():
                raise HTTPException(409, "that person is already a member")
            cur.execute(
                "SELECT count(*) FROM organization_invites WHERE organization_id = %s "
                "AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now()",
                (org_id,),
            )
            if cur.fetchone()[0] >= 50:
                raise HTTPException(429, "too many open invites; revoke some first")
            cur.execute(
                "INSERT INTO organization_invites (organization_id, email, role, token_hash, "
                "invited_by, expires_at) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (org_id, email, payload.role, _hash(token), user["id"], expires),
            )
            invite_id = str(cur.fetchone()[0])
            cur.execute("SELECT name FROM organizations WHERE id = %s", (org_id,))
            org_name = cur.fetchone()[0]
    url = f"{settings.web_origin}/settings/organization?invite={token}"
    email_outbox.queue(
        email, "org_invite", f"You are invited to {org_name} on ClipDesk",
        f"{user.get('display_name') or 'A ClipDesk user'} invited you to join "
        f"{org_name} as {payload.role}.\n\nSign in with this address and open:\n{url}\n\n"
        f"The link expires in {INVITE_DAYS} days. Joining lets this organization's "
        "shared computers run your model jobs and lets its directors assign you work.",
        expires_hours=INVITE_DAYS * 24,
    )
    audit(user["id"], "org.invite", "organization", org_id,
          {"invite_id": invite_id, "role": payload.role})
    return {"id": invite_id, "email": email, "role": payload.role,
            "expires_at": expires.isoformat(), "url": url}


@router.get("/organizations/{org_id}/invites")
def list_invites(org_id: str, request: Request):
    user = current_user(request)
    org_id = _uuid(org_id)
    require_manager(user, org_id)
    rows = db.read(
        "SELECT id, email, role, created_at, expires_at, accepted_at, revoked_at "
        "FROM organization_invites WHERE organization_id = %s ORDER BY created_at DESC LIMIT 100",
        (org_id,),
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    return {"items": [
        {"id": str(r[0]), "email": r[1], "role": r[2],
         "created_at": r[3].isoformat(), "expires_at": r[4].isoformat(),
         "state": ("accepted" if r[5] else "revoked" if r[6]
                   else "expired" if r[4] < now else "open")}
        for r in rows
    ]}


@router.post("/organizations/{org_id}/invites/{invite_id}/revoke")
def revoke_invite(org_id: str, invite_id: str, request: Request):
    user = current_user(request)
    org_id = _uuid(org_id)
    require_manager(user, org_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE organization_invites SET revoked_at = now() WHERE id = %s::uuid "
                "AND organization_id = %s AND accepted_at IS NULL AND revoked_at IS NULL "
                "RETURNING id",
                (_uuid(invite_id), org_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "invite not found")
    audit(user["id"], "org.invite.revoke", "organization", org_id, {"invite_id": invite_id})
    return {"id": invite_id, "revoked": True}


@router.post("/organizations/invites/accept")
def accept_invite(request: Request, payload: AcceptInvite):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT i.id, i.organization_id, i.email, i.role, i.expires_at, "
                "i.accepted_at, i.revoked_at FROM organization_invites i "
                "WHERE i.token_hash = %s FOR UPDATE",
                (_hash(payload.token.strip()),),
            )
            row = cur.fetchone()
            now = datetime.datetime.now(datetime.timezone.utc)
            if row is None or row[5] or row[6] or row[4] < now:
                raise HTTPException(400, "invite is not valid or has expired")
            cur.execute("SELECT lower(email), email_verified_at FROM users WHERE id = %s",
                        (user["id"],))
            me = cur.fetchone()
            if not me or me[0] != row[2].lower():
                # Same answer as an unknown token: the invite is not for you.
                raise HTTPException(400, "invite is not valid or has expired")
            if me[1] is None:
                raise HTTPException(403, "verify your email address before joining an organization")
            cur.execute(
                "INSERT INTO organization_members (organization_id, user_id, role) "
                "VALUES (%s, %s, %s) ON CONFLICT (organization_id, user_id) DO NOTHING",
                (row[1], user["id"], row[3]),
            )
            cur.execute(
                "UPDATE organization_invites SET accepted_at = now(), accepted_by = %s "
                "WHERE id = %s",
                (user["id"], row[0]),
            )
    audit(user["id"], "org.join", "organization", str(row[1]), {"role": row[3]})
    return {"organization_id": str(row[1]), "role": row[3]}


@router.patch("/organizations/{org_id}/members/{member_id}")
def change_member_role(org_id: str, member_id: str, request: Request, payload: MemberRole):
    user = current_user(request)
    org_id = _uuid(org_id)
    member_id = _uuid(member_id)
    my_role = require_manager(user, org_id)
    if payload.role not in ORG_ROLES:
        raise HTTPException(422, f"role must be one of: {', '.join(ORG_ROLES)}")
    current = role_in(member_id, org_id)
    if current is None:
        raise HTTPException(404, "member not found")
    if my_role != "owner" and (payload.role in MANAGER_ROLES or current in MANAGER_ROLES):
        raise HTTPException(403, "only an owner can grant or change owner and admin roles")
    with db.session() as conn:
        with conn.cursor() as cur:
            if current == "owner" and payload.role != "owner":
                _refuse_last_owner(cur, org_id)
            cur.execute(
                "UPDATE organization_members SET role = %s WHERE organization_id = %s "
                "AND user_id = %s",
                (payload.role, org_id, member_id),
            )
    audit(user["id"], "org.member.role", "organization", org_id,
          {"user_id": member_id, "role": payload.role})
    return {"user_id": member_id, "role": payload.role}


@router.delete("/organizations/{org_id}/members/{member_id}")
def remove_member(org_id: str, member_id: str, request: Request):
    """Remove a member (owner/admin), or leave (any member, for themselves).

    Whatever the removed person shared with this organization stops at once:
    their devices shared to it are unshared, so they can no longer claim the
    organization's jobs."""
    user = current_user(request)
    org_id = _uuid(org_id)
    member_id = _uuid(member_id)
    leaving = member_id == str(user["id"])
    if leaving:
        if require_member(user, org_id) is None:
            raise HTTPException(404, "organization not found")
    else:
        my_role = require_manager(user, org_id)
        target = role_in(member_id, org_id)
        if target is None:
            raise HTTPException(404, "member not found")
        if target in MANAGER_ROLES and my_role != "owner":
            raise HTTPException(403, "only an owner can remove an owner or admin")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT personal_owner_id FROM organizations WHERE id = %s", (org_id,))
            org = cur.fetchone()
            if org is None:
                raise HTTPException(404, "organization not found")
            if org[0] is not None and str(org[0]) == member_id:
                raise HTTPException(409, "the owner cannot leave their personal organization")
            cur.execute(
                "SELECT role FROM organization_members WHERE organization_id = %s AND user_id = %s",
                (org_id, member_id),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "member not found")
            if row[0] == "owner":
                _refuse_last_owner(cur, org_id)
            cur.execute(
                "DELETE FROM organization_members WHERE organization_id = %s AND user_id = %s",
                (org_id, member_id),
            )
            cur.execute(
                "UPDATE worker_devices SET shared = false, organization_id = NULL "
                "WHERE user_id = %s AND organization_id = %s",
                (member_id, org_id),
            )
            cur.execute(
                "UPDATE users u SET active_organization_id = o.id FROM organizations o "
                "WHERE u.id = %s AND u.active_organization_id = %s "
                "AND o.personal_owner_id = u.id",
                (member_id, org_id),
            )
    audit(user["id"], "org.member.leave" if leaving else "org.member.remove",
          "organization", org_id, {"user_id": member_id})
    return {"removed": True}


def _refuse_last_owner(cur, org_id: str) -> None:
    cur.execute(
        "SELECT count(*) FROM organization_members WHERE organization_id = %s AND role = 'owner'",
        (org_id,),
    )
    if cur.fetchone()[0] <= 1:
        raise HTTPException(409, "an organization needs at least one owner")


# --- platform admin ----------------------------------------------------------

@router.get("/admin/organizations")
def admin_organizations(request: Request):
    """Platform superadmin only: every organization with its plan state."""
    from .users import require_admin

    require_admin(request)
    rows = db.read(
        "SELECT o.id, o.name, o.personal_owner_id IS NOT NULL, o.created_at, "
        "(SELECT count(*) FROM organization_members m WHERE m.organization_id = o.id), "
        "op.plan_code, op.status FROM organizations o "
        "LEFT JOIN organization_plans op ON op.organization_id = o.id "
        "ORDER BY o.created_at DESC LIMIT 500"
    )
    return {"items": [
        {"id": str(r[0]), "name": r[1], "personal": bool(r[2]),
         "created_at": r[3].isoformat() if r[3] else None, "members": int(r[4]),
         "plan": r[5], "plan_status": r[6]}
        for r in rows
    ]}
