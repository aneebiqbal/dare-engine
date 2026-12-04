"""Provider status, quota-aware routing, trending fallback chain, evidence
freshness and duplicate-request reuse. All HTTP and every database call is
mocked; nothing here reaches a provider."""
import datetime
import io
import json
import pathlib
import sys
import threading
import time
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence, keys, socialcrawl, trending, web_research  # noqa: E402

KEY = "yt-test-key-not-real"
QUOTA_BODY = json.dumps({"error": {"code": 403, "message": "The request cannot be completed "
                                   "because you have exceeded your quota.",
                                   "errors": [{"reason": "quotaExceeded"}]}}).encode()


@pytest.fixture(autouse=True)
def shared_state(monkeypatch):
    """Inline background writes into a list; an empty, fast shared store."""
    writes: list[tuple] = []
    store: dict[str, str] = {}

    def db_write(sql, params):
        writes.append((sql, params))
        if "global_settings" in sql and params and str(params[0]).startswith(
                ("provider_", "webcache:")):
            store[params[0]] = params[1]

    def bounded_read(sql, params, timeout=0.8):
        if "LIKE 'provider_status:" in sql:
            return [(k, v) for k, v in store.items()
                    if k.startswith("provider_status:") or k == connectors.YOUTUBE_BLOCK_KEY]
        if "global_settings WHERE key = %s" in sql:
            return [(store[params[0]],)] if params[0] in store else []
        return []

    monkeypatch.setattr(connectors, "BACKGROUND_SYNC", True)
    monkeypatch.setattr(connectors, "_db_write", db_write)
    monkeypatch.setattr(connectors, "bounded_read", bounded_read)
    monkeypatch.setattr(connectors, "LAST_STATUS", {})
    connectors._youtube_block_mem.clear()
    connectors._read_cache.clear()
    connectors._persist_memo.clear()
    yield {"writes": writes, "store": store}
    connectors._youtube_block_mem.clear()
    connectors._read_cache.clear()
    connectors._persist_memo.clear()


def _http_error(code, body=b""):
    return urllib.error.HTTPError("https://x.test/y", code, "err", {}, io.BytesIO(body))


# --- classification: meaningful errors -------------------------------------------

def test_youtube_errors_are_classified_by_reason_not_just_status():
    assert connectors.classify_http("youtube", 403, QUOTA_BODY)[0] == "quota_exhausted"
    assert "midnight Pacific" in connectors.classify_http("youtube", 403, QUOTA_BODY)[1]
    assert connectors.classify_http("youtube", 429)[0] == "quota_exhausted"
    rate = json.dumps({"error": {"errors": [{"reason": "rateLimitExceeded"}]}})
    assert connectors.classify_http("youtube", 403, rate)[0] == "rate_limited"
    bad = json.dumps({"error": {"message": "API key not valid. Please pass a valid API key.",
                                "errors": [{"reason": "badRequest"}]}})
    assert connectors.classify_http("youtube", 400, bad)[0] == "key_rejected"
    disabled = json.dumps({"error": {"errors": [{"reason": "accessNotConfigured"}]}})
    kind, reason = connectors.classify_http("youtube", 403, disabled)
    assert kind == "key_rejected" and "enable YouTube Data API v3" in reason


def test_paid_provider_errors_are_plain_sentences():
    assert connectors.classify_http("tavily", 432)[0] == "credits_exhausted"
    assert connectors.classify_http("exa", 402)[0] == "credits_exhausted"
    kind, reason = connectors.classify_http("firecrawl", 401)
    assert kind == "key_rejected" and "Firecrawl rejected the API key" in reason
    assert connectors.classify_http("tavily", 429)[0] == "rate_limited"
    assert connectors.classify_http("exa", 503)[0] == "provider_error"


# --- YouTube quota: skip for the rest of the Pacific day, for every process ------

def test_pacific_day_and_reset_time():
    winter = datetime.datetime(2026, 12, 3, 10, 0, tzinfo=datetime.timezone.utc)
    assert connectors.pacific_today(winter) == datetime.date(2026, 12, 3)
    assert connectors.next_pacific_midnight(winter) == datetime.datetime(
        2026, 12, 4, 8, 0, tzinfo=datetime.timezone.utc)
    early = datetime.datetime(2026, 12, 3, 5, 0, tzinfo=datetime.timezone.utc)
    assert connectors.pacific_today(early) == datetime.date(2026, 12, 2)
    summer = datetime.datetime(2026, 7, 1, 12, 0, tzinfo=datetime.timezone.utc)
    assert connectors.next_pacific_midnight(summer) == datetime.datetime(
        2026, 7, 2, 7, 0, tzinfo=datetime.timezone.utc)


def test_quota_refusal_is_persisted_and_then_youtube_is_not_asked(monkeypatch, shared_state):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY if name == "youtube" else "")
    calls = []

    def refuse(url, headers=None, timeout=None):
        calls.append(url)
        raise _http_error(403, QUOTA_BODY)

    monkeypatch.setattr(connectors, "_fetch", refuse)
    assert connectors.youtube_search("first") == []
    assert len(calls) == 1
    seen = connectors.LAST_STATUS["youtube"]
    assert seen["kind"] == "quota_exhausted" and seen["http_status"] == 403
    # The run's failure mapper must read this as a rate limit, not a bad key.
    assert intelligence._empty_provider_failure("youtube")["reason"] == "rate_limited"
    stored = json.loads(shared_state["store"][connectors.YOUTUBE_BLOCK_KEY])
    assert stored["key_fp"] and KEY not in json.dumps(stored)  # the key is never stored
    assert connectors.youtube_available() is False

    assert connectors.youtube_search("second") == []
    assert len(calls) == 1  # skipped: no request spent
    assert intelligence._empty_provider_failure("youtube")["reason"] == "rate_limited"


def test_block_seen_by_another_process_applies_to_the_same_key_only(monkeypatch, shared_state):
    now = datetime.datetime.now(datetime.timezone.utc)
    block = {"pacific_day": connectors.pacific_today(now).isoformat(),
             "until": connectors.next_pacific_midnight(now).isoformat(),
             "http_status": 429, "reason": "quota", "key_fp": connectors._key_fp(KEY)}
    shared_state["store"][connectors.YOUTUBE_BLOCK_KEY] = json.dumps(block)
    assert connectors.youtube_block(KEY)["http_status"] == 429
    assert connectors.youtube_block("a-replaced-key") is None
    tomorrow = now + datetime.timedelta(days=1, hours=1)
    assert connectors.youtube_block(KEY, now=tomorrow) is None
    assert "midnight Pacific" in connectors.youtube_skip_reason(KEY)


def test_discovery_route_when_youtube_quota_is_used_up(monkeypatch):
    monkeypatch.setattr(keys, "resolve_many", lambda names: {
        "youtube": KEY, "socialcrawl": "sc", "tavily": "tv", "exa": ""})
    assert connectors.discovery_route()["youtube"] is True
    connectors.mark_youtube_quota_exhausted(403, "quota", key=KEY)
    route = connectors.discovery_route()
    assert route["youtube"] is False and "midnight Pacific" in route["youtube_skip_reason"]
    assert route["socialcrawl_youtube_platform"] is True
    assert route["fallbacks"] == ["socialcrawl", "tavily", "rss", "gdelt"]


def test_socialcrawl_youtube_platform_leads_while_youtube_is_paused(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY if name == "youtube" else "")
    assert socialcrawl.platforms_for_topic("cooking at home")[0] == "youtube"
    plats = socialcrawl.platforms_for_topic("cooking", disabled=["youtube"])
    connectors.mark_youtube_quota_exhausted(403, "quota", key=KEY)
    assert socialcrawl.platforms_for_topic("tiktok dances", ["creative"])[0] == "youtube"
    # A platform the admin disabled stays disabled even as a fallback.
    assert "youtube" not in socialcrawl.platforms_for_topic("cooking", disabled=["youtube"])
    assert plats == [p for p in plats if p != "youtube"]


def test_source_status_shows_paused_youtube_and_plain_last_error(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY if name == "youtube" else "")
    connectors._note_http("youtube", _http_error(403, QUOTA_BODY))
    connectors._note_http("brave", _http_error(401))
    by_id = {s["id"]: s for s in connectors.source_status()}
    assert by_id["youtube"]["status"] == "paused"
    assert "midnight Pacific" in by_id["youtube"]["reason"]
    assert by_id["youtube"]["last_kind"] == "quota_exhausted"


# --- never fabricate view counts ---------------------------------------------------

def test_youtube_search_records_have_unknown_views(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY)
    monkeypatch.setattr(connectors, "fetch_json", lambda *a, **k: {"items": [
        {"id": {"videoId": "v1"}, "snippet": {"title": "T", "publishedAt": "2026-12-01T00:00:00Z"}}]})
    record = connectors.youtube_search("q")[0]
    assert record["views"] is None and record["retrieved_at"]


def test_socialcrawl_records_keep_real_engagement_or_none():
    result = {"request_id": "r1", "credits_used": 2, "items": [
        {"platform": "youtube", "url": "https://youtube.com/watch?v=a", "title": "A",
         "views": 1200, "likes": None},
        {"platform": "reddit", "url": "https://reddit.com/r/x/1", "title": "B"},
    ]}
    a, b = socialcrawl.items_to_records(result)
    assert a["views"] == 1200 and b["views"] is None and b["likes"] is None
    reused = socialcrawl.items_to_records({**result, "reused": True,
                                           "retrieved_at": "2026-11-20T10:00:00+00:00"})
    assert reused[0]["reused"] is True
    assert reused[0]["retrieved_at"] == "2026-11-20T10:00:00+00:00"


# --- trending fallback chain ---------------------------------------------------------

def _days_ago(n):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=n)).isoformat()


def _social_posts():
    return [
        {"id": "s1", "title": "Air fryer recall explained", "url": "https://t.test/1",
         "channel": "alice", "published_at": _days_ago(1), "views": 50_000, "kind": "social"},
        {"id": "s2", "title": "The air fryer recall and you", "url": "https://t.test/2",
         "channel": "bob", "published_at": _days_ago(2), "views": None, "kind": "social"},
        {"id": "s3", "title": "Air fryer recall: what now", "url": "https://t.test/3",
         "channel": "cara", "published_at": _days_ago(2), "views": None, "kind": "social"},
    ]


def test_trending_goes_to_socialcrawl_when_youtube_quota_is_used_up(monkeypatch):
    monkeypatch.setattr(connectors, "resolve",
                        lambda name: {"youtube": KEY, "socialcrawl": "sc"}.get(name, ""))
    connectors.mark_youtube_quota_exhausted(403, "quota", key=KEY)
    monkeypatch.setattr(trending, "_youtube_window",
                        lambda *a: pytest.fail("YouTube must not be asked while paused"))
    monkeypatch.setattr(trending, "_socialcrawl_enabled", lambda: True)
    monkeypatch.setattr(trending, "_social_window", lambda seed: _social_posts())
    monkeypatch.setattr(trending, "_news_window", lambda seed: pytest.fail("not reached"))
    out = trending.trending_for(["cooking"], set())
    assert out["status"] == "ok" and out["source"] == "social"
    assert out["chain"][0]["source"] == "youtube" and out["chain"][0]["outcome"] == "skipped"
    top = out["items"][0]
    assert top["source"] == "trending_social" and top["source_label"].startswith("SocialCrawl")
    assert top["views"] == 50_000  # only the real count; the two unknowns are not zeros
    assert "1 of 3 report views" in top["why_now"]
    assert all(e["views"] in (None, 50_000) for e in top["evidence"])


def test_trending_uses_recent_web_with_coverage_labels_and_no_views(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "tv" if name == "tavily" else "")
    pages = [{"id": f"w{i}", "title": t, "url": f"https://site{i}.test/a", "channel": f"site{i}.test",
              "published_at": _days_ago(i + 1), "views": None, "kind": "web"}
             for i, t in enumerate(["Air fryer recall widens", "Air fryer recall: what to do",
                                    "Why the air fryer recall matters"])]
    monkeypatch.setattr(trending, "_web_window", lambda seed, provider: pages)
    monkeypatch.setattr(trending, "_news_window", lambda seed: pytest.fail("not reached"))
    out = trending.trending_for(["cooking"], set())
    assert out["source"] == "web" and out["items"]
    top = out["items"][0]
    assert top["source"] == "trending_web" and top["views"] is None
    assert "web pages from 3 sites" in top["why_now"] and "no view counts" in top["why_now"]
    assert "From recent web coverage" in out["detail"]


def test_trending_falls_through_to_news_last(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "")
    arts = [{"id": f"n{i}", "title": t, "url": f"https://n{i}.test/a", "channel": f"n{i}.test",
             "published_at": _days_ago(i + 1), "views": 0, "kind": "news"}
            for i, t in enumerate(["Air fryer recall widens", "Air fryer recall: what to do",
                                   "Why the air fryer recall matters"])]
    monkeypatch.setattr(trending, "_news_window", lambda seed: arts)
    out = trending.trending_for(["cooking"], set())
    assert out["source"] == "news" and out["items"][0]["source"] == "trending_news"
    assert [c["source"] for c in out["chain"]] == ["youtube", "gdelt"]


def test_trending_youtube_window_views_stay_unknown_when_statistics_fail(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY)
    body = json.dumps({"items": [{"id": {"videoId": "v1"}, "snippet": {
        "title": "Air fryer", "channelTitle": "A", "publishedAt": _days_ago(1)}}]}).encode()
    monkeypatch.setattr(connectors, "_fetch", lambda url, headers=None, timeout=None: body)
    monkeypatch.setattr(connectors, "fetch_json", lambda *a, **k: None)
    videos = trending._youtube_window("cooking", "2026-11-20T00:00:00Z")
    trending._youtube_views(videos)
    assert videos[0]["views"] is None


def test_trending_window_marks_the_quota_for_everyone(monkeypatch, shared_state):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY)

    def refuse(url, headers=None, timeout=None):
        raise _http_error(403, QUOTA_BODY)

    monkeypatch.setattr(connectors, "_fetch", refuse)
    with pytest.raises(trending.QuotaExceeded):
        trending._youtube_window("cooking", "2026-11-20T00:00:00Z")
    assert connectors.YOUTUBE_BLOCK_KEY in shared_state["store"]


# --- evidence freshness ---------------------------------------------------------------

NOW = datetime.datetime(2026, 12, 3, 12, tzinfo=datetime.timezone.utc)


def test_freshness_sensitive_claims_from_old_evidence_need_revalidation():
    old = (NOW - datetime.timedelta(days=10)).isoformat()
    recent = (NOW - datetime.timedelta(days=3)).isoformat()
    verdict = connectors.needs_revalidation("The latest version 19.1 adds AI masks", old, NOW)
    assert verdict["needs_revalidation"] is True and verdict["age_days"] == 10.0
    assert "version number" in verdict["reasons"] and "says new/latest" in verdict["reasons"]
    assert connectors.needs_revalidation("The latest version 19.1", recent, NOW)[
        "needs_revalidation"] is False
    assert connectors.needs_revalidation("Colour grading uses scopes", old, NOW)[
        "needs_revalidation"] is False
    # Unknown retrieval time on a time-sensitive claim is flagged, not passed.
    assert connectors.needs_revalidation("New in December 2026", None, NOW)[
        "needs_revalidation"] is True


def test_annotate_keeps_original_retrieval_date_on_reused_records():
    records = [{"title": "Resolve 20 is new", "summary": "", "retrieved_at": "2026-11-20T00:00:00+00:00"}]
    connectors.annotate_freshness(records, NOW, reused=True)
    assert records[0]["retrieved_at"] == "2026-11-20T00:00:00+00:00"
    assert records[0]["reused"] is True and records[0]["needs_revalidation"] is True


# --- duplicate paid requests are reused -------------------------------------------------

class _Resp:
    def __init__(self, body):
        self.status, self.reason, self.headers = 200, "OK", {}
        self._body = json.dumps(body).encode()

    def read(self, n=-1):
        return self._body


@pytest.fixture
def tavily_http(monkeypatch):
    calls = []
    lock = threading.Lock()

    class Conn:
        sock = None

        def __init__(self, *a, **k):
            pass

        def request(self, method, path, body=None, headers=None):
            with lock:
                calls.append(json.loads(body))
            time.sleep(0.05)

        def getresponse(self):
            return _Resp({"results": [{"url": "https://a.test/1", "title": "One",
                                       "content": "c", "published_date": "2026-12-01"}],
                          "usage": {"credits": 1}})

        def close(self):
            pass

    monkeypatch.setattr(web_research.http.client, "HTTPConnection", Conn)
    monkeypatch.setattr(connectors, "validate_destination", lambda url: url)
    monkeypatch.setattr(connectors, "_pin_connect", lambda parsed, timeout: object())
    reserved = []
    monkeypatch.setattr(web_research, "reserve_daily", lambda p, u: reserved.append((p, u)))
    monkeypatch.setattr(web_research, "adjust_daily", lambda p, d: None)
    monkeypatch.setattr(web_research, "REUSE_SECONDS", 1800)
    return {"calls": calls, "reserved": reserved}


def test_identical_request_is_reused_with_its_original_retrieval_time(tavily_http):
    first = web_research.tavily_search("air fryer recall", key="tvly-x")
    second = web_research.tavily_search("air fryer recall", key="tvly-x")
    assert len(tavily_http["calls"]) == 1 and len(tavily_http["reserved"]) == 1
    assert second[0]["reused"] is True and "reused" not in first[0]
    assert second[0]["retrieved_at"] == first[0]["retrieved_at"]
    web_research.tavily_search("something else", key="tvly-x")
    assert len(tavily_http["calls"]) == 2


def test_concurrent_identical_requests_make_one_paid_call(tavily_http):
    budget = web_research.RunBudget({"tavily": 5})
    results = []
    threads = [threading.Thread(target=lambda: results.append(
        web_research.tavily_search("same", key="tvly-x", budget=budget))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(tavily_http["calls"]) == 1 and len(results) == 4
    assert budget.used("tavily") == 1  # reuse spends no run budget either


def test_daily_reservation_is_one_conditional_statement(monkeypatch):
    executed = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            executed.append((sql, params))

        def fetchone(self):
            return None  # the WHERE guard refused the increment

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return Cur()

    monkeypatch.setattr(web_research.db, "session", lambda: Conn())
    with pytest.raises(web_research.BudgetExhausted):
        web_research.reserve_daily("tavily", 1)
    assert len(executed) == 1
    sql = executed[0][0]
    assert "ON CONFLICT" in sql and "WHERE provider_usage.units + EXCLUDED.units <=" in sql
    assert "RETURNING" in sql


# --- admin provider status --------------------------------------------------------------

def test_provider_overview_reports_true_state_quota_and_setup(monkeypatch):
    monkeypatch.setattr(keys, "resolve_many", lambda names: {
        "youtube": KEY, "tavily": "tv", "firecrawl": "fc"})
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY if name == "youtube" else "")
    monkeypatch.setattr(connectors, "_usage_today", lambda: {
        "youtube": {"requests": 98, "units": 9_800}, "tavily": {"requests": 3, "units": 3}})
    connectors.mark_youtube_quota_exhausted(403, "quota", key=KEY)
    connectors._note_http("tavily", _http_error(401))
    connectors._status("firecrawl", True, "1 page extracted")
    out = {p["id"]: p for p in connectors.provider_overview(
        {"firecrawl": {"remaining": 480, "unit": "credits"}})}
    yt = out["youtube"]
    assert yt["state"] == "quota_exhausted" and yt["blocked_until"]
    assert yt["quota"]["used"] == 9_800 and yt["quota"]["limit"] == 10_000
    assert "midnight Pacific" in yt["message"]
    tv = out["tavily"]
    assert tv["state"] == "key_rejected" and tv["last_result"]["http_status"] == 401
    assert "Tavily rejected the API key" in tv["message"]
    assert out["firecrawl"]["state"] == "ok"
    assert out["firecrawl"]["quota"]["provider"]["remaining"] == 480
    assert out["exa"]["state"] == "not_configured"
    assert out["exa"]["setup"]["env"] == "EXA_API_KEY" and out["exa"]["setup"]["docs"]
    assert out["gdelt"]["configured"] is True
    assert [p["id"] for p in out.values()][:3] == ["youtube", "rss", "gdelt"]  # free first
    order = connectors.ROUTING_ORDER
    paid = ("socialcrawl", "tavily", "exa", "firecrawl")
    for name in ("github_issues", "stackexchange"):
        assert order.index(name) < min(order.index(p) for p in paid)
    assert KEY not in json.dumps(list(out.values()))


def test_admin_youtube_test_reports_quota_not_a_bad_key(monkeypatch, shared_state):
    class Err(urllib.error.HTTPError):
        def __init__(self):
            super().__init__("https://www.googleapis.com/youtube/v3/videos", 403, "Forbidden",
                             {}, io.BytesIO(QUOTA_BODY))

    def urlopen(*a, **k):
        raise Err()

    monkeypatch.setattr(keys.urllib.request, "urlopen", urlopen)
    status, detail = keys._test_youtube(KEY)
    assert status == "connected" and "quota" in detail and "midnight Pacific" in detail
    assert connectors.YOUTUBE_BLOCK_KEY in shared_state["store"]


def test_persisted_status_is_shared_and_throttled(shared_state):
    connectors._status("exa", False, "http 401", http_status=401, kind="key_rejected",
                       reason="Exa rejected the API key (HTTP 401).")
    connectors._status("exa", False, "http 401", http_status=401, kind="key_rejected",
                       reason="Exa rejected the API key (HTTP 401).")
    status_writes = [w for w in shared_state["writes"] if w[1][0] == "provider_status:exa"]
    assert len(status_writes) == 1  # unchanged state is not rewritten
    connectors.LAST_STATUS.clear()  # another process: only the shared store
    connectors._read_cache.clear()
    assert connectors.last_status("exa")["kind"] == "key_rejected"


# --- trending spend control (shared 10,000-unit YouTube quota) ---------------------------

def _yt_videos(seed, since):
    return [{"id": f"{seed}{i}", "title": t, "url": f"https://y.test/{seed}{i}",
             "channel": f"ch{i}", "published_at": _days_ago(1), "views": None, "kind": "youtube"}
            for i, t in enumerate(["Air fryer recall explained", "Air fryer recall news"])]


def test_repeat_trending_clicks_reuse_the_fetch_with_its_timestamp(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY if name == "youtube" else "")
    calls = []
    monkeypatch.setattr(trending, "_youtube_window",
                        lambda seed, since: calls.append(seed) or _yt_videos(seed, since))
    monkeypatch.setattr(trending, "_youtube_views", lambda videos: None)
    first = trending.trending_for(["Cooking"], set())
    second = trending.trending_for(["cooking "], {"something else"})
    assert len(calls) == 1
    assert first["cached"] is False and second["cached"] is True
    assert second["fetched_at"] == first["fetched_at"]
    # The channel's own topics are still filtered on the reused window.
    third = trending.trending_for(["cooking"], {"air fryer recall"})
    assert len(calls) == 1 and all(t["label"].lower() != "air fryer recall" for t in third["items"])


def test_trending_has_a_daily_youtube_allowance_then_uses_the_fallbacks(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: KEY if name == "youtube" else "")
    calls = []
    monkeypatch.setattr(trending, "_youtube_window",
                        lambda seed, since: calls.append(seed) or [])
    monkeypatch.setattr(trending, "_news_window", lambda seed: [])
    monkeypatch.setattr(trending, "TRENDING_DAILY_SEARCHES", 2)
    trending.trending_for(["a1"], set())
    trending.trending_for(["b2"], set())
    out = trending.trending_for(["c3"], set())
    assert calls == ["a1", "b2"]
    assert out["chain"][0]["outcome"] == "skipped"
    assert "allowance for trending is used up" in out["detail"]


def test_per_user_cooldown():
    assert trending.allow_request("u1", now=100.0) == (True, 0.0)
    allowed, wait = trending.allow_request("u1", now=105.0)
    assert allowed is False and wait == 15.0
    assert trending.allow_request("u2", now=105.0)[0] is True
    assert trending.allow_request("u1", now=121.0)[0] is True


def test_connectors_and_trending_agree_on_the_quota_api():
    for name in ("youtube_block", "youtube_skip_reason", "youtube_available",
                 "mark_youtube_quota_exhausted", "record_youtube_units", "pacific_today",
                 "_note_http", "_host"):
        assert callable(getattr(connectors, name)), name
