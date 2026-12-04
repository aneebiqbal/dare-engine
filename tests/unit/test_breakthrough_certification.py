"""Hermetic certification of the empty-success and research-again failure modes.

No network, no database, no model. Topic names from the mandate are labels
and steer fixtures only; nothing here invents a live retrieval result.
"""
import datetime
import inspect
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, creative, ideas, intelligence, ui_feeds  # noqa: E402


def _function_source(name: str) -> str:
    """Read one top-level function from disk.

    ``inspect.getsource`` follows the line numbers captured at import, which
    drift while the engine file is open in another edit. The file on disk is
    the contract this certification checks.
    """
    text = (ROOT / "api/app/intelligence.py").read_text()
    start = text.index(f"\ndef {name}")
    nxt = text.find("\ndef ", start + 1)
    return text[start:nxt if nxt != -1 else None]

# Mandate labels. Packaging names must narrow; the others are specific premises.
NAMED_TOPICS = (
    "Node.js release",
    "GitHub command palette",
    "Scheduled security releases",
    "AI tools explained",
    "Broad technology discovery",
)
BROAD_TOPICS = ("AI tools explained", "Broad technology discovery")
SPECIFIC_TOPICS = tuple(name for name in NAMED_TOPICS if name not in BROAD_TOPICS)

_SUCCESS = {intelligence.OUTCOME_COMPLETE}


def _topic(name, categories=("technology",), keywords=()):
    return {"name": name, "categories": list(categories),
            "keywords": list(keywords), "region": None, "language": None}


def _record(provider, url, title, summary="", published="2026-11-28T00:00:00+00:00"):
    return connectors._record(provider, "test", url, title, summary=summary,
                              published_at=published)


def _t(minutes: float) -> datetime.datetime:
    return datetime.datetime(2026, 12, 4, 12, 0, tzinfo=datetime.timezone.utc) + \
        datetime.timedelta(minutes=minutes)


def _run(rid, minutes, status="done", label="Node.js release", **kw):
    created = _t(minutes)
    return {
        "id": rid, "status": status, "stage": None, "detail": None, "mode": "daily",
        "created_at": created.isoformat(), "finished_at": created.isoformat(),
        "error": None, "resumed_from": None, "interest_id": kw.get("interest_id", rid),
        "label": label, "topic_name": label, "ideas": kw.get("ideas", 0),
        "evidence": kw.get("evidence", 4), "sources": None,
        "no_new": kw.get("no_new", False), "outcome": kw.get("outcome"),
        "evidence_reused": kw.get("evidence_reused", 0),
        "_created": created,
    }


def _daily(report_id, run_ids, state="done", picked=0, trigger="manual"):
    return {
        "id": report_id, "state": state, "stage": "finished", "trigger": trigger,
        "created_at": _t(0).isoformat(), "finished_at": _t(30).isoformat(),
        "error": None, "run_ids": list(run_ids), "reused": 0, "picked": picked,
    }


def _filmable(title, *, sources, video_only=False):
    """A specific, filmable concept. ``video_only`` cites a video while news exists."""
    return {
        "title": title,
        "angle": "Open one screen and show the single control that changed",
        "audience": "developers who ship on a schedule",
        "why_now": "The control is already in the current release notes.",
        "hook": "One shortcut replaced a menu that used to take six clicks.",
        "promise": "You can open the same screen and repeat the check.",
        "sources": sources,
        "evidence_refs": [{
            "id": "e1", "title": "Command palette changelog",
            "authority": "video" if video_only else "official",
            "url": sources[0], "summary": "",
        }],
        "concept": {
            "audience_problem": "The old jump menu hid the command people needed.",
            "premise": "The command palette replaced that menu with one shortcut.",
            "demonstration": "Open the palette on screen and jump to one file.",
            "visible_result": "The file opens from the palette, on camera.",
            "viewer_transformation": "Can reach the same file without the old menu.",
            "unique_contribution": "Shows the shortcut against the changelog, not a tour.",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
    }


# --- 1. zero ideas never look like unqualified COMPLETE / success ------------

def test_zero_ideas_never_classify_as_complete():
    for name in NAMED_TOPICS:
        for status in ("done", "completed", "partially_completed"):
            outcome = intelligence.classify_run_outcome(
                status=status, ideas_count=0, ready_scripts=3,
                ai_fallback=False, generated=4, no_new_reason=None,
                rescued=0, records=12,
            )
            assert outcome not in _SUCCESS, name
            assert outcome == intelligence.OUTCOME_NO_QUALIFIED
            assert outcome in intelligence.OUTCOMES
    # The finish path's empty-run status, when the engine defines it. A saved
    # idea can still be done; zero ideas, or a repeated archived concept, cannot.
    status_of = getattr(intelligence, "discovery_run_status", None)
    reason_for = getattr(intelligence, "no_new_reason_for", None)
    if status_of is None and reason_for is None:
        return
    assert status_of is not None and reason_for is not None
    assert status_of(ideas_count=0, failures=False) != "done"
    assert status_of(ideas_count=0, failures=True) == "partially_completed"
    assert status_of(ideas_count=2, failures=False) == "done"
    assert "discovery_run_status(" in _function_source("execute_topic_run")
    assert reason_for(
        ideas_count=0, records=6, ai_fallback=False, generated=2, ideas_reused=1,
    ) == "already_covered"
    assert reason_for(
        ideas_count=1, records=6, ai_fallback=False, generated=2, ideas_reused=1,
    ) is None


def test_completed_topic_with_zero_ideas_is_attention_not_success():
    """A finished topic line that saved nothing is partial, even if a stored
    outcome still says COMPLETE and the run forgot ``no_new``."""
    run = _run(
        "sec", 0, status="done", label="Scheduled security releases",
        ideas=0, outcome="COMPLETE", no_new=False,
    )
    group = ui_feeds.group_investigations([run], [])[0]
    assert group["kind"] == "single"
    assert group["state"] == "partial"
    assert group["counts"]["ideas"] == 0
    topic = group["topics"][0]
    assert topic["label"] == "Scheduled security releases"
    assert topic["outcome"] == intelligence.OUTCOME_NO_QUALIFIED
    assert topic["outcome"] not in _SUCCESS
    assert topic["no_new"] is True
    tab = (ROOT / "web/components/channel-research-tab.tsx").read_text()
    assert 'partial: { label: "Needs attention"' in tab
    assert 'done: { label: "Done", tone: "success" }' in tab
    # Topic rows must not keep a green Done badge when the run saved nothing.
    assert "emptyFinished" in tab
    assert 'emptyFinished ? "needs"' in tab
    overview = (ROOT / "web/components/channel-overview.tsx").read_text()
    assert 'status === "partially_completed"' in overview
    assert 'return "needs"' in overview


def test_a_topic_that_saved_ideas_can_still_be_done():
    run = _run("node", 0, label="Node.js release", ideas=2, outcome="COMPLETE")
    group = ui_feeds.group_investigations([run], [])[0]
    assert group["state"] == "done"
    assert group["topics"][0]["outcome"] == "COMPLETE"
    assert group["counts"]["ideas"] == 2


# --- 2. daily discovery Done + zero new ideas → partial / attention ----------

def test_daily_discovery_done_with_zero_new_ideas_needs_attention():
    runs = [
        _run("n1", 0, label="Node.js release", ideas=0, no_new=True,
             outcome="NO_QUALIFIED_OPPORTUNITY"),
        _run("g1", 0.2, label="GitHub command palette", ideas=0, no_new=True,
             outcome="NO_QUALIFIED_OPPORTUNITY"),
        _run("s1", 0.4, label="Scheduled security releases", ideas=0,
             outcome="COMPLETE", no_new=False),
    ]
    daily = [_daily("d-zero", ["n1", "g1", "s1"], state="done", picked=0)]
    group = next(g for g in ui_feeds.group_investigations(runs, daily)
                 if g["kind"] == "daily")
    assert group["label"].startswith("Daily discovery")
    assert group["daily_state"] == "done"
    assert group["state"] == "partial"
    assert group["counts"]["ideas"] == 0
    assert group["picked"] == 0
    assert {t["label"] for t in group["topics"]} == {
        "Node.js release", "GitHub command palette", "Scheduled security releases",
    }
    assert all(t["outcome"] not in _SUCCESS for t in group["topics"])
    assert all(t["ideas"] == 0 and t["no_new"] for t in group["topics"])


def test_daily_report_done_with_nothing_picked_is_attention_without_runs():
    daily = [_daily("d-empty", [], state="done", picked=0)]
    group = ui_feeds.group_investigations([], daily)[0]
    assert group["kind"] == "daily" and group["topics"] == []
    assert group["state"] == "partial"
    assert group["counts"]["ideas"] == 0


def test_daily_discovery_done_with_new_ideas_stays_done():
    runs = [_run("n1", 0, label="Node.js release", ideas=3, outcome="COMPLETE",
                 no_new=False)]
    daily = [_daily("d-ok", ["n1"], state="done", picked=3)]
    group = next(g for g in ui_feeds.group_investigations(runs, daily)
                 if g["id"] == "daily:d-ok")
    assert group["state"] == "done"
    assert group["counts"]["ideas"] == 3


# --- 3. evidence_reused is surfaced on counters and the workspace feed -------

def test_evidence_reused_reaches_topic_lines_and_the_feed_query():
    reused = _run("ai", 0, label="AI tools explained", ideas=1, evidence_reused=14)
    fresh = _run("node", 1, label="Node.js release", ideas=1)
    groups = {g["topics"][0]["label"]: g for g in ui_feeds.group_investigations(
        [reused, fresh], [])}
    assert groups["AI tools explained"]["topics"][0]["evidence_reused"] == 14
    assert groups["Node.js release"]["topics"][0]["evidence_reused"] == 0

    feed = inspect.getsource(ui_feeds._channel_runs)
    assert "counters->>'evidence_reused'" in feed
    assert '"evidence_reused"' in feed
    engine = _function_source("execute_topic_run")
    assert 'counters["evidence_reused"] = len(records)' in engine
    assert 'counters["evidence_reused_days"] = EVIDENCE_REUSE_DAYS' in engine
    assert intelligence.followup_skip_reason({"evidence_reused": 14})
    tab = (ROOT / "web/components/channel-research-tab.tsx").read_text()
    assert "evidence_reused" in tab
    assert 'emptyFinished ? "needs"' in tab
    assert "Reused evidence" in tab
    alone = ui_feeds.group_investigations([reused], [])[0]
    assert alone["state"] == "partial"
    assert alone["topics"][0]["ideas"] == 1
    types = (ROOT / "web/lib/workspace-api.ts").read_text()
    assert "evidence_reused?: number" in types


# --- 4. soft-gated rescue is exploratory or partial, never empty success -----

def test_rescued_concepts_classify_as_exploratory_or_partial():
    exploratory = intelligence.classify_run_outcome(
        status="done", ideas_count=2, ready_scripts=0, ai_fallback=False,
        generated=2, no_new_reason=None, rescued=2, records=8,
    )
    partial = intelligence.classify_run_outcome(
        status="done", ideas_count=2, ready_scripts=1, ai_fallback=False,
        generated=2, no_new_reason=None, rescued=1, records=8,
    )
    assert exploratory == intelligence.OUTCOME_EXPLORATORY
    assert partial == intelligence.OUTCOME_PARTIAL
    assert intelligence.OUTCOME_COMPLETE not in (exploratory, partial)
    # Rescue that never became a saved idea is still not a silent success.
    empty = intelligence.classify_run_outcome(
        status="done", ideas_count=0, ready_scripts=0, ai_fallback=False,
        generated=2, no_new_reason="nothing_qualified", rescued=1, records=8,
    )
    assert empty == intelligence.OUTCOME_NO_QUALIFIED


def test_soft_gated_ideation_is_not_an_empty_success(monkeypatch):
    video = _record("youtube", "https://www.youtube.com/watch?v=palette",
                    "GitHub command palette replaces the jump menu")
    official = _record("rss", "https://github.blog/changelog/command-palette",
                       "GitHub command palette changelog")
    soft = _filmable(
        "The Shortcut That Replaced GitHub's Jump Menu",
        sources=[video["source_url"]], video_only=True,
    )

    def fake_generate(*_a, **_k):
        return [dict(soft)], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic("GitHub command palette"),
        [video, official], record_rules=False,
    )
    assert out["candidates"], "a filmable soft-gated concept must not vanish"
    assert out["stats"]["rescued"] >= 1
    assert out["candidates"][0]["rescued"] is True
    assert out["fallback"] is False
    outcome = intelligence.classify_run_outcome(
        status="done",
        ideas_count=len(out["candidates"]),
        ready_scripts=0,
        ai_fallback=False,
        generated=out["stats"]["generated"],
        no_new_reason=None,
        rescued=out["stats"]["rescued"],
        records=2,
    )
    assert outcome in (intelligence.OUTCOME_EXPLORATORY, intelligence.OUTCOME_PARTIAL)
    assert outcome != intelligence.OUTCOME_COMPLETE


# --- 5. broad-topic narrowing and the one recovery steer ---------------------

def test_named_topics_narrow_only_when_the_label_is_packaging():
    for name in BROAD_TOPICS:
        steer = intelligence.narrow_topic_steer(name)
        assert steer and name in steer
        assert "packaging, not a video" in steer
        built = intelligence.build_steer([], [], None, topic_name=name)
        assert built["broad_topic"] is True
        prompt = intelligence.steer_prompt(built)
        assert "packaging, not a video" in prompt
        forced = intelligence._with_broad_topic_steer(None, _topic(name))
        assert forced["broad_topic"] is True
        assert any("packaging, not a video" in item for item in forced["live_instructions"])
    for name in SPECIFIC_TOPICS:
        assert intelligence.narrow_topic_steer(name) is None
        built = intelligence.build_steer([], [], None, topic_name=name)
        assert built["broad_topic"] is False
        assert "packaging, not a video" not in intelligence.steer_prompt(built)


def test_recovery_steer_names_the_topic_and_does_not_invent_a_result():
    for name in NAMED_TOPICS:
        text = creative.failure_recovery_prompt(name)
        assert name in text
        lowered = text.lower()
        assert "refine" in lowered and "adjacent" in lowered
        assert "never invent" in lowered
        wrapped = intelligence.steer_prompt({"failure_recovery": text, "wanted": 2})
        assert name in wrapped
        assert "failure_recovery" not in intelligence.steer_prompt({"wanted": 2})


def test_broad_topic_with_nothing_filmable_spends_one_recovery_and_stops(monkeypatch):
    prompts = []

    def fake_generate(*_a, steer=None, **_k):
        prompts.append(intelligence.steer_prompt(steer))
        return [], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    out = intelligence.ideate(
        {"id": "u"}, _topic("Broad technology discovery"),
        [_record("rss", "https://example.com/release-notes",
                 "Release notes for a specific developer tool")],
        record_rules=False,
    )
    assert len(prompts) == 2
    assert len(prompts) <= intelligence.MAX_IDEATION_ROUNDS
    assert "packaging, not a video" in prompts[0]
    assert "Broad technology discovery" in prompts[1]
    assert "adjacent" in prompts[1].lower()
    assert out["candidates"] == []
    assert out["stats"]["recovery_rounds"] == 1
    assert out["stats"]["rescued"] == 0
    outcome = intelligence.classify_run_outcome(
        status="done", ideas_count=0, ready_scripts=0, ai_fallback=False,
        generated=0, no_new_reason="nothing_qualified",
        rescued=0, records=1,
    )
    assert outcome == intelligence.OUTCOME_NO_QUALIFIED


# --- 6. Research Again prior includes archived ideas -------------------------

def test_existing_concepts_include_archived_for_duplicate_detection(monkeypatch):
    archived = {
        "title": "The Shortcut That Replaced GitHub's Jump Menu",
        "angle": "Open the command palette and jump to one file",
        "status": "archived",
        "promise": "The file opens from the palette, on camera.",
        "sources": ["https://github.blog/changelog/command-palette"],
        "concept": {
            "premise": "The command palette replaced the old jump menu.",
            "demonstration": "Open the palette on screen and jump to one file.",
            "other": "drop",
        },
    }
    calls = []

    def fake_list(**kwargs):
        calls.append(kwargs.get("status"))
        if kwargs.get("status") == "archived":
            return [archived]
        return []

    monkeypatch.setattr(ideas, "list_ideas", fake_list)
    prior = intelligence._existing_concepts({"id": "u"}, "channel-github")
    assert None in calls and "rejected" in calls and "archived" in calls
    assert len(prior) == 1
    assert prior[0]["status"] == "archived"
    assert prior[0]["title"] == archived["title"]
    assert prior[0]["concept"]["premise"] == archived["concept"]["premise"]
    assert "other" not in prior[0]["concept"]
    assert prior[0]["sources"] == archived["sources"]

    kept, dropped = intelligence.drop_covered(
        [{"title": archived["title"]}], [p["title"] for p in prior])
    assert kept == [] and dropped == 1

    again = creative.research_again_steer(
        prior, [], [], topic="GitHub command palette")
    assert any(archived["title"] in item["title"] for item in again["avoid"])
    assert archived["title"][:40] in again["prompt"]

    body = _function_source("execute_topic_run")
    assert "submit(_existing_concepts" in body
