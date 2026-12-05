"""Channel research: source routing, the Hacker News ban, bounded queries and
"research more" steering. Hermetic: no network, no database."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import channel_research, connectors, gaps, intelligence  # noqa: E402


def _topic(name, categories=(), keywords=()):
    return {"name": name, "categories": list(categories),
            "keywords": list(keywords), "region": None, "language": None}


def _ban_hackernews(monkeypatch):
    calls = []

    def banned(*a, **k):
        calls.append(a)
        raise AssertionError("hackernews must never be queried")

    monkeypatch.setattr(connectors, "hackernews_search", banned)
    return calls


# --- Hacker News is gone from channel research ------------------------------

def test_no_hackernews_task_is_planned_or_run(monkeypatch):
    calls = _ban_hackernews(monkeypatch)
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    monkeypatch.setattr(connectors, "youtube_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "feed_items", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "github_issues_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "stackexchange_search", lambda *a, **k: [])
    topic = _topic("Artificial intelligence", ["technology", "programming"], ["LLM"])
    plan = intelligence.source_plan(topic)
    assert "hackernews" not in {s["source"] for s in plan["sources"]}
    assert {"source": "hackernews", "reason": "disabled (owner decision)"} in plan["skipped"]
    _, counters = intelligence.collect_evidence(topic, plan)
    assert calls == []
    assert "hackernews" not in counters["requests_by_provider"]
    assert all(s["source"] != "hackernews" for s in counters["source_plan"])


def test_no_curated_feed_points_at_hacker_news():
    for urls in connectors.CURATED_FEEDS.values():
        assert not any("ycombinator" in u or "hn.algolia" in u for u in urls)
    assert "hackernews" not in connectors.ACTIVE_PROVIDERS
    assert "hackernews" not in {p["provider"] for p in _health()}


def _health():
    # `health()` resolves the YouTube key; keep the unit test off the database.
    import app.connectors as c
    original = c.resolve
    c.resolve = lambda name: ""
    try:
        return c.health()
    finally:
        c.resolve = original


def test_gap_followups_never_ask_hackernews(monkeypatch):
    calls = _ban_hackernews(monkeypatch)
    asked = []
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda q, **k: asked.append(("youtube", q)) or [])
    monkeypatch.setattr(connectors, "gdelt_articles",
                        lambda q, **k: asked.append(("gdelt", q)) or [])
    gaps._search("sourdough problem", 5, ["youtube"])
    gaps._search("sourdough problem", 5, ["gdelt"])
    gaps._search("sourdough problem", 5, ["hackernews"])  # unknown: ignored
    assert calls == []
    assert [a[0] for a in asked] == ["youtube", "gdelt"]


def test_demand_questions_use_youtube_only(monkeypatch):
    calls = _ban_hackernews(monkeypatch)
    asked = []
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda q, **k: asked.append(q) or [])
    assert intelligence._demand_signals(_topic("Who controls the money?")) == []
    assert calls == []
    assert len(asked) == len(intelligence.DEMAND_QUERIES) <= 3
    assert all("?" not in q and "HN" not in q for q in asked)
    # Without a key nothing is asked at all.
    asked.clear()
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    assert intelligence._demand_signals(_topic("Sourdough")) == []
    assert asked == []


def test_sources_endpoint_reports_honest_states(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "")
    by_id = {s["id"]: s for s in connectors.source_status()}
    assert by_id["hackernews"]["status"] == "disabled"
    assert by_id["hackernews"]["reason"] == "owner decision"
    assert by_id["youtube"]["status"] == "unavailable"
    for sid in ("reddit", "x", "instagram", "tiktok", "google_trends"):
        assert by_id[sid]["status"] == "unavailable" and by_id[sid]["reason"]
    assert by_id["gdelt"]["status"] == "available"
    monkeypatch.setattr(connectors, "resolve", lambda name: "configured")
    by_id = {s["id"]: s for s in connectors.source_status()}
    assert by_id["youtube"]["status"] == "available"
    assert "configured" not in str(by_id["youtube"]["reason"]).replace(
        "key configured", "")


# --- topic-appropriate routing ----------------------------------------------

def test_cooking_topic_never_queries_tech_feeds(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    brief = {"category": "Food & cooking", "niches": ["weeknight recipes"],
             "persona": {}}
    categories = channel_research.derive_categories("Air fryer dinners", None, brief)
    assert categories == ["food"]
    plan = intelligence.source_plan(_topic("Air fryer dinners", categories))
    urls = [u for _, u in plan["feeds"]]
    assert urls and all("food" in u for u in urls)
    tech = (connectors.CURATED_FEEDS["technology"]
            + connectors.CURATED_FEEDS["programming"])
    assert not set(urls) & set(tech)
    # No key: YouTube is reported skipped with the reason, never silently used.
    assert {"source": "youtube",
            "reason": "no YouTube Data API key configured"} in plan["skipped"]
    names = [s["source"] for s in plan["sources"]]
    assert names[:2] == ["gdelt", "rss"]
    # The keyless audience lanes are planned for every topic: they are the
    # safety net when the topic's feeds or news index are unreachable.
    assert {"github_issues", "stackexchange"} <= set(names)


def test_finance_question_gets_finance_and_economics_feeds(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    brief = {"category": "Finance", "niches": [], "persona": {}}
    categories = channel_research.derive_categories(
        "Who controls the worldwide money?", None, brief)
    assert "finance" in categories and "economics" in categories
    plan = intelligence.source_plan(_topic("Who controls the worldwide money?",
                                           categories))
    urls = {u for _, u in plan["feeds"]}
    assert set(connectors.CURATED_FEEDS["finance"]) <= urls
    assert set(connectors.CURATED_FEEDS["economics"]) <= urls
    rss = next(s for s in plan["sources"] if s["source"] == "rss")
    assert rss["reason"] and rss["feeds"] == len(urls)
    assert all(s.get("reason") for s in plan["sources"])


def test_unmatched_topic_gets_no_default_feed(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    plan = intelligence.source_plan(_topic("Zxqv plorb"))
    assert plan["feeds"] == []
    assert "rss" not in {s["source"] for s in plan["sources"]}
    assert any(s["source"] == "rss" for s in plan["skipped"])


def test_registry_covers_the_added_verticals_with_https_feeds():
    for category in ("finance", "economics", "science", "health", "business",
                     "education"):
        assert len(connectors.CURATED_FEEDS[category]) >= 2
    for urls in connectors.CURATED_FEEDS.values():
        assert all(u.startswith("https://") for u in urls)


def test_reference_channels_join_the_plan_only_with_a_real_channel_id(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    refs = [
        {"name": "Peer", "resolved_id": "UC" + "a" * 22},
        {"name": "Private example", "resolved_id": None},
        {"name": "Not an id", "resolved_id": "http://127.0.0.1/x"},
    ]
    plan = intelligence.source_plan(_topic("Sourdough", ["food"]), None, refs)
    assert len(plan["reference_feeds"]) == 1
    assert plan["reference_feeds"][0][1].startswith(
        "https://www.youtube.com/feeds/videos.xml?channel_id=UC")
    assert "references" in {s["source"] for s in plan["sources"]}


def test_feeds_are_fetched_once_and_filtered_to_the_topic(monkeypatch):
    fetched = []

    def feed(url, **kwargs):
        fetched.append(url)
        return [
            {"provider": "rss", "method": "feed.entry",
             "source_url": f"{url}#1", "external_id": None,
             "title": "Central bank raises rates as money supply grows",
             "summary": "Who controls the money", "published_at": None,
             "fingerprint": f"{url}#1"},
            {"provider": "rss", "method": "feed.entry",
             "source_url": f"{url}#2", "external_id": None,
             "title": "Celebrity opens a restaurant", "summary": None,
             "published_at": None, "fingerprint": f"{url}#2"},
        ]

    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "feed_items", feed)
    topic = _topic("Who controls the worldwide money?", ["economics"],
                   ["controls worldwide money", "central bank money supply"])
    records, counters = intelligence.collect_evidence(topic)
    feeds = connectors.CURATED_FEEDS["economics"]
    assert sorted(fetched) == sorted(feeds), "one fetch per feed, not per query"
    assert len(records) == len(feeds)
    assert all("Celebrity" not in r["title"] for r in records)
    assert counters["source_plan"] and counters["queries"] <= 4


def test_atom_feed_links_and_dates_are_read(monkeypatch):
    atom = (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        '<id>yt:video:abc</id><title>Upload</title>'
        '<link rel="alternate" href="https://www.youtube.com/watch?v=abc"/>'
        '<published>2026-11-20T10:00:00+00:00</published></entry></feed>'
    )
    monkeypatch.setattr(connectors, "validate_destination", lambda u: u)
    monkeypatch.setattr(connectors, "fetch_text", lambda u, timeout=None, provider=None: atom)
    out = connectors.feed_items("https://www.youtube.com/feeds/videos.xml?channel_id=x")
    assert out[0]["source_url"] == "https://www.youtube.com/watch?v=abc"
    assert out[0]["published_at"].startswith("2026-11-20T10:00:00")


# --- interests become bounded queries ---------------------------------------

def test_a_question_becomes_three_or_four_bounded_queries():
    label = "Who controls the worldwide money?"
    keywords = channel_research.derive_keywords(label)
    assert keywords == channel_research.derive_keywords(label), "deterministic"
    queries = intelligence._queries(_topic(label, keywords=keywords))
    assert 3 <= len(queries) <= 4
    assert queries[0] == "Who controls the worldwide money"
    assert "controls worldwide money" in queries
    assert all("?" not in q and len(q) <= 80 for q in queries)


def test_a_broad_interest_with_a_question_uses_both():
    keywords = channel_research.derive_keywords(
        "Central banks", "Why do central banks print money during a crisis?")
    queries = intelligence._queries(_topic("Central banks", keywords=keywords))
    assert 3 <= len(queries) <= 4
    assert queries[0] == "Central banks"
    assert any("print money" in q for q in queries)


def test_queries_never_exceed_the_cap():
    keywords = channel_research.derive_keywords(
        "Sourdough", "How do I keep a starter alive?",
        ["Why does my loaf collapse?", "Which flour works best?", "Is rye better?"])
    assert len(keywords) <= 3
    assert len(intelligence._queries(_topic("Sourdough", keywords=keywords))) <= 4


# --- research more: explicit avoid/steer context -----------------------------

def test_research_more_passes_prior_titles_rejections_and_feedback():
    steer = intelligence.build_steer(
        ["I cooked shawarma on a £20 budget", "Rejected one", ""],
        [{"title": "Rejected one", "reason": "too generic"}],
        {"codes": ["too_generic", "not_a_code", "different_direction"],
         "note": "more about street food", "more": True},
    )
    assert steer["existing_titles"] == ["I cooked shawarma on a £20 budget"]
    assert steer["feedback"] == ["too_generic", "different_direction"]
    assert steer["more"] is True
    prompt = intelligence.steer_prompt(steer)
    assert "I cooked shawarma on a £20 budget" in prompt
    assert "Rejected one (reason: too generic)" in prompt
    assert "too generic:" in prompt and "different direction:" in prompt
    assert "more about street food" in prompt
    assert "Never pad" in prompt


def test_steer_context_is_bounded():
    steer = intelligence.build_steer(
        [f"Title number {i} about a distinct subject" for i in range(200)],
        [{"title": f"Rejected {i}", "reason": None} for i in range(50)],
        {"note": "x" * 5000},
    )
    assert len(steer["existing_titles"]) == intelligence.MAX_STEER_TITLES
    assert len(steer["rejected"]) == intelligence.MAX_STEER_REJECTED
    assert len(steer["note"]) == 300
    assert len(intelligence.steer_prompt(steer)) < 8000


def test_generation_prompt_carries_the_steer(monkeypatch):
    seen = {}

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        seen["prompt"] = prompt
        seen.setdefault("kinds", []).append(kind)
        return {"candidates": []}, False

    monkeypatch.setattr(intelligence, "run_ai", fake_run_ai)
    records = [{"provider": "gdelt", "title": "Rates rise", "source_url": "https://a.test/1",
                "published_at": None, "summary": None}]
    steer = intelligence.build_steer(["An earlier idea about rates"], [],
                                     {"codes": ["already_covered"], "more": True})
    out, fallback = intelligence.generate_with_user(
        {"id": "u"}, _topic("Interest rates"), records, steer=steer)
    # An empty candidate list from a model asked for candidates is a decoding
    # fault (schema-constrained output takes the shortest valid path), not a
    # finding: it is retried once on the legacy contract, never padded, and
    # reported as a fallback when the retry is empty too.
    assert out == [] and fallback is True
    assert seen["kinds"] == ["topic_candidates", "topic_candidates_legacy"]
    assert "An earlier idea about rates" in seen["prompt"]
    assert "already covered:" in seen["prompt"]


def test_candidates_restating_an_existing_title_are_dropped_not_kept():
    prior = ["I cooked shawarma on a £20 budget and weighed it"]
    candidates = [
        {"title": "I cooked shawarma on a £20 budget and weighed it again"},
        {"title": "Three fermentation times for sourdough, measured by crumb"},
    ]
    kept, dropped = intelligence.drop_covered(candidates, prior)
    assert dropped == 1
    assert [c["title"] for c in kept] == [candidates[1]["title"]]
    kept, dropped = intelligence.drop_covered(candidates, [])
    assert dropped == 0 and len(kept) == 2


def test_feedback_codes_match_the_contract():
    assert set(intelligence.FEEDBACK_CODES) == {
        "too_generic", "not_interesting", "wrong_audience", "too_difficult",
        "already_covered", "not_original", "not_enough_evidence",
        "different_direction",
    }
    assert set(intelligence._FEEDBACK_STEER) == set(intelligence.FEEDBACK_CODES)


def test_a_waiting_run_is_not_duplicated_by_a_second_click():
    assert intelligence.should_dedupe("waiting") is True
    assert intelligence.should_dedupe("cancelled") is False


def test_router_exposes_the_contract_routes():
    routes = {(m, r.path) for r in channel_research.router.routes for m in r.methods}
    for expected in (
        ("GET", "/me/channels/{channel_id}/interests"),
        ("POST", "/me/channels/{channel_id}/interests"),
        ("PATCH", "/me/channels/{channel_id}/interests/{interest_id}"),
        ("DELETE", "/me/channels/{channel_id}/interests/{interest_id}"),
        ("POST", "/me/channels/{channel_id}/interests/suggest"),
        ("POST", "/me/channels/{channel_id}/research"),
        ("GET", "/me/channels/{channel_id}/research"),
        ("POST", "/me/research-runs/{run_id}/cancel"),
        ("GET", "/research/sources"),
    ):
        assert expected in routes


def test_suggested_topics_are_unique_mined_and_never_existing(monkeypatch):
    demands = [
        ("How do I add shakes in CapCut?", "How do I add shakes?", "OBSERVED_DEMAND"),
        ("How do I add shakes in CapCut?", "duplicate", "OBSERVED_DEMAND"),
        ("NitroSense software guide", "", "OBSERVED_DEMAND"),
    ]
    evidence = [("How do I add shakes in CapCut?",), ("DaVinci Resolve multi-cam workflow",)]

    def fake_read(sql, params):
        if "demand_signals" in sql:
            return demands
        if "evidence_items" in sql:
            return evidence
        if "UNION" in sql:
            return [("DaVinci Resolve",)]  # already researched
        return []

    monkeypatch.setattr(channel_research.db, "read", fake_read)
    out = channel_research.suggest_topics("chan")
    labels = [o["label"] for o in out]
    assert labels, "mines real topics from the channel's own research"
    assert len(labels) == len(set(labels)), "duplicates removed"
    assert all(l.lower().strip() != "davinci resolve" for l in labels), "not an existing topic"
    assert all(o["source"] for o in out), "every suggestion names its source"
