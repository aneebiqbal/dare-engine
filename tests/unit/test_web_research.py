"""Tavily / Exa / Firecrawl web research: request shapes (key only in a header,
never in a URL), record mapping, budgets, missing-key skips and failure
reasons. All HTTP is mocked; nothing here reaches a provider."""
import datetime
import json
import pathlib
import sys
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence, keys, web_research  # noqa: E402

SECRET = "sk-test-not-a-real-key-123"


class FakeResponse:
    def __init__(self, status, body, reason="OK"):
        self.status = status
        self.reason = reason
        self.headers = {}
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def read(self, n=-1):
        return self._body if n < 0 else self._body[:n]


class FakeTransport:
    """Stands in for http.client.HTTPConnection over the pinned socket."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def factory(self, host, port, timeout=None):
        transport = self

        class Conn:
            sock = None

            def request(self, method, path, body=None, headers=None):
                transport.calls.append({
                    "host": host, "port": port, "method": method, "path": path,
                    "body": json.loads(body), "headers": dict(headers or {}),
                })

            def getresponse(self):
                return transport.responses.pop(0)

            def close(self):
                pass

        return Conn()


@pytest.fixture
def transport(monkeypatch):
    fake = FakeTransport([])
    monkeypatch.setattr(web_research.http.client, "HTTPConnection", fake.factory)
    monkeypatch.setattr(connectors, "validate_destination", lambda url: url)
    monkeypatch.setattr(connectors, "_pin_connect", lambda parsed, timeout: object())
    return fake


@pytest.fixture
def ledger(monkeypatch):
    """In-memory stand-in for the provider_usage reservation ledger."""
    state = {"reserved": [], "adjusted": []}
    monkeypatch.setattr(web_research, "reserve_daily",
                        lambda p, u: state["reserved"].append((p, u)))
    monkeypatch.setattr(web_research, "adjust_daily",
                        lambda p, d: state["adjusted"].append((p, d)))
    return state


def _assert_no_key_in_url(call):
    assert SECRET not in call["path"]
    assert "?" not in call["path"]
    assert SECRET not in json.dumps(call["body"])
    assert call["headers"]["Authorization"] == f"Bearer {SECRET}"


# --- request shapes and record mapping -------------------------------------

def test_tavily_request_shape_and_mapping(transport, ledger):
    transport.responses.append(FakeResponse(200, {
        "query": "q",
        "results": [
            {"title": "Central banks and stablecoins", "url": "https://www.bis.org/a",
             "content": "The BIS looks at stablecoins.", "score": 0.9,
             "published_date": "2026-11-30T10:00:00Z"},
            {"title": "", "url": "https://example.com/no-title"},  # dropped
            {"title": "Undated page", "url": "https://example.org/x", "content": "x"},
        ],
        "usage": {"credits": 1},
    }))
    records = web_research.tavily_search("who controls the money?", max_results=5,
                                         timeout=7, days=14, key=SECRET)
    call = transport.calls[0]
    assert (call["host"], call["method"], call["path"]) == ("api.tavily.com", "POST", "/search")
    _assert_no_key_in_url(call)
    body = call["body"]
    assert body["query"] == "who controls the money?"
    assert body["search_depth"] == "basic"          # 1 credit, never advanced
    assert body["max_results"] == 5
    assert body["include_usage"] is True
    since = datetime.date.today() - datetime.timedelta(days=14)
    assert body["start_date"] == since.isoformat()
    assert [r["provider"] for r in records] == ["tavily", "tavily"]
    first = records[0]
    assert first["source_url"] == "https://www.bis.org/a"
    assert first["summary"] == "The BIS looks at stablecoins."
    assert first["published_at"] == "2026-11-30T10:00:00+00:00"
    assert records[1]["published_at"] is None        # never guessed
    assert ledger["reserved"] == [("tavily", 1)]
    assert ledger["adjusted"] == []                  # charge matched reservation


def test_tavily_reconciles_to_reported_charge(transport, ledger):
    transport.responses.append(FakeResponse(200, {"results": [], "usage": {"credits": 2}}))
    web_research.tavily_search("x", key=SECRET)
    assert ledger["adjusted"] == [("tavily", 1)]


def test_exa_request_shape_and_mapping(transport, ledger):
    transport.responses.append(FakeResponse(200, {
        "requestId": "r1",
        "results": [{
            "id": "https://arxiv.org/abs/1", "url": "https://arxiv.org/abs/1",
            "title": "Overlooked liquidity channels", "publishedDate": "2026-10-01T00:00:00.000Z",
            "highlights": ["First highlight.", "Second highlight."],
        }],
    }))
    records = web_research.exa_search("overlooked monetary angles", max_results=3,
                                      timeout=7,
                                      start_published_date=datetime.date(2026, 6, 1),
                                      key=SECRET)
    call = transport.calls[0]
    assert (call["host"], call["method"], call["path"]) == ("api.exa.ai", "POST", "/search")
    _assert_no_key_in_url(call)
    body = call["body"]
    assert body["type"] == "auto"
    assert body["numResults"] == 3
    assert body["startPublishedDate"] == "2026-06-01T00:00:00.000Z"
    assert body["contents"] == {"highlights": {"maxCharacters": 600}}
    (record,) = records
    assert record["provider"] == "exa"
    assert record["external_id"] == "https://arxiv.org/abs/1"
    assert record["summary"] == "First highlight. … Second highlight."
    assert record["published_at"] == "2026-10-01T00:00:00+00:00"
    assert connectors.authority_class("exa", record["source_url"]) == "authoritative"
    assert ledger["reserved"] == [("exa", 1)]


def test_firecrawl_request_shape_and_mapping(transport, ledger):
    markdown = (
        "# Title\n\n[Home](https://x) | [About](https://y) | [News](https://z)\n\n"
        "The committee decided to keep the policy rate unchanged at its meeting, "
        "citing persistent services inflation and a resilient labour market.\n\n"
        "Short caption."
    )
    transport.responses.append(FakeResponse(200, {
        "success": True,
        "data": {"markdown": markdown, "metadata": {
            "title": "Monetary policy decision", "description": "Short.",
            "sourceURL": "https://www.ecb.europa.eu/press/1", "statusCode": 200,
        }},
    }))
    records = web_research.firecrawl_extract("https://www.ecb.europa.eu/press/1",
                                             timeout=10, key=SECRET)
    call = transport.calls[0]
    assert (call["host"], call["method"], call["path"]) == ("api.firecrawl.dev", "POST", "/v2/scrape")
    _assert_no_key_in_url(call)
    body = call["body"]
    assert body["url"] == "https://www.ecb.europa.eu/press/1"
    assert body["formats"] == ["markdown"]
    assert body["onlyMainContent"] is True
    assert body["timeout"] == 8000                    # ms, ends before our socket timeout
    (record,) = records
    assert record["provider"] == "firecrawl"
    assert record["summary"].startswith("The committee decided")
    assert "Home" not in record["summary"]


def test_post_helper_never_follows_a_redirect(transport, ledger):
    transport.responses.append(FakeResponse(302, b"", reason="Found"))
    with pytest.raises(urllib.error.HTTPError):
        web_research.tavily_search("x", key=SECRET)
    assert len(transport.calls) == 1


# --- budgets ------------------------------------------------------------------

def test_per_run_cap_refuses_without_a_request(transport, ledger):
    transport.responses.append(FakeResponse(200, {"results": []}))
    budget = web_research.RunBudget({"tavily": 1})
    web_research.tavily_search("one", key=SECRET, budget=budget)
    with pytest.raises(web_research.BudgetExhausted) as info:
        web_research.tavily_search("two", key=SECRET, budget=budget)
    assert len(transport.calls) == 1
    assert web_research.failure_detail(info.value)["reason"] == "budget_exhausted"


class _FakeCursor:
    def __init__(self, row, executed):
        self.row, self.executed = row, executed

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return self.row


class _FakeConn:
    def __init__(self, row, executed):
        self.row, self.executed = row, executed

    def cursor(self):
        return _FakeCursor(self.row, self.executed)


def _fake_session(row, executed):
    import contextlib

    @contextlib.contextmanager
    def session(direct=False):
        yield _FakeConn(row, executed)

    return session


def test_daily_cap_refusal_is_budget_exhausted_and_sends_nothing(monkeypatch, transport):
    executed = []
    # The conditional upsert returned no row: today's units would cross the cap.
    monkeypatch.setattr(web_research.db, "session", _fake_session(None, executed))
    with pytest.raises(web_research.BudgetExhausted) as info:
        web_research.exa_search("x", key=SECRET)
    assert transport.calls == []
    sql, params = executed[0]
    assert "provider_usage" in sql and "WHERE provider_usage.units + EXCLUDED.units <=" in sql
    assert params == ("exa", 1, web_research.daily_cap("exa"))
    assert web_research.failure_detail(info.value)["reason"] == "budget_exhausted"


def test_daily_reservation_fails_closed_when_ledger_is_down(monkeypatch, transport):
    def broken(direct=False):
        raise RuntimeError("db down")

    monkeypatch.setattr(web_research.db, "session", broken)
    with pytest.raises(web_research.BudgetExhausted):
        web_research.tavily_search("x", key=SECRET)
    assert transport.calls == []


# --- failures -------------------------------------------------------------------

@pytest.mark.parametrize("status,reason", [
    (401, "unauthorized"), (403, "unauthorized"), (429, "rate_limited"),
    (402, "budget_exhausted"), (432, "budget_exhausted"), (433, "budget_exhausted"),
])
def test_error_status_maps_to_failure_reason_and_releases_reservation(
        transport, ledger, status, reason):
    transport.responses.append(FakeResponse(status, {"detail": "nope"}, reason="err"))
    with pytest.raises(urllib.error.HTTPError) as info:
        web_research.tavily_search("x", key=SECRET)
    exc = info.value
    assert SECRET not in str(exc) and SECRET not in exc.filename
    detail = web_research.failure_detail(exc) or intelligence._failure_detail(exc)
    assert detail["reason"] == reason
    # The provider refused: the reserved unit goes back to today's budget.
    assert ledger["adjusted"] == [("tavily", -1)]
    assert connectors.LAST_STATUS["tavily"]["detail"] == f"http {status}"


def test_missing_key_is_unauthorized_without_a_request(monkeypatch, transport, ledger):
    monkeypatch.setattr(keys, "resolve", lambda name: "")
    with pytest.raises(web_research.ProviderRefused) as info:
        web_research.tavily_search("x")
    assert info.value.reason == "unauthorized"
    assert transport.calls == [] and ledger["reserved"] == []


# --- planning and collection ------------------------------------------------------

def _stub_other_sources(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(intelligence, "_reddit_and_brave_configured", lambda: (False, False))
    monkeypatch.setattr(intelligence, "_socialcrawl_settings_cached", lambda: {
        "configured": False, "enabled": False, "disabled_platforms": []})


def test_missing_keys_are_skipped_with_no_credentials(monkeypatch):
    _stub_other_sources(monkeypatch)
    monkeypatch.setattr(web_research, "configured_providers",
                        lambda: {p: False for p in web_research.PROVIDERS})
    plan = intelligence.source_plan({"name": "Sourdough starter"})
    planned = {s["source"] for s in plan["sources"]}
    assert not planned & {"tavily", "exa", "firecrawl"}
    for provider in ("tavily", "exa", "firecrawl"):
        assert {"source": provider, "reason": "no credentials"} in plan["skipped"]


def test_configured_keys_are_planned(monkeypatch):
    _stub_other_sources(monkeypatch)
    monkeypatch.setattr(web_research, "configured_providers",
                        lambda: {"tavily": True, "exa": True, "firecrawl": False})
    plan = intelligence.source_plan({"name": "Sourdough starter"})
    planned = [s["source"] for s in plan["sources"]]
    assert "tavily" in planned and "exa" in planned and "firecrawl" not in planned
    assert {"source": "firecrawl", "reason": "no credentials"} in plan["skipped"]


def test_collect_evidence_runs_capped_lanes_and_enriches_top_authoritative(monkeypatch):
    asked = {"tavily": [], "exa": [], "firecrawl": []}

    def fake_tavily(q, max_results=5, timeout=10, days=None, *, budget=None, key=None):
        budget.take("tavily")
        asked["tavily"].append((q, days))
        return [connectors._record("tavily", "search", f"https://www.ecb.europa.eu/{len(asked['tavily'])}",
                                   f"Sourdough starter policy {len(asked['tavily'])}",
                                   summary="short")]

    def fake_exa(q, max_results=5, timeout=10, start_published_date=None, *, budget=None, key=None):
        budget.take("exa")
        asked["exa"].append(q)
        if len(asked["exa"]) == 2:
            raise web_research.BudgetExhausted("exa: daily cap of 20 unit(s) reached")
        return [connectors._record("exa", "search", "https://blog.example.com/sourdough",
                                   "Sourdough starter overlooked angle")]

    def fake_firecrawl(url, timeout=15, *, budget=None, key=None):
        budget.take("firecrawl")
        asked["firecrawl"].append(url)
        return [connectors._record("firecrawl", "scrape", url, "Page",
                                   summary="A much longer extracted summary of the page.")]

    monkeypatch.setattr(web_research, "tavily_search", fake_tavily)
    monkeypatch.setattr(web_research, "exa_search", fake_exa)
    monkeypatch.setattr(web_research, "firecrawl_extract", fake_firecrawl)
    topic = {"name": "Sourdough starter", "keywords": ["levain", "rye starter", "hydration"]}
    plan = {"sources": [{"source": s} for s in ("tavily", "exa", "firecrawl")],
            "skipped": [], "feeds": [], "reference_feeds": []}
    records, counters = intelligence.collect_evidence(topic, plan, deadline=10)

    assert len(asked["tavily"]) == 2                      # per-run cap, not 4 queries
    assert all(days == intelligence.RESEARCH_WINDOW_DAYS for _, days in asked["tavily"])
    assert len(asked["exa"]) == 2
    assert counters["failures"]["exa"]["reason"] == "budget_exhausted"
    providers = {r["provider"] for r in records}
    assert {"tavily", "exa"} <= providers
    # Firecrawl only touched authoritative records (ecb.europa.eu), at most 2,
    # and the enriched record keeps its own provider and fingerprint.
    assert 1 <= len(asked["firecrawl"]) <= 2
    assert all("ecb.europa.eu" in u for u in asked["firecrawl"])
    enriched = [r for r in records if r.get("enriched_by") == "firecrawl"]
    assert enriched and all(r["provider"] == "tavily" for r in enriched)
    assert counters["enriched_by_firecrawl"] == len(enriched)
    assert counters["requests_by_provider"]["firecrawl"] == len(asked["firecrawl"])


def test_admin_key_tests_send_key_in_header_only(monkeypatch):
    seen = []

    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return b'{"account": {"plan_usage": 3, "plan_limit": 1000}, "data": {"remainingCredits": 400}}'

    def fake_urlopen(req, timeout=None):
        seen.append(req)
        return Resp()

    monkeypatch.setattr(keys.urllib.request, "urlopen", fake_urlopen)
    assert keys._test_tavily(SECRET)[0] == "connected"
    assert keys._test_firecrawl(SECRET) == ("connected", "Connected. Remaining: 400 Firecrawl credits.")
    assert keys._test_exa(SECRET)[0] == "connected"
    for req in seen:
        assert SECRET not in req.full_url
        assert req.get_header("Authorization") == f"Bearer {SECRET}"
    assert [r.full_url for r in seen] == [
        "https://api.tavily.com/usage",
        "https://api.firecrawl.dev/v2/team/credit-usage",
        "https://api.exa.ai/search",
    ]
    assert {"tavily", "exa", "firecrawl"} <= set(keys.INTEGRATIONS)
    assert keys.INTEGRATIONS["tavily"]["env"] == "tavily_api_key"
