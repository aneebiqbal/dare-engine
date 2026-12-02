"""Reddit and Brave Search connectors, and the batched key resolver they
share with ``source_plan``'s credential check."""
import contextlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors  # noqa: E402


def test_reddit_search_returns_nothing_without_credentials(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "")
    assert connectors.reddit_search("DaVinci Resolve") == []


def test_reddit_search_normalizes_results(monkeypatch):
    monkeypatch.setattr(connectors, "resolve",
                        lambda name: "x" if name in ("reddit_client", "reddit_secret") else "")
    monkeypatch.setattr(connectors, "_reddit_access_token", lambda: "tok")
    monkeypatch.setattr(connectors, "fetch_json", lambda url, headers=None, timeout=None, provider=None: {
        "data": {"children": [
            {"data": {
                "id": "abc123", "title": "Why are free DaVinci plugins disappearing?",
                "permalink": "/r/editors/comments/abc123/why/",
                "selftext": "Noticed three free plugins vanished in the last update.",
                "created_utc": 1700000000.0,
            }},
            {"data": {"id": "no_title"}},  # missing title: dropped, not fabricated
        ]},
    })
    records = connectors.reddit_search("DaVinci Resolve plugins")
    assert len(records) == 1
    r = records[0]
    assert r["provider"] == "reddit"
    assert r["source_url"] == "https://www.reddit.com/r/editors/comments/abc123/why/"
    assert r["external_id"] == "abc123"
    assert r["published_at"] == "2023-11-14T22:13:20+00:00"
    assert connectors.authority_class("reddit", r["source_url"]) == "social"


def test_reddit_access_token_cached_across_calls(monkeypatch):
    calls = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"access_token": "tok123", "expires_in": 3600}'

    def fake_urlopen(req, timeout=None):
        calls.append(req)
        return FakeResp()

    monkeypatch.setattr(connectors, "resolve",
                        lambda name: "x" if name in ("reddit_client", "reddit_secret") else "")
    monkeypatch.setattr(connectors.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(connectors, "json", __import__("json"))
    connectors._reddit_token.clear()
    tok1 = connectors._reddit_access_token()
    tok2 = connectors._reddit_access_token()
    assert tok1 == tok2 == "tok123"
    assert len(calls) == 1, "a cached, unexpired token must not re-request"


def test_reddit_token_is_bound_to_the_credential_and_can_be_invalidated(monkeypatch):
    calls = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"access_token": "tok", "expires_in": 3600}'

    def fake_urlopen(req, timeout=None):
        calls.append(req.headers.get("Authorization"))
        return FakeResp()

    creds = {"reddit_client": "client-a", "reddit_secret": "secret"}
    monkeypatch.setattr(connectors, "resolve", lambda name: creds.get(name, ""))
    monkeypatch.setattr(connectors.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(connectors, "json", __import__("json"))
    connectors._reddit_token.clear()

    assert connectors._reddit_access_token() == "tok"
    assert connectors._reddit_access_token() == "tok"
    assert len(calls) == 1, "same credential reuses the token"

    creds["reddit_client"] = "client-b"  # rotation must not reuse the old token
    assert connectors._reddit_access_token() == "tok"
    assert len(calls) == 2, "a rotated credential must fetch a new token"

    creds["reddit_client"] = "client-a"
    connectors.invalidate_reddit_token()
    assert connectors._reddit_access_token() == "tok"
    assert len(calls) == 3, "invalidation forces a fresh token"


def test_http_status_is_recorded_not_reported_as_a_network_outage(monkeypatch):
    import urllib.error

    def boom(url, headers=None, timeout=None):
        raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(connectors, "_fetch", boom)
    connectors.LAST_STATUS.pop("youtube", None)
    assert connectors.fetch_json("https://example.com", provider="youtube") is None
    assert connectors.LAST_STATUS["youtube"]["detail"] == "http 401"
    connectors.LAST_STATUS.pop("youtube", None)


def test_brave_search_returns_nothing_without_key(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "")
    assert connectors.brave_search("Django deployment") == []


def test_brave_search_normalizes_results(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "key" if name == "brave" else "")
    seen_urls = []

    def fake_fetch(url, headers=None, timeout=None, provider=None):
        seen_urls.append(url)
        return {"web": {"results": [
            {"url": "https://example.com/django-5", "title": "Django 5 upgrade notes",
             "description": "What changed since Django 3.2"},
            {"url": "https://example.com/no-title"},  # missing title: dropped
        ]}}

    monkeypatch.setattr(connectors, "fetch_json", fake_fetch)
    records = connectors.brave_search("Django deployment")
    assert len(records) == 1
    assert records[0]["provider"] == "brave"
    assert records[0]["published_at"] is None, "never guess a date Brave did not give"
    assert "q=Django" in seen_urls[0] and "site%3A" not in seen_urls[0]


def test_quora_discovery_is_labelled_indexed_not_official(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "key" if name == "brave" else "")
    seen_urls = []

    def fake_fetch(url, headers=None, timeout=None, provider=None):
        seen_urls.append(url)
        return {"web": {"results": [
            {"url": "https://www.quora.com/Why-is-X-true", "title": "Why is X true?",
             "description": "A Quora question"},
        ]}}

    monkeypatch.setattr(connectors, "fetch_json", fake_fetch)
    records = connectors.quora_discovery("why is X true")
    assert len(records) == 1
    assert records[0]["provider"] == "quora_indexed"
    assert connectors.authority_class("quora_indexed", records[0]["source_url"]) == "social"
    assert "site%3Aquora.com" in seen_urls[0]


# --- keys.resolve_many ------------------------------------------------------

def test_resolve_many_batches_into_one_round_trip(monkeypatch):
    from app import keys

    calls = {"n": 0}

    class FakeCur:
        def execute(self, sql, params=None):
            calls["n"] += 1
            self._sql = sql

        def fetchall(self):
            return [("reddit_client", b"irrelevant-ciphertext")]

    class FakeConn:
        @contextlib.contextmanager
        def cursor(self):
            yield FakeCur()

    class FakeDb:
        @contextlib.contextmanager
        def session(self):
            yield FakeConn()

    monkeypatch.setattr(keys, "db", FakeDb())
    monkeypatch.setattr(keys, "decrypt", lambda secret, token: "")  # bad ciphertext: falls to env
    monkeypatch.setattr(keys.settings, "reddit_client_id", "env-client-id")
    monkeypatch.setattr(keys.settings, "reddit_client_secret", "")
    monkeypatch.setattr(keys.settings, "brave_api_key", "")

    out = keys.resolve_many(("reddit_client", "reddit_secret", "brave"))
    assert calls["n"] == 1, "must be one round trip, not one per name"
    assert out["reddit_client"] == "env-client-id"
    assert out["reddit_secret"] == ""
    assert out["brave"] == ""
