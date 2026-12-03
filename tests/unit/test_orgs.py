"""Organizations: roles, consent-based membership, tenant scoping and the
migrations that introduce them.

Hermetic: the database is a scripted fake. The cross-organization guarantees
run for real over HTTP in tests/acceptance/test_org_isolation.py.
"""
import contextlib
import datetime
import inspect
import pathlib
import re
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import director, ideas, orgs, worker_protocol  # noqa: E402

ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BOB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ORG = "11111111-1111-1111-1111-111111111111"


def _status(call) -> int:
    with pytest.raises(HTTPException) as caught:
        call()
    return caught.value.status_code


class _Req:
    def __init__(self, user):
        self.user = user


class _Script:
    """A cursor that answers statements by substring, in order of the rules."""

    def __init__(self, rules):
        self.rules, self.log, self.row, self.rowcount = rules, [], None, 0

    @contextlib.contextmanager
    def session(self):
        script = self

        class Cur:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=()):
                sql = " ".join(sql.split())
                script.log.append((sql, params))
                for needle, answer in script.rules:
                    if needle in sql:
                        script.row = answer(params) if callable(answer) else answer
                        return
                script.row = None

            def fetchone(self):
                return script.row

        class Conn:
            def cursor(self):
                return Cur()

        yield Conn()


def _now(**delta):
    return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(**delta)


@pytest.fixture
def as_user(monkeypatch):
    def use(user_id, role="creator", **extra):
        monkeypatch.setattr(orgs, "current_user",
                            lambda request: {"id": user_id, "role": role, **extra})
        monkeypatch.setattr(orgs, "audit", lambda *a, **k: None)
    return use


# --- roles ----------------------------------------------------------------------

def test_require_manager_hides_foreign_orgs_and_refuses_plain_members(monkeypatch):
    roles = {}
    monkeypatch.setattr(orgs, "role_in", lambda uid, org: roles.get(uid))
    assert _status(lambda: orgs.require_manager({"id": ALICE, "role": "creator"}, ORG)) == 404
    roles[ALICE] = "member"
    assert _status(lambda: orgs.require_manager({"id": ALICE, "role": "creator"}, ORG)) == 403
    roles[ALICE] = "admin"
    assert orgs.require_manager({"id": ALICE, "role": "creator"}, ORG) == "admin"
    assert _status(lambda: orgs.require_manager({"id": ALICE, "role": "creator"}, "x")) == 404


def test_the_platform_admin_is_global(monkeypatch):
    monkeypatch.setattr(orgs, "role_in", lambda uid, org: None)
    monkeypatch.setattr(orgs.db, "read", lambda sql, p: [(1,)])
    assert orgs.require_manager({"id": ALICE, "role": "admin"}, ORG) == "owner"
    assert orgs.peer_user_ids({"id": ALICE, "role": "admin"}) is None


def test_peers_are_everyone_who_shares_an_organization(monkeypatch):
    monkeypatch.setattr(orgs.db, "read", lambda sql, p: [(BOB,), (ALICE,)])
    assert orgs.peer_user_ids({"id": ALICE, "role": "director"}) == sorted([ALICE, BOB])


def test_an_org_admin_cannot_invite_or_promote_owners_and_admins(monkeypatch, as_user):
    as_user(ALICE)
    monkeypatch.setattr(orgs, "require_manager", lambda user, org: "admin")
    with pytest.raises(HTTPException) as caught:
        orgs.invite_member(ORG, _Req(ALICE), orgs.NewInvite(email="x@example.com", role="admin"))
    assert caught.value.status_code == 403
    monkeypatch.setattr(orgs, "role_in", lambda uid, org: "member")
    assert _status(lambda: orgs.change_member_role(
        ORG, BOB, _Req(ALICE), orgs.MemberRole(role="owner"))) == 403
    monkeypatch.setattr(orgs, "role_in", lambda uid, org: "owner")
    assert _status(lambda: orgs.change_member_role(
        ORG, BOB, _Req(ALICE), orgs.MemberRole(role="member"))) == 403


# --- consent-based membership ---------------------------------------------------

def _invite_row(email="bob@example.com", expires=None, accepted=None, revoked=None):
    return ("inv-1", ORG, email, "member", expires or _now(days=1), accepted, revoked)


def test_only_the_invited_verified_address_can_accept(monkeypatch, as_user):
    as_user(BOB)
    me = {"email": "carol@example.com", "verified": _now()}
    fake = _Script([
        ("FROM organization_invites i WHERE i.token_hash", lambda p: _invite_row()),
        ("SELECT lower(email), email_verified_at FROM users",
         lambda p: (me["email"], me["verified"])),
    ])
    monkeypatch.setattr(orgs, "db", fake)
    body = orgs.AcceptInvite(token="t" * 20)
    assert _status(lambda: orgs.accept_invite(_Req(BOB), body)) == 400   # wrong address
    me.update(email="bob@example.com", verified=None)
    assert _status(lambda: orgs.accept_invite(_Req(BOB), body)) == 403   # unverified
    me["verified"] = _now()
    assert orgs.accept_invite(_Req(BOB), body) == {"organization_id": ORG, "role": "member"}
    inserted = [p for sql, p in fake.log if sql.startswith("INSERT INTO organization_members")]
    assert inserted == [(ORG, BOB, "member")]
    # The token is looked up by its hash, never stored or compared raw.
    lookup = next(p for sql, p in fake.log if "i.token_hash" in sql)
    assert lookup == (orgs._hash("t" * 20),)


@pytest.mark.parametrize("row", [
    None, _invite_row(expires=_now(seconds=-1)), _invite_row(accepted=_now()),
    _invite_row(revoked=_now()),
])
def test_expired_used_or_revoked_invites_are_refused(monkeypatch, as_user, row):
    as_user(BOB)
    monkeypatch.setattr(orgs, "db", _Script([
        ("FROM organization_invites i WHERE i.token_hash", row)]))
    assert _status(lambda: orgs.accept_invite(_Req(BOB), orgs.AcceptInvite(token="t" * 20))) == 400


def test_the_last_owner_cannot_leave_and_removal_unshares_devices(monkeypatch, as_user):
    as_user(ALICE)
    monkeypatch.setattr(orgs, "require_manager", lambda user, org: "owner")
    monkeypatch.setattr(orgs, "role_in", lambda uid, org: "member")
    owners = {"n": 1}
    fake = _Script([
        ("SELECT personal_owner_id FROM organizations", (None,)),
        ("SELECT role FROM organization_members", lambda p: ("owner" if p[1] == ALICE
                                                             else "member",)),
        ("role = 'owner'", lambda p: (owners["n"],)),
    ])
    monkeypatch.setattr(orgs, "db", fake)
    monkeypatch.setattr(orgs, "require_member", lambda user, org: "owner")
    assert _status(lambda: orgs.remove_member(ORG, ALICE, _Req(ALICE))) == 409
    assert orgs.remove_member(ORG, BOB, _Req(ALICE)) == {"removed": True}
    sqls = [sql for sql, _ in fake.log]
    assert any(s.startswith("UPDATE worker_devices SET shared = false, organization_id = NULL")
               for s in sqls)
    assert any("active_organization_id = o.id" in s for s in sqls)


def test_the_owner_cannot_leave_their_personal_organization(monkeypatch, as_user):
    as_user(ALICE)
    monkeypatch.setattr(orgs, "require_member", lambda user, org: "owner")
    monkeypatch.setattr(orgs, "db", _Script([
        ("SELECT personal_owner_id FROM organizations", (ALICE,))]))
    assert _status(lambda: orgs.remove_member(ORG, ALICE, _Req(ALICE))) == 409


def test_create_personal_is_idempotent():
    fake = _Script([
        ("INSERT INTO organizations", None),               # ON CONFLICT DO NOTHING
        ("SELECT id FROM organizations WHERE personal_owner_id", (ORG,)),
    ])
    with fake.session() as conn:
        with conn.cursor() as cur:
            assert orgs.create_personal(cur, ALICE, "Alice", "a@example.com") == ORG
    sqls = [sql for sql, _ in fake.log]
    assert "ON CONFLICT (personal_owner_id) DO NOTHING" in sqls[0]
    assert any("ON CONFLICT (organization_id, user_id) DO NOTHING" in s for s in sqls)
    assert any("active_organization_id IS NULL" in s for s in sqls)
    assert orgs.personal_name("", "bob@example.com") == "bob (personal)"


# --- tenant scoping of shared surfaces ------------------------------------------

def test_assignment_requires_one_shared_organization(monkeypatch):
    pairs = {(ALICE, BOB)}
    monkeypatch.setattr(orgs, "share_an_org",
                        lambda a, b: a == b or (a, b) in pairs or (b, a) in pairs)
    director_user = {"id": ALICE, "role": "director"}
    assert ideas._same_tenant(director_user, {"owner_id": BOB})
    assert not ideas._same_tenant(director_user, {"owner_id": "carol"})
    assert not ideas._same_tenant(director_user, {"owner_id": BOB}, "carol")
    assert ideas._same_tenant(director_user, {"owner_id": BOB}, BOB)
    assert not ideas._same_tenant(director_user, {"owner_id": None, "channel_id": None})
    assert ideas._same_tenant({"id": ALICE, "role": "admin"}, {"owner_id": "carol"})


def test_director_today_filters_every_query_by_peers(monkeypatch):
    peers = [ALICE, BOB]
    monkeypatch.setattr(orgs, "peer_user_ids", lambda user: peers)
    log = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=()):
            log.append((" ".join(sql.split()), params))

        def fetchall(self):
            return []

    class Conn:
        def cursor(self):
            return Cur()

    @contextlib.contextmanager
    def session():
        yield Conn()

    monkeypatch.setattr(director.db, "session", session)
    director.today({"id": ALICE, "role": "director"})
    assert len(log) >= 8
    for sql, params in log:
        assert "uuid[]" in sql, sql
        assert peers in list(params), sql


def test_claim_sql_scopes_sharing_to_organization_members():
    source = inspect.getsource(worker_protocol.claim_jobs)
    assert "organization_members m" in source and "m.organization_id = %s::uuid" in source
    assert "(j.user_id = %s::uuid OR %s)" not in source
    assert "require_admin(request)" in inspect.getsource(worker_protocol.list_devices)
    assert "require_admin(request)" in inspect.getsource(worker_protocol.create_device)


# --- migrations -----------------------------------------------------------------

MIGRATIONS = ("0072_organizations.sql", "0073_plans_billing.sql",
              "0074_auth_tokens_sessions.sql")


@pytest.mark.parametrize("name", MIGRATIONS)
def test_new_migrations_are_additive_and_idempotent(name):
    sql = (ROOT / "api/app/migrations" / name).read_text()
    body = re.sub(r"--[^\n]*", "", sql)
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN|INDEX|CONSTRAINT)\b|\bTRUNCATE\b|\bDELETE\s+FROM\b|\bRENAME\b", body, re.I)
    assert not re.search(r"ALTER\s+COLUMN", body, re.I)
    for stmt in re.findall(r"CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)\b[^;(]*", body, re.I):
        assert "IF NOT EXISTS" in stmt.upper(), stmt
    # ADD COLUMN outside a DO-guarded block must be IF NOT EXISTS.
    unguarded = re.sub(r"DO \$\$.*?\$\$;", "", body, flags=re.S)
    for stmt in re.findall(r"ADD\s+COLUMN[^\n]*", unguarded, re.I):
        assert "IF NOT EXISTS" in stmt.upper(), stmt
    for stmt in re.findall(r"INSERT\s+INTO.*?;", unguarded, re.S | re.I):
        assert "ON CONFLICT" in stmt.upper(), stmt


def test_backfill_gives_every_user_a_personal_org_once():
    sql = (ROOT / "api/app/migrations/0072_organizations.sql").read_text()
    assert "WHERE NOT EXISTS (SELECT 1 FROM organizations o WHERE o.personal_owner_id = u.id)" in sql
    assert "u.active_organization_id IS NULL" in sql
    assert "d.organization_id IS NULL" in sql
