"""YouTube-first discovery: query families, dedupe, channels, provenance."""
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
    assert out["counts"] == {"queries": 3, "results": 3, "duplicates": 1, "failures": {}}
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
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda q, **k: asked.append(q) or [])
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "curated_for", lambda cats: [])
    monkeypatch.setattr(connectors, "github_issues_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "stackexchange_search", lambda *a, **k: [])
    topic = _topic("video editing", ["AI editing"])
    plan = intelligence.source_plan(topic)
    intelligence.collect_evidence(topic, plan)
    assert len(asked) >= 3, "a topic becomes several query families"
    assert len(set(asked)) == len(asked)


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
             published, 600, 1000, 10, 1, "long", ["challenge"], retrieved,
             "video editing", topic_id)]

    class Cur:
        def execute(self, sql, params):
            self.sql, self.params = sql, params

        def fetchall(self):
            return rows

    class Conn:
        def cursor(self):
            return contextlib.nullcontext(Cur())

    monkeypatch.setattr(cr.db, "session", lambda: contextlib.nullcontext(Conn()))
    monkeypatch.setattr(cr, "current_user", lambda req: {"id": "u"})
    monkeypatch.setattr(cr, "_own", lambda cid, user: cid)
    out = cr.channel_discovery(topic_id, object(), limit=10)
    assert out["count"] == 1
    assert out["videos"][0]["topic_name"] == "video editing"
    assert out["channels"][0]["channel_title"] == "Alpha"
    assert out["channels"][0]["families"] == ["challenge"]
