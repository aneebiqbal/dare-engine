"""Private SearXNG client: private-only, approved engines, breakers, hygiene.

Hermetic: DNS and HTTP are stubbed. Nothing here opens a socket.
"""
import ipaddress
import json
import pathlib
import socket
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, searxng  # noqa: E402
from app.config import settings  # noqa: E402


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    searxng.reset_state()
    monkeypatch.setattr(settings, "searxng_url", "http://searxng-gateway:8080")
    monkeypatch.setattr(settings, "searxng_token", "")
    monkeypatch.setattr(settings, "searxng_engines", "")
    monkeypatch.setattr(settings, "searxng_cache_seconds", 900)
    monkeypatch.setattr(connectors, "unavailable", lambda provider, now=None: None)
    yield
    searxng.reset_state()


def _resolve_to(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(None, None, None, "", (address, 0))])


def _answer(monkeypatch, data, status=200, seen=None):
    def fake_get(path, params, timeout):
        if seen is not None:
            seen.append({"path": path, "params": dict(params or {}), "timeout": timeout})
        return status, json.dumps(data).encode() if isinstance(data, dict) else data
    monkeypatch.setattr(searxng, "_get", fake_get)


def _result(url, title="A result", engines=("wikipedia",), content="words", date=None):
    out = {"url": url, "title": title, "content": content, "engines": list(engines),
           "engine": engines[0], "score": 1.5}
    if date:
        out["publishedDate"] = date
    return out


# --- instance safety ------------------------------------------------------------

@pytest.mark.parametrize("address,ok", [
    ("127.0.0.1", True), ("10.0.0.5", True), ("172.18.0.3", True), ("192.168.1.9", True),
    ("100.101.102.103", True),          # tailnet / CGNAT
    ("fd00::5", True), ("::1", True),
    ("169.254.169.254", False),         # cloud metadata / link-local
    ("8.8.8.8", False), ("2606:4700::1111", False), ("0.0.0.0", False),
])
def test_only_private_addresses_are_accepted(address, ok):
    assert searxng._private_address(ipaddress.ip_address(address)) is ok


def test_public_instance_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "https://searx.example.org")
    _resolve_to(monkeypatch, "93.184.216.34")
    with pytest.raises(searxng.SearxngError) as exc:
        searxng._resolve_private("searx.example.org")
    assert exc.value.kind == "unsafe_instance"


def test_instance_url_rules(monkeypatch):
    for bad in ("ftp://searx.local", "http://user:pw@searx.local", "http://searx.local/?q=x"):
        monkeypatch.setattr(settings, "searxng_url", bad)
        with pytest.raises(searxng.SearxngError) as exc:
            searxng.instance()
        assert exc.value.kind == "unsafe_instance"
    monkeypatch.setattr(settings, "searxng_url", "")
    with pytest.raises(searxng.SearxngError) as exc:
        searxng.search("solar panels")
    assert exc.value.kind == "not_configured"


def test_token_is_sent_as_bearer_and_redirects_are_not_followed(monkeypatch):
    monkeypatch.setattr(settings, "searxng_token", "tok-123")
    sent = {}

    class FakeResponse:
        status = 302

        def read(self, n):
            return b""

    class FakeConn:
        def __init__(self, host, port, timeout):
            sent["host"] = host

        def request(self, method, target, headers):
            sent.update(method=method, target=target, headers=headers)

        def getresponse(self):
            return FakeResponse()

        def close(self):
            pass

    class FakeSock:
        def settimeout(self, t):
            pass

    monkeypatch.setattr(searxng, "_connect", lambda parsed, timeout: FakeSock())
    monkeypatch.setattr(searxng.http.client, "HTTPConnection", FakeConn)
    status, _ = searxng._get("/search", {"q": "x", "format": "json"}, 3)
    assert sent["headers"]["Authorization"] == "Bearer tok-123"
    assert sent["headers"]["Accept-Language"] == "en"
    assert sent["method"] == "GET" and sent["target"].startswith("/search?")
    assert searxng._classify(status, b"").kind == "misconfigured"


# --- query and engine policy ----------------------------------------------------

def test_engine_routing_syntax_is_stripped():
    assert searxng.sanitize_query("!go cats :de !!w dogs\x00") == "cats dogs"
    assert searxng.sanitize_query("!g") == ""


def test_requests_name_only_approved_engines(monkeypatch):
    seen = []
    _answer(monkeypatch, {"results": [], "unresponsive_engines": []}, seen=seen)
    searxng.search("tidal power", engines=["wikipedia", "google", "arxiv"])
    params = seen[0]["params"]
    assert params["format"] == "json"
    assert params["engines"] == "wikipedia,arxiv"
    assert "google" not in params["engines"]


def test_hackernews_is_never_approved_even_if_configured(monkeypatch):
    monkeypatch.setattr(settings, "searxng_engines", "wikipedia, hackernews ,github")
    assert searxng.allowlist() == ("wikipedia", "github")


def test_default_allowlist_has_no_scraped_commercial_engines():
    scraped = {"google", "bing", "duckduckgo", "brave", "startpage", "yahoo", "qwant",
               "youtube", "reddit"}
    assert not scraped & set(searxng.DEFAULT_ENGINES)


def test_input_validation(monkeypatch):
    _answer(monkeypatch, {"results": []})
    with pytest.raises(searxng.SearxngError) as exc:
        searxng.search("x y", time_range="week")
    assert exc.value.kind == "invalid_input"
    with pytest.raises(searxng.SearxngError):
        searxng.search("x y", language="en; drop")
    with pytest.raises(searxng.SearxngError):
        searxng.search("x y", domain="not a domain")


def test_language_time_range_and_domain_reach_the_request(monkeypatch):
    seen = []
    _answer(monkeypatch, {"results": [
        _result("https://docs.python.org/3/library/asyncio.html", "asyncio"),
        _result("https://elsewhere.example.com/asyncio", "off-domain copy"),
    ]}, seen=seen)
    out = searxng.search("asyncio", language="en-GB", time_range="month",
                         domain="python.org")
    params = seen[0]["params"]
    assert params["q"] == "asyncio site:python.org"
    assert params["language"] == "en-GB"
    # Never sent upstream: SearXNG would drop every approved engine.
    assert "time_range" not in params
    assert out["time_filter"] == {"range": "month", "applied": "client", "undated_dropped": 1}
    assert out["records"] == []  # the on-domain result is undated: recency unproven


def test_time_range_is_applied_on_publication_dates(monkeypatch):
    import datetime as dt

    now = dt.datetime.now(dt.timezone.utc)
    fresh = (now - dt.timedelta(days=3)).isoformat()
    stale = (now - dt.timedelta(days=90)).isoformat()
    _answer(monkeypatch, {"results": [
        _result("https://example.org/fresh", "Fresh", date=fresh),
        _result("https://example.org/stale", "Stale", date=stale),
        _result("https://example.org/undated", "Undated"),
    ]})
    out = searxng.search("tidal news", time_range="month")
    assert [r["source_url"] for r in out["records"]] == ["https://example.org/fresh"]
    assert out["time_filter"]["undated_dropped"] == 1


# --- results ---------------------------------------------------------------------

def test_results_are_deduplicated_and_normalized():
    data = {"results": [
        _result("https://www.example.org/page/?utm_source=x", "Page", ("wikipedia",),
                date="2026-11-30T10:00:00"),
        _result("https://example.org/page#section", "Page again", ("crossref",)),
        _result("javascript:alert(1)", "bad"),
        _result("https://example.org/other", ""),
    ]}
    records = searxng.parse_results(data)
    assert len(records) == 1
    assert records[0]["engines"] == ["crossref", "wikipedia"]
    assert records[0]["provider"] == "searxng"
    assert records[0]["published_at"].endswith("+00:00")
    assert records[0]["retrieved_at"]


def test_cache_returns_reused_copies(monkeypatch):
    seen = []
    _answer(monkeypatch, {"results": [_result("https://example.org/a")]}, seen=seen)
    first = searxng.search("geothermal heat")
    second = searxng.search("geothermal heat")
    assert len(seen) == 1
    assert second["cached"] is True and second["records"][0]["reused"] is True
    assert first["records"][0].get("reused") is None


# --- engine circuit breakers -----------------------------------------------------

def test_engine_breaker_opens_after_strikes_and_skips_the_engine(monkeypatch):
    searxng.note_engines([["arxiv", "timeout"]], set(), now=100.0)
    use, _ = searxng.active_engines(now=100.0)
    assert "arxiv" in use  # one strike: still asked
    searxng.note_engines([["arxiv", "timeout"]], set(), now=101.0)
    use, skipped = searxng.active_engines(now=102.0)
    assert "arxiv" not in use
    assert any(s["engine"] == "arxiv" and "circuit open" in s["reason"] for s in skipped)
    use, _ = searxng.active_engines(now=101.0 + searxng.ENGINE_COOLDOWN + 1)
    assert "arxiv" in use  # cooldown passed


def test_captcha_or_rate_limit_opens_at_once_and_is_not_retried(monkeypatch):
    searxng.note_engines([["github", "CAPTCHA"]], set(), now=0.0)
    use, _ = searxng.active_engines(now=1.0)
    assert "github" not in use
    state = {e["engine"]: e for e in searxng.engine_state(now=1.0)}
    assert state["github"]["kind"] == "blocked"
    assert state["github"]["retry_in_seconds"] >= searxng.ENGINE_BLOCK_COOLDOWN - 2


def test_answering_engine_closes_its_breaker():
    searxng.note_engines([["pubmed", "timeout"]], set(), now=0.0)
    searxng.note_engines([], {"pubmed"}, now=1.0)
    assert searxng._engine_strikes.get("pubmed") is None


def test_unresponsive_engines_feed_the_breakers_through_search(monkeypatch):
    _answer(monkeypatch, {"results": [_result("https://example.org/x")],
                          "unresponsive_engines": [["openalex", "HTTP error 429"]]})
    out = searxng.search("ocean heat")
    assert out["unresponsive"] == [{"engine": "openalex", "reason": "HTTP error 429"}]
    use, _ = searxng.active_engines()
    assert "openalex" not in use


def test_every_engine_open_is_unavailable_not_a_request(monkeypatch):
    for name in searxng.allowlist():
        searxng.note_engines([[name, "captcha"]], set())
    asked = []
    _answer(monkeypatch, {"results": []}, seen=asked)
    with pytest.raises(searxng.SearxngError) as exc:
        searxng.search("anything here")
    assert exc.value.kind == "unavailable" and asked == []


# --- error classification --------------------------------------------------------

def test_http_errors_are_classified(monkeypatch):
    assert searxng._classify(401, b"").kind == "unauthorized"
    assert searxng._classify(403, b"format json not allowed").kind == "misconfigured"
    assert searxng._classify(429, b"").kind == "rate_limited"
    _answer(monkeypatch, b"<html>not json</html>")
    with pytest.raises(searxng.SearxngError) as exc:
        searxng.search("abc def")
    assert exc.value.kind == "provider_error"


def test_evidence_lane_maps_failures_for_the_sweep(monkeypatch):
    _answer(monkeypatch, {"results": []}, status=429)
    with pytest.raises(connectors.RateLimited):
        searxng.evidence_lane("wind farms")


def test_health_without_configuration(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "")
    out = searxng.health()
    assert out["configured"] is False and "keyless lanes still run" in out["detail"]
    assert "token" in out and out["token"] is False


def test_source_status_lists_searxng_from_searxng_url(monkeypatch):
    ids = {e["id"] for e in connectors.SOURCE_REGISTRY}
    assert "searxng" in ids
    monkeypatch.setattr(settings, "searxng_url", "http://searxng-gateway:8080")
    monkeypatch.setattr(settings, "searxng_token", "")
    by_id = {s["id"]: s for s in connectors.source_status()}
    row = by_id["searxng"]
    assert row["status"] == "available"
    assert "SEARXNG_URL" in row["reason"]
    assert "approved engine" in row["reason"]
    monkeypatch.setattr(settings, "searxng_url", "")
    by_id = {s["id"]: s for s in connectors.source_status()}
    assert by_id["searxng"]["status"] == "unavailable"
    assert "SEARXNG_URL" in by_id["searxng"]["reason"]
    monkeypatch.setattr(settings, "searxng_url", "http://searxng-gateway:8080")
    monkeypatch.setattr(settings, "searxng_token", "gateway-tok")
    by_id = {s["id"]: s for s in connectors.source_status()}
    assert by_id["searxng"]["status"] == "available"
    assert "SEARXNG_TOKEN" in by_id["searxng"]["reason"]


def test_source_status_github_and_stackexchange_not_software_only():
    by_id = {s["id"]: s for s in connectors.source_status()}
    gh = by_id["github_issues"]["reason"].lower()
    se = by_id["stackexchange"]["reason"].lower()
    assert "software" not in gh and "every topic" in gh
    assert "software" not in se and "every topic" in se


# --- research sweep integration ---------------------------------------------------

def test_source_plan_lists_searxng_planned_or_skipped(monkeypatch):
    from app import intelligence

    topic = {"name": "Tidal power", "keywords": [], "categories": ["science"],
             "region": None, "language": None}
    plan = intelligence.source_plan(topic)
    assert "searxng" in {s["source"] for s in plan["sources"]}
    monkeypatch.setattr(settings, "searxng_url", "")
    plan = intelligence.source_plan(topic)
    skipped = {s["source"]: s["reason"] for s in plan["skipped"]}
    assert "SEARXNG_URL" in skipped["searxng"]


def test_sweep_reads_the_searxng_lane(monkeypatch):
    from app import intelligence

    monkeypatch.setattr(searxng, "search", lambda q, **k: {"records": [connectors._record(
        "searxng", "search", "https://en.wikipedia.org/wiki/Tidal_power",
        "Tidal power", summary="Tidal power converts tides into electricity",
        published_at="2026-11-01T00:00:00+00:00")]})
    plan = {"sources": [{"source": "searxng", "reason": "test"}], "skipped": [],
            "feeds": [], "reference_feeds": []}
    monkeypatch.setattr(intelligence, "_fallback_evidence", lambda topic, timeout: [],
                        raising=False)
    records, counters = intelligence.collect_evidence(
        {"name": "Tidal power", "keywords": []}, plan, deadline=5)
    assert [r["provider"] for r in records] == ["searxng"]
    queried = {row["source"]: row for row in counters["sources_queried"]}
    assert queried["searxng"]["evidence"] == 1


def test_sweep_lane_drops_off_topic_results(monkeypatch):
    rows = [connectors._record("searxng", "search", f"https://example.org/{i}", title)
            for i, title in enumerate([
                "Tidal power plant output forecasts",
                "Wikinews interviews a council candidate",
                "Submitting Python request to ASP.Net form service"])]
    monkeypatch.setattr(searxng, "search", lambda q, **k: {"records": rows})
    kept = searxng.evidence_lane("Tidal power")
    assert [r["title"] for r in kept] == ["Tidal power plant output forecasts"]


def test_results_pointing_at_the_instance_are_dropped():
    data = {"results": [_result("http://searxng-gateway:8080/preferences", "Preferences"),
                        _result("https://example.org/real", "Real")]}
    assert [r["source_url"] for r in searxng.parse_results(data)] == ["https://example.org/real"]


# --- deployment stays in step with the code ----------------------------------------

def test_deployed_settings_match_the_approved_engines():
    import yaml

    cfg = yaml.safe_load((ROOT / "deploy" / "searxng" / "settings.yml").read_text())
    assert tuple(cfg["use_default_settings"]["engines"]["keep_only"]) == searxng.DEFAULT_ENGINES
    assert "json" in cfg["search"]["formats"]
    assert cfg["server"]["limiter"] is False and cfg["server"]["public_instance"] is False
    assert {e["name"] for e in cfg["engines"]} == set(searxng.DEFAULT_ENGINES)


def test_compose_overlay_pins_images_and_publishes_no_port():
    import yaml

    compose = yaml.safe_load((ROOT / "docker-compose.searxng.yml").read_text())
    for name in ("searxng", "searxng-gateway"):
        service = compose["services"][name]
        assert "@sha256:" in service["image"], name
        assert "ports" not in service, name
    assert compose["networks"]["searxng_private"]["internal"] is True
    assert "default" not in compose["services"]["searxng"]["networks"]
