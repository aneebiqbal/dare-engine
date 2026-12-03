"""Reuse versus a new result, and archived concepts in duplicate detection.

Hermetic: no database, no network. Covers daily topic scans, Today's
opportunities, research-again dedupe, and the Research tab's outcome labels.
"""
import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence, opportunities, topic_discovery as td, ui_feeds  # noqa: E402


ARCHIVED = {
    "title": "Old headline the creator already archived",
    "status": "archived",
    "angle": "",
    "promise": "The fixed clip next to the muddy one.",
    "concept": {
        "premise": "One node clears muddy skin tones in a real Resolve grade.",
        "demonstration": "Apply one node to a muddy clip and show the before-and-after difference.",
        "visible_result": "The fixed clip next to the muddy one.",
        "audience_problem": "Editors whose footage looks muddy.",
    },
}

REWORD = {
    "title": "Clearing muddy skin tones with a single Resolve node today",
    "angle": "",
    "hook": "What changes when one node meets a muddy clip?",
    "promise": ARCHIVED["promise"],
    "why_now": "evergreen",
    "audience": "Editors whose footage looks muddy.",
    "concept": dict(ARCHIVED["concept"]),
    "sources": [],
    "evidence_refs": [{"id": "a1", "url": "https://y.test/muddy", "authority": "video"}],
}


def test_an_archived_concept_blocks_a_reworded_title():
    kept, rejected = intelligence.dedupe_concepts([REWORD], prior=[ARCHIVED])
    assert kept == []
    assert rejected[0]["gates"] == ["already_covered"]
    assert rejected[0]["similar_to"] == ARCHIVED["title"]


def test_existing_concepts_load_archived_rows(monkeypatch):
    from app import ideas

    seen = []

    def fake(**kwargs):
        seen.append(kwargs.get("status"))
        if kwargs.get("status") == "archived":
            return [ARCHIVED]
        return []

    monkeypatch.setattr(ideas, "list_ideas", fake)
    out = intelligence._existing_concepts({"id": "u"}, "c")
    assert "archived" in seen
    assert out[0]["status"] == "archived"
    assert out[0]["concept"]["premise"] == ARCHIVED["concept"]["premise"]
    kept, rejected = intelligence.dedupe_concepts([REWORD], prior=out)
    assert kept == [] and rejected[0]["gates"] == ["already_covered"]


def test_zero_new_ideas_is_not_a_completed_run():
    assert intelligence.discovery_run_status(ideas_count=0, failures=False) == \
        "partially_completed"
    assert intelligence.discovery_run_status(ideas_count=3, failures=False) == "done"
    assert intelligence.discovery_run_status(ideas_count=3, failures=True) == \
        "partially_completed"
    assert intelligence.no_new_reason_for(
        ideas_count=0, records=12, ai_fallback=False, generated=4, ideas_reused=2,
    ) == "already_covered"
    assert intelligence.no_new_reason_for(
        ideas_count=2, records=12, ai_fallback=False, generated=4,
    ) is None
    assert intelligence.classify_run_outcome(
        status="partially_completed", ideas_count=0, ready_scripts=0, ai_fallback=False,
        generated=4, no_new_reason="already_covered", records=12,
    ) == intelligence.OUTCOME_NO_QUALIFIED


def test_archived_card_is_not_recommended_and_a_blank_card_is_not_done():
    pack = opportunities.build_pack(
        [{"id": "i-a", "label": "Color Grade", "topic_id": "t-a"}],
        {"i-a": [{"title": "Why Your Colors Look Muddy.", "authority": "video",
                  "source_url": "https://y.test/muddy", "published_at": "2026-11-27",
                  "summary": "Muddy colours explained"}]},
        [], [])
    raw = {
        "interest": "a", "archetype": "PRACTICAL_SOLUTION",
        "title": REWORD["title"], "hook": REWORD["hook"],
        "premise": ARCHIVED["concept"]["premise"], "why_now": "evergreen",
        "why_care": "Editors whose footage looks muddy.",
        "why_keep_watching": "Each wrong guess is ruled out on screen.",
        "demonstration": ARCHIVED["concept"]["demonstration"],
        "payoff": ARCHIVED["promise"],
        "contribution": "Shows the exact node on a real clip.",
        "thumbnail": "Muddy frame split against a clean one.", "effort": "quick",
        "source_ids": ["a1"],
    }
    assessed = opportunities.assess([raw], pack, None, [ARCHIVED])
    assert assessed[0]["new_direction"] is False
    picked, dropped, reason = opportunities.select(assessed)
    assert picked == []
    assert any(d["dropped"].startswith("repeats") for d in dropped)
    state, _detail = opportunities.slate_outcome(0, 1, reason)
    assert state == "failed"
    assert opportunities.slate_outcome(5, 7, None)[0] == "done"

    blank = dict(raw, hook="no", why_now="  ")
    missing = opportunities.assess([blank], pack, None, [])
    assert missing[0]["verdict"] == "REJECT"
    assert "missing_central_question" in missing[0]["codes"]
    assert "missing_why_now" in missing[0]["codes"]

    buckets = ui_feeds.bucket_ideas([
        {"id": "live", "status": "candidate", "recommended": True, "script_state": "ready",
         "score": 4},
        {"id": "gone", "status": "archived", "recommended": True, "script_state": "ready",
         "score": 9},
    ])
    assert [i["id"] for i in buckets["recommended"]] == ["live"]
    assert all(i["id"] != "gone" for group in buckets.values() for i in group)


def _t(minutes: float) -> datetime.datetime:
    return datetime.datetime(2026, 12, 3, 12, 0, tzinfo=datetime.timezone.utc) + \
        datetime.timedelta(minutes=minutes)


def _run(rid, minutes, status="done", resumed_from=None, label="Gold", **kw):
    created = _t(minutes)
    return {
        "id": rid, "status": status, "stage": None, "detail": None, "mode": "daily",
        "created_at": created.isoformat(), "finished_at": kw.get("finished_at"),
        "error": None, "resumed_from": resumed_from, "interest_id": label, "label": label,
        "topic_name": label, "ideas": kw.get("ideas", 0), "evidence": None, "sources": None,
        "no_new": kw.get("no_new", False), "outcome": kw.get("outcome"),
        "evidence_reused": kw.get("evidence_reused", 0), "_created": created,
    }


def test_research_again_with_no_new_ideas_is_not_done():
    runs = [
        _run("again", 10, ideas=0, no_new=True, outcome="COMPLETE", resumed_from="first"),
        _run("first", 0, ideas=3, outcome="COMPLETE"),
    ]
    out = ui_feeds.group_investigations(runs, [])
    topic = out[0]["topics"][0]
    assert topic["run_id"] == "again"
    assert topic["ideas"] == 0
    assert topic["outcome"] == "NO_QUALIFIED_OPPORTUNITY"
    assert out[0]["state"] == "partial"


def test_reused_only_daily_report_is_not_a_new_completion():
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    empty = {"id": "d0", "state": "done", "stage": "finished", "trigger": "manual",
             "created_at": now, "finished_at": now, "error": None, "run_ids": [],
             "reused": 0, "picked": 0}
    reused = {**empty, "id": "d1", "picked": 4, "reused": 2}
    real = {**empty, "id": "d2", "picked": 5, "reused": 0, "run_ids": ["r1"]}
    assert ui_feeds.closed_daily_state(empty) == "partial"
    assert ui_feeds.closed_daily_state(reused) == "partial"
    assert ui_feeds.closed_daily_state(real) == "done"
    grouped = ui_feeds.group_investigations([], [empty, reused, real])
    by_id = {g["id"]: g["state"] for g in grouped}
    assert by_id["daily:d0"] == "partial"
    assert by_id["daily:d1"] == "partial"
    assert by_id["daily:d2"] == "done"
    done = ui_feeds._completions([], [], [empty, reused, real])
    daily = [c for c in done if c["kind"] == "daily"]
    assert [c["ref"] for c in daily] == ["d2"]


def test_completion_line_does_not_count_reused_ideas_as_new():
    now = datetime.datetime.now(datetime.timezone.utc)
    fresh = (now - datetime.timedelta(minutes=5)).isoformat()
    older = (now - datetime.timedelta(minutes=30)).isoformat()
    runs = [
        _run("new", 0, ideas=0, no_new=True, finished_at=fresh, label="Gold"),
        _run("old", 0, ideas=3, finished_at=older, label="Gold"),
    ]
    # Same interest, newest first, as the workspace query returns them.
    runs[0]["_created"] = now
    detail = ui_feeds.run_completion_detail(runs[0], passes=2, new_ideas=3)
    assert detail.startswith("No new qualified ideas")
    reused = _run("re", 0, ideas=2, evidence_reused=11, finished_at=fresh, label="Gold")
    assert "from reused evidence" in ui_feeds.run_completion_detail(reused, 1, 2)
    lines = ui_feeds._completions(runs, [], [])
    gold = next(c for c in lines if c["kind"] == "run")
    assert gold["detail"].startswith("No new qualified ideas")
    assert "3 idea" not in gold["detail"]


def test_empty_topic_scan_is_not_a_successful_day():
    now = datetime.datetime(2026, 12, 3, 12, tzinfo=datetime.timezone.utc)
    out = td.scan(
        td.channel_context({"niche": "open source"}, ["open source"]),
        tz=datetime.timezone.utc, now=now, deadline=2,
        lanes=[("none", "changelog", lambda: [])],
    )
    assert out["items"] == []
    assert out["status"] == "empty"
    archived_title = "ollama ships a local runner for open models"
    assert td.repeats_known(archived_title, {archived_title})
    assert td.repeats_known(
        "Ollama ships a local runner for open models this week",
        {archived_title},
    )
