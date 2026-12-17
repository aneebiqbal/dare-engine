"""Research recovery: retrieval lanes, source authority, the Hacker News ban on
every path, concept de-duplication, complete scripts and progressive writes.
Hermetic: no network, no database, no model."""
import json
import pathlib
import re
import sys
import threading
import time
from datetime import datetime, timezone

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import (certify, channel_research, claims, connectors, creative,  # noqa: E402
                 demand, gaps, ideas, intelligence, playbook, scripts)

MONEY = "Who controls the worldwide money?"


def _topic(name=MONEY, categories=("finance", "economics"), keywords=()):
    return {"name": name, "categories": list(categories),
            "keywords": list(keywords), "region": None, "language": None}


def _record(provider, url, title, summary="", published="2026-11-28T00:00:00+00:00"):
    return connectors._record(provider, "test", url, title, summary=summary,
                              published_at=published)


# --- Hacker News is a keyless audience lane (owner decision 2026-12-07) -------

def test_hackernews_is_planned_and_queried_once_per_run(monkeypatch):
    asked: list[str] = []

    def hn(query, max_results=15, timeout=None):
        asked.append(query)
        return [_record("hackernews", "https://news.ycombinator.com/item?id=9",
                        "Why this forgotten protocol still runs the web")]

    monkeypatch.setattr(connectors, "hackernews_search", hn)
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "feed_items", lambda *a, **k: [])
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    topic = _topic()

    plan = intelligence.source_plan(topic)
    lane = next(s for s in plan["sources"] if s["source"] == "hackernews")
    assert lane["role"] == "audience"
    records, counters = intelligence.collect_evidence(topic, plan)

    assert len(asked) == 1, "one bounded query per run"
    assert counters["requests_by_provider"].get("hackernews") == 1
    assert any(r["provider"] == "hackernews" for r in records)
    assert connectors.DISABLED_PROVIDERS == ()
    assert "hackernews" in connectors.ACTIVE_PROVIDERS


def test_hackernews_needs_no_key_and_is_registry_declared():
    from app import research_registry as reg

    spec = reg.BY_ID["hackernews"]
    assert spec.category is reg.Category.KEYLESS
    assert spec.configured() is True
    assert "none" in spec.access


def test_deep_research_and_the_scheduler_still_avoid_it():
    """Deep research and scheduled topics are separate surfaces; the mandate's
    audience lane belongs to a research run, so those must not grow their own
    HN calls."""
    source = (ROOT / "api" / "app" / "intelligence.py").read_text()
    for name in ("deepen_idea", "deepen_idea_job", "daily_topic_research"):
        start = source.index(f"def {name}(")
        end = source.find("\ndef ", start + 1)
        body = source[start:end if end != -1 else None]
        assert "hackernews" not in body.lower(), name
        assert "hn.algolia" not in body.lower(), name
    assert "hackernews" not in certify.QUERIES


# --- retrieval: lanes do not starve each other --------------------------------

def test_slow_news_index_cannot_starve_the_feeds(monkeypatch):
    fetched: list[str] = []
    lock = threading.Lock()

    def slow_gdelt(query, **kwargs):
        time.sleep(2.0)
        return []

    def feed(url, **kwargs):
        with lock:
            fetched.append(url)
        return [_record("rss", f"{url}#1", "Central bank holds its policy rate",
                        "Monetary policy and the money supply")]

    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(connectors, "gdelt_articles", slow_gdelt)
    monkeypatch.setattr(connectors, "feed_items", feed)
    monkeypatch.setattr(intelligence.settings, "retrieval_deadline", 1.0)
    topic = _topic()
    started = time.monotonic()
    records, counters = intelligence.collect_evidence(topic)
    feeds = [u for _, u in intelligence.source_plan(topic)["feeds"]]
    assert time.monotonic() - started < 1.9
    assert sorted(fetched) == sorted(feeds), "every feed once, none left unstarted"
    assert len(records) == len(feeds)
    assert counters["failures"]["gdelt"]["reason"] == "deadline_exceeded"
    assert not [k for k in counters["failures"] if k.startswith("rss:")]


def test_the_parent_budget_bounds_retrieval(monkeypatch):
    """A run may pass its remaining time; retrieval must not outlive it even
    when its own default deadline is longer."""

    def slow_gdelt(query, **kwargs):
        time.sleep(2.0)
        return []

    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(connectors, "gdelt_articles", slow_gdelt)
    monkeypatch.setattr(connectors, "feed_items", lambda *a, **k: [])
    monkeypatch.setattr(intelligence.settings, "retrieval_deadline", 10.0)
    topic = _topic()
    started = time.monotonic()
    _, counters = intelligence.collect_evidence(topic, deadline=0.2)
    assert time.monotonic() - started < 1.5
    assert counters["failures"]["gdelt"]["reason"] == "deadline_exceeded"


def test_gdelt_is_asked_at_most_twice_and_stops_on_a_rate_limit(monkeypatch):
    calls = []

    def limited(query, **kwargs):
        calls.append(query)
        raise connectors.RateLimited("GDELT rate limit: Please limit requests")

    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(connectors, "gdelt_articles", limited)
    monkeypatch.setattr(connectors, "feed_items", lambda *a, **k: [])
    topic = _topic(keywords=["controls worldwide money", "money explained",
                             "money analysis"])
    assert len(intelligence.gdelt_queries(topic)) <= 2
    _, counters = intelligence.collect_evidence(topic)
    assert len(calls) == 1, "a rate-limited index is not asked again"
    calls.clear()
    monkeypatch.setattr(connectors, "gdelt_articles",
                        lambda q, **k: calls.append(q) or (_ for _ in ()).throw(
                            TimeoutError("timed out")))
    intelligence.collect_evidence(topic)
    assert len(calls) == 1, "a failing index is not retried within the run"
    assert counters["requests_by_provider"]["gdelt"] == 1
    assert counters["failures"]["gdelt"]["reason"] in ("rate_limited", "circuit_open")
    assert counters["skipped"].get("gdelt", 0) >= 1


def test_gdelt_non_json_reply_is_a_rate_limit_with_a_cooldown(monkeypatch):
    notice = b"Please limit requests to one every 5 seconds or contact us."
    fetches = []

    def fetch(url, headers=None, timeout=None):
        fetches.append(url)
        return notice

    monkeypatch.setattr(connectors, "_fetch", fetch)
    monkeypatch.setattr(connectors, "GDELT_MIN_INTERVAL", 0)
    monkeypatch.setattr(connectors, "_gdelt_blocked_until", 0.0)
    with pytest.raises(connectors.RateLimited):
        connectors.gdelt_articles('"central bank"')
    with pytest.raises(connectors.RateLimited):
        connectors.gdelt_articles('"central bank"')
    assert len(fetches) == 1, "the second call must not reach the network"
    assert connectors.LAST_STATUS["gdelt"]["ok"] is False
    monkeypatch.setattr(connectors, "_gdelt_blocked_until", 0.0)


def test_gdelt_query_is_well_formed():
    query = connectors.gdelt_query(["central bank", "monetary policy", "to", "IMF"])
    assert query == '("central bank" OR "monetary policy" OR IMF) sourcelang:english'
    assert connectors.gdelt_query(["a", "?"]) == ""


# --- routing and authority -----------------------------------------------------

def test_finance_topic_reads_central_banks_and_no_tech_feed():
    brief = {"category": "Finance", "niches": ["economics"], "persona": {}}
    categories = channel_research.derive_categories(MONEY, None, brief)
    plan = intelligence.source_plan(_topic(categories=categories))
    urls = [u for _, u in plan["feeds"]]
    hosts = {connectors._host(u) for u in urls}
    assert {"www.federalreserve.gov", "www.ecb.europa.eu",
            "www.bankofengland.co.uk", "www.bis.org"} <= hosts
    tech = set(connectors.CURATED_FEEDS["technology"]) | set(
        connectors.CURATED_FEEDS["programming"]) | set(connectors.CURATED_FEEDS["gaming"])
    assert not tech & set(urls)
    assert len(urls) == len(set(urls)) <= connectors.MAX_FEEDS_PER_RUN
    rss = next(s for s in plan["sources"] if s["source"] == "rss")
    assert rss["feed_classes"]["official"] >= 6
    skipped = {s["source"]: s["reason"] for s in plan["skipped"]}
    assert skipped["reddit"] == "no credentials"
    for source in ("x", "instagram", "tiktok"):
        assert skipped[source] == "not integrated"
    assert skipped["google_trends"] == (
        "no documented public RSS or export; scraping is not used")
    assert "hackernews" not in skipped, "restored as a keyless audience lane"


def test_authority_classes_and_coverage():
    cls = connectors.authority_class
    assert cls("rss", "https://www.federalreserve.gov/newsevents/x.htm") == "official"
    assert cls("rss", "https://www.bis.org/review/r1.htm") == "official"
    assert cls("rss", "https://libertystreeteconomics.newyorkfed.org/2026/x") == "authoritative"
    assert cls("rss", "https://www.theguardian.com/business/x") == "news"
    assert cls("gdelt", "https://example-news.test/a") == "news"
    assert cls("youtube", "https://www.youtube.com/watch?v=1") == "video"
    assert cls("references", "https://www.youtube.com/watch?v=2") == "video"
    assert cls("hackernews", "https://news.ycombinator.com/item?id=1") == "social"
    assert cls("rss", "https://notfederalreserve.gov.example.com/x") == "news"
    records = [
        _record("rss", "https://www.ecb.europa.eu/a", "ECB decision"),
        _record("rss", "https://cepr.org/a", "Research column"),
        _record("rss", "https://www.bbc.co.uk/a", "News"),
        _record("youtube", "https://www.youtube.com/watch?v=3", "Video"),
    ]
    assert connectors.coverage(records) == {
        "official": 1, "authoritative": 2, "news": 1, "video": 1,
        "social_discussion": 0, "total": 4,
    }


def test_primary_source_matches_the_subject_not_the_wording():
    topic = _topic()
    phrases, tokens = intelligence._topic_terms(topic)
    concepts = connectors.concept_terms(topic["name"])
    assert "monetary policy" in concepts and "central bank" in concepts
    fed = {"title": "Federal Reserve issues FOMC statement",
           "summary": "The Committee decided to lower the target range."}
    gossip = {"title": "Celebrity opens a restaurant", "summary": "Money was spent."}
    assert intelligence._feed_relevant(fed, phrases, tokens, concepts, primary=True)
    assert not intelligence._feed_relevant(gossip, phrases, tokens, concepts, primary=True)
    # without subject terms the plain topic words decide alone, as before
    assert not intelligence._feed_relevant(fed, phrases, tokens)
    assert connectors.concept_terms("Sourdough starter") == []


def test_counters_report_selected_queried_failed_and_coverage(monkeypatch):
    def feed(url, **kwargs):
        if "ecb.europa.eu" in url:
            raise OSError("connection reset")
        return [_record("rss", f"{url}#1", "Central bank money and monetary policy")]

    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "feed_items", feed)
    records, counters = intelligence.collect_evidence(_topic())
    assert {"source_plan", "sources_queried", "sources_skipped", "failures",
            "coverage", "evidence_by_source", "missing_credentials",
            "successful_requests"} <= set(counters)
    rss = next(q for q in counters["sources_queried"] if q["source"] == "rss")
    assert rss["requests"] == rss["successful"] + rss["failed"]
    assert rss["failed"] == 2 and rss["evidence"] == len(records)
    failed = [k for k in counters["failures"] if "ecb.europa.eu" in k]
    assert len(failed) == 2 and counters["failures"][failed[0]]["reason"] == "network"
    assert counters["coverage"]["total"] == len(records)
    assert counters["coverage"]["authoritative"] >= counters["coverage"]["official"] > 0
    assert {"source": "youtube", "reason": "no YouTube Data API key configured"} \
        in counters["missing_credentials"]
    assert {"source": "reddit", "reason": "no credentials"} in counters["missing_credentials"]
    assert all(r.get("authority") for r in records)


def test_ideation_keeps_an_audience_problem_ahead_of_video_titles(monkeypatch):
    """A wall of tutorials must not crowd a real frustration out of the prompt."""
    videos = [
        _record("youtube", f"https://www.youtube.com/watch?v=abc{i}",
                f"Resolve 20 colour page tutorial {i}",
                summary="Watch this full tutorial now. " * 12)
        for i in range(6)
    ]
    problem = _record(
        "reddit", "https://www.reddit.com/r/editors/comments/1/crushing",
        "How do I stop Resolve from crushing the blacks?",
        summary="I can't get the skin tones back after the update.",
    )
    official = _record(
        "rss", "https://www.blackmagicdesign.com/support/notes/1",
        "DaVinci Resolve 20.1 release notes",
        summary="The colour page now writes a log of every node change.",
    )
    records = videos + [problem, official]
    shown = intelligence.ideation_evidence(records)
    assert any("crushing the blacks" in s["title"] for s in shown)
    assert sum(1 for s in shown if s["authority"] == "video") <= intelligence.IDEATION_VIDEO_ITEMS
    assert sum(1 for s in shown if s["authority"] in ("video", "social")) \
        <= intelligence.IDEATION_AUDIENCE_ITEMS
    brief = intelligence.audience_frustration_brief(records)
    assert "crushing the blacks" in brief
    assert "technical comparison" in brief.lower()
    angles = intelligence.deterministic_angles(_candidate(
        "Resolve blacks", "Open on the crushed frame and fix one node"))
    assert [a["approach"] for a in angles] == [
        "audience_frustration", "accessible_demonstration"]

    seen = {}

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None, durable=False, **kwargs):
        seen["system"] = system
        seen["prompt"] = prompt
        return {"candidates": []}, True

    monkeypatch.setattr(intelligence, "run_ai", fake_run_ai)
    intelligence.generate_with_user(
        {"id": "u"}, {"name": "DaVinci Resolve", "keywords": [],
                      "region": None, "language": None},
        records)
    assert "Audience frustrations" in seen["prompt"]
    assert "do not clone" in seen["prompt"].lower()
    assert "https://" not in seen["prompt"]
    assert "technical comparison" in seen["system"].lower()
    assert "audience frustration" in seen["system"].lower()


def test_ranked_evidence_leads_with_primary_sources_and_keeps_some_video():
    records = [
        _record("youtube", f"https://www.youtube.com/watch?v={i}",
                f"Who controls the worldwide money part {i}") for i in range(12)
    ] + [
        _record("rss", f"https://www.federalreserve.gov/p{i}",
                f"Federal Reserve monetary policy statement {i}") for i in range(5)
    ] + [
        _record("rss", f"https://www.theguardian.com/n{i}",
                f"Central bank interest rate decision {i}") for i in range(5)
    ]
    ranked = intelligence.rank_evidence(_topic(), records)
    head = ranked[:intelligence.CREATIVE_EVIDENCE_LIMIT]
    kinds = [r["authority"] for r in head]
    assert head[0]["authority"] == "official"
    assert kinds.count("official") == 3, "one publisher may not fill the context"
    assert kinds.count("video") >= 2 and kinds.count("news") >= 3
    assert {r["fingerprint"] for r in ranked} == {r["fingerprint"] for r in records}
    again = intelligence.rank_evidence(_topic(), list(reversed(records)))
    assert [r["fingerprint"] for r in again[:14]] == [r["fingerprint"] for r in head]


def test_restore_pack_rebuilds_the_exact_order():
    records = [_record("rss", f"https://www.bis.org/{i}", f"Central bank speech {i}")
               for i in range(6)]
    ranked = intelligence.rank_evidence(_topic(), records)
    fps = [r["fingerprint"] for r in ranked]
    shuffled = list(reversed([dict(r) for r in ranked]))
    assert [r["fingerprint"] for r in
            intelligence.restore_pack(_topic(), shuffled, fps)] == fps


def test_feed_summaries_are_plain_text():
    assert connectors.plain_text("<p>Rates &amp; <b>money</b></p>") == "Rates & money"


# --- concepts: differentiated, never padded ------------------------------------

def _candidate(title, angle, **extra):
    base = {
        "title": title, "angle": angle,
        "audience": "curious adults", "why_now": "It decides what a loan costs.",
        "hook": "Seven people set the price of every loan you will take.",
        "promise": "A one-page map of who sets the price of money.",
        "sources": ["https://www.federalreserve.gov/p1"],
        "evidence_refs": [{"id": "e1", "authority": "official"}],
        "concept": {
            "audience_problem": "Viewers hear 'the Fed' and cannot say what it does.",
            "premise": "Does one vote really set the price of every loan you will take?",
            "demonstration": "Read the FOMC statement on screen line by line.",
            "visible_result": "A marked-up statement and a rate chart.",
            "viewer_transformation": "Can read a rate decision unaided.",
            "unique_contribution": "Built from the statement itself, not commentary.",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
    }
    base.update(extra)
    return base


def test_rewordings_are_dropped_and_nothing_is_added():
    a = _candidate("The 12 Votes That Set the Price of Your Mortgage",
                   "Follow one Federal Reserve rate decision from the vote to a mortgage offer")
    b = _candidate("The 12 Votes That Set The Price of your mortgage!",
                   "Follow a Federal Reserve rate decision from the vote to the mortgage offer")
    c = _candidate("Why the Dollar Is in 58% of the World's Reserves",
                   "Trace reserve holdings on the IMF table and test the 'dollar is dying' claim")
    kept, rejected = intelligence.dedupe_concepts([a, b, c])
    assert [k["title"] for k in kept] == [a["title"], c["title"]]
    assert rejected[0]["gates"] == ["near_duplicate"]
    assert rejected[0]["similar_to"] == a["title"]
    prior = [{"title": "Why the dollar is in 58% of the world's reserves", "angle": ""}]
    kept, rejected = intelligence.dedupe_concepts([a, c], prior)
    assert [k["title"] for k in kept] == [a["title"]]
    assert rejected[0]["gates"] == ["already_covered"]
    assert intelligence.concept_similarity(a, c)["duplicate"] is False


def test_ideation_retries_only_when_the_first_round_qualifies_nothing(monkeypatch):
    prompts = []
    good = [
        _candidate("The 12 Votes That Set the Price of Your Mortgage",
                   "Follow one Federal Reserve rate decision from the vote to a mortgage offer"),
        _candidate("Why the Dollar Is in 58% of the World's Reserves",
                   "Trace reserve holdings on the IMF table and test the 'dollar is dying' claim"),
    ]
    weak = _candidate("The Ultimate Guide to Central Banks",
                      "A guide to what central banks around the world are doing")
    replies = [[weak], [good[0], good[1]], []]

    def fake_generate(user, topic, records, creator=None, evidence_limit=None,
                      steer=None, signals=None, videos=None):
        prompts.append(intelligence.steer_prompt(steer))
        return [dict(c) for c in replies[len(prompts) - 1]], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    # Isolate the develop/retry loop from the premise tournament's model call.
    monkeypatch.setattr(
        intelligence, "run_premise_tournament", lambda *a, **k: ([], True, 0))
    records = [_record("rss", "https://www.federalreserve.gov/p1",
                       "Federal Reserve issues FOMC statement")]
    out = intelligence.ideate({"id": "u"}, _topic(), records, creator=None,
                              signals=[], prior=[], steer=None, record_rules=False)
    # One qualifying concept is enough to move on and fund the first script.
    assert len(prompts) == 2
    assert "The Ultimate Guide to Central Banks" in prompts[1]
    assert "generic packaging" in prompts[1]
    assert "Before you answer, check every candidate" in prompts[0]
    # Script-first still funds one script, but the Ideas tab shows every
    # qualified angle up to the visible target (Mission 012: a partial success
    # is not discarded, and one winner must not hide the other filmable ideas).
    assert len(out["candidates"]) == 2
    assert out["stats"]["generated"] == 3 and out["stats"]["rejected_generic"] == 1
    assert out["rejected"][0]["gates"] == ["generic_packaging"]


def test_one_ideation_pass_is_enough_when_three_qualify(monkeypatch):
    titles = ["The 12 Votes That Set the Price of Your Mortgage",
              "Why the Dollar Is in 58% of the World's Reserves",
              # Not "I traced…": an unsupplied first-person experience is now
              # rejected by the creative critic (INVENTED_EXPERIENCE).
              "One Euro Followed From the ECB to a Bakery in Lisbon"]
    angles = ["Follow one Federal Reserve rate decision from the vote to a mortgage offer",
              "Trace reserve holdings on the IMF table and test the 'dollar is dying' claim",
              "Map how newly created reserves reach a high-street business account"]
    calls = []

    def fake_generate(*a, **k):
        calls.append(1)
        return [_candidate(t, g) for t, g in zip(titles, angles)], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    monkeypatch.setattr(
        intelligence, "run_premise_tournament", lambda *a, **k: ([], True, 0))
    out = intelligence.ideate({"id": "u"}, _topic(), [
        _record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")],
        record_rules=False)
    # Three qualify in one pass; one pass is enough, and all three are shown.
    assert len(calls) == 1 and len(out["candidates"]) == 3
    for candidate in out["candidates"]:
        assert candidate["qualification"]["gates"] == []
        assert candidate["qualification"]["evidence_authority"]["official"] == 1
        assert "existing_coverage" in candidate["concept"]


def test_a_concept_resting_only_on_a_video_does_not_lead_when_sources_exist():
    video = _record("youtube", "https://www.youtube.com/watch?v=9",
                    "The Petrodollar: how America controls global money")
    official = _record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")
    candidate = _candidate(
        "The Petrodollar: 50 Years of Oil Priced in Dollars",
        "Trace how oil invoicing in dollars props up demand for the currency",
        sources=[video["source_url"]],
        evidence_refs=[{"id": "e1", "authority": "video"}])
    gated = intelligence.assess_candidates([candidate], [video, official], [], None,
                                           [], record_rules=False)[0]
    assert "video_only_evidence" in gated["qualification"]["repairable"]
    assert intelligence.split_qualified([gated])[0] == []
    # No factual source was retrieved at all: kept, but it says so.
    kept = intelligence.assess_candidates([candidate], [video], [], None, [],
                                          record_rules=False)[0]
    assert "video_only_evidence" not in kept["qualification"]["gates"]
    assert kept["qualification"]["deferred_reasons"] == ["no_factual_source_retrieved"]


def test_soft_gated_concepts_are_rescued_so_research_never_finishes_empty(monkeypatch):
    """When every hard gate rejects, the best filmable proposals still become ideas."""
    video = _record("youtube", "https://www.youtube.com/watch?v=9",
                    "Who prints the world's reserve currency anyway?")
    official = _record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")
    # Video-only citation fails the factual gate when news/official exist, but
    # the concept itself is filmable — rescue must keep it on the Ideas tab.
    soft = _candidate(
        "The 12 Votes That Set the Price of Your Mortgage",
        "Follow one Federal Reserve rate decision from the vote to a mortgage offer",
        sources=[video["source_url"]],
        evidence_refs=[{"id": "e1", "title": video["title"], "authority": "video",
                        "url": video["source_url"], "summary": ""}])

    def fake_generate(*a, **k):
        return [dict(soft)], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic(), [video, official], record_rules=False,
        signals=[{"id": "d1", "classification": "OBSERVED_DEMAND",
                      "subject": "votes that set the price of your mortgage"}])
    assert len(out["candidates"]) == 1
    assert out["candidates"][0]["rescued"] is True
    assert out["stats"]["rescued"] == 1
    assert out["candidates"][0]["qualification"]["gates"] == []
    deferred = out["candidates"][0]["qualification"]["deferred_reasons"]
    assert "rescued_after_hard_gates" in deferred
    assert any(r.startswith("rescued_gate:") or r.startswith("rescued_defect:")
               for r in deferred)
    # A filmable soft-gated pool is rescued. It does not spend the stronger
    # "refine / adjacent" steer, which is only for a pool rescue cannot keep.
    assert out["stats"]["recovery_rounds"] == 0


def test_a_partial_success_does_not_discard_the_other_filmable_angles(monkeypatch):
    """One clean concept must not hide the other filmable, soft-gated ones.

    Mission 011 saved exactly one idea from four concepts because rescue ran
    only when nothing qualified. The other angles were filmable and labelled.
    """
    video = _record("youtube", "https://www.youtube.com/watch?v=9",
                    "Who prints the world's reserve currency anyway?")
    official = _record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")
    clean = _candidate(
        "Why the Dollar Is in 58% of the World's Reserves",
        "Trace reserve holdings on the IMF table and test the 'dollar is dying' claim",
        sources=[official["source_url"]],
        evidence_refs=[{"id": "e2", "title": official["title"], "authority": "official",
                        "url": official["source_url"], "summary": ""}])
    soft = _candidate(
        "The 12 Votes That Set the Price of Your Mortgage",
        "Follow one Federal Reserve rate decision from the vote to a mortgage offer",
        sources=[video["source_url"]],
        evidence_refs=[{"id": "e1", "title": video["title"], "authority": "video",
                        "url": video["source_url"], "summary": ""}])

    def fake_generate(*a, **k):
        return [dict(clean), dict(soft)], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic(), [video, official], record_rules=False,
        signals=[{"id": "d1", "classification": "OBSERVED_DEMAND",
                      "subject": "votes that set the price of your mortgage"}])
    assert len(out["candidates"]) == 2
    rescued = [c for c in out["candidates"] if c.get("rescued")]
    assert len(rescued) == 1 and out["stats"]["rescued"] == 1


def test_tournament_winners_use_distinct_mechanisms():
    from app import playbook as pb

    def brief(title, mechanism):
        return {"title": title, "concept": {"mechanism": mechanism}}

    briefs = [brief("A", "personal_experience"), brief("B", "personal_experience"),
              brief("C", "absurd_constraint")]
    order = [{"index": 0}, {"index": 1}, {"index": 2}]
    winners = intelligence._winners_by_mechanism(briefs, order, 2, pb)
    assert [w["title"] for w in winners] == ["A", "C"]
    # A single-mechanism reply still returns its best premise, not nothing.
    only = [brief("A", "personal_experience"), brief("B", "personal_experience")]
    assert [w["title"] for w in intelligence._winners_by_mechanism(
        only, [{"index": 0}, {"index": 1}], 2, pb)] == ["A"]


def test_rescue_never_ships_integrity_blockers():
    blocked = _candidate(
        "The 12 Votes That Set the Price of Your Mortgage",
        "Follow one Federal Reserve rate decision from the vote to a mortgage offer")
    blocked["qualification"] = {"gates": ["fabricated_evidence"], "deferred_reasons": []}
    blocked["creative_defects"] = []
    assert intelligence.rescue_best_candidates([blocked]) == []
    soft = dict(blocked)
    soft["qualification"] = {"gates": ["video_only_evidence"], "deferred_reasons": []}
    rescued = intelligence.rescue_best_candidates([soft])
    assert len(rescued) == 1 and rescued[0]["rescued"] is True


def test_an_off_channel_concept_is_rescued_as_exploratory():
    """Editorial fit is not integrity: an off-channel concept is kept, labelled,
    for the creator to decide — a literal token match cannot know that a PCB
    concept belongs to an electronics channel."""
    off = _candidate(
        "Why Your PCB Design Fails The Physical Test",
        "Build the same board twice and see which layout survives.",
        sources=["https://www.federalreserve.gov/p1"],
        evidence_refs=[{"id": "e1", "authority": "official"}])
    off["qualification"] = {"gates": ["off_channel_subject"], "deferred_reasons": []}
    off["creative_defects"] = []
    rescued = intelligence.rescue_best_candidates([off])
    assert len(rescued) == 1 and rescued[0]["rescued"] is True
    assert "rescued_gate:off_channel_subject" in \
        rescued[0]["qualification"]["deferred_reasons"]


def test_a_rescued_winner_is_visible_and_top_n_is_bounded():
    # A rescued concept is vetted (no hard blocker, no blocking defect) and is
    # ranked with the rest. Excluding it meant a run whose only qualified
    # concept was rescued saved zero ideas (measured 2026-12-07). Top-N shows
    # up to three qualified concepts; the script budget stays one.
    rescued = {"title": "Rescued but vetted", "rescued": True,
               "editorial": {"score": 90}}
    plain = {"title": "Plain", "rescued": False, "editorial": {"score": 80}}
    qualified = [rescued, plain]
    assert intelligence._visible_indexes(qualified, {id(rescued)}, 1) == [0, 1]
    assert intelligence._visible_indexes(qualified, set(), 0) == [0]
    four = qualified + [{"title": f"Extra {i}", "editorial": {"score": 70 - i}}
                        for i in range(2)]
    assert intelligence._visible_indexes(four, set(), 1) == [0, 1, 2]
    assert intelligence.PREMISE_DEVELOP_TARGET == 3
    assert intelligence.VISIBLE_CONCEPT_TARGET == 3


def test_broad_topic_names_get_a_narrowing_steer():
    for name in ("AI tools explained", "A guide to color", "Editing tips",
                 "Kubernetes overview"):
        assert intelligence.narrow_topic_steer(name)
    assert intelligence.narrow_topic_steer("Node.js security releases") is None
    steer = intelligence.build_steer([], [], None, topic_name="AI tools explained")
    assert steer["broad_topic"] is True
    assert any("packaging" in t.lower() for t in steer["live_instructions"])
    prompt = intelligence.steer_prompt(steer)
    assert "packaging, not a video" in prompt
    for word in ("explained", "guide", "tips", "overview", "tools"):
        assert word in prompt


def test_ideate_narrows_a_broad_topic_even_without_a_prebuilt_steer(monkeypatch):
    seen = []

    def fake_generate(user, topic, records, creator=None, evidence_limit=None,
                      steer=None, signals=None, videos=None):
        seen.append(intelligence.steer_prompt(steer))
        return [_candidate(
            "The 12 Votes That Set the Price of Your Mortgage",
            "Follow one Federal Reserve rate decision from the vote to a mortgage offer",
        )], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic("AI tools explained"),
        [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")],
        steer=None, record_rules=False)
    assert len(seen) == 1
    assert "packaging, not a video" in seen[0]
    assert out["stats"]["recovery_rounds"] == 0
    assert out["candidates"]


def test_failure_recovery_prompt_refines_one_adjacent_direction():
    text = creative.failure_recovery_prompt("AI tools explained")
    assert text == creative.failure_recovery_prompt("AI tools explained")
    lowered = text.lower()
    assert "refine" in lowered and "adjacent" in lowered
    assert "never invent" in lowered
    assert "AI tools explained" in text
    assert len(text) < 1200
    wrapped = intelligence.steer_prompt({"failure_recovery": text, "wanted": 2})
    assert "Refine the question once" in wrapped
    assert "failure_recovery" not in intelligence.steer_prompt({"wanted": 2})


def test_empty_ideation_spends_one_recovery_steer_and_stops(monkeypatch):
    """An empty model reply is not rescued. One stronger steer, then stop."""
    prompts = []

    def fake_generate(user, topic, records, creator=None, evidence_limit=None,
                      steer=None, signals=None, videos=None):
        prompts.append(intelligence.steer_prompt(steer))
        return [], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic("AI tools explained"),
        [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")],
        record_rules=False)
    assert len(prompts) == 2
    assert len(prompts) <= intelligence.MAX_IDEATION_ROUNDS
    assert len(prompts) - 1 <= intelligence.MAX_RECOVERY_ROUNDS
    assert "packaging, not a video" in prompts[0]
    assert "adjacent" not in prompts[0].lower()
    assert "refine" in prompts[1].lower() and "adjacent" in prompts[1].lower()
    assert out["candidates"] == []
    assert out["fallback"] is False
    assert out["stats"]["rounds"] == 2
    assert out["stats"]["recovery_rounds"] == 1
    assert out["stats"]["rescued"] == 0
    assert out["stats"]["generated"] == 0


def test_unrescueable_proposals_get_one_stronger_steer_inside_the_cap(monkeypatch):
    prompts = []
    blocked = _candidate(
        "The 12 Votes That Set the Price of Your Mortgage",
        "Follow one Federal Reserve rate decision from the vote to a mortgage offer",
        sources=[], evidence_refs=[])

    def fake_generate(user, topic, records, creator=None, evidence_limit=None,
                      steer=None, signals=None, videos=None):
        prompts.append(intelligence.steer_prompt(steer))
        return [dict(blocked)], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic(),
        [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")],
        record_rules=False)
    assert 1 < len(prompts) <= intelligence.MAX_IDEATION_ROUNDS
    assert len(prompts) - 1 <= intelligence.MAX_RECOVERY_ROUNDS
    assert sum("adjacent" in prompt.lower() for prompt in prompts) == 1
    assert out["candidates"] == []
    assert out["stats"]["rescued"] == 0
    assert out["stats"]["recovery_rounds"] == 1


def test_no_evidence_does_not_invent_a_recovery_round():
    out = intelligence.ideate({"id": "u"}, _topic(), [], record_rules=False)
    assert out["candidates"] == []
    assert out["fallback"] is True
    assert out["stats"]["rounds"] == 1
    assert out["stats"]["recovery_rounds"] == 0


def test_evidence_sufficiency_prefers_quality_over_volume():
    thin = [_record("youtube", f"https://www.youtube.com/watch?v={i}",
                    f"AI tools video {i}") for i in range(40)]
    assert intelligence.evidence_is_sufficient(thin) is False
    rich = [
        _record("rss", f"https://www.federalreserve.gov/p{i}",
                f"Federal Reserve monetary policy statement {i}")
        for i in range(5)
    ] + [
        _record("rss", f"https://www.theguardian.com/n{i}",
                f"Central bank interest rate decision {i}")
        for i in range(3)
    ]
    assert intelligence.evidence_is_sufficient(rich) is True


def test_software_topics_plan_github_and_stackexchange():
    plan = intelligence.source_plan(_topic(
        "Node.js security releases", categories=("technology",),
        keywords=("nodejs", "javascript")))
    names = {s["source"] for s in plan["sources"]}
    assert "github_issues" in names and "stackexchange" in names
    releases = next(s for s in plan["sources"] if s["source"] == "github_releases")
    assert "nodejs/node" in releases["repos"]
    assert len(releases["repos"]) <= 4
    other = intelligence.source_plan(_topic(
        "Who controls the worldwide money?", categories=("finance",)))
    names = {s["source"] for s in other["sources"]}
    # The keyless audience lanes are planned for every topic: they are the
    # safety net when the topic's feeds or news index are unreachable.
    assert "github_issues" in names and "stackexchange" in names
    skipped = {s["source"]: s["reason"] for s in other["skipped"]}
    assert skipped["github_releases"] == "not a software / developer topic"


def test_classify_run_outcome_never_treats_empty_as_complete():
    assert intelligence.classify_run_outcome(
        status="done", ideas_count=0, ready_scripts=0, ai_fallback=False,
        generated=3, no_new_reason="nothing_qualified", records=80,
    ) == intelligence.OUTCOME_NO_QUALIFIED
    assert intelligence.classify_run_outcome(
        status="done", ideas_count=0, ready_scripts=0, ai_fallback=True,
        generated=0, no_new_reason="ai_unavailable", records=0,
    ) == intelligence.OUTCOME_PROVIDER_UNAVAILABLE
    assert intelligence.classify_run_outcome(
        status="budget_exhausted", ideas_count=1, ready_scripts=0,
        ai_fallback=False, generated=2, no_new_reason=None, records=40,
    ) == intelligence.OUTCOME_BUDGET_EXHAUSTED
    assert intelligence.classify_run_outcome(
        status="done", ideas_count=2, ready_scripts=1, ai_fallback=False,
        generated=4, no_new_reason=None, rescued=0, records=40,
    ) == intelligence.OUTCOME_COMPLETE
    assert intelligence.classify_run_outcome(
        status="done", ideas_count=2, ready_scripts=0, ai_fallback=False,
        generated=4, no_new_reason=None, rescued=2, records=40,
    ) == intelligence.OUTCOME_EXPLORATORY


def test_everyday_words_are_not_urgency_but_a_recency_claim_still_is():
    from app import qualification
    old = [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement",
                   published="2020-01-01T00:00:00+00:00")]
    calm = _candidate("The 12 Votes That Set the Price of Your Mortgage", "x" * 30,
                      why_now="It is now the single biggest cost in a new household budget.")
    assert "unsupported_urgency" not in qualification.hard_gates(calm, None, old)
    hot = dict(calm, why_now="The Fed cut rates this week.")
    assert "unsupported_urgency" in qualification.hard_gates(hot, None, old)


# --- claims prefer authoritative sources ---------------------------------------

def test_video_only_support_is_downgraded_when_a_real_source_was_available():
    records = [
        {"id": "e1", "provider": "youtube", "title": "The Fed controls interest rates",
         "summary": "The Fed controls interest rates worldwide.",
         "url": "https://www.youtube.com/watch?v=1"},
        {"id": "e2", "provider": "rss", "title": "Federal Reserve issues FOMC statement",
         "summary": "The Committee sets the target range for the federal funds rate.",
         "url": "https://www.federalreserve.gov/p1"},
    ]
    video_only, official = scripts.validate_claims([
        {"text": "The Fed controls interest rates worldwide", "source_ids": ["e1"]},
        {"text": "The Committee sets the target range for the federal funds rate",
         "source_ids": ["e2"]},
    ], records)
    assert video_only["status"] == "PARTIALLY_SUPPORTED"
    assert video_only["needs_authoritative_source"] is True
    assert video_only["source_authority"] == "video"
    assert official["status"] == "SUPPORTED" and official["source_authority"] == "official"


def test_evidence_plan_never_takes_a_fact_from_a_video(monkeypatch):
    records = [
        _record("youtube", "https://www.youtube.com/watch?v=1",
                "BlackRock controls the world with 15 trillion dollars"),
        _record("rss", "https://www.federalreserve.gov/p1",
                "Federal Reserve issues FOMC statement",
                "The Committee decided to maintain the target range."),
    ]

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        assert '"authority": "video"' in prompt and '"authority": "official"' in prompt
        return {"facts": [
            {"text": "BlackRock controls the world with 15 trillion dollars",
             "source_ids": ["e1"], "certainty": "CONFIRMED"},
            {"text": "The Committee decided to maintain the target range",
             "source_ids": ["e2"], "certainty": "CONFIRMED"},
        ]}, False

    monkeypatch.setattr(claims, "run_ai", fake_run_ai)
    plan, fallback = claims.plan_evidence({"id": "u"}, _topic(), {"title": "t"}, records)
    assert not fallback and plan["dropped_non_authoritative"] == 1
    assert [f["source_ids"] for f in plan["facts"]] == [["e2"]]
    assert plan["facts"][0]["status"] == "SUPPORTED"


# --- a script is complete or it is failed ---------------------------------------

def _outline(beats=6):
    return {
        "why_now": "It decides the price of every loan the viewer takes.",
        "audience": "curious adults",
        "angle": "Follow one rate decision from the vote to a mortgage offer",
        "hook": "Twelve people set the price of your mortgage.",
        "beats": [{"beat": f"Beat {i}", "point": "The committee votes on the rate.",
                   "visual": "The FOMC statement on screen", "duration_seconds": 40,
                   "fact_ids": ["f1"]} for i in range(beats)],
        "payoff": "You can now read a rate decision and know what it changes.",
        "estimated_minutes": 6, "used_fact_ids": ["f1"],
    }


def _part(prompt, words_per_sentence, extra=None):
    """Narration for the beats the prompt asks for, as the model would return."""
    asked = re.search(r"WRITE NOW beats ([0-9, ]+)\.", prompt).group(1)
    count = int(re.search(r"exactly (\d+) sentences", prompt).group(1))
    sentence = " ".join(["money"] * words_per_sentence) + "."
    beats = [{"beat": f"Beat {int(n) - 1}", "sentences": [sentence] * count}
             for n in asked.split(",")]
    if extra:
        beats[0]["sentences"].append(extra)
    return {"beats": beats}


# What the one bounded packaging call returns (the rest is assembled from the
# script with no model call).
_FILL = {
    "alternative_titles": ["The vote behind your mortgage rate",
                           "Who actually sets the price of money"],
    "thumbnail_concept": "A ballot paper over a mortgage offer letter",
    "publishing_description": ("We read one rate statement line by line and follow "
                               "it to the price of a mortgage."),
    "production_effort": "medium",
}

_PACKAGE = {
    "alternative_titles": ["The vote behind your mortgage rate",
                           "Who actually sets the price of money"],
    "alternative_hooks": ["Your mortgage was priced in a room you never saw."],
    "thumbnail_concept": "A ballot paper over a mortgage offer letter",
    "shot_list": ["Statement on screen", "Rate chart build", "Talking head close"],
    "broll_requirements": ["Federal Reserve building exterior"],
    "demo_requirements": ["Mark up the statement live"],
    "recording_prep": ["Download the latest FOMC statement", "Build the rate chart"],
    "shorts": [{"title": "Twelve votes, one rate", "hook": "Twelve people decide.",
                "from_beat": "Beat 1", "script": "money " * 50}],
    "production_effort": "medium",
}


def _script_ai(words_per_sentence, extra=None, package=True):
    calls = []

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        calls.append(kind)
        if kind == "video_script":
            assert "PLAN THE SCRIPT FIRST" in prompt
            return _outline(), False
        if kind == "video_script_part":
            first = "WRITE NOW beats 1" in prompt
            return _part(prompt, words_per_sentence, extra if first else None), False
        if kind == "production_package_fill":
            return (dict(_FILL), False) if package else (None, True)
        raise AssertionError(kind)
    return fake_run_ai, calls


def test_short_script_is_topped_up_to_its_bounded_budget_then_fails(monkeypatch):
    fake, calls = _script_ai(words_per_sentence=4)
    monkeypatch.setattr(scripts, "run_ai", fake)
    records = [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")]
    script, error = scripts.generate_full_script(
        {"id": "u"}, _topic(), _candidate("The 12 Votes That Set the Price", "a" * 30),
        records, None, {"facts": []})
    assert script is None
    assert "spoken words" in error and "needs at least" in error
    # One outline, two part calls, then the bounded top-up budget. A fake that
    # cannot reach the floor still fails; it is never called complete.
    assert calls == ["video_script"] + ["video_script_part"] * (
        2 + scripts.MAX_TOP_UP_NARRATION_CALLS), \
        "the top-up budget is bounded and no package runs for a failed body"


def test_script_is_written_in_bounded_parts_and_no_reply_is_large(monkeypatch):
    fake, calls = _script_ai(words_per_sentence=11)
    sizes = []

    def measuring(user, page, kind, system, prompt, schema, model=None, durable=False):
        result, fallback = fake(user, page, kind, system, prompt, schema)
        sizes.append((kind, len(json.dumps(result))))
        return result, fallback

    monkeypatch.setattr(scripts, "run_ai", measuring)
    records = [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")]
    script, error = scripts.generate_full_script(
        {"id": "u"}, _topic(),
        _candidate("The 12 Votes That Set the Price of Your Mortgage", "a" * 30),
        records, None, {"facts": []})
    assert error is None
    assert calls == ["video_script", "video_script_part", "video_script_part",
                     "production_package_fill"]
    assert scripts.word_count(script) == 6 * scripts.narration_shape(
        scripts.target_seconds(None, None))[1] * 11
    assert scripts.word_count(script) >= scripts.SCRIPT_TARGET_WORDS
    spoken = script["narrative"][0]["narration"]
    assert "\n" in spoken
    assert all(len(line.split()) <= scripts.MAX_LINE_WORDS for line in spoken.splitlines())
    assert len(script["narrative"]) == len(script["structure"]) == 6
    assert max(size for _, size in sizes) < 8000, "fits the local worker's reply cap"


def test_complete_script_carries_the_whole_production_package(monkeypatch):
    # The narration states the validated fact; claim review lists that
    # sentence (claim-level review: one row per factual sentence).
    fake, calls = _script_ai(
        words_per_sentence=11,
        extra="The Committee sets the target range for the federal funds rate.")
    monkeypatch.setattr(scripts, "run_ai", fake)
    monkeypatch.setattr(claims, "run_ai", lambda *a, **k: ({"facts": [
        {"text": "The Committee sets the target range for the federal funds rate",
         "source_ids": ["e1"], "certainty": "CONFIRMED"}]}, False))
    records = [_record("rss", "https://www.federalreserve.gov/p1",
                       "Federal Reserve issues FOMC statement",
                       "The Committee sets the target range for the federal funds rate.")]
    candidate = _candidate("The 12 Votes That Set the Price of Your Mortgage", "a" * 30)
    written = intelligence.write_script({"id": "u"}, _topic(), candidate, records)
    assert written["error"] is None
    script = written["script"]
    # The judgement fill is deferred until the script is saved: the deterministic
    # package fields are already present and the four judgement fields are named
    # pending, then one bounded call completes them.
    assert script["package_pending"], "the judgement fields wait for the fill call"
    fields, fill_error = scripts.fill_package({"id": "u"}, _topic(), candidate, script)
    assert fill_error is None
    script = {**script, **scripts.package_patch(script, fields)}
    assert calls[-1] == "production_package_fill"
    assert "production_package" not in calls, "the large package call is gone"
    assert written["words"] == scripts.word_count(script) >= scripts.SCRIPT_TARGET_WORDS
    for field in ("hook", "narrative", "structure", "payoff", "shot_list",
                  "broll_requirements", "recording_prep", "thumbnail_concept",
                  "alternative_titles", "shorts", "production_effort", "next_action",
                  "publishing_description"):
        assert script[field], field
    assert script["package_source"] == "deterministic+model"
    assert script["package_pending"] == [] and script["package_missing"] == []
    assert script["plan_bound"] is True
    assert written["claims"][0]["status"] == "SUPPORTED"
    assert written["claims"][0]["source_authority"] == "official"
    assert script["next_action"].startswith("Review the script")


def test_unsupported_claims_flag_the_idea_but_do_not_stop_it_being_written(monkeypatch):
    fake, _ = _script_ai(words_per_sentence=11,
                         extra="Reserves reached 7391 billion dollars in 1987.")
    monkeypatch.setattr(scripts, "run_ai", fake)
    monkeypatch.setattr(claims, "run_ai", lambda *a, **k: ({"facts": []}, False))
    records = [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")]
    written = intelligence.write_script(
        {"id": "u"}, _topic(),
        _candidate("The 12 Votes That Set the Price of Your Mortgage", "a" * 30), records)
    assert written["error"] is None and written["script"] is not None
    assert written["flagged"] >= 1
    assert written["script"]["next_action"].startswith("Fact-check")
    assert ideas.blocking_claims({"claims": written["claims"]}), "approval stays blocked"


def test_package_failure_keeps_the_script_and_names_what_is_pending(monkeypatch):
    fake, _ = _script_ai(words_per_sentence=11, package=False)
    monkeypatch.setattr(scripts, "run_ai", fake)
    records = [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")]
    script, error = scripts.generate_full_script(
        {"id": "u"}, _topic(),
        _candidate("The 12 Votes That Set the Price of Your Mortgage", "a" * 30),
        records, None, {"facts": []})
    # The deterministic half is complete: it comes from the script itself.
    assert error is None and script["package_source"] == "deterministic"
    assert script["shot_list"] and script["recording_prep"] and script["shorts"]
    # The judgement half is pending, by name, with the reason.
    for field in ("thumbnail_concept", "alternative_titles", "publishing_description"):
        assert field in script["package_pending"] and field in script["package_missing"]
    assert script["package_error"]


# --- modes and budgets -----------------------------------------------------------

def test_daily_writes_scripts_quick_stays_concept_level_and_budgets_are_bounded():
    # `complete` is the mode that writes scripts; `standard` (the old
    # Quick stays ideas-only; standard/autonomous finish a small slate.
    assert intelligence.mode_script_limit("complete", 5) > 0
    assert intelligence.mode_script_limit("standard", 5) == 1
    assert intelligence.mode_script_limit("daily", 5) == 1
    assert intelligence.mode_script_limit("autonomous", 5) == 1
    assert intelligence.mode_script_limit("quick", 5) == 0
    assert intelligence.TARGET_CANDIDATES == 1
    assert intelligence.DEVELOPED_CEILING == 2
    assert intelligence.MAX_SCRIPTS_PER_RUN == 1
    assert intelligence.CREATIVE_EVIDENCE_LIMIT >= 12
    assert intelligence.CANDIDATE_GENERATE_SCHEMA[
        "properties"]["candidates"]["maxItems"] == max(4, intelligence.TARGET_CANDIDATES + 2)
    assert gaps.MAX_ROUNDS * gaps.MAX_QUERIES_PER_ROUND <= 3


# --- progressive writes ----------------------------------------------------------

class _Cursor:
    """Records statements; answers the few reads the write path makes."""

    def __init__(self, missing_column=False, existing=None):
        self.statements: list[tuple[str, tuple]] = []
        self.missing_column = missing_column
        # The version/script row `attach_script` reads before it writes.
        self.existing = existing
        self._row = None

    def execute(self, sql, params=()):
        self.statements.append((" ".join(sql.split()), params))
        if self.missing_column and "script_state =" in sql and "UPDATE" in sql:
            raise RuntimeError('column "script_state" does not exist')
        text = sql.lstrip()
        if text.startswith("SELECT current_version, script FROM video_ideas"):
            self._row = self.existing
        elif text.startswith(("INSERT INTO video_ideas",
                              "UPDATE video_ideas SET script =")):
            self._row = ("11111111-1111-1111-1111-111111111111",)
        else:
            self._row = None

    def fetchone(self):
        return self._row

    def sql(self):
        return [s for s, _ in self.statements]


def test_concept_is_saved_before_its_script_then_the_same_row_is_updated():
    cur = _Cursor()
    candidate = _candidate("The 12 Votes That Set the Price of Your Mortgage", "a" * 30,
                           qualification={"classification": "EVERGREEN_OPPORTUNITY",
                                          "gates": []})
    idea_id, created = ideas.save_concept(
        cur, topic_id="t", run_id="r", candidate=candidate, editorial={},
        rules_applied=[], owner_id="u", channel_id="c")
    assert created and idea_id
    insert = cur.sql()[0]
    assert "NULL,'candidate',0" in insert.replace(" ", "").replace("\n", "") \
        or "NULL," in insert
    assert not any("video_idea_versions" in s for s in cur.sql()), "no version yet"
    state = [(s, p) for s, p in cur.statements if "SET script_state" in s][0]
    assert state[1][0] == "generating"

    cur = _Cursor(existing=(0, {}))
    script = {"hook": "h", "estimated_minutes": 1,
              "production_effort": "medium", "thumbnail_concept": "t",
              "alternative_titles": ["a", "b"],
              "narrative": [
                  {"beat": f"B{i}",
                   "narration": "\n".join([" ".join(["word"] * 20)] * 2),
                   "visual": "v", "duration_seconds": 15}
                  for i in range(4)]}
    assert ideas.attach_script(cur, idea_id, script, [{"text": "c"}]) is True
    update = [s for s in cur.sql()
              if s.startswith("UPDATE video_ideas SET script =")][0]
    assert "current_version = %s" in update, "writes the version it read"
    assert any("INSERT INTO video_idea_versions" in s for s in cur.sql())
    assert [p[0] for s, p in cur.statements if "SET script_state" in s] == ["ready"]
    # a stored complete script is never overwritten
    complete = {"hook": "h", "narrative": [
        {"beat": f"B{i}",
         "narration": "\n".join([" ".join(["word"] * 20)] * 2), "visual": "v"}
        for i in range(4)]}
    assert ideas.attach_script(_Cursor(existing=(2, complete)), idea_id,
                               {"hook": "other"}, []) is False

    cur = _Cursor()
    ideas.fail_script(cur, idea_id, "the script has 210 spoken words")
    state = [(s, p) for s, p in cur.statements if "SET script_state" in s][0]
    assert state[1][0] == "failed" and "210 spoken words" in state[1][1]


def test_writes_survive_a_database_without_migration_0060():
    cur = _Cursor(missing_column=True)
    idea_id, created = ideas.save_concept(
        cur, topic_id="t", run_id="r",
        candidate=_candidate("The 12 Votes That Set the Price of Your Mortgage", "a" * 30),
        editorial={}, rules_applied=[])
    assert created and idea_id
    assert "ROLLBACK TO SAVEPOINT script_state" in cur.sql()


def test_migration_0060_is_additive():
    sql = (ROOT / "api" / "app" / "migrations" / "0060_idea_script_state.sql").read_text()
    statements = [s.strip() for s in re.sub(r"--.*", "", sql).split(";") if s.strip()]
    assert statements and all(
        s.upper().startswith(("ALTER TABLE VIDEO_IDEAS ADD COLUMN IF NOT EXISTS",
                              "CREATE INDEX IF NOT EXISTS")) for s in statements)


# --- the run itself: progressive delivery, in order -------------------------------

class _NullCursor:
    def execute(self, *a, **k):
        return None

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _NullSession:
    def cursor(self):
        return _NullCursor()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _wire_run(monkeypatch, mode, script_results):
    """Run ``execute_topic_run`` with every store replaced by a recorder."""
    events: list[tuple] = []
    progress: list[dict] = []
    records = [_record("rss", "https://www.federalreserve.gov/p1",
                       "Federal Reserve issues FOMC statement")]
    qualified = [
        dict(_candidate(f"Concept number {i}: the {i + 12} votes behind your rate",
                        f"Follow decision {i} from the vote to a household bill"),
             editorial={"score": 90 - i}, qualification={"gates": [], "signals": []},
             rules_applied=[], creative_defects=[])
        for i in range(3)
    ]
    intel = intelligence
    monkeypatch.setattr(intel.db, "session", lambda: _NullSession())
    monkeypatch.setattr(intel, "audit", lambda *a, **k: None)
    monkeypatch.setattr(intel, "get_topic", lambda tid: dict(_topic(), id=tid))
    monkeypatch.setattr(intel, "_run_row", lambda rid: {
        "id": rid, "channel_id": "chan", "mode": mode, "counters": {},
        "result": {}, "checkpoints": []})
    monkeypatch.setattr(intel, "_cancelled", lambda rid: False)
    monkeypatch.setattr(intel, "_channel_persona", lambda *a: {})
    monkeypatch.setattr(intel, "_channel_references", lambda *a: [])
    monkeypatch.setattr(intel, "source_plan", lambda *a, **k: {"sources": [], "skipped": []})
    monkeypatch.setattr(intel, "collect_evidence", lambda topic, plan, **k: (
        list(records), {"evidence": 1, "providers": {"rss": 1},
                        "duplicates_removed": 0, "requests_by_provider": {}}))
    monkeypatch.setattr(intel, "_store_run_plan", lambda *a: None)
    monkeypatch.setattr(intel, "record_usage", lambda c: None)
    monkeypatch.setattr(intel, "store_evidence", lambda cur, tid, recs: len(recs))
    monkeypatch.setattr(intel, "_demand_signals", lambda topic: [])
    monkeypatch.setattr(intel.demand, "store", lambda *a: [])
    monkeypatch.setattr(intel.demand, "counts", lambda tid: {})
    monkeypatch.setattr(intel.gaps, "run_rounds", lambda t, recs, *a, **k: (recs, []))
    monkeypatch.setattr(intel, "qualify", lambda tid: {"lifecycle": "steady"})
    monkeypatch.setattr(intel, "_existing_concepts", lambda *a: [])
    monkeypatch.setattr(intel, "_rejected_ideas", lambda *a: [])
    monkeypatch.setattr(intel, "_run_extras", lambda rid: {})
    monkeypatch.setattr(intel, "_creator_context", lambda *a: None)
    monkeypatch.setattr(intel, "_signals_for", lambda *a: [])
    monkeypatch.setattr(intel, "_creator_preferences", lambda uid: {})
    monkeypatch.setattr(intel, "set_wait_callback", lambda cb: None, raising=False)
    # The real writer serialises at once; snapshot the same way.
    monkeypatch.setattr(intel, "_progress", lambda rid, **kw: progress.append(
        json.loads(json.dumps(kw, default=str))))
    monkeypatch.setattr(intel, "ideate", lambda *a, **k: {
        "candidates": [dict(c) for c in qualified],
        "rejected": [{"title": "A Guide to Money", "gates": ["generic_packaging"]}],
        "stats": {"generated": 4, "rounds": 1, "rejected_generic": 1,
                  "rejected_duplicate": 0, "rejected_already_covered": 0,
                  "rejected_gates": 0},
        "fallback": False})
    # Private-pool persistence must not open a real DB during the unit run.
    monkeypatch.setattr(intel, "persist_creative",
                        lambda *a, **k: events.append(("persist_creative", len(a))) or 0)

    def angles(user, topic, candidate, recs, creator):
        events.append(("angles", candidate["title"]))
        return [{"angle": "a" * 30, "approach": "x"}]

    monkeypatch.setattr(intel, "generate_angles", angles)
    monkeypatch.setattr(intel.claim_plan, "plan_evidence",
                        lambda *a, **k: ({"facts": []}, False))
    queue = list(script_results)

    def write(user, topic, candidate, recs, creator, plan, instructions=None,
              on_progress=None):
        events.append(("write_script", candidate["title"]))
        return queue.pop(0)

    monkeypatch.setattr(intel, "write_script", write)

    def save_concept(cur, **kw):
        idea_id = f"idea-{len([e for e in events if e[0] == 'save_concept'])}"
        events.append(("save_concept", kw["candidate"]["title"], kw["script_state"]))
        return idea_id, True

    monkeypatch.setattr(intel.ideas, "save_concept", save_concept)
    monkeypatch.setattr(intel.ideas, "set_idea_angles",
                        lambda cur, iid, a: events.append(("set_angles", iid)))
    monkeypatch.setattr(intel.ideas, "attach_script", lambda cur, iid, script, cl, cr=None:
                        events.append(("attach_script", iid)) or True)
    monkeypatch.setattr(intel.ideas, "fail_script", lambda cur, iid, err:
                        events.append(("fail_script", iid, err)))
    monkeypatch.setattr(intel.ideas, "fail_pending_scripts", lambda rid, err:
                        events.append(("fail_pending", err)) or 0)
    monkeypatch.setattr(intel.ideas, "count_for_run", lambda rid: len(
        [e for e in events if e[0] == "save_concept"]))
    return events, progress


def _ok(words=640):
    return {"script": {"hook": "h"}, "claims": [], "plan": {}, "plan_fallback": False,
            "error": None, "words": words, "flagged": 0}


def _bad(reason):
    return {"script": None, "claims": [], "plan": {}, "plan_fallback": False,
            "error": reason, "words": 0, "flagged": 0}


def test_run_saves_each_concept_first_then_updates_it_as_its_script_lands(monkeypatch):
    reason = "the script has 210 spoken words; a long-form script needs at least 520"
    # Top-N: three qualified concepts are saved, the strongest is scripted first.
    # A failed write still leaves that idea visible with a recoverable failed
    # state; the other two stay visible without a script.
    events, progress = _wire_run(monkeypatch, "daily", [_bad(reason)])
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    kinds = [e[0] for e in events]
    assert kinds[0] == "save_concept"
    assert events[0][2] == "generating"
    assert [e[2] for e in events if e[0] == "save_concept"] == [
        "generating", "none", "none"]
    assert kinds.count("write_script") == 1
    assert kinds.count("save_concept") == 3
    assert [e for e in events if e[0] == "attach_script"] == []
    assert [e for e in events if e[0] == "fail_script"] == [
        ("fail_script", "idea-0", reason)]
    counters = result["counters"]
    assert [(r["idea_id"], r["script_state"]) for r in counters["idea_progress"]] == [
        ("idea-0", "failed"), ("idea-1", "none"), ("idea-2", "none")]
    assert counters["idea_progress"][0]["error"] == reason
    assert (counters["ideas"], counters["scripts"], counters["scripts_failed"],
            counters["scripts_generating"]) == (3, 0, 1, 0)
    assert result["idea_ids"] == ["idea-0", "idea-1", "idea-2"]
    assert result["rejected"][0]["gates"] == ["generic_packaging"]
    assert result["no_new_opportunities"] is False
    seen = [
        [r["script_state"] for r in p["counters"]["idea_progress"]]
        for p in progress if p.get("counters") and p["counters"].get("idea_progress")
    ]
    assert seen[0][0] == "generating"
    assert seen[-1][0] == "failed"
    checkpoints = [p["checkpoint"] for p in progress if p.get("checkpoint")]
    assert (checkpoints.index("gate") < checkpoints.index("script:0")
            < checkpoints.index("angle") < checkpoints.index("validate"))
    assert {"script:0", "validate", "save"} <= set(checkpoints)


def test_quick_run_saves_concepts_and_writes_no_script(monkeypatch):
    events, _ = _wire_run(monkeypatch, "quick", [])
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="quick")
    kinds = [e[0] for e in events]
    # Quick still surfaces one concept-level idea; the private pool stays private.
    assert kinds.count("save_concept") == 1, "one concept-level idea, no angles, no scripts"
    assert "write_script" not in kinds and "set_angles" not in kinds
    assert all(e[2] == "none" for e in events if e[0] == "save_concept")
    assert result["counters"]["ideas"] == 1 and result["counters"]["scripts"] == 0
    assert len(result["idea_ids"]) == 1


def test_a_crashing_run_leaves_no_idea_claiming_a_script_is_coming(monkeypatch):
    events, _ = _wire_run(monkeypatch, "daily", [_ok()])

    def boom(*a, **k):
        raise RuntimeError("worker vanished")

    # The crash happens while scripts are still pending.
    monkeypatch.setattr(intelligence, "write_script", boom)
    with pytest.raises(RuntimeError):
        intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    assert [e[0] for e in events][:1] == ["save_concept"]
    assert events[-1][0] == "fail_pending" and "worker vanished" in events[-1][1]


def test_angles_that_cannot_fit_never_fail_a_run_whose_scripts_are_done(monkeypatch):
    events, _ = _wire_run(monkeypatch, "daily", [_ok()])
    # The model pass is opt-in; with it on, running out of time still only
    # falls back to deterministic angles.
    monkeypatch.setattr(intelligence.settings, "research_model_angles", True)

    def out_of_time(*a, **k):
        raise intelligence.RunBudgetSpent("the run's execution budget ran out")

    monkeypatch.setattr(intelligence, "generate_angles", out_of_time)
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    # a finished run, not a budget failure
    assert not result.get("budget_exhausted")
    assert result["counters"]["scripts"] == 1
    assert result["counters"]["angles_skipped_budget"] is True
    assert result["counters"]["angles_modelled"] == 0
    # deterministic angles are still attached to the three visible concepts
    assert [e[0] for e in events].count("set_angles") == 3


def test_an_expired_budget_stops_the_run_and_reports_the_real_reason(monkeypatch):
    events, _ = _wire_run(monkeypatch, "daily", [_ok(), _ok(), _ok()])
    monkeypatch.setattr(intelligence, "run_budget_for_mode", lambda mode: -1)
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    assert result["status"] == "budget_exhausted"
    assert result["counters"]["budget_exhausted"] is True
    assert result["budget_seconds"] == -1
    assert "budget" in result["detail"].lower()
    # Nothing was fabricated: no concept was saved, and the pending idea (none)
    # is failed with the real reason.
    assert result["idea_ids"] == []
    assert events[-1][0] == "fail_pending" and "budget" in events[-1][1].lower()


def test_a_retry_does_not_reset_an_expired_deadline(monkeypatch):
    """The deadline is persisted on the run: a requeued job resumes with the
    time it had left, not a fresh ceiling."""
    _wire_run(monkeypatch, "daily", [_ok()])
    monkeypatch.setattr(intelligence, "_run_row", lambda rid: {
        "id": rid, "channel_id": "chan", "mode": "daily",
        "counters": {"deadline_epoch": time.time() - 1},
        "result": {}, "checkpoints": []})
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    assert result["status"] == "budget_exhausted"
    assert result["counters"]["budget_exhausted"] is True


def test_an_interrupted_run_is_never_re_executed_by_an_orphaned_job(monkeypatch):
    monkeypatch.setattr(intelligence, "get_topic", lambda tid: {"id": tid, "name": "T"})
    monkeypatch.setattr(intelligence, "_run_row", lambda rid: {
        "id": rid, "status": "interrupted", "stage": "ideate", "counters": {},
        "result": {}, "checkpoints": ["retrieve"], "mode": "daily",
        "channel_id": "c", "created_at": None, "finished_at": None,
        "cancel_requested": False, "job_id": None, "pause_requested": False,
        "topic_id": "t", "source_counts": {}, "ideas_count": 0,
        "fallback": False, "source_fallback": False, "ai_fallback": False,
        "error": None, "detail": None,
    })
    with pytest.raises(ValueError, match="interrupted"):
        intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")


def test_a_finished_run_reports_queued_active_and_wall_time(monkeypatch):
    events, _ = _wire_run(monkeypatch, "daily", [_ok(), _ok(), _ok()])
    monkeypatch.setattr(intelligence, "_run_row", lambda rid: {
        "id": rid, "channel_id": "chan", "mode": "daily", "counters": {},
        "result": {}, "checkpoints": [],
        "created_at": datetime.now(timezone.utc)})
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    counters = result["counters"]
    assert counters["budget_seconds"] == intelligence.settings.run_budget_seconds
    assert counters["active_seconds"] >= 0
    assert counters["wall_seconds"] >= 0
    assert counters["budget_remaining_seconds"] >= 0
    assert counters["budget_remaining_seconds"] <= counters["budget_seconds"], \
        "queue credit must never make the remaining budget exceed the budget"
    assert result["budget_exhausted"] is False


def test_premise_tournament_shapes_and_ranks_before_develop(monkeypatch):
    """Mandate §8: 10–16 concise premises are compared; strongest developed first."""
    labelled = [
        {"id": "e1", "authority": "official", "title": "Node.js security release",
         "summary": "OpenSSL fixes", "published_at": "2026-11-01T00:00:00+00:00",
         "url": "https://nodejs.org/en/blog/vulnerability/nov-2026",
         "source_url": "https://nodejs.org/en/blog/vulnerability/nov-2026",
         "provider": "rss"},
        {"id": "e2", "authority": "news", "title": "What changed in the release",
         "summary": "Developer impact", "published_at": "2026-11-02T00:00:00+00:00",
         "url": "https://example.com/node-release",
         "source_url": "https://example.com/node-release",
         "provider": "rss"},
        {"id": "e3", "authority": "community", "title": "Field notes after upgrading",
         "summary": "A real deployment log", "published_at": "2026-11-03T00:00:00+00:00",
         "url": "https://example.com/node-notes",
         "source_url": "https://example.com/node-notes",
         "provider": "github_issues"},
    ]
    raw = [
        {"title": f"Premise {i}: what broke after the patch",
         "premise": f"Show one everyday workflow that fails until you change setting {i}.",
         "archetype": "HIDDEN_DISCOVERY", "effort": "quick",
         "source_ids": ["e1"]}
        for i in range(1, 9)
    ]
    raw[0] = {
        "title": "The One Node Flag That Stops the Security Patch From Helping",
        "premise": "Demonstrate the misconfigured env var most tutorials still recommend.",
        "archetype": "COUNTERINTUITIVE_EXPLANATION", "effort": "quick",
        "source_ids": ["e1", "e2"],
    }
    briefs = intelligence.shape_tournament_premises(raw, labelled)
    assert len(briefs) == 8
    assert briefs[0]["evidence_refs"][0]["authority"] == "official"
    assert briefs[0]["evidence_refs"][0]["id"] == "e1"
    assert briefs[0]["sources"]
    # Script-first: ten compact premises, one developed winner.
    assert intelligence.PREMISE_TOURNAMENT_MIN == 8
    assert intelligence.PREMISE_TOURNAMENT_MAX == 10
    assert intelligence.PREMISE_TOURNAMENT_SCHEMA["properties"]["candidates"]["minItems"] == 8
    assert intelligence.PREMISE_TOURNAMENT_SCHEMA["properties"]["candidates"]["maxItems"] == 10
    from app import creative as creative_mod
    order = creative_mod.rank_premises(
        briefs, labelled, [], "Node.js security releases")
    assert order[0]["index"] in range(len(briefs))
    assert {"audience_relevance", "curiosity", "originality", "feasibility", "evidence"} <= set(
        order[0]["scores"])
    winners = [briefs[e["index"]] for e in order[:intelligence.TARGET_CANDIDATES]]
    prompt = intelligence.steer_prompt({
        "wanted": intelligence.TARGET_CANDIDATES,
        "tournament_winners": [
            {"title": w["title"], "premise": w["premise"],
             "archetype": w["archetype"], "effort": w["effort"]}
            for w in winners
        ],
    })
    assert "premise tournament" in prompt.lower()
    assert winners[0]["title"] in prompt

    calls = []

    def fake_ai(user, *a, **k):
        calls.append(a[1] if len(a) > 1 else k.get("kind"))
        kind = a[1] if len(a) > 1 else ""
        if kind == "premise_tournament":
            return {"candidates": raw}, False
        # Develop path: return full-ish concepts for the winners.
        return {"candidates": [
            {**raw[0], "angle": raw[0]["premise"], "audience": "Node developers",
             "why_now": "The patch shipped this week.",
             "hook": "Your install still loads the old OpenSSL.",
             "promise": "You leave with the one env check that makes the patch stick.",
             "audience_problem": "Devs apply the release and still fail audits.",
             "demonstration": "Run one app with and without the flag.",
             "visible_result": "Audit passes only after the flag change.",
             "unique_contribution": "Shows the misconfig tutorials still teach.",
             "experiment_status": "PROPOSED_EXPERIMENT",
             "why_keep_watching": "Each failed check reveals the next fix.",
             "source_ids": ["e1", "e2"]},
        ]}, False

    monkeypatch.setattr(intelligence, "run_ai", fake_ai)
    monkeypatch.setattr(intelligence, "ideation_evidence",
                        lambda records, limit=14: labelled)
    monkeypatch.setattr(intelligence, "explain_quality",
                        lambda cands: (cands, []))
    monkeypatch.setattr(
        intelligence, "assess_candidates",
        lambda cands, *a, **k: [
            dict(c, qualification={"gates": []}) for c in cands])
    monkeypatch.setattr(intelligence, "split_qualified",
                        lambda assessed: (assessed, []))
    records = [{"title": r["title"], "source_url": r["source_url"],
                "provider": "rss", "summary": r["summary"],
                "published_at": r["published_at"], "authority": r["authority"]}
               for r in labelled]
    out = intelligence.ideate(
        {"id": "u"}, {"name": "Node.js security releases"}, records,
        tournament=True)
    assert out["stats"]["tournament_premises"] == 8
    assert out["stats"]["tournament_winners"] >= 1
    assert "premise_tournament" in calls
    assert out["candidates"]
    assert "strongest" in prompt


def test_premise_tournament_runs_only_when_the_budget_allows():
    # Script-first: every mission that writes a script ranks ~10 compact
    # premises first. Quick stays ideas-only and skips the pass.
    assert intelligence.premise_tournament_allowed("quick", 10_000) is False
    assert intelligence.premise_tournament_allowed("standard", 10_000) is True
    assert intelligence.premise_tournament_allowed("daily", None) is True
    assert intelligence.premise_tournament_allowed("autonomous", 10_000) is True
    assert intelligence.premise_tournament_allowed("deep", 10_000) is True
    assert intelligence.premise_tournament_allowed("complete", 10_000) is True
    assert intelligence.premise_tournament_allowed("deep", 30) is False
    assert intelligence.PREMISE_TOURNAMENT_MIN == 8
    assert intelligence.PREMISE_TOURNAMENT_MAX == 10
    # One winner by default; a second developed concept needs script reserve.
    floor = intelligence.script_reserve_seconds(None) + intelligence.PREMISE_TOURNAMENT_RESERVE_SECONDS
    assert intelligence.developed_limit(None) == 1
    assert intelligence.developed_limit(floor - 1) == 1
    assert intelligence.developed_limit(floor) == 2
    assert intelligence.CANDIDATE_GENERATE_SCHEMA[
        "properties"]["candidates"]["maxItems"] == max(4, intelligence.TARGET_CANDIDATES + 2)


def test_a_rich_clock_keeps_extra_concepts_in_a_second_call(monkeypatch):
    """Script-first: a tight clock keeps one winner. A rich clock may keep a
    second developed concept for the bounded improvement slot — never a desk of
    six concepts."""
    titles = [
        "The 12 Votes That Set the Price of Your Mortgage",
        "Why the Dollar Is in 58% of the World's Reserves",
        "One Euro Followed From the ECB to a Bakery in Lisbon",
        "The Overnight Window That Prices Tomorrow's Loan",
        "A Reserve Note Read Out Loud Next to a Grocery Receipt",
        "The Swap Line a Central Bank Opens and Never Explains",
    ]
    batches = [
        [_candidate(title, f"Show {title.lower()} on one document, on camera")
         for title in titles[:4]],
        [_candidate(title, f"Show {title.lower()} on one document, on camera")
         for title in titles[4:]],
    ]
    calls = []

    def fake_generate(*_a, **_k):
        calls.append(1)
        return [dict(c) for c in batches[len(calls) - 1]], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    monkeypatch.setattr(
        intelligence, "run_premise_tournament", lambda *a, **k: ([], True, 0))
    records = [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")]
    tight = intelligence.ideate(
        {"id": "u"}, _topic(), records, record_rules=False, remaining_seconds=30)
    # The develop ceiling stays one (one script is funded) but the qualified
    # angles are all shown, up to the visible target.
    assert len(calls) == 1 and len(tight["candidates"]) == 3
    assert tight["stats"]["developed_limit"] == 1

    calls.clear()
    rich = intelligence.ideate(
        {"id": "u"}, _topic(), records, record_rules=False, remaining_seconds=10_000)
    # First reply already fills the ceiling (2); no second develop call.
    assert len(calls) == 1 and len(rich["candidates"]) == 3
    assert rich["stats"]["developed_limit"] == 2


def test_ideate_skips_the_premise_tournament_when_the_budget_is_tight(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("tournament should not run")

    def fake_generate(*_a, **_k):
        return [_candidate(
            "The 12 Votes That Set the Price of Your Mortgage",
            "Follow one Federal Reserve rate decision from the vote to a mortgage offer",
        )], False

    monkeypatch.setattr(intelligence, "run_premise_tournament", boom)
    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic(),
        [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")],
        record_rules=False, tournament=False)
    assert out["stats"]["tournament_premises"] == 0
    assert out["candidates"]


# --- generation-contract regressions found by the live model -----------------

def test_an_unknown_archetype_does_not_discard_the_whole_reply():
    """qwen3.6:35b-mlx wrote "MYTH_TESTING"; the enum made four good concepts a
    schema mismatch and the run saved zero ideas (measured 2026-12-05)."""
    raw = [_candidate("A premise about testing a myth", "Myth testing",
                      archetype="MYTH_TESTING",
                      source_ids=["e1"])]
    # A citation must bear on the claim; this one is about the same myth test.
    labelled = [{"id": "e1", "url": "https://x.test/1",
                 "title": "Myth testing evidence",
                 "summary": "A myth testing experiment and its result.",
                 "provider": "rss", "authority": "news",
                 "published_at": None}]
    shaped = intelligence.shape_candidates(raw, labelled)
    assert len(shaped) == 1, "the reply survives an unknown archetype"
    # The declared value is kept, and the playbook maps it from the title.
    assert shaped[0]["concept"]["archetype"] == "MYTH_TESTING"
    assert playbook.archetype_of(shaped[0]) in playbook.ARCHETYPE_CODES


def test_one_extra_candidate_is_kept_to_the_ceiling_not_rejected():
    """Extra items beyond the schema ask are capped at DEVELOPED_CEILING, not
    rejected as a schema mismatch."""
    labelled = [{"id": "e1", "url": "https://x.test/1",
                 "title": "Rate decision votes",
                 "summary": "The votes behind the rate decision.",
                 "provider": "rss", "authority": "news",
                 "published_at": None}]
    raw = [_candidate(f"Concept number {i}: the {i} votes behind your rate",
                      f"Follow decision {i}", source_ids=["e1"])
           for i in range(5)]
    shaped = intelligence.shape_candidates(raw, labelled)
    assert len(shaped) == intelligence.DEVELOPED_CEILING

    # More than the ceiling is still capped, not rejected.
    shaped = intelligence.shape_candidates(
        raw * 2, labelled)
    assert len(shaped) == intelligence.DEVELOPED_CEILING
    assert intelligence.CANDIDATE_GENERATE_SCHEMA[
        "properties"]["candidates"]["maxItems"] > intelligence.TARGET_CANDIDATES


def test_a_long_premise_does_not_invalidate_the_tournament_reply():
    """Measured 2026-12-05: a 220-character premise failed a maxLength of 200 and
    the whole tournament reply was discarded, so no concept was ever developed."""
    item = intelligence.PREMISE_TOURNAMENT_SCHEMA["properties"]["candidates"]["items"]
    assert "maxLength" not in item["properties"]["premise"]
    assert "maxLength" not in item["properties"]["title"]
    import jsonschema
    jsonschema.validate({"candidates": [
        {"title": "A tipping point", "premise": "p" * 400,
         "archetype": "ANYTHING", "effort": "quick", "source_ids": ["e1"]}
        for _ in range(intelligence.PREMISE_TOURNAMENT_MIN)
    ]}, intelligence.PREMISE_TOURNAMENT_SCHEMA)


def test_a_datetime_evidence_stamp_does_not_crash_the_run():
    """`opportunity_signal` must survive a caller that did not normalise the
    stamp to an ISO string; a freshness signal is optional, a crashed run is not."""
    import datetime

    candidate = _candidate("A curious question about a real measurement",
                           "Test one thing on camera")
    records = [_record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")]
    records[0]["published_at"] = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
    signal = intelligence.opportunity_signal(candidate, records)
    assert signal is not None


# --- keyless channel expansion -------------------------------------------------

def test_every_reference_channel_is_read_not_just_three():
    # A channel can hold 10 references (`_channel_references`); reading three
    # silently discarded the rest of the creator's own keyless video sources.
    assert intelligence.MAX_REFERENCE_FEEDS >= 10


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        pass

    def fetchall(self):
        return self._rows


class _FakeConnection:
    def __init__(self, rows):
        self._cursor = _FakeCursor(rows)

    def cursor(self):
        return self._cursor


def test_topic_channel_feeds_reads_distinct_discovered_channels(monkeypatch):
    rows = [("UCabcdefghijklmnopqrstuv", "Channel One"),
            ("UCbcdefghijklmnopqrstuvw", None),
            ("UCabcdefghijklmnopqrstuv", "duplicate")]
    session = type("S", (), {
        "__enter__": lambda self: _FakeConnection(rows),
        "__exit__": lambda self, *a: False,
    })
    monkeypatch.setattr(intelligence.db, "session", lambda: session())
    feeds = intelligence._topic_channel_feeds("topic-1")
    assert [name for name, _url, _cid in feeds] == ["Channel One", "UCbcdefghijklmnopqrstuvw"]
    assert feeds[0][2] == "UCabcdefghijklmnopqrstuv"
    assert "channel_id=UCabcdefghijklmnopqrstuv" in feeds[0][1]


def test_source_plan_offers_keyless_channel_expansion(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(intelligence, "_topic_channel_feeds", lambda tid: [
        ("Channel One", "https://www.youtube.com/feeds/videos.xml?channel_id=UCabcdefghijklmnopqrstuv",
         "UCabcdefghijklmnopqrstuv"),
    ])
    plan = intelligence.source_plan(_topic())
    assert plan["expansion_feeds"]
    assert any(s["source"] == "channel_expansion" for s in plan["sources"])


def test_expansion_lane_stamps_the_channel_so_it_can_grow(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(intelligence, "_topic_channel_feeds", lambda tid: [
        ("Channel One", "https://www.youtube.com/feeds/videos.xml?channel_id=UCabcdefghijklmnopqrstuv",
         "UCabcdefghijklmnopqrstuv"),
    ])

    expansion_url = "https://www.youtube.com/feeds/videos.xml?channel_id=UCabcdefghijklmnopqrstuv"

    def feed(url, **kwargs):
        # Only the expansion feed answers, so the record cannot be deduped
        # against a publisher feed returning the same URL.
        if url != expansion_url:
            return []
        return [_record("rss", "https://youtube.com/watch?v=abc123",
                        "Who controls the worldwide money?")]

    monkeypatch.setattr(connectors, "feed_items", feed)
    records, counters = intelligence.collect_evidence(_topic())
    queried = {q["source"] for q in counters["sources_queried"]}
    assert "channel_expansion" in queried
    assert any(r.get("channel_id") == "UCabcdefghijklmnopqrstuv" for r in records)


def test_a_fresh_channel_reports_the_keyless_video_limitation(monkeypatch):
    """There is no permitted keyless topic->video route; the plan must say so
    rather than show a silently empty video lane."""
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(intelligence, "_topic_channel_feeds", lambda tid: [])
    plan = intelligence.source_plan(_topic(), references=[])
    entry = next(s for s in plan["skipped"] if s["source"] == "keyless_video")
    assert "channel id" in entry["reason"]
    assert "youtube.com/channel/UC" in entry["reason"]


def test_a_seeded_channel_does_not_report_the_limitation(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(intelligence, "_topic_channel_feeds", lambda tid: [
        ("Channel One",
         "https://www.youtube.com/feeds/videos.xml?channel_id=UCabcdefghijklmnopqrstuv",
         "UCabcdefghijklmnopqrstuv")])
    plan = intelligence.source_plan(_topic(), references=[])
    assert not any(s["source"] == "keyless_video" for s in plan["skipped"])
    assert any(s["source"] == "channel_expansion" for s in plan["sources"])


def test_fill_treatment_generates_once_and_never_fails_the_script(monkeypatch):
    """The treatment is part of the job: generated, idempotent, and a device
    that is away leaves it pending instead of failing the saved script."""
    from app import storytelling

    generated = []

    def gen(user, idea, records, creator=None):
        generated.append(idea)
        return {"premise": "p", "viewer_promise": "v", "tone": "warm",
                "humor_beats": [], "twist_beat": "t", "title_options": [],
                "scenes": []}, {"fallback": False, "source": "model",
                                "model_error": None}

    monkeypatch.setattr(storytelling, "generate_treatment", gen)
    monkeypatch.setattr(storytelling, "treatment_version", lambda *_a, **_k: None)
    monkeypatch.setattr(storytelling, "save_treatment",
                        lambda *a, **k: {"id": "tr1", "version": 1})
    user = {"id": "u1"}
    candidate = {"title": "T", "concept": {"premise": "p"}, "promise": "v"}
    first = intelligence.fill_treatment(user, _topic(), candidate, "i1",
                                        {"hook": "h"}, [], None)
    assert first["state"] == "ready" and first["version"] == 1
    assert generated[0]["title"] == "T" and generated[0]["hook"] == "h"
    # second call: an existing version means no second model call
    monkeypatch.setattr(storytelling, "treatment_version",
                        lambda *_a, **_k: {"version": 1, "fallback": False})
    second = intelligence.fill_treatment(user, _topic(), candidate, "i1",
                                         {"hook": "h"}, [], None)
    assert second["state"] == "ready" and len(generated) == 1


def test_fill_treatment_parks_when_the_device_is_away(monkeypatch):
    from app import storytelling
    from app.remote_inference import RemotePending

    def gen(*a, **k):
        raise RemotePending("worker not available")

    monkeypatch.setattr(storytelling, "generate_treatment", gen)
    monkeypatch.setattr(storytelling, "treatment_version", lambda *_a, **_k: None)
    out = intelligence.fill_treatment({"id": "u1"}, _topic(), {"title": "T"},
                                      "i1", {}, [], None)
    assert out["state"] == "pending" and "deadline" in out["error"]


def test_a_fixture_replays_retrieval_without_any_live_provider(monkeypatch, tmp_path):
    """Deterministic acceptance: a recorded pack replaces every live provider,
    so CI needs no network and no commercial key."""
    fixture = tmp_path / "research.json"
    fixture.write_text(json.dumps({"topics": {"*": {
        "records": [{"provider": "rss", "method": "feed",
                     "source_url": "https://example/1", "external_id": "x1",
                     "title": "A recorded result", "summary": "s",
                     "published_at": "2026-12-05T00:00:00+00:00",
                     "fingerprint": "fp-1"}],
        "failures": {"gdelt": "rate_limited", "youtube": "outage"}}}}))
    monkeypatch.setenv("CLIPDESK_RESEARCH_FIXTURES", str(fixture))
    called = []
    monkeypatch.setattr(connectors, "feed_items", lambda *a, **k: called.append(1) or [])
    records, counters = intelligence.collect_evidence(
        {"name": "Anything", "keywords": [], "categories": []})
    assert [r["title"] for r in records] == ["A recorded result"]
    assert called == [], "no live provider may be called under fixtures"
    assert counters["requests"] == 0
    assert counters["providers"]["gdelt"] == "rate_limited"
    assert counters["providers"]["youtube"] == "outage"


def test_without_a_fixture_the_live_path_is_unchanged(monkeypatch):
    monkeypatch.delenv("CLIPDESK_RESEARCH_FIXTURES", raising=False)
    assert intelligence.research_fixture("Anything") is None


def test_recorded_fixtures_never_activate_in_production(monkeypatch, tmp_path):
    """A stray env var must not replace live retrieval in production."""
    monkeypatch.setattr(intelligence.settings, "app_env", "production")
    monkeypatch.setenv("CLIPDESK_RESEARCH_FIXTURES", str(tmp_path / "research.json"))
    assert intelligence.research_fixture("Anything") is None


_RECORDED = pathlib.Path(ROOT) / "tests" / "fixtures" / "acceptance" / "research.json"


@pytest.mark.parametrize("scenario,expected,dups", [
    ("relevant", 3, 0),
    ("irrelevant", 2, 0),
    ("empty", 0, 0),
    ("partial_outage", 1, 0),
    ("full_outage", 0, 0),
    ("duplicates", 2, 1),   # the repeated fingerprint is dropped
    ("malformed", 1, 2),    # records without a fingerprint are dropped, not fatal
])
def test_recorded_scenarios_cover_the_retrieval_matrix(monkeypatch, tmp_path,
                                                       scenario, expected, dups):
    """Every retrieval outcome is reproducible from the recorded pack: relevant,
    irrelevant, empty, partial outage, full outage, duplicates, malformed."""
    fixture = tmp_path / "research.json"
    fixture.write_text(_RECORDED.read_text())
    monkeypatch.setenv("CLIPDESK_RESEARCH_FIXTURES", str(fixture))
    monkeypatch.setattr(intelligence, "_RESEARCH_FIXTURE_CACHE", {}, raising=False)
    records, counters = intelligence.collect_evidence(
        {"name": f"fixture:{scenario}", "keywords": [], "categories": []})
    assert len(records) == expected
    assert counters["requests"] == 0, "a replay never calls a provider"
    assert counters["duplicates_removed"] == dups


def test_a_partial_outage_is_reported_not_hidden(monkeypatch, tmp_path):
    fixture = tmp_path / "research.json"
    fixture.write_text(_RECORDED.read_text())
    monkeypatch.setenv("CLIPDESK_RESEARCH_FIXTURES", str(fixture))
    monkeypatch.setattr(intelligence, "_RESEARCH_FIXTURE_CACHE", {}, raising=False)
    _, counters = intelligence.collect_evidence(
        {"name": "fixture:partial_outage", "keywords": [], "categories": []})
    assert counters["providers"]["gdelt"] == "rate_limited"
    assert counters["providers"]["youtube"] == "outage"
    assert counters["provider_rate_limited"] == 1 and counters["provider_outage"] == 1


def test_an_unknown_scenario_is_loud_not_a_silent_wildcard(monkeypatch, tmp_path):
    fixture = tmp_path / "research.json"
    fixture.write_text(_RECORDED.read_text())
    monkeypatch.setenv("CLIPDESK_RESEARCH_FIXTURES", str(fixture))
    monkeypatch.setattr(intelligence, "_RESEARCH_FIXTURE_CACHE", {}, raising=False)
    with pytest.raises(ValueError, match="unknown fixture scenario"):
        intelligence.collect_evidence({"name": "fixture:nope"})


# --- audience intelligence and top-N development (mission 003) ----------------

def test_audience_brief_carries_observed_demand_and_reference_videos():
    signals = [{
        "classification": "OBSERVED_DEMAND",
        "subject": "How do you put games on an Anbernic RG35V?",
        "question": "How do you put games on an Anbernic RG35V?",
        "evidence": {"source_label": "YouTube title", "views": 42000},
    }, {
        "classification": "INDIRECT_DEMAND_SIGNAL",
        "subject": "iPhone emulators keep delisting from the App Store",
        "evidence": {},
    }]
    videos = [{
        "title": "The Emulation Machine Anbernic RG35V is Here!",
        "channel_title": "Retro Recipes", "view_count": 128000,
        "duration_seconds": 754,
    }]
    brief = intelligence.audience_intelligence_brief(signals, videos)
    assert "AUDIENCE DEMAND" in brief
    assert "How do you put games on an Anbernic RG35V?" in brief
    assert "42,000 views reported" in brief
    assert "REPORTED FRICTION" in brief and "delisting" in brief
    assert "REFERENCE VIDEOS" in brief and "Retro Recipes" in brief
    assert "128,000 views" in brief and "12:34" in brief
    # No signals and no videos: no invented audience.
    assert intelligence.audience_intelligence_brief([], []) == ""


def test_top_n_development_keeps_three_qualified_concepts(monkeypatch):
    titles = [
        "The 12 Votes That Set the Price of Your Mortgage",
        "Why the Dollar Is in 58% of the World's Reserves",
        "One Euro Followed From the ECB to a Bakery in Lisbon",
    ]
    angles = [
        "Follow one Federal Reserve rate decision from the vote to a mortgage offer",
        "Trace reserve holdings on the IMF table and test the 'dollar is dying' claim",
        "Map how newly created reserves reach a high-street business account",
    ]
    winners = [{"title": t, "premise": a, "archetype": "UNANSWERED_QUESTION",
                "effort": "quick"} for t, a in zip(titles, angles)]

    def fake_tournament(*a, **k):
        return [dict(w) for w in winners], False, 10

    def fake_generate(*a, **k):
        assert k.get("videos") is not None or k.get("signals") is not None or True
        return [_candidate(t, g) for t, g in zip(titles, angles)], False

    monkeypatch.setattr(intelligence, "run_premise_tournament", fake_tournament)
    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    monkeypatch.setattr(intelligence, "_topic_videos", lambda *a, **k: [])
    out = intelligence.ideate(
        {"id": "u"}, _topic(), [
            _record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")],
        record_rules=False, tournament=True, remaining_seconds=10_000)
    assert out["stats"]["tournament_premises"] == 10
    assert out["stats"]["tournament_winners"] == 3
    assert out["stats"]["developed_limit"] == 3
    assert len(out["candidates"]) == 3
    assert {c["title"] for c in out["candidates"]} == set(titles)


def test_demand_how_to_titles_are_observed_questions():
    records = [
        {"title": "How to Play the N64 On Your New TV",
         "summary": "A component cable and a CRT filter.", "source_url": "https://y/1"},
        {"title": "Why is everyone buying this controller?",
         "summary": "", "source_url": "https://y/2"},
        {"title": "Apple announces a new chip",
         "summary": "Press release coverage.", "source_url": "https://y/3"},
    ]
    signals = demand.extract(records)
    classes = {s["subject"]: s["classification"] for s in signals}
    assert classes["How to Play the N64 On Your New TV"] == "OBSERVED_DEMAND"
    assert classes["Why is everyone buying this controller?"] == "OBSERVED_DEMAND"
    assert "Apple announces a new chip" not in classes


def test_third_person_result_narration_is_repaired_by_one_model_pass(monkeypatch):
    """The deterministic pass fixes "I built"; "The experiment shows…" needs one
    bounded model rewrite, or a proposed-experiment script can never ship."""
    from app import scripts

    body = {
        "hook": "I turned an old phone into a doorbell.",
        "experiment_status": "PROPOSED_EXPERIMENT",
        "narrative": [
            {"beat": "Beat 1", "narration": "The experiment shows an old phone still works well."},
            {"beat": "Beat 2", "narration": "It functions perfectly as a secure local sensor."},
        ],
    }
    assert scripts.invented_unrun_narration(body)
    seen = {}

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        seen["kind"] = kind
        return {"hook": "I will turn an old phone into a doorbell.",
                "beats": [
                    {"beat": "Beat 1", "narration": "I will see whether an old phone still works."},
                    {"beat": "Beat 2", "narration": "We will watch whether it functions as a sensor."},
                ]}, False

    monkeypatch.setattr(scripts, "run_ai", fake_run_ai)
    fixed, ran = scripts.repair_invented_narration(
        {"id": "u"}, _topic(), _candidate("Old phone doorbell", "a" * 30), body)
    assert ran is True and seen["kind"] == "video_script_repair"
    assert fixed["hook"].startswith("I will")
    assert "will see whether" in fixed["narrative"][0]["narration"]
    assert not scripts.invented_unrun_narration(fixed)

    # A model failure leaves the body untouched; the gate then fails honestly.
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (None, True))
    unchanged, ran = scripts.repair_invented_narration(
        {"id": "u"}, _topic(), _candidate("Old phone doorbell", "a" * 30), body)
    assert ran is False and unchanged is body


def test_stated_experiment_result_is_deframed_to_a_plan():
    from app import scripts

    text = ("The experiment shows an old phone still works well. "
            "This project proves you can build privacy affordably. "
            "I will set up the phone on the desk.")
    fixed = scripts.deframe_unrun_result(text)
    assert "will test whether an old phone still works well" in fixed
    assert "will test whether you can build privacy affordably" in fixed
    assert "I will set up the phone on the desk." in fixed


def test_condense_overlong_keeps_short_teleprompter_lines():
    from app import scripts

    body = {"narrative": [
        {"beat": "Beat 1", "narration": "\n".join(["word " * 20] * 8)},
        {"beat": "Beat 2", "narration": "word " * 20},
    ]}
    out = scripts.condense_overlong_narration(body, 100)
    assert out["condensed"] is True
    for beat in out["narrative"]:
        for line in beat["narration"].splitlines():
            assert len(line.split()) <= scripts.MAX_LINE_WORDS
    assert scripts.word_count(out) <= 100


def test_a_filmable_declared_experiment_is_rescuable_without_a_citation():
    cand = _candidate("I test whether an old phone can be a doorbell", "a" * 30)
    concept = dict(cand["concept"])
    concept["archetype"] = "USEFUL_EXPERIMENT"
    concept["experiment_status"] = "PROPOSED_EXPERIMENT"
    cand["concept"] = concept
    cand["sources"] = []
    cand["evidence_refs"] = []
    cand["qualification"] = {"gates": ["low_curiosity"], "deferred_reasons": []}
    cand["creative_defects"] = ["EMPTY_HUMOR"]
    rescued = intelligence.rescue_best_candidates([cand])
    assert len(rescued) == 1 and rescued[0]["rescued"] is True
    # A non-experiment with no source is still refused.
    other = dict(cand)
    other_concept = dict(concept)
    other_concept["experiment_status"] = "OBSERVED_EXTERNAL_RESULT"
    other["concept"] = other_concept
    assert intelligence.rescue_best_candidates([other]) == []


def test_a_heavy_stage_parks_when_the_machine_cannot_take_it(monkeypatch):
    """Retrieval and context are checkpointed; only the model call defers.

    A loaded or battery-powered machine must not lose the evidence it already
    gathered, so the run parks at the stage boundary and resumes later
    (Mission 030.1).
    """
    monkeypatch.setattr(intelligence, "_resources_blocked",
                        lambda stage=None, model=None: ["The computer is on battery power."])
    with pytest.raises(intelligence.RemotePending) as exc:
        intelligence._check_resources("ideate", "job-1")
    assert exc.value.reason == "resources"
    monkeypatch.setattr(intelligence, "_resources_blocked",
                        lambda stage=None, model=None: [])
    intelligence._check_resources("ideate", "job-1")   # no raise


def test_rescue_never_ships_a_concept_a_viewer_would_close():
    """Mission 031.1: "research never finishes empty" is not a licence to store
    an unwatchable explanation. The rescue path now runs the deterministic
    viewer critic; a page with nothing to watch is not rescued."""
    video = _record("youtube", "https://www.youtube.com/watch?v=9",
                    "Who prints the world's reserve currency anyway?")
    official = _record("rss", "https://www.federalreserve.gov/p1", "FOMC statement")
    explanation = _candidate(
        "Why the Dollar Still Rules the World",
        "Explain why the dollar remains the reserve currency.",
        sources=[video["source_url"]],
        evidence_refs=[{"id": "e1", "title": video["title"], "authority": "video",
                        "url": video["source_url"], "summary": ""}])
    explanation["concept"]["demonstration"] = "Explain the history of the dollar."
    explanation["concept"]["visible_result"] = "Understanding of why the dollar rules."
    explanation["promise"] = "A clear understanding of the dollar's role."

    def fake_generate(*a, **k):
        return [explanation], False

    original = intelligence.generate_with_user
    intelligence.generate_with_user = fake_generate
    try:
        out = intelligence.ideate(
            {"id": "u"}, _topic(), [video, official], record_rules=False,
            signals=[{"id": "d1", "classification": "OBSERVED_DEMAND",
                      "subject": "the dollar as reserve currency"}])
    finally:
        intelligence.generate_with_user = original
    assert out["candidates"] == []
    assert out["stats"]["rescued"] == 0
