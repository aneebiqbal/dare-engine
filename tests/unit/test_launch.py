"""Launch list + anonymous event counter. Hermetic: storage is an in-memory stand-in."""
import asyncio
import json
import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from fastapi import HTTPException  # noqa: E402

from app import launch  # noqa: E402
from app.ratelimit import SlidingWindow  # noqa: E402


class Store:
    def __init__(self):
        self.rows: dict[str, tuple[str, str]] = {}
        self.events: dict[str, int] = {}
        self.recent = 0

    def store(self, email, norm, source):
        if norm in self.rows:
            return False
        self.rows[norm] = (email, source)
        return True

    def bump(self, name):
        self.events[name] = self.events.get(name, 0) + 1


@pytest.fixture
def store(monkeypatch):
    s = Store()
    monkeypatch.setattr(launch, "store_signup", s.store)
    monkeypatch.setattr(launch, "bump_event", s.bump)
    monkeypatch.setattr(launch, "recent_signups", lambda: s.recent)
    monkeypatch.setattr(launch, "SIGNUP_LIMIT", SlidingWindow(5, 600))
    monkeypatch.setattr(launch, "EVENT_LIMIT", SlidingWindow(60, 60))
    monkeypatch.setattr(launch.settings, "launch_signup_enabled", True)
    return s


def req(body, ip="203.0.113.7", raw=None, headers=None):
    data = raw if raw is not None else json.dumps(body).encode()

    async def _body():
        return data

    h = {"content-type": "application/json", "content-length": str(len(data))}
    h.update(headers or {})
    # No cookies and no CSRF header: exactly what an anonymous visitor sends.
    return types.SimpleNamespace(headers=h, client=types.SimpleNamespace(host=ip), body=_body, cookies={})


def post(body, **kw):
    return asyncio.run(launch.signup(req(body, **kw)))


def payload(resp):
    return json.loads(resp.body)


# ------------------------------------------------------------------ validation

@pytest.mark.parametrize("email", [
    "creator@example.com",
    "  Creator.Name+clips@Example.co.uk  ",
    "a@b.io",
    "first_last-99@sub.domain.example.org",
])
def test_valid_addresses_are_accepted(email):
    given, norm = launch.normalize_email(email)
    assert given == email.strip()
    assert norm == email.strip().lower()


@pytest.mark.parametrize("email", [
    "", "   ", None, 42, ["a@b.co"],
    "no-at-sign.example.com",
    "two@@example.com", "a@b@example.com",
    "@example.com", "user@",
    "user@localhost",
    "user@example", "user@.com", "user@example..com",
    "user@-example.com", "user@example-.com",
    "user@example.c", "user@example.123",
    ".user@example.com", "user.@example.com", "us..er@example.com",
    "us er@example.com", "user@exa mple.com", "user@exam\nple.com", "us\ter@example.com",
    "user\x00@example.com",
    "<script>@example.com", "user@exam_ple.com",
    "a" * 65 + "@example.com",
    "a@" + "b" * 250 + ".com",
])
def test_invalid_addresses_are_refused(email):
    assert launch.normalize_email(email) is None


def test_invalid_email_is_422_and_stores_nothing(store):
    with pytest.raises(HTTPException) as e:
        post({"email": "not-an-email"})
    assert e.value.status_code == 422 and e.value.detail == "invalid email"
    assert store.rows == {}


def test_source_is_a_short_token_or_the_default():
    assert launch.clean_source("hero") == "hero"
    assert launch.clean_source("final_cta-2") == "final_cta-2"
    for bad in (None, "", "Has Space", "UPPER", "x" * 33, "a;drop", 7):
        assert launch.clean_source(bad) == "landing"


# -------------------------------------------------------------------- signups

def test_new_address_is_stored_once_with_201(store):
    r = post({"email": " New@Example.com ", "source": "hero"})
    assert r.status_code == 201 and payload(r) == {"status": "ok"}
    assert store.rows == {"new@example.com": ("New@Example.com", "hero")}


def test_duplicate_is_one_row_and_the_same_body(store):
    first = post({"email": "dup@example.com"})
    second = post({"email": "DUP@example.com"})
    assert len(store.rows) == 1
    assert payload(first) == payload(second) == {"status": "ok"}
    assert (first.status_code, second.status_code) == (201, 200)


def test_honeypot_gets_the_normal_answer_and_stores_nothing(store):
    r = post({"email": "bot@example.com", "website": "http://spam.example"})
    assert r.status_code == 200 and payload(r) == {"status": "ok"}
    assert store.rows == {}


def test_sixth_request_from_one_address_is_429(store):
    for i in range(5):
        post({"email": f"u{i}@example.com"})
    with pytest.raises(HTTPException) as e:
        post({"email": "u5@example.com"})
    assert e.value.status_code == 429
    assert len(store.rows) == 5
    # Another address is unaffected.
    assert post({"email": "other@example.com"}, ip="198.51.100.9").status_code == 201


def test_invalid_attempts_also_spend_the_limit(store):
    for _ in range(5):
        with pytest.raises(HTTPException):
            post({"email": "nope"})
    with pytest.raises(HTTPException) as e:
        post({"email": "fine@example.com"})
    assert e.value.status_code == 429


def test_disabled_flag_is_503_before_anything_else(store, monkeypatch):
    monkeypatch.setattr(launch.settings, "launch_signup_enabled", False)
    with pytest.raises(HTTPException) as e:
        post({"email": "a@example.com"})
    assert e.value.status_code == 503 and e.value.detail == "launch list is not open"
    assert store.rows == {}


def test_daily_cap_closes_the_list(store):
    store.recent = launch.DAILY_SIGNUP_CAP
    with pytest.raises(HTTPException) as e:
        post({"email": "late@example.com"})
    assert e.value.status_code == 503 and "temporarily closed" in e.value.detail
    assert store.rows == {}


def test_oversized_and_malformed_bodies_are_refused(store):
    with pytest.raises(HTTPException) as e:
        post(None, raw=b'{"email":"a@example.com","pad":"' + b"x" * 3000 + b'"}')
    assert e.value.status_code == 413
    # A lying Content-Length does not get past the real size check.
    with pytest.raises(HTTPException) as e:
        post(None, raw=b"x" * 3000, headers={"content-length": "10"}, ip="198.51.100.1")
    assert e.value.status_code == 413
    for raw in (b"not json", b"[1,2]", b'"string"', b"\xff\xfe"):
        with pytest.raises(HTTPException) as e:
            post(None, raw=raw, ip="198.51.100.2")
        assert e.value.status_code == 422
    assert store.rows == {}


def test_forwarded_address_from_the_local_proxy_is_the_bucket(store):
    # The Next.js proxy on loopback forwards the visitor address; two visitors
    # behind it must not share one bucket.
    for i in range(5):
        post({"email": f"a{i}@example.com"}, ip="127.0.0.1", headers={"x-forwarded-for": "203.0.113.50"})
    with pytest.raises(HTTPException):
        post({"email": "a5@example.com"}, ip="127.0.0.1", headers={"x-forwarded-for": "203.0.113.50"})
    r = post({"email": "b@example.com"}, ip="127.0.0.1", headers={"x-forwarded-for": "203.0.113.51"})
    assert r.status_code == 201


# --------------------------------------------------------------------- events

def send_event(body, **kw):
    return asyncio.run(launch.event(req(body, **kw)))


def test_allowed_event_is_counted_and_unknown_is_ignored(store):
    assert send_event({"name": "hero_get"}).status_code == 204
    assert send_event({"name": "hero_get"}).status_code == 204
    assert send_event({"name": "made_up"}).status_code == 204
    assert send_event({"name": 5}).status_code == 204
    assert send_event(None, raw=b"garbage").status_code == 204
    assert store.events == {"hero_get": 2}


def test_required_event_names_are_allowed():
    for name in ("nav_github", "nav_get", "menu_get", "menu_github", "hero_get", "hero_watch",
                 "hero_github", "demo_get", "finale_get", "finale_star", "signup_ok"):
        assert name in launch.EVENT_NAMES


def test_every_name_the_landing_page_emits_is_allowed():
    """A new `data-track` on the page must be added to the allow-list, or it is silently dropped."""
    import re
    names: set[str] = set()
    for base in (ROOT / "web" / "components" / "landing", ROOT / "web" / "app" / "landing"):
        for path in base.rglob("*.tsx"):
            src = path.read_text(encoding="utf-8")
            names |= set(re.findall(r'data-track="([a-z0-9_]+)"', src))
            names |= set(re.findall(r'\btrack\("([a-z0-9_]+)"\)', src))
    names.discard("event_name")  # the placeholder in the runtime's own documentation
    assert names, "the landing page emits no events at all?"
    assert names <= launch.EVENT_NAMES, f"not in launch.EVENT_NAMES: {sorted(names - launch.EVENT_NAMES)}"


def test_event_limit_drops_silently(store):
    for _ in range(60):
        send_event({"name": "nav_get"})
    assert send_event({"name": "nav_get"}).status_code == 204
    assert store.events == {"nav_get": 60}


def test_event_storage_failure_never_reaches_the_visitor(store, monkeypatch):
    def boom(name):
        raise RuntimeError("db down")
    monkeypatch.setattr(launch, "bump_event", boom)
    assert send_event({"name": "hero_get"}).status_code == 204


# ---------------------------------------------------------------- wiring/auth

def test_public_routes_are_registered_without_csrf_and_summary_needs_admin(monkeypatch):
    paths = {(r.path, tuple(sorted(r.methods))) for r in launch.router.routes}
    assert ("/launch/signups", ("POST",)) in paths
    assert ("/launch/events", ("POST",)) in paths
    assert ("/admin/launch/summary", ("GET",)) in paths
    main_src = (ROOT / "api" / "app" / "main.py").read_text()
    assert "app.include_router(launch_router)\n" in main_src  # no csrf_protect dependency

    # Not signed in → 401, signed in but not admin → 403.
    anon = types.SimpleNamespace(cookies={}, headers={}, client=None)
    with pytest.raises(HTTPException) as e:
        launch.summary(anon)
    assert e.value.status_code == 401

    def not_admin(request):
        raise HTTPException(status_code=403, detail="admin role required")
    monkeypatch.setattr(launch, "require_admin", not_admin)
    with pytest.raises(HTTPException) as e:
        launch.summary(anon)
    assert e.value.status_code == 403


def test_summary_returns_counts_and_no_addresses(monkeypatch):
    monkeypatch.setattr(launch, "require_admin", lambda request: {"role": "admin"})

    def read(sql, params=None):
        if sql == launch._TOTAL_SQL:
            return [(3,)]
        if sql == launch._PER_DAY_SQL:
            return [("2026-12-05", 2), ("2026-12-04", 1)]
        return [("hero_get", 7)]
    monkeypatch.setattr(launch.db, "read", read)
    out = launch.summary(types.SimpleNamespace())
    assert out["signups_total"] == 3
    assert out["signups_per_day"] == [{"day": "2026-12-05", "count": 2}, {"day": "2026-12-04", "count": 1}]
    assert out["events_today"] == {"hero_get": 7}
    assert "@" not in json.dumps(out)


def test_module_never_logs():
    src = (ROOT / "api" / "app" / "launch.py").read_text()
    assert "logging" not in src and "print(" not in src
