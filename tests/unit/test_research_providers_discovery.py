"""Provider reliability, evidence storage (QA D8/D9) and daily topic discovery.

Recorded fixtures (tests/fixtures/discovery, fetched 2026-12-03): the Ollama
GitHub releases Atom feed, LWN headlines and kernel.org releases. No test
makes a network call.
"""
import datetime
import json
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence  # noqa: E402
from app import socialcrawl as sc  # noqa: E402
from app import topic_discovery as td  # noqa: E402
from app import web_research  # noqa: E402

FIXTURES = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "discovery"
NOW = datetime.datetime(2026, 12, 3, 18, 0, tzinfo=datetime.timezone.utc)


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# --- QA D8: evidence is stored once per TOPIC, not once in the whole database ----

class _Cur:
    def __init__(self):
        self.calls = []
        self.rowcount = 1

    def execute(self, sql, params=()):
        self.calls.append((sql, params))


def test_store_evidence_scopes_the_fingerprint_to_the_topic():
    record = {"provider": "rss", "method": "feed.entry", "source_url": "https://x.test/a",
              "title": "Meal prep", "fingerprint": "abc"}
    stored = {}
    for topic in ("11111111-1111-1111-1111-111111111111",
                  "22222222-2222-2222-2222-222222222222"):
        cur = _Cur()
        intelligence.store_evidence(cur, topic, [record])
        sql, params = cur.calls[0]
        rows = json.loads(params[1])
        stored[topic] = rows[0]["fingerprint"]
        # The old global UNIQUE index and old code's ON CONFLICT stay valid.
        assert "ON CONFLICT (fingerprint) DO NOTHING" in sql
        # A legacy unscoped row of the same source on this topic counts as stored.
        assert rows[0]["legacy"] == "abc" and "l.topic_id = %s::uuid" in sql
        assert params[2] == topic
    a, b = stored.values()
    assert a != b, "two accounts' topics must each store the same feed item"
    assert {connectors.logical_fingerprint(a), connectors.logical_fingerprint(b)} == {"abc"}
    # Scoping is idempotent: a record read back from storage is not double-scoped.
    assert connectors.scoped_fingerprint(a, "t") == "abc@t"


def test_stored_readers_return_the_sources_own_fingerprint(monkeypatch):
    now = datetime.datetime(2026, 12, 3, tzinfo=datetime.timezone.utc)
    rows = [("rss", "feed.entry", "https://x.test/a", None, "Meal prep weekly plan",
             "meal prep", None, "abc@topic-1", now)]
    monkeypatch.setattr(intelligence.db, "read", lambda sql, params=None: rows)
    out = intelligence.recent_evidence("topic-1", "Meal prep", "user-1")
    assert out[0]["fingerprint"] == "abc"
    assert out[0]["reused"] is True and out[0]["retrieved_at"].startswith("2026-12-03")
    assert "Reused from earlier research: retrieved 2026-12-03" in out[0]["reuse_note"]


def test_reused_evidence_must_still_be_about_the_topic():
    records = [
        {"title": "Meal prep for a busy week", "summary": "", "retrieved_at": "2026-12-01",
         "published_at": "2026-11-30T00:00:00+00:00", "source_url": "https://a", "provider": "rss"},
        {"title": "Stock markets close higher", "summary": "", "retrieved_at": "2026-12-02",
         "published_at": None, "source_url": "https://b", "provider": "rss"},
    ]
    kept = intelligence.mark_reused(records, {"name": "Meal prep", "keywords": []})
    assert [r["source_url"] for r in kept] == ["https://a"]
    assert "published 2026-11-30" in kept[0]["reuse_note"]


# --- QA D9: a run explains its OWN outcome, never another run's ----------------------

def test_no_evidence_reason_never_reads_process_wide_status(monkeypatch):
    monkeypatch.setattr(connectors, "LAST_STATUS", {
        "rss": {"ok": False, "detail": "no response"},
        "youtube": {"ok": False, "detail": "http 429", "kind": "quota_exhausted"}})
    plan = {"sources": [{"source": "youtube"}, {"source": "rss"}]}
    counters = {"failures": {"youtube": {"reason": "rate_limited", "kind": "rate_limited",
                                         "detail": "http 429"}},
                "sources_queried": [{"source": "rss", "requests": 9, "successful": 9}]}
    text = intelligence.no_evidence_reason(plan, counters)
    assert "youtube: rate limited (temporary" in text
    assert "quota" not in text, "a transient 429 is not 'quota used up'"
    assert "rss: found nothing matching" in text


def test_collect_evidence_classifies_empty_answers_from_its_own_requests(monkeypatch):
    topic = {"name": "Quiet subject", "keywords": []}
    plan = {"sources": [{"source": "gdelt"}], "skipped": []}

    def gdelt(query, timeout=None, **kw):
        # Another concurrent run's failure lands in the process-wide status...
        connectors.LAST_STATUS["gdelt"] = {"ok": False, "detail": "no response"}
        return []  # ...but THIS request simply found nothing.

    monkeypatch.setattr(connectors, "gdelt_articles", gdelt)
    monkeypatch.setattr(intelligence, "gdelt_queries", lambda t: ["quiet subject"])
    _, counters = intelligence.collect_evidence(topic, plan, deadline=5)
    assert counters["failures"] == {}, counters["failures"]

    def gdelt_down(query, timeout=None, **kw):
        connectors._status("gdelt", False, "http 503", http_status=503)
        return []

    monkeypatch.setattr(connectors, "gdelt_articles", gdelt_down)
    _, counters = intelligence.collect_evidence(topic, plan, deadline=5)
    assert counters["failures"]["gdelt"]["reason"] == "provider_error"


# --- unavailable providers are skipped instantly ----------------------------------------

def test_an_open_circuit_skips_the_provider_without_a_request(monkeypatch):
    connectors.note_network_failure("gdelt", "SSLError: The handshake operation timed out")
    monkeypatch.setattr(connectors, "gdelt_articles",
                        lambda *a, **k: pytest.fail("GDELT must not be asked"))
    monkeypatch.setattr(intelligence, "gdelt_queries", lambda t: ["x y"])
    # The keyless fallback is a separate production lane; this test is about
    # the open circuit, so keep it hermetic instead of depending on GitHub's
    # response time (the measured cause of this test's >1s tail latency).
    monkeypatch.setattr(intelligence, "_fallback_evidence", lambda *a, **k: [])
    plan = {"sources": [{"source": "gdelt"}], "skipped": []}
    started = time.monotonic()
    _, counters = intelligence.collect_evidence({"name": "x y", "keywords": []}, plan, deadline=5)
    assert time.monotonic() - started < 1.0
    (info,) = counters["unavailable"]
    assert info["provider"] == "gdelt" and info["resets_at"]
    assert info["detail"].startswith("unavailable: SSLError") and ", resets 20" in info["detail"]
    assert counters["failures"]["gdelt"]["reason"] == "unavailable"
    assert counters["requests_by_provider"].get("gdelt", 0) == 0
    text = intelligence.no_evidence_reason(plan, counters)
    assert "gdelt: unavailable: SSLError" in text


def test_a_gdelt_handshake_timeout_opens_the_circuit_for_every_caller(monkeypatch):
    calls = []

    def fetch(url, headers=None, timeout=None):
        calls.append(url)
        raise connectors.ConnectFailed(
            "could not connect to api.gdeltproject.org: _ssl.c:984: The handshake "
            "operation timed out")

    monkeypatch.setattr(connectors, "_fetch", fetch)
    monkeypatch.setattr(connectors, "GDELT_MIN_INTERVAL", 0)
    with pytest.raises(connectors.ConnectFailed):
        connectors.gdelt_articles("x")
    with pytest.raises(connectors.ProviderUnavailable) as exc:
        connectors.gdelt_articles("x")
    assert len(calls) == 1
    assert exc.value.info["kind"] == "network"
    assert intelligence._failure_detail(exc.value)["reason"] == "unavailable"
    connectors.note_provider_ok("gdelt")
    assert connectors.unavailable("gdelt") is None


# --- timeouts, deadline propagation and bounded retries ------------------------------------

def test_fetch_uses_provider_connect_and_read_timeouts(monkeypatch):
    seen = []
    monkeypatch.setattr(connectors, "_raw_fetch",
                        lambda url, h, t, connect_timeout=None: seen.append((t, connect_timeout)) or b"x")
    with connectors.call_scope("gdelt"):
        connectors._fetch("https://api.gdeltproject.org/x", timeout=20)
    assert seen[-1] == (8.0, 4.0)
    with connectors.call_scope("gdelt", deadline=time.monotonic() + 2.0):
        connectors._fetch("https://api.gdeltproject.org/x", timeout=20)
    read, connect = seen[-1]
    assert read <= 2.0 and connect <= 2.0
    with connectors.call_scope("gdelt", deadline=time.monotonic() + 0.1):
        with pytest.raises(connectors.DeadlineExceeded):
            connectors._fetch("https://api.gdeltproject.org/x", timeout=20)


def test_free_feeds_retry_once_on_a_connect_failure_but_gdelt_does_not(monkeypatch):
    calls = []

    def flaky(url, headers, timeout, connect_timeout=None):
        calls.append(url)
        if len(calls) == 1:
            raise connectors.ConnectFailed("could not connect to feed.test: reset")
        return b"<rss/>"

    monkeypatch.setattr(connectors, "_raw_fetch", flaky)
    monkeypatch.setattr(connectors.time, "sleep", lambda s: None)
    with connectors.call_scope("rss"):
        assert connectors._fetch("https://feed.test/rss") == b"<rss/>"
    assert len(calls) == 2
    calls.clear()
    with connectors.call_scope("gdelt"):
        with pytest.raises(connectors.ConnectFailed):
            connectors._fetch("https://api.gdeltproject.org/x")
    assert len(calls) == 1


def test_evidence_pool_is_bounded_between_four_and_eight():
    assert (intelligence.MIN_POOL, intelligence.MAX_POOL) == (4, 8)


# --- SocialCrawl: atomic budget, skip until reset, one paid search per query per day -------

def test_socialcrawl_budget_counts_reservations_still_in_flight():
    assert "status IN ('reserved', 'running')" in sc._USED_SQL
    assert "socialcrawl_daily" in sc._USED_SQL


def test_socialcrawl_is_unavailable_until_reset_or_a_raised_cap(monkeypatch):
    settings = {"enabled": True, "daily_budget": 30, "disabled_platforms": []}
    monkeypatch.setattr(sc, "get_settings", lambda: settings)
    monkeypatch.setattr(sc, "configured", lambda: True)
    monkeypatch.setattr(sc, "_today_used", lambda: 28)
    info = sc.unavailable(3)
    assert info["kind"] == "budget_exhausted" and "28 of 30" in info["reason"]
    assert info["resets_at"] and info["detail"].startswith("unavailable: daily budget spent")
    settings["daily_budget"] = 40  # the owner raised the cap: usable at once
    assert sc.unavailable(3) is None


def test_socialcrawl_ledger_refuses_before_any_network_call(monkeypatch):
    monkeypatch.setattr(sc, "get_settings", lambda: {
        "enabled": True, "daily_budget": 30, "per_run_budget": 12, "live_test_budget": 3})
    monkeypatch.setattr(sc, "_today_used", lambda: 28)
    monkeypatch.setattr(sc, "credits_balance", lambda: pytest.fail("no balance call when spent"))
    with pytest.raises(sc.SocialCrawlError) as exc:
        sc.assert_budget(3, purpose="research")
    assert exc.value.code == "DAILY_BUDGET"


def test_socialcrawl_reuse_is_per_calendar_day(monkeypatch):
    monkeypatch.delenv("SOCIALCRAWL_REUSE_TTL", raising=False)
    morning = datetime.datetime(2026, 12, 3, 1, 0).timestamp()
    evening = datetime.datetime(2026, 12, 3, 23, 0).timestamp()
    tomorrow = datetime.datetime(2026, 12, 4, 1, 0).timestamp()
    assert sc.reuse_bucket(morning) == sc.reuse_bucket(evening) != sc.reuse_bucket(tomorrow)


def test_paid_web_results_are_reused_until_the_end_of_the_utc_day():
    now = datetime.datetime(2026, 12, 3, 22, 0, tzinfo=datetime.timezone.utc).timestamp()
    assert web_research._reuse_expiry(now) == datetime.datetime(
        2026, 12, 4, tzinfo=datetime.timezone.utc).timestamp()


# --- credential status ---------------------------------------------------------------------

@pytest.mark.parametrize("entry,status", [
    ({"configured": False, "state": "not_configured"}, "absent"),
    ({"configured": True, "state": "key_rejected", "message": "bad"}, "invalid"),
    ({"configured": True, "state": "quota_exhausted", "message": "used",
      "blocked_until": "2026-12-04T08:00:00+00:00"}, "exhausted"),
    ({"configured": True, "state": "ok", "quota": {"used": 30, "limit": 30}}, "exhausted"),
    ({"configured": True, "state": "ok"}, "present"),
])
def test_credential_status_is_present_absent_invalid_or_exhausted(entry, status):
    out = connectors.credential_status("youtube", entry)
    assert out["status"] == status
    if status == "exhausted":
        assert out["resets_at"]
    assert "key" not in {k for k in out if k not in ("status", "resets_at", "detail", "available")}


# --- daily topic discovery ---------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Edit Gta", "Kaise Banaye", "edit", "GTA 6 edit slowed reverb",
                                  "kaise banaye video", "how", "Make"])
def test_vague_noise_is_rejected_with_a_reason(text):
    assert td.vague_reason(text)


@pytest.mark.parametrize("text", ["Ollama v0.40.20", "Mastodon 5.0 released",
                                  "Hardening system-call dispatch",
                                  "Asymmetric cryptography is feeling the squeeze"])
def test_specific_topics_pass_the_gate(text):
    assert td.vague_reason(text) is None


BRIEF = {  # Breakthrough Pulse's shape, as stored (provenance-wrapped fields)
    "category": "technology",
    "persona": {"niche": {"value": "Open-source projects", "provenance": "USER_SELECTED"},
                "audience": {"value": "People who already care about Open-source projects"}},
    "strategy": {"primary_niche": {"value": "Open-source projects"},
                 "supporting_niches": {"value": ["Developer productivity",
                                                 "Home lab and self-hosting"]},
                 "formats": {"value": ["News and release analysis", "Tool and product reviews"]}},
}


def _context():
    return td.channel_context(BRIEF, ["AI agents and automation", "Time management"])


def test_channel_context_unwraps_provenance_and_maps_tags():
    ctx = _context()
    assert ctx["primary"] == "open-source projects"
    tags = [t for t, _, _ in td.tags_for(ctx)]
    assert tags[0] == "open_source"
    assert {"self_hosting", "dev_productivity", "ai_agents"} <= set(tags)


def _feed_lanes(monkeypatch):
    bodies = {
        "https://github.com/ollama/ollama/releases.atom": _fixture("ollama_releases.atom"),
        "https://lwn.net/headlines/rss": _fixture("lwn_headlines.rss"),
        "https://www.kernel.org/feeds/kdist.xml": _fixture("kernel_kdist.rss"),
    }
    monkeypatch.setattr(connectors, "validate_destination", lambda url: url)
    monkeypatch.setattr(connectors, "_fetch", lambda url, headers=None, timeout=None: bodies[url])
    td._feed_cache.clear()
    return [
        ("release:ollama/ollama", "github_releases", lambda: td.release_lane("ollama/ollama")),
        ("feed:lwn", "changelog", lambda: td.changelog_lane("https://lwn.net/headlines/rss")),
        ("feed:kernel", "changelog",
         lambda: td.changelog_lane("https://www.kernel.org/feeds/kdist.xml")),
    ]


def test_scan_of_recorded_feeds_gives_dated_actionable_suggestions(monkeypatch):
    lanes = _feed_lanes(monkeypatch)
    tz = td.resolve_timezone("Asia/Karachi")
    out = td.scan(_context(), tz=tz, lanes=lanes, now=NOW, deadline=5)
    topics = [s["topic"] for s in out["items"]]
    # GitHub titles tag v0.40.20-rc1 "v0.40.20": the TAG is authoritative, so no
    # stable 0.40.20 exists yet and the newest pre-release leads, flagged.
    assert "Ollama v0.40.20-rc2" in topics, topics
    assert "Mastodon 5.0 released" in topics
    assert not any("Security updates for" in t or "Weekly Edition" in t for t in topics)
    ollama = next(s for s in out["items"] if s["topic"] == "Ollama v0.40.20-rc2")
    assert ollama["freshness"]["label"] == "today"
    assert "Asia/Karachi" in ollama["why_today"] and "v0.40.20-rc1" in ollama["why_today"]
    assert any("pre-release" in u for u in ollama["uncertainty"])
    assert "open-source" in ollama["why_fits"]
    assert 2 <= len(ollama["angles"]) <= 3 and ollama["audience_need"]
    assert ollama["sources"][0]["published_at"] and ollama["sources"][0]["url"].endswith(
        "/releases/tag/v0.40.20-rc2")
    assert ollama["uncertainty"]
    reasons = {r["reason"] for r in out["rejected"]}
    assert any("digest" in r for r in reasons)
    assert {c["source"] for c in out["coverage"]} == {"github_releases", "changelog"}
    assert all(c["outcome"] == "ok" for c in out["coverage"])


def test_scan_respects_the_hard_deadline_and_skips_unavailable_sources(monkeypatch):
    connectors.note_network_failure("gdelt", "handshake timed out")

    def slow():
        time.sleep(3)
        return []

    lanes = [("slow", "changelog", slow),
             ("gdelt", "gdelt", lambda: pytest.fail("GDELT must not be asked"))]
    started = time.monotonic()
    out = td.scan(_context(), tz=datetime.timezone.utc, lanes=lanes, now=NOW, deadline=1)
    assert time.monotonic() - started < 2.0
    rows = {c["source"]: c for c in out["coverage"]}
    assert rows["changelog"]["outcome"] == "deadline"
    assert rows["gdelt"]["outcome"] == "unavailable" and rows["gdelt"]["resets_at"]


def test_dismissed_and_existing_topics_are_not_suggested_again(monkeypatch):
    lanes = _feed_lanes(monkeypatch)
    first = td.scan(_context(), tz=datetime.timezone.utc, lanes=lanes, now=NOW, deadline=5)
    key = next(s["key"] for s in first["items"] if s["topic"] == "Ollama v0.40.20-rc2")
    again = td.scan(_context(), tz=datetime.timezone.utc, lanes=_feed_lanes(monkeypatch), now=NOW,
                    deadline=5, dismissed={key}, existing={"mastodon 5.0 released"})
    topics = [s["topic"] for s in again["items"]]
    assert "Ollama v0.40.20-rc2" not in topics and "Mastodon 5.0 released" not in topics


def test_trending_never_offers_vague_phrases(monkeypatch):
    from app import trending

    window = {"videos": [{"id": "1", "title": "x", "url": "u", "published_at": None, "views": 1}],
              "notes": [], "chain": [], "source": "youtube", "fetched_at": NOW.isoformat()}
    monkeypatch.setattr(trending, "rank", lambda *a, **k: [
        {"label": "Edit Gta"}, {"label": "Kaise Banaye"}, {"label": "Ollama local models"}])
    out = trending._rank_window(window, ["open source"], set(), 6, cached=False)
    assert [i["label"] for i in out["items"]] == ["Ollama local models"]
    assert {f["phrase"] for f in out["filtered"]} == {"Edit Gta", "Kaise Banaye"}


def test_trending_seeds_read_the_wizard_niche():
    from app import trending

    seeds = trending.seeds_for(BRIEF, [])
    assert seeds[0] == "Open-source projects"


def test_a_rate_limited_provider_is_not_asked_again_until_the_backoff_passes():
    connectors._status("youtube", False, "http 429", http_status=429, kind="rate_limited",
                       reason="YouTube is rate limiting requests; try again in a few minutes.")
    info = connectors.unavailable("youtube")
    assert info and info["kind"] == "rate_limited" and info["resets_at"]
    # Feeds are separate publishers: one 429 does not take the source down.
    connectors._status("rss", False, "http 429", http_status=429, kind="rate_limited")
    assert connectors.unavailable("rss") is None
    connectors.LAST_STATUS.pop("youtube", None)
    connectors.LAST_STATUS.pop("rss", None)


def test_automated_build_tags_are_not_release_topics():
    ctx = _context()
    now = NOW
    items = [
        {"title": "b12966", "source_url": "https://github.com/ggml-org/llama.cpp/releases/tag/b12966",
         "published_at": "2026-12-03T17:00:00+00:00", "kind": "release", "repo": "ggml-org/llama.cpp",
         "project": "llama.cpp", "provider": "github_releases"},
        {"title": "Nvim development (prerelease) build",
         "source_url": "https://github.com/neovim/neovim/releases/tag/nightly",
         "published_at": "2026-12-03T05:00:00+00:00", "kind": "release", "repo": "neovim/neovim",
         "project": "Neovim", "provider": "github_releases"},
        {"title": "v1.32.0", "source_url": "https://github.com/zed-industries/zed/releases/tag/v1.32.0-pre",
         "published_at": "2026-12-03T16:00:00+00:00", "kind": "release",
         "repo": "zed-industries/zed", "project": "Zed", "provider": "github_releases"},
    ]
    out, rejected = td.build_suggestions(items, ctx, now=now, tz=datetime.timezone.utc)
    assert [s["topic"] for s in out] == ["Zed v1.32.0-pre"]
    assert any("pre-release" in u for u in out[0]["uncertainty"])
    assert sum("automated build" in r["reason"] for r in rejected) == 2


def test_a_refused_youtube_search_returns_the_trending_allowance(monkeypatch):
    from app import trending

    released = []
    monkeypatch.setattr(trending, "reserve_user_searches", lambda uid, n: ("2026-12-03", None))
    monkeypatch.setattr(trending, "release_user_searches",
                        lambda uid, n, day: released.append((uid, n, day)))

    def refused(seed, since):
        connectors._status("youtube", False, "http 429", http_status=429, kind="rate_limited",
                           reason="YouTube is rate limiting requests")
        return []

    monkeypatch.setattr(trending, "_youtube_window", refused)
    with pytest.raises(RuntimeError, match="rate limiting"):
        td.youtube_lane("open source", NOW, "user-1")
    assert released == [("user-1", 1, "2026-12-03")]
    connectors.LAST_STATUS.pop("youtube", None)


def test_the_cached_view_serves_only_the_latest_scan(monkeypatch):
    seen = {}

    class FakeDb:
        @staticmethod
        def read(sql, params=None):
            seen["sql"] = sql
            return []

    monkeypatch.setattr(td, "_db", lambda: FakeDb)
    assert td.stored("c", "2026-12-03") is None
    assert "t.scan_id = s.id OR t.state IN ('saved', 'researched')" in seen["sql"]
    assert "t.state <> 'dismissed'" in seen["sql"]
