"""Email verification, self-service password reset, the email outbox, session
management and account deletion confirmation.

Hermetic: the database is a scripted fake and no email is delivered anywhere
(there is no delivery code to call). Real end-to-end runs are in
tests/acceptance/test_org_isolation.py.
"""
import contextlib
import datetime
import hashlib
import inspect
import pathlib
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import account, auth, email_outbox, users  # noqa: E402
from app.ratelimit import SlidingWindow  # noqa: E402

UID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SID = "99999999-9999-9999-9999-999999999999"


def _status(call) -> int:
    with pytest.raises(HTTPException) as caught:
        call()
    return caught.value.status_code


def _now(**delta):
    return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(**delta)


class _Script:
    def __init__(self, rules):
        self.rules, self.log, self.row, self.rowcount = rules, [], None, 0

    @contextlib.contextmanager
    def session(self):
        script = self

        class Cur:
            rowcount = 0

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


class _Request:
    def __init__(self, ip="203.0.113.9", agent="Mozilla/5.0 Test", cookies=None):
        self.headers = {"user-agent": agent}
        self.client = type("C", (), {"host": ip})()
        self.cookies = cookies or {}


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(email_outbox, "queue",
                        lambda to, template, subject, body, **kw: sent.append(
                            {"to": to, "template": template, "body": body, **kw}))
    monkeypatch.setattr(auth, "audit", lambda *a, **k: None)
    monkeypatch.setattr(auth, "_email_ip_window", SlidingWindow(1000, 3600))
    monkeypatch.setattr(auth, "_email_addr_window", SlidingWindow(1000, 3600))
    return sent


# --- helpers ----------------------------------------------------------------------

def test_session_ip_is_stored_as_a_network_not_an_address():
    assert auth.coarse_ip("203.0.113.77") == "203.0.113.0/24"
    assert auth.coarse_ip("2001:db8:1234:5678::1") == "2001:db8:1234::/48"
    assert auth.coarse_ip("unknown") is None and auth.coarse_ip("not-an-ip") is None
    assert auth.coarse_ip(None) is None


def test_new_sessions_record_agent_and_network_but_only_the_token_hash():
    fake = _Script([])
    with fake.session() as conn:
        with conn.cursor() as cur:
            token = auth._new_session(cur, UID, _Request(agent="A" * 500 + "\x00"))
    sql, params = fake.log[0]
    assert "user_agent, ip, last_seen_at" in sql
    assert params[0] == users.hash_token(token) and token not in str(params)
    assert len(params[2]) == 200 and "\x00" not in params[2]
    assert params[3] == "203.0.113.0/24"


def test_current_user_touches_last_seen_in_the_same_statement():
    assert "UPDATE sessions SET last_seen_at = now()" in users._CURRENT_USER_SQL
    assert "make_interval(mins => %s)" in users._CURRENT_USER_SQL
    assert users.SESSION_TOUCH_MINUTES >= 1


# --- forgot password --------------------------------------------------------------

def test_forgot_password_answers_the_same_for_known_and_unknown_addresses(monkeypatch, outbox):
    fake = _Script([
        ("FROM users WHERE lower(email)", lambda p: (UID, True) if p[0] == "a@example.com" else None),
        ("SELECT count(*) FROM password_resets", (0,)),
    ])
    monkeypatch.setattr(auth, "db", fake)
    unknown = auth.forgot_password(_Request(), auth.ForgotPassword(email="nobody@example.com"))
    known = auth.forgot_password(_Request(), auth.ForgotPassword(email="A@Example.com "))
    assert unknown == known == auth.FORGOT_ANSWER
    assert len(outbox) == 1 and outbox[0]["template"] == "password_reset"
    link = next(w for w in outbox[0]["body"].split() if "/reset?token=" in w)
    token = link.split("token=", 1)[1]
    insert = next(p for sql, p in fake.log if sql.startswith("INSERT INTO password_resets"))
    # Stored hashed, self-service (created_by NULL), short-lived, with the network.
    assert insert[0] == hashlib.sha256(token.encode()).hexdigest() and token not in str(insert)
    assert insert[1] == UID and insert[2] == auth.RESET_MINUTES <= 60
    assert insert[3] == "203.0.113.0/24"


def test_forgot_password_is_rate_limited_without_revealing_it(monkeypatch, outbox):
    fake = _Script([
        ("FROM users WHERE lower(email)", (UID, True)),
        ("SELECT count(*) FROM password_resets", (auth.EMAIL_REQUESTS_PER_ADDRESS_HOUR,)),
    ])
    monkeypatch.setattr(auth, "db", fake)
    assert auth.forgot_password(_Request(), auth.ForgotPassword(email="a@example.com")) == \
        auth.FORGOT_ANSWER
    assert outbox == [] and not any(s.startswith("INSERT") for s, _ in fake.log)
    # The in-process window refuses before any query.
    monkeypatch.setattr(auth, "_email_addr_window", SlidingWindow(0, 3600))
    fake.log.clear()
    assert auth.forgot_password(_Request(), auth.ForgotPassword(email="a@example.com")) == \
        auth.FORGOT_ANSWER
    assert fake.log == []


def test_reset_is_single_use_kills_other_links_and_proves_the_address(monkeypatch):
    rows = {"used": None}
    fake = _Script([
        ("FROM password_resets WHERE token_hash", lambda p: ("h", UID, rows["used"],
                                                            _now(minutes=30), None)),
    ])
    monkeypatch.setattr(auth, "db", fake)
    from starlette.responses import Response

    auth.reset_password(auth.ResetPassword(token="t" * 30, new_password="x" * 12), Response())
    sqls = [s for s, _ in fake.log]
    assert any("used_at IS NULL AND token_hash <> %s" in s for s in sqls)
    assert any("email_verified_via = 'reset_link'" in s for s in sqls)
    assert any(s.startswith("DELETE FROM sessions") for s in sqls)
    rows["used"] = _now()
    assert _status(lambda: auth.reset_password(
        auth.ResetPassword(token="t" * 30, new_password="x" * 12), Response())) == 400


def test_an_admin_issued_reset_does_not_mark_the_address_verified(monkeypatch):
    fake = _Script([("FROM password_resets WHERE token_hash",
                     ("h", UID, None, _now(minutes=30), "admin-id"))])
    monkeypatch.setattr(auth, "db", fake)
    from starlette.responses import Response

    auth.reset_password(auth.ResetPassword(token="t" * 30, new_password="x" * 12), Response())
    assert not any("reset_link" in s for s, _ in fake.log)


# --- email verification -----------------------------------------------------------

@pytest.mark.parametrize("row", [
    None,
    ("h", UID, "a@example.com", _now(), _now(hours=1), "a@example.com"),          # used
    ("h", UID, "a@example.com", None, _now(seconds=-1), "a@example.com"),         # expired
    ("h", UID, "old@example.com", None, _now(hours=1), "new@example.com"),        # changed
])
def test_bad_verification_links_are_refused(monkeypatch, row):
    monkeypatch.setattr(auth, "db", _Script([("FROM email_verifications v", row)]))
    monkeypatch.setattr(auth, "audit", lambda *a, **k: None)
    assert _status(lambda: auth.confirm_verification(auth.TokenBody(token="t" * 30))) == 400


def test_a_good_verification_link_verifies_once(monkeypatch):
    fake = _Script([("FROM email_verifications v",
                     ("h", UID, "a@example.com", None, _now(hours=1), "A@example.com"))])
    monkeypatch.setattr(auth, "db", fake)
    monkeypatch.setattr(auth, "audit", lambda *a, **k: None)
    assert auth.confirm_verification(auth.TokenBody(token="t" * 30))["verified"] is True
    lookup = next(p for s, p in fake.log if "FROM email_verifications v" in s)
    assert lookup == (hashlib.sha256(("t" * 30).encode()).hexdigest(),)
    assert any(s.startswith("UPDATE email_verifications SET used_at") for s, _ in fake.log)


def test_sign_up_creates_an_org_and_an_unverified_address(monkeypatch, outbox):
    monkeypatch.setattr(auth.settings, "invite_required", False)
    created = []
    monkeypatch.setattr(auth.orgs, "create_personal",
                        lambda cur, uid, name, email: created.append(uid) or "org-1")
    fake = _Script([("INSERT INTO users", ("new-user",))])
    monkeypatch.setattr(auth, "db", fake)
    from starlette.responses import Response

    out = auth.sign_up(auth.SignUp(email="New@Example.com", password="p" * 12,
                                   display_name="New"), Response(), _Request())
    assert out["user"]["email_verified"] is False and out["user"]["organization_id"] == "org-1"
    assert created == ["new-user"]
    assert [m["template"] for m in outbox] == ["verify_email"]
    assert any(s.startswith("INSERT INTO email_verifications") for s, _ in fake.log)


# --- outbox -------------------------------------------------------------------------

def test_the_dev_outbox_exists_only_with_dev_auth(monkeypatch):
    monkeypatch.setattr(email_outbox.settings, "dev_auth_enabled", False)
    assert _status(lambda: email_outbox.dev_outbox(type("R", (), {"query_params": {}})())) == 404
    monkeypatch.setattr(email_outbox.settings, "dev_auth_enabled", True)
    monkeypatch.setattr(email_outbox.settings, "app_env", "production")
    assert _status(lambda: email_outbox.dev_outbox(type("R", (), {"query_params": {}})())) == 404


def test_the_outbox_never_delivers_and_purges_expired_mail():
    source = inspect.getsource(email_outbox)
    for word in ("smtplib", "sendgrid", "postmark", "mailgun", "urlopen", "requests."):
        assert word not in source
    assert "DELETE FROM email_outbox WHERE expires_at < now()" in source
    assert "expires_at > now()" in inspect.getsource(email_outbox._rows)


# --- sessions -----------------------------------------------------------------------

def test_the_sessions_list_never_returns_a_token(monkeypatch):
    monkeypatch.setattr(auth, "current_user", lambda r: {"id": UID, "session_id": SID})
    monkeypatch.setattr(auth.db, "read", lambda sql, p: [
        (SID, _now(), _now(), _now(days=30), "Firefox", "203.0.113.0/24"),
        ("88888888-8888-8888-8888-888888888888", _now(), None, _now(days=3), None, None)])
    items = auth.list_sessions(_Request())["items"]
    assert [i["current"] for i in items] == [True, False]
    assert all(set(i) == {"id", "created_at", "last_seen_at", "expires_at", "user_agent",
                          "network", "current"} for i in items)


def test_revoking_is_owner_scoped(monkeypatch):
    monkeypatch.setattr(auth, "current_user", lambda r: {"id": UID, "session_id": SID})
    monkeypatch.setattr(auth, "audit", lambda *a, **k: None)
    fake = _Script([("DELETE FROM sessions WHERE id", None)])
    monkeypatch.setattr(auth, "db", fake)
    from starlette.responses import Response

    assert _status(lambda: auth.revoke_session("not-a-uuid", _Request(), Response())) == 404
    assert _status(lambda: auth.revoke_session(SID, _Request(), Response())) == 404
    sql, params = fake.log[-1]
    assert "AND user_id = %s" in sql and params == (SID, UID)


# --- account deletion ---------------------------------------------------------------

def test_deleting_an_account_needs_the_password_again(monkeypatch):
    hashed = auth._hash("correct-horse-1")
    reads = {"pw": hashed, "orphans": []}

    def read(sql, params):
        if "password_hash FROM users" in sql:
            return [(reads["pw"],)]
        return reads["orphans"]

    monkeypatch.setattr(account.db, "read", read)
    confirm = account._confirm_deletion
    assert _status(lambda: confirm(UID, None)) == 401
    assert _status(lambda: confirm(UID, account.DeleteAccount(password="wrong-one-12"))) == 401
    confirm(UID, account.DeleteAccount(password="correct-horse-1"))
    reads["orphans"] = [("Team X",)]
    assert _status(lambda: confirm(UID, account.DeleteAccount(password="correct-horse-1"))) == 409
    # No password on the account (development sign-in): the phrase instead.
    reads.update(pw=None, orphans=[])
    assert _status(lambda: confirm(UID, account.DeleteAccount())) == 422
    confirm(UID, account.DeleteAccount(confirm="Delete my account"))
