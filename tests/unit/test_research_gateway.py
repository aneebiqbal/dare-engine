"""Research gateway: typed operations, free-first routing, URL provenance,
explicit partial results. Hermetic: every provider adapter is stubbed."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, research_gateway as gw, research_registry as reg  # noqa: E402
from app import searxng  # noqa: E402
from app.config import settings  # noqa: E402
from app.research_registry import Category, Policy  # noqa: E402

KEYED = ("youtube", "brave", "tavily", "exa", "firecrawl", "reddit_client", "reddit_secret")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    gw.reset_cache()
    searxng.reset_state()
    reg._key_cache.clear()
    monkeypatch.setattr(settings, "searxng_url", "")
    monkeypatch.setattr(settings, "research_gateway_allow_paid", False)
    monkeypatch.setattr(reg, "configured_keys", lambda: {k: False for k in KEYED})
    monkeypatch.setattr(connectors, "unavailable", lambda provider, now=None: None)
    monkeypatch.setattr(gw, "_local_evidence", lambda q, user, limit: [])
    yield
    gw.reset_cache()


def _keys(monkeypatch, **present):
    value = {k: False for k in KEYED}
    value.update(present)
    monkeypatch.setattr(reg, "configured_keys", lambda: value)


def _rec(provider, url, title="A title", **extra):
    out = connectors._record(provider, "test", url, title, summary=title,
                             published_at="2026-12-01T00:00:00+00:00")
    out.update(extra)
    return out


def _adapter(monkeypatch, op, provider, fn):
    monkeypatch.setitem(gw.ADAPTERS[op], provider, fn)


# --- contract ---------------------------------------------------------------------

REQUIRED_OPS = {
    "search_web", "search_domain", "discover_feeds", "read_feed", "fetch_document",
    "extract_document", "search_questions", "search_repositories", "search_releases",
    "discover_trends", "search_video_metadata", "retrieve_permitted_comments",
    "verify_source", "research_question", "research_topic",
}


def test_all_fifteen_operations_exist_with_a_full_contract():
    assert set(gw.OPERATIONS) == REQUIRED_OPS
    for spec in gw.OPERATIONS.values():
        assert spec.timeout > 0 and spec.max_providers >= 1 and spec.enough >= 1
        assert spec.cache_seconds >= 0 and spec.quota and spec.access
        assert spec.retry.attempts >= 1
        assert spec.capability in reg.CAPABILITIES
        schema = spec.input_model.model_json_schema()
        assert schema.get("type") == "object"
        public = spec.public()
        for field in ("input_schema", "output", "timeout_seconds", "retry",
                      "cache_seconds", "quota", "access", "url_policy", "providers"):
            assert field in public


def test_every_adapter_is_a_registered_provider_with_that_capability():
    for op, adapters in gw.ADAPTERS.items():
        capability = gw.OPERATIONS[op].capability
        for provider in adapters:
            spec = reg.BY_ID[provider]
            assert capability in spec.capabilities, (op, provider)


def test_fetching_operations_require_known_or_owner_urls():
    fetching = {n for n, s in gw.OPERATIONS.items() if s.url_policy == "known_or_owner"}
    assert fetching == {"discover_feeds", "read_feed", "fetch_document",
                        "extract_document", "verify_source"}


def test_inputs_are_typed_and_extra_fields_are_refused():
    out = gw.execute("search_web", {"query": "x"})
    assert out.status == "invalid" and out.warnings
    out = gw.execute("search_web", {"query": "solar", "url": "http://evil"})
    assert out.status == "invalid"
    out = gw.execute("read_feed", {"url": "file:///etc/passwd"})
    assert out.status == "invalid"
    out = gw.execute("search_releases", {"repo": "../../etc"})
    assert out.status == "invalid"
    with pytest.raises(gw.GatewayError):
        gw.execute("open_socket", {})


# --- free-first routing -------------------------------------------------------------

def test_routing_order_is_local_keyless_free_paid_authorized(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "http://10.0.0.2:8080")
    monkeypatch.setattr(settings, "research_gateway_allow_paid", True)
    _keys(monkeypatch, brave=True, tavily=True, exa=True)
    use, _ = reg.route("web.search", Policy(allow_paid=True))
    ranks = [reg.CATEGORY_ORDER[p.category] for p in use]
    assert ranks == sorted(ranks)
    assert [p.id for p in use][:2] == ["searxng", "brave"]


def test_paid_is_never_used_without_both_switches(monkeypatch):
    _keys(monkeypatch, tavily=True, exa=True)
    use, skipped = reg.route("web.search", Policy(allow_paid=True))
    assert not {p.id for p in use} & {"tavily", "exa"}
    reasons = {s["provider"]: s["reason"] for s in skipped}
    assert "RESEARCH_GATEWAY_ALLOW_PAID" in reasons["tavily"]
    monkeypatch.setattr(settings, "research_gateway_allow_paid", True)
    use, skipped = reg.route("web.search", Policy())
    assert not {p.id for p in use} & {"tavily", "exa"}
    assert "did not opt in" in {s["provider"]: s["reason"] for s in skipped}["exa"]
    use, _ = reg.route("web.search", Policy(allow_paid=True))
    assert {"tavily", "exa"} <= {p.id for p in use}


def test_restricted_platform_needs_explicit_authorization(monkeypatch):
    _keys(monkeypatch, reddit_client=True, reddit_secret=True)
    use, skipped = reg.route("questions.search", Policy())
    assert "reddit" not in {p.id for p in use}
    assert any(s["provider"] == "reddit" and "authorization" in s["reason"] for s in skipped)
    use, _ = reg.route("questions.search", Policy(authorized=frozenset({"reddit"})))
    assert "reddit" in {p.id for p in use}


def test_open_circuit_skips_a_provider_with_its_reason(monkeypatch):
    monkeypatch.setattr(connectors, "unavailable", lambda p, now=None: (
        {"detail": "unavailable: rate limited, resets 10:00"} if p == "stackexchange" else None))
    use, skipped = reg.route("questions.search", Policy())
    assert "stackexchange" not in {p.id for p in use}
    assert {"provider": "stackexchange", "category": "KEYLESS",
            "reason": "unavailable: rate limited, resets 10:00"} in skipped


def test_overview_carries_no_secrets(monkeypatch):
    monkeypatch.setattr(settings, "searxng_token", "s3cret-token-value")
    text = repr(reg.overview())
    assert "s3cret" not in text
    assert all(row["category"] in {c.value for c in Category} for row in reg.overview())


# --- usable with every commercial integration disabled ------------------------------

def test_search_web_answers_keyless_with_all_commercial_disabled(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "http://10.0.0.2:8080")
    _adapter(monkeypatch, "search_web", "searxng",
             lambda inp, ctx: [_rec("searxng", "https://en.wikipedia.org/wiki/Tide")])
    out = gw.execute("search_web", {"query": "tidal energy"})
    assert out.status == "complete"
    assert [i.provider for i in out.items] == ["searxng"]
    states = {p.provider: p.status for p in out.providers}
    assert states["searxng"] == "ok"
    assert states["tavily"] == "skipped" and states["exa"] == "skipped"
    assert states["brave"] == "skipped"


def test_questions_answer_keyless_without_any_key_or_searxng(monkeypatch):
    _adapter(monkeypatch, "search_questions", "stackexchange",
             lambda inp, ctx: [_rec("stackexchange", "https://stackoverflow.com/q/1",
                                    "How do I fix audio drift in my editor?")])
    _adapter(monkeypatch, "search_questions", "github_issues", lambda inp, ctx: [])
    out = gw.execute("search_questions", {"query": "audio drift editor"})
    assert out.status == "complete" and out.items[0].provider == "stackexchange"
    assert {p.provider: p.status for p in out.providers}["searxng"] == "skipped"


def test_no_provider_is_reported_unavailable_not_empty():
    out = gw.execute("search_web", {"query": "tidal energy"})
    assert out.status == "unavailable"
    assert all(p.status == "skipped" and p.detail for p in out.providers)
    assert out.warnings


# --- partial results, sufficiency, retries ------------------------------------------

def test_one_provider_failing_is_an_explicit_partial_result(monkeypatch):
    def limited(inp, ctx):
        raise connectors.RateLimited("Stack Exchange backoff")
    _adapter(monkeypatch, "search_questions", "stackexchange", limited)
    _adapter(monkeypatch, "search_questions", "github_issues",
             lambda inp, ctx: [_rec("github_issues", "https://github.com/o/r/issues/1",
                                    "Export crashes on long timelines")])
    out = gw.execute("search_questions", {"query": "export crash timeline"})
    assert out.status == "partial"
    failed = {p.provider: p for p in out.providers if p.status == "failed"}
    assert failed["stackexchange"].error_kind == "rate_limited"
    assert out.items[0].provider == "github_issues"


def test_later_providers_are_not_asked_once_enough(monkeypatch):
    asked = []
    many = [_rec("stackexchange", f"https://stackoverflow.com/q/{i}", f"Question {i}")
            for i in range(12)]
    _adapter(monkeypatch, "search_questions", "stackexchange",
             lambda inp, ctx: asked.append("se") or many)
    _adapter(monkeypatch, "search_questions", "github_issues",
             lambda inp, ctx: asked.append("gh") or [])
    out = gw.execute("search_questions", {"query": "render queue stuck"})
    assert asked == ["se"]
    gh = {p.provider: p for p in out.providers}["github_issues"]
    assert gh.status == "skipped" and "not needed" in gh.detail


def test_network_errors_retry_once_rate_limits_never(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "http://10.0.0.2:8080")
    calls = []

    def flaky(inp, ctx):
        calls.append(1)
        if len(calls) == 1:
            raise connectors.ConnectFailed("could not connect to host")
        return [_rec("searxng", "https://example.org/a")]
    _adapter(monkeypatch, "search_web", "searxng", flaky)
    out = gw.execute("search_web", {"query": "flaky network"})
    assert out.status == "complete" and len(calls) == 2

    gw.reset_cache()
    limited = []

    def refusing(inp, ctx):
        limited.append(1)
        raise searxng.SearxngError("rate limited", "rate_limited")
    _adapter(monkeypatch, "search_web", "searxng", refusing)
    out = gw.execute("search_web", {"query": "rate limited query"})
    assert len(limited) == 1
    assert {p.provider: p for p in out.providers}["searxng"].error_kind == "rate_limited"


def test_results_are_cached_per_user(monkeypatch):
    calls = []
    _adapter(monkeypatch, "search_questions", "stackexchange",
             lambda inp, ctx: calls.append(1) or [_rec("stackexchange", "https://stackoverflow.com/q/9")])
    _adapter(monkeypatch, "search_questions", "github_issues", lambda inp, ctx: [])
    a = gw.execute("search_questions", {"query": "cache me"}, user={"id": "u1"})
    b = gw.execute("search_questions", {"query": "cache me"}, user={"id": "u1"})
    c = gw.execute("search_questions", {"query": "cache me"}, user={"id": "u2"})
    assert (a.cached, b.cached, c.cached) == (False, True, False)
    assert len(calls) == 2


# --- URL provenance: no model-invented requests --------------------------------------

def test_a_skill_cannot_fetch_an_unseen_url(monkeypatch):
    fetched = []
    monkeypatch.setattr(gw, "_fetch_raw", lambda url, timeout: fetched.append(url) or "<p>x</p>")
    out = gw.execute("fetch_document", {"url": "https://attacker.example/exfil?d=1"})
    assert out.status == "invalid" and fetched == []
    assert out.providers[0].error_kind == "policy_refused"


def test_a_skill_may_fetch_what_research_returned(monkeypatch):
    session = gw.ResearchSession(origin="skill")
    _adapter(monkeypatch, "search_questions", "stackexchange",
             lambda inp, ctx: [_rec("stackexchange", "https://stackoverflow.com/q/77",
                                    "Why does my export stutter?")])
    _adapter(monkeypatch, "search_questions", "github_issues", lambda inp, ctx: [])
    gw.execute("search_questions", {"query": "export stutter"}, session=session)
    monkeypatch.setattr(gw, "_fetch_raw", lambda url, timeout: "<title>Q</title><p>answer</p>")
    out = gw.execute("fetch_document", {"url": "https://stackoverflow.com/q/77"},
                     session=session)
    assert out.status == "complete" and "answer" in out.document["content"]


def test_owner_urls_still_pass_the_ssrf_guard():
    session = gw.ResearchSession(origin="owner")
    out = gw.execute("fetch_document", {"url": "http://127.0.0.1:8000/admin"},
                     session=session)
    assert out.status == "unavailable"
    assert out.providers[0].status == "failed"
    assert out.providers[0].error_kind == "blocked_destination"


# --- documents -------------------------------------------------------------------------

PAGE = """<!doctype html><html lang="en-GB"><head>
<title>Fallback title</title>
<meta property="og:title" content="Why tides make power">
<meta property="article:published_time" content="2026-11-20T08:00:00Z">
<link rel="canonical" href="/energy/tides">
<link rel="alternate" type="application/rss+xml" title="Energy feed" href="/feeds/energy.xml">
<script>tracker()</script></head><body><p>Tidal stream turbines convert currents
into electricity. Output is predictable because tides follow the moon.</p></body></html>"""


def test_extract_document_returns_text_and_metadata(monkeypatch):
    monkeypatch.setattr(gw, "_fetch_raw", lambda url, timeout: PAGE)
    monkeypatch.setattr(connectors, "_optional_trafilatura", lambda markup: None)
    session = gw.ResearchSession(origin="owner")
    out = gw.execute("extract_document", {"url": "https://news.example.com/a"},
                     session=session)
    doc = out.document
    assert out.status == "complete"
    assert doc["title"] == "Why tides make power"
    assert doc["published_at"].startswith("2026-11-20")
    assert doc["canonical_url"] == "https://news.example.com/energy/tides"
    assert doc["language"] == "en-GB"
    assert "tracker" not in doc["text"] and "predictable" in doc["text"]
    assert doc["word_count"] > 5


def test_discover_feeds_from_a_page_and_from_a_topic(monkeypatch):
    monkeypatch.setattr(gw, "_fetch_raw", lambda url, timeout: PAGE)
    session = gw.ResearchSession(origin="owner")
    out = gw.execute("discover_feeds", {"url": "https://news.example.com/a"}, session=session)
    assert [i.url for i in out.items] == ["https://news.example.com/feeds/energy.xml"]
    # The discovered feed is now known to the session: read_feed may follow it.
    assert session.may_fetch("https://news.example.com/feeds/energy.xml")
    topic = gw.execute("discover_feeds", {"topic": "central bank interest rates"})
    assert topic.items and all(i.provider == "curated_feeds" for i in topic.items)


def test_verify_source_is_lexical_and_says_so(monkeypatch):
    monkeypatch.setattr(gw, "_fetch_raw", lambda url, timeout: PAGE)
    session = gw.ResearchSession(origin="owner")
    out = gw.execute("verify_source", {"url": "https://news.example.com/a",
                                       "claim": "tidal turbines output is predictable"},
                     session=session)
    doc = out.document
    assert doc["reachable"] is True and doc["https"] is True
    assert doc["claim_support"] == "terms_present"
    assert "not a fact-check" in doc["method"]
    out = gw.execute("verify_source", {"url": "https://news.example.com/a",
                                       "claim": "volcanoes erupt diamonds weekly"},
                     session=session)
    assert out.document["claim_support"] == "absent"


# --- composites ------------------------------------------------------------------------

def test_research_question_runs_keyless_and_reads_pages(monkeypatch):
    monkeypatch.setattr(gw, "_local_evidence", lambda q, user, limit: [
        _rec("rss", "https://www.bbc.co.uk/news/1", "Older note on tidal power", local=True)])
    _adapter(monkeypatch, "search_questions", "stackexchange",
             lambda inp, ctx: [_rec("stackexchange", "https://stackoverflow.com/q/5",
                                    "Is tidal power predictable?")])
    _adapter(monkeypatch, "search_questions", "github_issues", lambda inp, ctx: [])
    monkeypatch.setattr(gw, "_fetch_raw", lambda url, timeout: PAGE)
    out = gw.execute("research_question",
                     {"question": "Is tidal power predictable enough for the grid?",
                      "max_documents": 1}, user={"id": "u1"})
    assert out.status in ("complete", "partial")
    providers = {i.provider for i in out.items}
    assert {"rss", "stackexchange"} <= providers
    assert out.document["pages"] and out.document["pages"][0]["url"] == "https://stackoverflow.com/q/5"
    assert not any(p.provider in ("tavily", "exa") and p.status != "skipped"
                   for p in out.providers)


def test_research_topic_removes_paid_lanes_without_opt_in(monkeypatch):
    from app import intelligence

    monkeypatch.setattr(intelligence, "source_plan", lambda topic: {
        "sources": [{"source": "rss", "reason": "r"}, {"source": "tavily", "reason": "t"},
                    {"source": "socialcrawl", "reason": "s"}],
        "skipped": [], "feeds": [], "reference_feeds": []})
    seen = {}

    def fake_collect(topic, plan, deadline=None, user_id=None):
        seen["plan"] = [s["source"] for s in plan["sources"]]
        return [_rec("rss", "https://www.bbc.co.uk/news/2", "Tidal power news")], {
            "sources_queried": [{"source": "rss", "evidence": 1, "failed": 0}],
            "failures": {}, "evidence": 1}
    monkeypatch.setattr(intelligence, "collect_evidence", fake_collect)
    out = gw.execute("research_topic", {"name": "Tidal power"})
    assert seen["plan"] == ["rss"]
    states = {p.provider: p for p in out.providers}
    assert states["rss"].status == "ok"
    assert states["tavily"].status == "skipped" and "did not opt in" in states["tavily"].detail
    assert states["socialcrawl"].status == "skipped"


def test_discover_trends_clusters_recurring_subjects(monkeypatch):
    rows = [_rec("rss", f"https://www.theguardian.com/a{i}", "Tidal power plant approved in Wales")
            for i in range(3)]
    rows += [_rec("gdelt", "https://example.com/g", "Tidal power plant approved by ministers")]
    _adapter(monkeypatch, "discover_trends", "rss", lambda inp, ctx: rows[:3])
    _adapter(monkeypatch, "discover_trends", "gdelt", lambda inp, ctx: rows[3:])
    out = gw.execute("discover_trends", {"topic": "tidal power", "max_results": 10})
    assert out.status == "complete"
    clusters = out.document["clusters"]
    assert clusters and clusters[0]["size"] >= 2
    assert "heuristic" in clusters[0]["method"]


def test_video_metadata_uses_keyless_channel_feed_without_a_key(monkeypatch):
    _adapter(monkeypatch, "search_video_metadata", "youtube_feeds", lambda inp, ctx: [
        _rec("youtube_feeds", "https://www.youtube.com/watch?v=abc123def45", "My upload")])
    out = gw.execute("search_video_metadata",
                     {"channel_id": "UC" + "a" * 22, "published_within_days": 30})
    assert out.status == "complete"
    assert {p.provider: p.status for p in out.providers}["youtube"] == "skipped"


def test_comments_need_the_free_quota_key(monkeypatch):
    out = gw.execute("retrieve_permitted_comments", {"video_id": "abc123def45"})
    assert out.status == "unavailable"
    assert "not configured" in out.providers[0].detail


# --- error classes ---------------------------------------------------------------------

def test_classification_covers_the_connector_errors():
    import urllib.error

    cases = [
        (connectors.RateLimited("x"), "rate_limited"),
        (connectors.DeadlineExceeded("x"), "timeout"),
        (connectors.ConnectFailed("could not connect to h"), "network"),
        (connectors.UnsafeDestination("refusing non-public address"), "blocked_destination"),
        (urllib.error.HTTPError("u", 404, "nf", None, None), "not_found"),
        (urllib.error.HTTPError("u", 401, "no", None, None), "unauthorized"),
        (searxng.SearxngError("x", "unsafe_instance"), "policy_refused"),
        (ValueError("bad json"), "invalid_response"),
    ]
    for exc, kind in cases:
        assert gw.classify(exc)[0] == kind, exc
        assert kind in gw.ERROR_KINDS


# --- relevance gate on SearXNG results (measured live 2026-12-05) -------------------

def test_off_topic_bag_of_words_results_are_dropped(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "http://10.0.0.2:8080")
    live_like = [
        _rec("searxng", "https://arxiv.org/abs/1", "Stutter Diagnosis and Therapy System Based on Deep Learning"),
        _rec("searxng", "https://doi.org/2", "Economic Complexity: can value-added exports explain growth?"),
        _rec("searxng", "https://superuser.com/q/3", "DaVinci Resolve video export stutters on playback"),
    ]
    monkeypatch.setattr(searxng, "search", lambda *a, **k: {"records": [dict(r) for r in live_like]})
    out = gw.execute("search_web", {"query": "Why do video exports stutter in DaVinci Resolve?"})
    assert [i.url for i in out.items] == ["https://superuser.com/q/3"]
    assert any("off-topic" in w for w in out.warnings)


def test_query_terms_and_thresholds():
    assert gw.query_terms("Why do video exports stutter in DaVinci Resolve?") == [
        "video", "exports", "stutter", "davinci", "resolve"]
    rec = {"title": "Tidal stream turbines", "summary": "energy output"}
    assert gw.relevant_to(rec, ["tidal", "stream", "energy"])
    assert not gw.relevant_to({"title": "Stream processing"}, ["tidal", "stream", "energy"])
    assert gw.relevant_to({"title": "anything"}, [])


def test_a_composite_with_no_items_is_empty_not_complete(monkeypatch):
    for provider in ("stackexchange", "github_issues"):
        _adapter(monkeypatch, "search_questions", provider, lambda inp, ctx: [])
    out = gw.execute("research_question", {"question": "Why do exports stutter in my editor?"})
    assert out.items == [] and out.status == "empty"
    assert out.document["queries"]
