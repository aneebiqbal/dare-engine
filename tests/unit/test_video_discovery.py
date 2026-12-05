"""YouTube-first discovery: query families, dedupe, channels, provenance."""
import datetime
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence, video_discovery  # noqa: E402


def _topic(name="video editing", keywords=None):
    return {"name": name, "keywords": keywords or []}


def _video(video_id, title, channel="Channel", channel_id="CH1", **extra):
    row = {
        "provider": "youtube", "method": "search.list",
        "source_url": f"https://www.youtube.com/watch?v={video_id}",
        "external_id": video_id, "title": title, "summary": None,
        "published_at": "2026-11-20T00:00:00+00:00",
        "fingerprint": f"fp:{video_id}",
        "channel_title": channel, "channel_id": channel_id, "thumbnail": None,
    }
    row.update(extra)
    return row


# --- query families ---------------------------------------------------------

def test_families_start_with_the_subject_and_are_distinct_and_bounded():
    families = video_discovery.query_families(_topic("video editing", ["AI editing"]))
    assert families[0]["family"] == "subject"
    assert families[0]["query"] == "video editing"
    queries = [f["query"] for f in families]
    assert len(queries) == len(set(q.lower() for q in queries)), "no repeated phrase"
    assert len(families) <= video_discovery.MAX_VIDEO_QUERIES
    # The angle families are different *angles*, not the same words.
    assert {"subject", "challenge", "transformation"} <= {f["family"] for f in families}


def test_a_one_word_topic_still_gets_distinct_angles():
    families = video_discovery.query_families(_topic("sourdough"))
    assert len(families) == video_discovery.MAX_VIDEO_QUERIES
    assert len({f["query"].lower() for f in families}) == len(families)


def test_the_limit_is_respected_and_never_zero():
    assert video_discovery.query_families(_topic(), limit=2).__len__() == 2
    assert len(video_discovery.query_families(_topic(), limit=0)) == 1


# --- format and channels ----------------------------------------------------

def test_format_comes_from_the_shorts_tag_or_duration_never_guessed():
    assert video_discovery.classify_format({"title": "Fast #shorts clip"}) == "shorts"
    assert video_discovery.classify_format({"duration_seconds": 45}) == "shorts"
    assert video_discovery.classify_format({"duration_seconds": 600}) == "long"
    assert video_discovery.classify_format({"title": "A normal video"}) == "unknown"


def test_channel_landscape_groups_and_ranks_by_video_count():
    videos = [
        _video("1", "a", channel="Alpha", channel_id="A"),
        _video("2", "b", channel="Alpha", channel_id="A"),
        _video("3", "c", channel="Beta", channel_id="B"),
    ]
    landscape = video_discovery.channel_landscape(videos)
    assert landscape[0]["channel_title"] == "Alpha" and landscape[0]["videos"] == 2
    assert {c["channel_title"] for c in landscape} == {"Alpha", "Beta"}


# --- discover ---------------------------------------------------------------

def test_discover_dedupes_by_video_id_and_merges_families(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)
    seen = []

    def search(query, **kwargs):
        seen.append(query)
        if query == "video editing challenge":
            return [_video("v1", "Challenge edit"), _video("v2", "Other")]
        if query == "video editing experiment":
            return [_video("v1", "Challenge edit", summary="seen again")]
        return []

    monkeypatch.setattr(connectors, "youtube_search", search)
    monkeypatch.setattr(connectors, "youtube_video_details", lambda *a, **k: {})
    out = video_discovery.discover(_topic(), families=[
        {"family": "challenge", "query": "video editing challenge", "intent": ""},
        {"family": "experiment", "query": "video editing experiment", "intent": ""},
        {"family": "workflow", "query": "video editing workflow", "intent": ""},
    ])
    assert out["skipped"] is None
    assert len(out["videos"]) == 2
    v1 = next(v for v in out["videos"] if v["video_id"] == "v1")
    assert v1["families"] == ["challenge", "experiment"], "both families kept"
    counts = out["counts"]
    assert (counts["queries"], counts["results"], counts["duplicates"],
            counts["unique"]) == (3, 3, 1, 2)
    assert counts["failures"] == {}
    assert len(counts["per_query"]) == 3
    assert out["channels"][0]["videos"] >= 1


def test_discover_reports_the_missing_key_instead_of_imitating_a_result(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason",
                        lambda *a, **k: "no YouTube Data API key configured")
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda *a, **k: pytest.fail("must not be asked"))
    out = video_discovery.discover(_topic())
    assert out["videos"] == [] and out["skipped"].startswith("no YouTube")


def test_one_failing_family_never_sinks_the_others(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)

    def search(query, **kwargs):
        if query == "video editing myth":
            raise OSError("connection reset")
        return [_video("v1", "A find")]

    monkeypatch.setattr(connectors, "youtube_search", search)
    monkeypatch.setattr(connectors, "youtube_video_details", lambda *a, **k: {})
    out = video_discovery.discover(_topic(), families=[
        {"family": "subject", "query": "video editing", "intent": ""},
        {"family": "myth", "query": "video editing myth", "intent": ""},
    ])
    assert [v["video_id"] for v in out["videos"]] == ["v1"]
    assert "myth" in out["counts"]["failures"]


def test_enrichment_adds_public_duration_and_statistics(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda *a, **k: [_video("v1", "A find")])
    monkeypatch.setattr(connectors, "youtube_video_details", lambda ids, **k: {
        "v1": {"duration_seconds": 42, "view_count": 1000, "like_count": 50,
               "comment_count": 3},
    })
    out = video_discovery.discover(_topic())
    video = out["videos"][0]
    assert video["duration_seconds"] == 42 and video["view_count"] == 1000
    assert video["format"] == "shorts"


# --- pipeline integration ---------------------------------------------------

def test_the_pipeline_asks_several_video_families_not_one_phrase(monkeypatch):
    asked = []
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)
    # The hermetic suite stubs every provider ledger read to None; the video
    # lane must be told the day is unspent or it honestly declines to search.
    monkeypatch.setattr(connectors, "youtube_units_today", lambda: 0)
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda q, **k: asked.append(q) or [])
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "curated_for", lambda cats: [])
    monkeypatch.setattr(connectors, "github_issues_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "stackexchange_search", lambda *a, **k: [])
    topic = _topic("video editing", ["AI editing"])
    plan = intelligence.source_plan(topic)
    _, counters = intelligence.collect_evidence(topic, plan)
    assert len(asked) >= 3, "a topic becomes several query families"
    assert len(set(asked)) == len(asked)
    # One adaptive lane, not one task per family, and the run keeps the metrics.
    assert counters["video_counts"]["queries"] == len(asked)
    assert counters["video_counts"]["units"] == 100 * len(asked)


def test_youtube_is_never_the_lane_skipped_for_sufficiency():
    assert "youtube" in intelligence._SUFFICIENCY_KEEP


# --- persistence ------------------------------------------------------------

class _Cur:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))

    rowcount = 1


def test_store_discovered_upserts_one_row_per_topic_video():
    cur = _Cur()
    videos = [_video("v1", "Title", channel="Alpha", channel_id="A",
                     families=["challenge"], format="unknown")]
    stored = video_discovery.store_discovered(
        cur, "11111111-1111-1111-1111-111111111111", videos, None)
    assert stored == 1
    sql, params = cur.calls[0]
    rows = json.loads(params[0])
    assert rows[0]["video_id"] == "v1" and rows[0]["families"] == ["challenge"]
    assert "ON CONFLICT (topic_id, video_id) DO UPDATE" in sql
    assert "discovered_videos" in sql


def test_store_discovered_ignores_rows_without_a_video_id():
    cur = _Cur()
    assert video_discovery.store_discovered(cur, "t", [{"title": "no id"}]) == 0
    assert cur.calls == []


# --- discovery API ----------------------------------------------------------

def test_the_discovery_endpoint_joins_topics_and_aggregates_channels(monkeypatch):
    import contextlib
    import datetime

    import app.channel_research as cr

    topic_id = "11111111-1111-1111-1111-111111111111"
    published = datetime.datetime(2026, 11, 20, tzinfo=datetime.timezone.utc)
    retrieved = datetime.datetime(2026, 12, 5, tzinfo=datetime.timezone.utc)
    rows = [("v1", "https://youtu.be/v1", "A edit", None, "Alpha", "A", None,
             published, 600, 1000, 10, 1, "long", ["challenge"], "evergreen",
             ["edit"], retrieved, "video editing", topic_id)]

    class Cur:
        def execute(self, sql, params):
            self.sql, self.params = sql, params

        def fetchall(self):
            return [] if "research_briefs" in self.sql else rows

    class Conn:
        def cursor(self):
            return contextlib.nullcontext(Cur())

    monkeypatch.setattr(cr.db, "session", lambda: contextlib.nullcontext(Conn()))
    monkeypatch.setattr(cr, "current_user", lambda req: {"id": "u"})
    monkeypatch.setattr(cr, "_own", lambda cid, user: cid)
    monkeypatch.setattr(cr.connectors, "youtube_units_today", lambda: 0)
    out = cr.channel_discovery(topic_id, object(), limit=10)
    assert out["count"] == 1
    assert out["videos"][0]["topic_name"] == "video editing"
    assert out["videos"][0]["strategy"] == "evergreen"
    assert out["videos"][0]["matched_terms"] == ["edit"]
    assert out["channels"][0]["channel_title"] == "Alpha"
    assert out["channels"][0]["families"] == ["challenge"]
    assert out["quota"]["allowed_queries"] == video_discovery.MAX_VIDEO_QUERIES


# --- strategies, quota and adaptive allocation (mandate §3/§4) ----------------

def test_each_strategy_has_its_own_order_and_window():
    assert video_discovery.STRATEGIES["evergreen"]["order"] == "viewCount"
    # No window: the canon is not hidden by a recency filter.
    assert video_discovery.STRATEGIES["evergreen"]["window_days"] is None
    assert video_discovery.STRATEGIES["recent"]["order"] == "date"
    assert video_discovery.STRATEGIES["recent"]["window_days"] <= 30
    assert video_discovery.STRATEGIES["relevance"]["order"] == "relevance"


def test_candidates_carry_a_strategy_and_stay_bounded():
    families = video_discovery.candidate_queries(_topic("video editing", ["AI editing"]))
    assert len(families) == video_discovery.MAX_CANDIDATE_QUERIES
    assert families[0]["family"] == "subject"
    assert families[0]["strategy"] == "evergreen"
    assert all(f["strategy"] in video_discovery.STRATEGIES for f in families)
    assert all(f["order"] for f in families)


def test_search_budget_reserves_units_for_interactive_requests():
    allowed, remaining = video_discovery.search_budget(0)
    assert allowed == video_discovery.MAX_VIDEO_QUERIES
    assert remaining == (video_discovery.DEFAULT_DAILY_SEARCH_UNITS
                         - video_discovery.RESERVED_SEARCH_UNITS)
    # A day already near the ceiling leaves nothing for autonomous work.
    assert video_discovery.search_budget(
        video_discovery.DEFAULT_DAILY_SEARCH_UNITS
        - video_discovery.RESERVED_SEARCH_UNITS)[0] == 0
    # An unreadable ledger is "no proven capacity", never a free day.
    assert video_discovery.search_budget(None) == (0, 0)


def test_allocate_prefers_the_strategy_that_is_producing_evidence():
    candidates = [
        {"family": "a", "strategy": "relevance", "query": "a"},
        {"family": "b", "strategy": "recent", "query": "b"},
        {"family": "c", "strategy": "evergreen", "query": "c"},
    ]
    ordered = video_discovery.allocate(candidates, 2, {"recent": 3})
    assert [c["family"] for c in ordered] == ["b", "a"]
    # No observations: the planned order stands.
    assert [c["family"] for c in video_discovery.allocate(candidates, 3)] == ["a", "b", "c"]


def test_discover_redirects_budget_when_a_family_returns_nothing(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)
    asked = []

    def search(query, **kwargs):
        asked.append(query)
        if query == "sourdough":
            return []                      # the subject angle found nothing
        return [_video("v1", "Sourdough attempt")]

    monkeypatch.setattr(connectors, "youtube_search", search)
    monkeypatch.setattr(connectors, "youtube_video_details", lambda *a, **k: {})
    out = video_discovery.discover(_topic("sourdough"), enrich=False)
    assert asked[0] == "sourdough"
    assert len(asked) >= 3, "the empty family's budget went to other angles"
    assert [v["video_id"] for v in out["videos"]] == ["v1"]
    assert out["counts"]["unique"] == 1


def test_per_query_metrics_report_yield_cost_and_gain(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda q, **k: [_video("v1", "Sourdough attempt")])
    monkeypatch.setattr(connectors, "youtube_video_details", lambda *a, **k: {})
    out = video_discovery.discover(_topic("sourdough"), families=[
        {"family": "subject", "query": "sourdough", "intent": "",
         "strategy": "evergreen", "order": "viewCount", "window_days": None},
    ])
    row = out["counts"]["per_query"][0]
    assert row["units"] == video_discovery.SEARCH_UNITS_PER_QUERY
    assert row["returned"] == 1 and row["unique"] == 1 and row["relevant"] == 1
    assert row["information_gain"] == 1
    assert row["latency_ms"] >= 0
    assert row["strategy"] == "evergreen"


def test_discover_declines_when_the_ledger_is_unreadable(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda *a, **k: pytest.fail("must not spend unproven quota"))
    out = video_discovery.discover(_topic("sourdough"), used_units=None)
    assert out["videos"] == []
    assert out["counts"]["budget"] == 0
    assert "no search budget" in out["counts"]["reason"]


def test_published_after_follows_the_strategy_window():
    assert video_discovery.published_after_for("evergreen") is None
    assert video_discovery.published_after_for("relevance") is None
    recent = video_discovery.published_after_for("recent")
    assert recent and recent < datetime.datetime.now(
        datetime.timezone.utc).isoformat()
    # An explicit window always wins.
    assert video_discovery.published_after_for("recent", published_after="X") == "X"


# --- the structured research brief (mandate §2) --------------------------------

def test_build_brief_reports_the_landscape_and_its_limitations():
    videos = [
        _video("v1", "Sourdough oven test", channel="Alpha", channel_id="A",
               format="long", families=["challenge"], strategy="recent"),
        _video("v2", "Sourdough oven test 2", channel="Alpha", channel_id="A",
               format="long", families=["challenge"], strategy="evergreen"),
        _video("v3", "Pasta oven test", channel="Beta", channel_id="B",
               format="shorts", families=["tools"], strategy="relevance"),
    ]
    counts = {
        "queries": 3, "units": 300, "strategies": {"recent": 1},
        "per_query": [{"family": "questions", "unique": 0},
                      {"family": "challenge", "unique": 2}],
    }
    brief = video_discovery.build_brief(
        _topic("sourdough"), videos, counts, evidence=[])
    assert brief["video_landscape"]["videos"] == 3
    assert brief["video_landscape"]["channels"] == 2
    assert brief["existing_formats"] == {"long": 2, "shorts": 1}
    assert brief["underexplored_questions"] == ["questions"]
    assert brief["repeated_premises"], "two alike titles are observed"
    assert brief["creative_opportunities"]
    assert any("no video was watched" in x
               for x in brief["evidence_limitations"])
    assert any("no audience-problem" in x
               for x in brief["evidence_limitations"])


def test_brief_roundtrip_through_a_cursor():
    class Cur:
        def __init__(self):
            self.calls = []
            self.row = None

        def execute(self, sql, params=()):
            self.calls.append((sql, params))
            if "SELECT" in sql:
                self.row = ({"video_landscape": {}}, {}, "2026-12-05T00:00:00+00:00")

        def fetchone(self):
            return self.row

    cur = Cur()
    video_discovery.store_brief(cur, "t", {"video_landscape": {"videos": 1}}, {"units": 100})
    sql, params = cur.calls[0]
    assert "ON CONFLICT (topic_id) DO UPDATE" in sql
    assert params[0] == "t"
    assert video_discovery.load_brief(cur, "t")["counts"] == {}


def test_a_rate_limited_answer_is_reported_not_counted_as_no_matches(monkeypatch):
    monkeypatch.setattr(connectors, "youtube_skip_reason", lambda *a, **k: None)
    monkeypatch.setattr(connectors, "youtube_search", lambda *a, **k: [])
    ticks = {"n": 0}

    def status(provider):
        ticks["n"] += 1
        return {"ok": False, "kind": "rate_limited", "detail": "http 429",
                "checked_at": f"t{ticks['n']}"}

    monkeypatch.setattr(connectors, "last_status", status)
    out = video_discovery.discover(_topic("sourdough"), families=[
        {"family": "subject", "query": "sourdough", "intent": "",
         "strategy": "evergreen", "order": "viewCount", "window_days": None},
    ])
    assert out["videos"] == []
    assert "rate_limited" in out["counts"]["failures"]["subject"]
    assert out["counts"]["per_query"][0]["error"]
    # The brief must say so rather than presenting an empty result as "no match".
    brief = video_discovery.build_brief(_topic("sourdough"), [], out["counts"], [])
    assert any("rate_limited" in line for line in brief["evidence_limitations"])


def test_load_videos_returns_the_last_discoveries():
    class Cur:
        def __init__(self):
            self.sql = self.params = None

        def execute(self, sql, params=()):
            self.sql, self.params = sql, params

        def fetchall(self):
            return [
                ("v2", "https://youtube.com/watch?v=v2", "Newer", None, "UC_two",
                 "Two", None, "2026-11-20T00:00:00+00:00", 120, 5, 1, 0, "long",
                 ["challenge"], "established", ["video"], "youtube",
                 "search.list", "2026-12-05T00:00:00+00:00"),
                ("v1", "https://youtube.com/watch?v=v1", "Older", None, None,
                 None, None, None, None, None, None, None, None, None, None,
                 None, None, None, None),
            ]

    cur = Cur()
    rows = video_discovery.load_videos(cur, "t")
    assert [r["video_id"] for r in rows] == ["v2", "v1"]
    assert rows[0]["channel_id"] == "UC_two" and rows[0]["format"] == "long"
    assert "discovered_videos" in cur.sql and "ORDER BY" in cur.sql
    assert cur.params == ("t", 40)


def test_load_videos_never_queries_without_a_topic():
    class Cur:
        def execute(self, *a, **k):
            raise AssertionError("must not query without a topic")

    assert video_discovery.load_videos(Cur(), None) == []
