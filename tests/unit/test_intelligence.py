"""Connectors, provenance, dedup, clustering and the no-fake-fallback rule."""
import datetime
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence, video_discovery  # noqa: E402

# Captured at import, before the autouse conftest stub replaces it per test.
_REAL_HACKERNEWS_SEARCH = connectors.hackernews_search


# --- destination safety ---------------------------------------------------

@pytest.mark.parametrize("bad", [
    "file:///etc/passwd",
    "ftp://example.com/x",
    "http://user:pw@example.com/",
    "http://127.0.0.1/admin",
    "http://169.254.169.254/latest/meta-data",
    "http://10.0.0.5/",
    "http://[::1]/",
])
def test_private_and_non_http_destinations_are_refused(bad):
    with pytest.raises(connectors.UnsafeDestination):
        connectors.validate_destination(bad)


# --- normalized records ---------------------------------------------------

def test_youtube_search_records_provenance(monkeypatch):
    payload = {"items": [{
        "id": {"videoId": "abc"},
        "snippet": {"title": "A real trend", "publishedAt": "2026-11-20T00:00:00Z",
                    "description": "d"},
    }]}
    seen = {}

    def fake_fetch(url, timeout=None, provider=None):
        seen["url"] = url
        return payload

    monkeypatch.setattr(connectors, "fetch_json", fake_fetch)
    monkeypatch.setattr(connectors, "resolve", lambda name: "key")
    out = connectors.youtube_search("AI news", published_after="2026-11-01T00:00:00+00:00")
    assert len(out) == 1
    record = out[0]
    assert record["provider"] == "youtube"
    assert record["source_url"] == "https://www.youtube.com/watch?v=abc"
    assert record["external_id"] == "abc"
    assert record["fingerprint"]
    assert "publishedAfter=2026-11-01" in seen["url"]


def test_hackernews_search(monkeypatch):
    monkeypatch.setattr(connectors, "hackernews_search", _REAL_HACKERNEWS_SEARCH)
    monkeypatch.setattr(connectors, "fetch_json", lambda url, timeout=None, provider=None: {"hits": [{
        "objectID": "1", "title": "Show HN: thing", "url": "https://x.test",
        "created_at": "2026-11-21T10:00:00.000Z",
    }]})
    out = connectors.hackernews_search("AI")
    assert out[0]["provider"] == "hackernews"
    assert out[0]["external_id"] == "1"


def test_gdelt_parses_its_compact_date(monkeypatch):
    monkeypatch.setattr(connectors, "_last_gdelt_call", 0.0)
    monkeypatch.setattr(connectors.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(connectors, "_fetch", lambda url, timeout=None: json.dumps({"articles": [{
        "title": "Pakistan economy", "url": "https://news.test/a",
        "seendate": "20261121T120000Z", "language": "English", "country": "Pakistan",
        "domain": "news.test",
    }]}).encode())
    out = connectors.gdelt_articles("Pakistan economy")
    assert out[0]["published_at"].startswith("2026-11-21T12:00:00")
    assert out[0]["summary"] == "English Pakistan"


def test_feed_filters_by_keyword_and_keeps_missing_dates(monkeypatch):
    xml = """<?xml version="1.0"?><rss><channel>
      <item><title>AI chip breakthrough</title><link>https://f.test/1</link>
        <pubDate>Wed, 25 Nov 2026 09:00:00 GMT</pubDate></item>
      <item><title>Cooking with lentils</title><link>https://f.test/2</link></item>
    </channel></rss>"""
    monkeypatch.setattr(connectors, "validate_destination", lambda url: url)
    monkeypatch.setattr(connectors, "fetch_text", lambda url, timeout=None, provider=None: xml)
    out = connectors.feed_items("https://f.test/rss", keywords=["AI"])
    assert [r["source_url"] for r in out] == ["https://f.test/1"]
    assert out[0]["published_at"].startswith("2026-11-25T09:00:00")


def test_dedupe_counts_repeats():
    a = connectors._record("rss", "feed.entry", "https://x/1", "One")
    b = connectors._record("rss", "feed.entry", "https://x/1", "One again")
    c = connectors._record("gdelt", "doc.artlist", "https://x/2", "Two")
    unique, removed = connectors.dedupe([a, b, c])
    assert len(unique) == 2 and removed == 1


def test_curated_feed_registry_is_multi_niche():
    categories = {c for c, _ in connectors.curated_for(
        ["technology", "business", "gaming", "unknown"])}
    assert {"technology", "business", "gaming"} <= categories
    urls = [u for _, u in connectors.curated_for(["gaming"])]
    assert len(urls) == len(set(urls))


def test_curated_registry_covers_the_requested_verticals():
    required = {
        "technology", "programming", "business", "education", "science",
        "entertainment", "lifestyle", "food", "sports", "gaming", "finance",
        "regional", "world",
    }
    assert required <= set(connectors.CURATED_FEEDS)
    assert len(connectors.CURATED_FEEDS["gaming"]) < len(connectors.CURATED_FEEDS)


# --- pipeline -------------------------------------------------------------

def _no_hackernews(monkeypatch):
    """Hacker News is a planned audience lane (owner decision 2026-12-07); in
    these provider tests it answers nothing, so it contributes no records."""
    monkeypatch.setattr(connectors, "hackernews_search", lambda *a, **k: [])
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    # The hermetic suite stubs every ledger read to None, which the video lane
    # reads as "no proven quota". These tests are about provider behaviour, so
    # the day is explicitly unspent.
    monkeypatch.setattr(connectors, "youtube_units_today", lambda: 0)
    # `_youtube_configured` is stubbed True without a real key, so the lane's
    # own "is YouTube usable" gate is stubbed the same way.
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)


def test_collect_evidence_uses_no_sample_data(monkeypatch):
    def fake(query, **kwargs):
        return [{
            "provider": "youtube", "method": "search.list",
            "source_url": f"https://yt.test/{query}", "external_id": query,
            "title": f"Video {query}", "summary": None,
            "published_at": "2026-11-21T00:00:00+00:00",
            "fingerprint": connectors.hashlib.sha256(
                f"youtube:https://yt.test/{query}".encode()).hexdigest(),
        }]
    _no_hackernews(monkeypatch)
    monkeypatch.setattr(connectors, "youtube_search", fake)
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "curated_for", lambda cats: [])
    monkeypatch.setattr(connectors, "github_issues_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "stackexchange_search", lambda *a, **k: [])
    records, counters = intelligence.collect_evidence({
        "name": "Artificial intelligence", "keywords": ["LLM"],
        "categories": [], "region": None, "language": None,
    })
    assert records
    assert counters["duplicates_removed"] >= 0
    assert counters["providers"]["youtube"] == len(records)
    assert "hackernews" not in counters["providers"]
    assert "sample" not in json.dumps(records).lower()


def _record(url, provider="youtube"):
    return {
        "provider": provider, "method": "test",
        "source_url": url, "external_id": url,
        "title": f"Trend at {url}", "summary": None,
        "published_at": "2026-11-21T00:00:00+00:00",
        "fingerprint": connectors.hashlib.sha256(f"{provider}:{url}".encode()).hexdigest(),
    }


def test_slow_provider_cannot_block_the_whole_retrieval(monkeypatch):
    import time as _time

    def slow(query, **kwargs):
        _time.sleep(1.0)
        return []

    def fast(query, **kwargs):
        return [_record(f"https://fast.test/{query}")]

    _no_hackernews(monkeypatch)
    monkeypatch.setattr(connectors, "youtube_search", fast)
    monkeypatch.setattr(connectors, "gdelt_articles", slow)
    monkeypatch.setattr(connectors, "curated_for", lambda cats: [])
    monkeypatch.setattr(intelligence.settings, "retrieval_deadline", 0.25)
    started = _time.monotonic()
    records, counters = intelligence.collect_evidence({
        "name": "Artificial intelligence", "keywords": [],
        "categories": [], "region": None, "language": None,
    })
    elapsed = _time.monotonic() - started
    assert records, "the healthy source must survive a slow one"
    assert elapsed < 0.9, f"retrieval was not bounded ({elapsed:.2f}s)"
    assert counters["failures"]["gdelt"]["reason"] == "deadline_exceeded"


def test_network_failure_is_recorded_distinct_from_no_matches(monkeypatch):
    def down(query, **kwargs):
        raise OSError("connection reset")

    _no_hackernews(monkeypatch)
    monkeypatch.setattr(connectors, "youtube_search", lambda *a, **k: [
        _record("https://fast.test/ok")
    ])
    monkeypatch.setattr(connectors, "gdelt_articles", down)
    monkeypatch.setattr(connectors, "curated_for", lambda cats: [])
    records, counters = intelligence.collect_evidence({
        "name": "Artificial intelligence", "keywords": [],
        "categories": [], "region": None, "language": None,
    })
    assert records
    assert counters["failures"]["gdelt"]["reason"] == "network"


def test_repeated_provider_failure_opens_a_circuit(monkeypatch):
    calls = {"youtube": 0}

    def down(query, **kwargs):
        calls["youtube"] += 1
        raise OSError("connection reset")

    _no_hackernews(monkeypatch)
    monkeypatch.setattr(connectors, "youtube_search", down)
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [
        _record("https://fast.test/ok", provider="gdelt")
    ])
    monkeypatch.setattr(connectors, "curated_for", lambda cats: [])
    monkeypatch.setattr(connectors, "github_issues_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "stackexchange_search", lambda *a, **k: [])
    topic = {"name": "Artificial intelligence",
             "keywords": ["LLM", "agents", "tools"],
             "categories": [], "region": None, "language": None}
    records, counters = intelligence.collect_evidence(topic)
    assert records, "the healthy news lane still stands"
    # One adaptive lane tries its whole bounded plan; each failed family is a
    # real call, and the run reports the provider as unreachable.
    assert calls["youtube"] == video_discovery.MAX_VIDEO_QUERIES
    assert counters["failures"]["youtube"]["reason"] == "network"
    # The cross-run circuit opens at its threshold; from then on the lane is
    # skipped before a single query is spent.
    intelligence.collect_evidence(topic)
    assert calls["youtube"] == 2 * video_discovery.MAX_VIDEO_QUERIES
    assert connectors.unavailable("youtube"), "the circuit must be open now"
    records_three, counters_three = intelligence.collect_evidence(topic)
    assert calls["youtube"] == 2 * video_discovery.MAX_VIDEO_QUERIES, \
        "a circuit that is already open must skip the lane entirely"
    assert counters_three["failures"]["youtube"]["reason"] == "unavailable"
    assert any(u.get("provider") == "youtube"
               for u in counters_three["unavailable"]), \
        "the open circuit must be named as the reason the lane did not run"


def test_research_mode_budgets_share_one_pipeline():
    assert intelligence.mode_script_limit("quick", 3) == 0
    # Script-first: one flagship script per creative mission.
    assert intelligence.mode_script_limit("daily", 5) == 1
    assert intelligence.mode_script_limit("standard", 5) == 1
    assert intelligence.mode_script_limit("autonomous", 5) == 1
    assert intelligence.mode_script_limit("complete", 3) == 1
    assert intelligence.mode_script_limit("deep", 3) == 1
    assert intelligence._mode_evidence_limit("quick", 14) == 14
    assert intelligence._mode_evidence_limit("deep", 14) == 28
    assert set(intelligence.RESEARCH_MODES) == {
        "quick", "standard", "complete", "deep", "autonomous"}
    # The old name still resolves, so a saved link keeps working.
    assert intelligence.normalise_mode("daily") == "standard"
    # Compact premise tournament is on for every mission that writes a script.
    assert intelligence.premise_tournament_allowed("standard") is True
    assert intelligence.premise_tournament_allowed("autonomous") is True
    assert intelligence.premise_tournament_allowed("quick") is False
    assert intelligence.TARGET_CANDIDATES == 1
    assert intelligence.MAX_SCRIPTS_PER_RUN == 1
    assert intelligence.PREMISE_TOURNAMENT_MAX == 10



    assert intelligence.should_dedupe("running") is True
    assert intelligence.should_dedupe("done") is True
    assert intelligence.should_dedupe("partially_completed") is True
    assert intelligence.should_dedupe("failed") is False


def test_clusters_group_similar_titles():
    def rec(title):
        return {"title": title, "provider": "rss", "source_url": f"https://x/{title}",
                "fingerprint": title}
    records = [
        rec("OpenAI releases new model"),
        rec("OpenAI unveils another model"),
        rec("Weather forecast for Karachi"),
    ]
    clusters = intelligence.cluster_records(records)
    sizes = sorted(c["members"] for c in clusters)
    assert sizes == [1, 2]


def test_score_candidate_leaves_subjective_dimensions_unevidenced():
    candidate = {
        "title": "A specific angle", "sources": ["https://x/1"],
    }
    records = [{"source_url": "https://x/1", "provider": "gdelt",
                "published_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}]
    block = intelligence.score_candidate(candidate, records)
    assert block["score"] < 100
    assert block["coverage"] < 1.0
    assert block["breakdown"]["hook_packaging_potential"]["evidenced"] is False
    assert block["breakdown"]["hook_packaging_potential"]["rating"] == 0


def test_quality_filter_rejects_generic_and_duplicate_angles():
    candidates = [
        {"title": "The future of AI", "angle": "what we can expect next", "hook": "short"},
        {"title": "A real specific angle on model evaluation", "angle": "measuring reasoning", "hook": "Wait until you see this result"},
        {"title": "A real specific angle on model evaluation", "angle": "a copy of the last one", "hook": "Another hook that is long enough"},
        {"title": "AI in Education: Enhancing Learning Experiences", "angle": "classroom tools", "hook": "A real hook worth saying out loud"},
    ]
    kept, rejected = intelligence.quality_filter(candidates)
    assert rejected == 2
    assert [c["title"] for c in kept] == [
        "A real specific angle on model evaluation",
        "AI in Education: Enhancing Learning Experiences",
    ]


def test_ideation_payload_drops_optional_self_ratings(monkeypatch):
    captured = {}

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        captured["schema"] = schema
        return {"candidates": [{
            "title": "A specific angle", "angle": "a concrete differentiated take",
            "audience": "developers", "why_now": "it matters this week",
            "hook": "Wait until you see this", "promise": "you leave with a result",
            "source_ids": ["e1"],
        }]}, False

    monkeypatch.setattr(intelligence, "run_ai", fake_run_ai)
    # The cited source must share a specific term with the idea
    # (citation_supports); "developers" is that term here.
    records = [{"id": "e1", "provider": "gdelt", "title": "Real trend among developers",
                "summary": "Evidence", "source_url": "https://x/1",
                "published_at": "2026-11-27T00:00:00+00:00"}]
    out, fallback = intelligence.generate_with_user(
        {"id": "u"}, {"name": "AI news"}, records, None
    )
    assert fallback is False and out
    props = captured["schema"]["properties"]["candidates"]["items"]["properties"]
    assert "ratings" not in props



    from editorial import DIMENSIONS
    records = [{"source_url": "https://x/1", "provider": "gdelt",
                "published_at": "2026-11-27T00:00:00+00:00"}]
    base = {"title": "A specific angle", "sources": ["https://x/1"]}
    rated = {
        **base,
        "ratings": {
            dim: {"rating": 4, "rationale": "strong because of the evidence",
                  "evidence_ids": ["e1"]}
            for dim in DIMENSIONS
        },
    }
    with_ratings = intelligence.score_candidate(rated, records)
    without = intelligence.score_candidate(base, records)
    assert with_ratings["score"] == without["score"]
    assert with_ratings["advisory_ratings"]


def test_candidate_schema_tolerates_verbose_model_output():
    import jsonschema
    good = {
        "title": "A specific angle " * 4,
        "angle": "A detailed explanation " * 10,
        "audience": "builders",
        "why_now": "It matters today " * 12,
        "hook": "Wait until you see this result, and then try it yourself tonight " * 3,
        "promise": "You leave with a working result " * 12,
        "audience_problem": "builders hit this exact friction " * 3,
        "premise": "a one sentence premise that is specific " * 2,
        "demonstration": "the creator builds and measures it on camera " * 2,
        "visible_result": "a chart of the measured result",
        "viewer_transformation": "you can repeat the measurement yourself",
        "unique_contribution": "only this creator has the hardware",
        "source_ids": ["e1"],
        "ratings": {
            dim: {"rating": 3, "rationale": "r" * 200, "evidence_ids": ["e1"]}
            for dim in (
                "audience_relevance", "verified_current_demand",
                "originality_differentiation", "hook_packaging_potential",
                "viewer_value_payoff", "creator_production_fit", "timeliness",
                "evidence_quality",
            )
        },
    }
    jsonschema.validate({"candidates": [good]}, intelligence.CANDIDATE_SCHEMA)


def test_candidate_schema_requires_a_citation():
    schema = intelligence.CANDIDATE_SCHEMA
    good = {"title": "t" * 10, "angle": "a" * 20, "audience": "audience",
            "why_now": "w" * 10, "hook": "a real hook", "promise": "payoff",
            "audience_problem": "p" * 12, "premise": "m" * 20,
            "demonstration": "d" * 15, "visible_result": "v" * 12,
            "viewer_transformation": "c" * 12, "unique_contribution": "u" * 10,
            "source_ids": ["e1"]}
    bad = {**good, "source_ids": []}
    import jsonschema
    jsonschema.validate({"candidates": [good]}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"candidates": [bad]}, schema)


def test_quality_filter_rejects_a_repeated_creative_mechanism():
    base = {"title": "A real specific angle on model evaluation",
            "hook": "Wait until you see this result"}
    candidates = [
        {**base, "angle": "measuring reasoning", "mechanism": "myth_testing"},
        {**base, "angle": "a different subject entirely", "mechanism": "Myth Testing"},
        {**base, "angle": "a third distinct subject", "mechanism": "hidden_discovery"},
    ]
    kept, rejected = intelligence.explain_quality(candidates)
    assert [c["mechanism"] for c in kept] == ["myth_testing", "hidden_discovery"]
    assert [r["gates"] for r in rejected] == [["repeated_mechanism"]]


def test_mechanism_id_reads_an_id_and_its_prose():
    from app import playbook

    assert playbook.mechanism_id("myth_testing") == "myth_testing"
    assert playbook.mechanism_id("Myth Testing") == "myth_testing"
    assert playbook.mechanism_id("free_vs_paid_showdown") == "free_vs_paid_showdown"
    assert playbook.mechanism_id("an experiment about sound") is None


def test_retry_steer_names_the_question_and_forces_a_different_one():
    steer = {"retry": [{
        "title": "Why AI says no", "premise": "why models refuse a direct order",
        "reasons": ["it repeats another concept in the same answer"],
        "codes": ["near_duplicate"]}]}
    prompt = intelligence.steer_prompt(steer)
    assert "why models refuse a direct order" in prompt
    assert "DIFFERENT question" in prompt


def test_retry_steer_is_silent_without_a_duplicate_code():
    # The advice prose says "repeats another concept"; the code is what matters.
    # Testing the prose was always False, so the steer never fired.
    steer = {"retry": [{
        "title": "Why AI says no",
        "reasons": ["it repeats another concept in the same answer"],
        "codes": ["unsupported_urgency"]}]}
    assert "DIFFERENT question" not in intelligence.steer_prompt(steer)


def test_a_candidate_is_deduped_against_an_earlier_rounds_rejection():
    # Measured 2026-12-05: one topic stored twelve candidates that were three
    # wordings each of three questions. Each round's survivors were deduped, but
    # the rejected rows were not a reference, so the same question returned.
    base = {"hook": "Wait until you see this result"}
    kept, _ = intelligence.dedupe_concepts([{
        **base, "title": "Why your voice sounds flat when you're trying to be heard",
        "angle": "one direction", "premise": "why your voice sounds flat"}])
    retry = {**base, "title": "Your voice sounds flat when you're trying to be heard",
             "angle": "a different direction", "premise": "why voices flatten"}
    kept2, rejected = intelligence.dedupe_concepts(
        [retry], None, [],
        [{"title": "Why your voice sounds flat when you're trying to be heard"}])
    assert kept2 == [] and rejected[0]["gates"] == ["near_duplicate"]


def test_retry_steer_forbids_the_mechanisms_already_spent():
    prompt = intelligence.steer_prompt(
        {"used_mechanisms": ["everyday_frustration", "myth_testing"]})
    assert "everyday_frustration, myth_testing" in prompt
    assert "DIFFERENT mechanism" in prompt


def test_reconcile_runs_finalizes_only_terminal_undelivered_runs(monkeypatch):
    """Mission 031.3: the pipeline waits for `delivered_at`. Only a terminal run
    that has not been finalized is reconciled; a live or already-delivered run
    is left exactly as it is."""
    rows = {"run-1": ("budget_exhausted", None),
            "run-2": ("running", None),
            "run-3": ("done", "2026-12-18T00:00:00+00:00")}
    monkeypatch.setattr(intelligence.db, "read",
                        lambda sql, params=None: [rows[params[0]]])
    marked = []
    monkeypatch.setattr(intelligence, "finalize_run",
                        lambda rid: marked.append(rid) or True)
    assert intelligence.reconcile_runs(["run-1", "run-2", "run-3"]) == 1
    assert marked == ["run-1"]


def test_reconcile_undelivered_is_bounded_and_never_raises(monkeypatch):
    monkeypatch.setattr(intelligence.db, "read", lambda sql, params=None: [("run-9",)])
    marked = []
    monkeypatch.setattr(intelligence, "reconcile_runs",
                        lambda ids: marked.extend(ids) or len(ids))
    assert intelligence.reconcile_undelivered(limit=5) == 1
    assert marked == ["run-9"]

    def boom(sql, params=None):
        raise RuntimeError("no database")

    monkeypatch.setattr(intelligence.db, "read", boom)
    assert intelligence.reconcile_undelivered() == 0
