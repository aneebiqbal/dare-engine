"""Audience-problem discovery and competitor coverage gaps.

Network is mocked; every lane is checked for its bounds (rate limit, cache,
cooldown), its labels and that it never invents engagement or keeps authors.
"""
import io
import json
import pathlib
import sys
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import connectors, demand, gaps, keys  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_github(monkeypatch):
    connectors._github_cache.clear()
    monkeypatch.setattr(connectors, "_github_blocked_until", 0.0)
    monkeypatch.setattr(connectors, "_github_last_call", 0.0)
    yield
    connectors._github_cache.clear()


def _issue(i, title, reactions=3, comments=2):
    return {"id": i, "html_url": f"https://github.com/o/r/issues/{i}", "title": title,
            "body": "Steps to reproduce:\n1. export\n2. crash", "created_at": "2026-11-20T10:00:00Z",
            "comments": comments, "reactions": {"total_count": reactions}, "state": "open",
            "repository_url": "https://api.github.com/repos/o/r"}


# --- GitHub issues -----------------------------------------------------------------------

def test_github_search_is_keyless_labelled_and_cached(monkeypatch):
    calls = []

    def fetch(url, headers=None, timeout=None):
        calls.append((url, headers))
        return json.dumps({"items": [
            _issue(1, "Render crashes on export with NVENC"),
            {**_issue(2, "Add AV1 export"), "pull_request": {"url": "x"}},  # a PR: skipped
        ]}).encode()

    monkeypatch.setattr(connectors, "_fetch", fetch)
    monkeypatch.setattr(connectors.time, "sleep", lambda s: None)
    first = connectors.github_issues_search("Shotcut export", timeout=5)
    url, headers = calls[0]
    assert url.startswith("https://api.github.com/search/issues?")
    assert "in%3Atitle" in url and "is%3Aissue" in url and "sort=reactions" in url
    assert not any(h.lower() == "authorization" for h in headers)  # no key, ever
    assert len(first) == 1 and first[0]["provider"] == "github_issues"
    assert first[0]["reactions"] == 3 and first[0]["comments"] == 2
    assert connectors.authority_class("github_issues", first[0]["source_url"]) == "social"
    second = connectors.github_issues_search("Shotcut export", timeout=5)
    assert len(calls) == 1  # cached
    assert second[0]["reused"] is True
    assert second[0]["retrieved_at"] == first[0]["retrieved_at"]  # original time


def test_github_waits_its_turn_and_cools_down_after_a_rate_limit(monkeypatch):
    slept = []
    monkeypatch.setattr(connectors.time, "sleep", lambda s: slept.append(s))
    answers = [json.dumps({"items": []}).encode()]

    def fetch(url, headers=None, timeout=None):
        if answers:
            return answers.pop()
        raise urllib.error.HTTPError(url, 403, "rate limited",
                                     {"X-RateLimit-Reset": "0"}, io.BytesIO(b"{}"))

    monkeypatch.setattr(connectors, "_fetch", fetch)
    connectors.github_issues_search("obs studio audio")
    with pytest.raises(connectors.RateLimited):
        connectors.github_issues_search("obs studio crash")
    assert slept and slept[0] > 0  # second request waited for the interval
    monkeypatch.setattr(connectors, "_fetch", lambda *a, **k: pytest.fail("cooling down"))
    with pytest.raises(connectors.RateLimited, match="cooling down"):
        connectors.github_issues_search("obs studio crash again")


def test_software_topics_are_recognised():
    assert connectors.is_software_topic("DaVinci Resolve")
    assert connectors.is_software_topic("Home lab and self-hosting")
    assert connectors.is_software_topic("AI agents and automation")
    assert not connectors.is_software_topic("Sustainable living")
    assert not connectors.is_software_topic("Personal routines")


# --- YouTube comments -----------------------------------------------------------------------

def _thread(cid, text, likes=4):
    return {"id": cid, "snippet": {"topLevelComment": {"snippet": {
        "textDisplay": text, "likeCount": likes, "publishedAt": "2026-11-30T00:00:00Z",
        "authorDisplayName": "Some Person", "authorChannelId": {"value": "UCx"}}}}}


def test_comment_questions_keep_the_question_not_the_person(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "k" if name == "youtube" else "")
    spent = []
    monkeypatch.setattr(connectors, "record_youtube_units", lambda u: spent.append(u))
    monkeypatch.setattr(connectors, "_fetch", lambda url, headers=None, timeout=None: json.dumps({
        "items": [_thread("c1", "How do I fix audio drift after export?"),
                  _thread("c2", "Great video!"),
                  _thread("c3", "what settings did you use for the color grade")]}).encode())
    out = connectors.youtube_comment_questions("abcDEF12345")
    assert [r["title"] for r in out] == ["How do I fix audio drift after export?",
                                        "what settings did you use for the color grade"]
    assert spent == [1]
    flat = json.dumps(out)
    assert "Some Person" not in flat and "UCx" not in flat
    assert out[0]["provider"] == "youtube_comments" and out[0]["likes"] == 4


def test_disabled_comments_are_not_reported_as_a_bad_key(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "k" if name == "youtube" else "")
    body = json.dumps({"error": {"code": 403, "errors": [{"reason": "commentsDisabled"}]}})

    def fetch(url, headers=None, timeout=None):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, io.BytesIO(body.encode()))

    monkeypatch.setattr(connectors, "_fetch", fetch)
    connectors.LAST_STATUS.pop("youtube", None)
    assert connectors.youtube_comment_questions("abcDEF12345") == []
    assert "youtube" not in connectors.LAST_STATUS


# --- demand relevance and discovery ----------------------------------------------------------

def _rec(provider, title, url, **extra):
    r = connectors._record(provider, "search", url, title, external_id=extra.pop("vid", None))
    r.update(extra)
    return r


def test_a_question_about_something_else_is_not_demand_for_the_topic():
    topic = {"name": "DaVinci Resolve"}
    records = [
        _rec("youtube", "Why does DaVinci Resolve crash on export?", "https://y.test/1"),
        # Real result of the old "{topic} problem" query (2026-12-03): a song.
        _rec("youtube", "Ariana Grande - Problem ft. Iggy Azalea", "https://y.test/2"),
        _rec("youtube", "How do I learn Python?", "https://y.test/3"),
    ]
    signals = demand.extract(records, topic)
    assert [s["subject"] for s in signals] == ["Why does DaVinci Resolve crash on export?"]
    assert signals[0]["evidence"]["retrieved_at"] == records[0]["retrieved_at"]
    assert signals[0]["evidence"]["source_label"] == "YouTube title"
    assert "{topic} problem" not in demand.QUESTION_QUERIES
    # Without a topic the classifier behaves as before (the song is no question).
    assert len(demand.extract(records)) == 2


def test_discover_runs_the_free_lanes_and_labels_the_skipped_ones(monkeypatch):
    monkeypatch.setattr(keys, "resolve_many",
                        lambda names: {"youtube": "k", "reddit_client": "", "reddit_secret": "",
                                       "brave": ""})
    monkeypatch.setattr(connectors, "youtube_available", lambda key=None: True)
    monkeypatch.setattr(connectors, "youtube_comment_questions", lambda vid, **k: [
        _rec("youtube_comments", f"How do I stop DaVinci Resolve stuttering on {vid}?",
             f"https://y.test/{vid}?lc=1", likes=7)])
    monkeypatch.setattr(connectors, "github_issues_search", lambda q, **k: [
        _rec("github_issues", "DaVinci Resolve plugin crashes on export", "https://github.com/a/b/issues/1",
             reactions=12, comments=5)])
    monkeypatch.setattr(connectors, "reddit_search", lambda *a, **k: pytest.fail("no key"))
    monkeypatch.setattr(connectors, "quora_discovery", lambda *a, **k: pytest.fail("no key"))
    records = [_rec("youtube", "DaVinci Resolve 21 Beginners Tutorial", "https://y.test/v1",
                    vid="vid1", views=900),
               _rec("youtube", "How do I color grade in DaVinci Resolve?", "https://y.test/v2",
                    vid="vid2", views=100)]
    out = demand.discover({"name": "DaVinci Resolve"}, records, budget_seconds=5)
    by_source = {s["source"]: s for s in out["sources"]}
    assert by_source["youtube_comments"]["outcome"] == "ok"
    assert by_source["github_issues"]["outcome"] == "ok"
    assert by_source["reddit"]["outcome"] == "skipped"
    assert "Brave" in by_source["quora_indexed"]["detail"]
    assert by_source["quora_indexed"]["label"].startswith("Quora (indexed via Brave")
    providers = {s["provider"] for s in out["signals"]}
    assert providers == {"youtube", "youtube_comments", "github_issues"}
    gh = next(s for s in out["signals"] if s["provider"] == "github_issues")
    assert gh["classification"] == "INDIRECT_DEMAND_SIGNAL"
    assert gh["evidence"]["reactions"] == 12 and "views" not in gh["evidence"]


def test_discover_does_not_ask_github_for_a_non_software_topic(monkeypatch):
    monkeypatch.setattr(keys, "resolve_many", lambda names: {})
    monkeypatch.setattr(connectors, "github_issues_search",
                        lambda *a, **k: pytest.fail("not a software topic"))
    out = demand.discover({"name": "Sustainable living"}, [], budget_seconds=1)
    assert {s["source"]: s["outcome"] for s in out["sources"]}["github_issues"] == "skipped"


# --- competitor coverage -> gaps -------------------------------------------------------------

def test_coverage_gaps_are_questions_no_top_video_names():
    topic = {"name": "DaVinci Resolve"}
    videos = [
        _rec("youtube", "DaVinci Resolve color grading for beginners", "https://y.test/a",
             channel="A"),
        _rec("youtube", "Color grading in DaVinci Resolve: node tree", "https://y.test/b",
             channel="B"),
        _rec("youtube", "DaVinci Resolve 21 Beginners Tutorial", "https://y.test/c",
             channel="C"),
    ]
    asked = [
        _rec("youtube_comments", "How do I fix audio sync drift after export?",
             "https://y.test/a?lc=1"),
        _rec("reddit", "Why does my audio drift out of sync in DaVinci Resolve?",
             "https://reddit.test/1"),
        _rec("youtube", "How do I start color grading in DaVinci Resolve?", "https://y.test/q"),
    ]
    signals = demand.extract(asked)
    out = gaps.coverage_gaps(topic, videos + asked[2:], signals)
    assert out["videos_considered"] == 4
    assert any(c["angle"] == "color grading" for c in out["covered"])
    assert len(out["gaps"]) == 1
    gap = out["gaps"][0]
    assert "audio" in gap["question"].lower() and gap["asked"] == 2
    assert gap["classification"] == "COVERAGE_GAP" and set(gap["sources"]) == {
        "reddit", "youtube_comments"}
    assert "title" in gap["label"] and out["method"].startswith("title-level")
