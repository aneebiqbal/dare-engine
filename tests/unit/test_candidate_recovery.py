"""Stored concepts reach the creator: validated one by one, never regenerated."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import candidate_recovery as rec  # noqa: E402


def _seed(cur, run_status: str = "running", with_channel: bool = True) -> dict:
    """One stored concept with its topic, run and (optionally) owner."""
    user, profile = str(uuid.uuid4()), str(uuid.uuid4())
    channel = str(uuid.uuid4()) if with_channel else None
    topic, run = str(uuid.uuid4()), str(uuid.uuid4())
    cur.execute("INSERT INTO users (id) VALUES (%s)", (user,))
    cur.execute("INSERT INTO creator_profiles (id,user_id) VALUES (%s,%s)", (profile, user))
    if channel:
        cur.execute("INSERT INTO creator_channels (id,profile_id,channel_ref) "
                    "VALUES (%s,%s,'seed')", (channel, profile))
    cur.execute("INSERT INTO topics (id,slug,name,channel_id) VALUES (%s,%s,'Seed topic',%s)",
                (topic, "t-" + topic[:8], channel))
    cur.execute("INSERT INTO research_runs (id,status,topic_id) VALUES (%s,%s,%s)",
                (run, run_status, topic))
    cur.execute("INSERT INTO creative_candidates (topic_id,run_id,stage,fingerprint,title,raw) "
                "VALUES (%s,%s,'concept',%s,%s,%s)",
                (topic, run, uuid.uuid4().hex,
                 "A real video idea title about bread",
                 json.dumps({"concept": {"premise": "x" * 60}, "sources": []})))
    return {"user": user, "profile": profile, "channel": channel,
            "topic": topic, "run": run}


def _cleanup(cur, seed: dict) -> None:
    cur.execute("DELETE FROM creative_candidates WHERE topic_id=%s", (seed["topic"],))
    cur.execute("DELETE FROM research_runs WHERE id=%s", (seed["run"],))
    cur.execute("DELETE FROM topics WHERE id=%s", (seed["topic"],))
    if seed["channel"]:
        cur.execute("DELETE FROM creator_channels WHERE id=%s", (seed["channel"],))
    cur.execute("DELETE FROM creator_profiles WHERE id=%s", (seed["profile"],))
    cur.execute("DELETE FROM users WHERE id=%s", (seed["user"],))


@pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                    reason="needs the isolated database")
def test_auto_recovery_never_adds_to_a_finished_run():
    """A run the creator has already seen as finished must not keep producing.

    The background sweep used to read every stored concept, including one whose
    run was `done`, so new ideas appeared long after the mission was presented
    as complete (15 such concepts on 2026-12-07).
    """
    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            seed = _seed(cur, run_status="done")
            conn.commit()
    try:
        auto = rec.recover(topic_id=seed["topic"], auto=True)
        assert auto["examined"] == 0 and auto["created"] == 0
        # The creator asking is still honoured.
        asked = rec.recover(topic_id=seed["topic"])
        assert asked["created"] == 1
        assert rec.pending_for_run(seed["run"]) == 0
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM video_ideas WHERE topic_id=%s", (seed["topic"],))
                _cleanup(cur, seed)
                conn.commit()


@pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                    reason="needs the isolated database")
def test_pending_counts_only_counts_what_can_reach_a_creator():
    """A concept whose topic has no channel can never be delivered, so it must
    not sit in the "waiting" number forever."""
    from app import db

    before = rec.pending_counts()["waiting"]
    with db.session() as conn:
        with conn.cursor() as cur:
            orphan = _seed(cur, with_channel=False)
            deliverable = _seed(cur, with_channel=True)
            conn.commit()
    try:
        # The orphan's topic has no channel: it is not waiting, it is stuck.
        assert rec.pending_counts()["waiting"] == before + 1
        assert rec.pending_counts(channel_id=deliverable["channel"])["waiting"] == 1
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                _cleanup(cur, deliverable)
                _cleanup(cur, orphan)
                conn.commit()


ROW = {
    "id": "c1", "topic_id": "t1", "run_id": "r1", "stage": "concept",
    "title": "Why your bread collapses at exactly minute 23",
    "premise": None, "archetype": "FAILURE_INVESTIGATION", "effort": None,
    "angle": "Oven spring is a race", "hook": "I am going to ruin this loaf on purpose.",
    "raw": {
        "concept": {"premise": "A thermal camera shows the second the crust sets.",
                    "audience_problem": "Bakers with flat loaves",
                    "viewer_transformation": "You will know the one temperature that matters",
                    "effort": "moderate"},
        "sources": ["https://example.test/a"],
        "evidence_refs": [{"id": "e1", "url": "https://example.test/b", "title": "Oven spring study"}],
    },
}


def test_rebuild_keeps_what_the_model_wrote_and_only_its_sources():
    c = rec.rebuild(ROW)
    assert c["title"] == ROW["title"]
    assert c["hook"] == ROW["hook"]
    assert c["premise"].startswith("A thermal camera")
    assert c["concept"]["archetype"] == "FAILURE_INVESTIGATION"
    assert c["sources"] == ["https://example.test/a", "https://example.test/b"]


def test_rebuild_survives_raw_stored_as_text_or_garbage():
    assert rec.rebuild({**ROW, "raw": '{"hook": "x"}'})["title"] == ROW["title"]
    assert rec.rebuild({**ROW, "raw": "not json"})["sources"] == []


def test_structure_rejects_what_cannot_be_shown():
    assert rec.structural_reason({"title": "Bread", "premise": "x" * 80}) is not None
    assert rec.structural_reason({"title": "12345 67890 !!!!", "premise": "x" * 80}) is not None
    assert rec.structural_reason({"title": "A real video idea title", "premise": "", "hook": ""}) is not None
    assert rec.structural_reason(rec.rebuild(ROW)) is None


def test_evaluate_is_exploratory_never_qualified_and_never_raises():
    verdict = rec.evaluate(rec.rebuild(ROW))
    assert verdict["state"] == "exploratory"
    assert isinstance(verdict["defects"], list)
    assert rec.evaluate({"title": "x"})["state"] == "rejected"
    assert rec.evaluate({})["state"] == "rejected"


def test_idea_fields_carry_provenance_and_invent_no_evidence():
    c = rec.rebuild(ROW)
    for_save, script, q = rec.idea_fields(c, rec.evaluate(c), ROW)
    assert q["state"] == "exploratory" and q["origin"] == rec.ORIGIN
    assert q["candidate_id"] == "c1" and q["source_run_id"] == "r1"
    assert for_save["sources"] == c["sources"]
    # A recovered concept has no script; a placeholder body here is what made
    # 64 ideas read as "ready" with nothing to record.
    assert script == {}
    assert for_save["why_now"] == "Cited source: Oven spring study"
    bare = rec.rebuild({**ROW, "raw": {"concept": ROW["raw"]["concept"]}})
    assert rec.idea_fields(bare, rec.evaluate(bare), ROW)[0]["why_now"] == ""
    assert rec.idea_fields(bare, rec.evaluate(bare), ROW)[0]["sources"] == []


def test_near_duplicates_are_caught_and_different_ideas_are_not():
    seen = [rec._tokens("Why your AI says no when it means yes")]
    assert rec.near_duplicate("Why AI says no when it means yes", seen)
    assert not rec.near_duplicate("Editing a video with only one cut", seen)
    assert not rec.near_duplicate("", seen)


def test_deliver_for_run_never_raises(monkeypatch):
    def boom(**_):
        raise RuntimeError("database down")

    monkeypatch.setattr(rec, "recover", boom)
    # Quick still recovers; a recover crash must not escape.
    assert rec.deliver_for_run("r1", mode="quick") is None
    assert rec.deliver_for_run(None) is None
    # Script-first modes skip without calling recover.
    assert rec.deliver_for_run("r1", mode="standard") == {
        "created": 0, "skipped": "script_first", "pending": 0,
    }


def test_routes_are_owner_or_admin_scoped():
    paths = {r.path: r.methods for r in rec.router.routes}
    assert set(paths) == {
        "/me/channels/{channel_id}/candidates/recovery",
        "/me/channels/{channel_id}/candidates/recover",
        "/admin/candidates/recovery",
        "/admin/candidates/recover",
        "/admin/ideas/develop",
    }
    import inspect

    assert "_owned_channel_id" in inspect.getsource(rec.channel_recover)
    assert "_owned_channel_id" in inspect.getsource(rec.channel_recovery_status)
    assert "require_admin" in inspect.getsource(rec.admin_recover)
    assert "require_admin" in inspect.getsource(rec.admin_recovery_status)
    assert "require_admin" in inspect.getsource(rec.admin_develop_ideas)


def test_pending_for_run_counts_only_undelivered_concepts():
    """A finished run reports the concepts it never delivered, so a research
    mission cannot read as complete while recovery is still outstanding."""
    import uuid
    from app import db

    run_id = uuid.uuid4()
    topic_id = uuid.uuid4()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO topics (id, slug, name) VALUES (%s,%s,%s)",
                        (topic_id, f"s-{topic_id.hex[:8]}", "Bread"))
            for i, (selected, validation) in enumerate(
                    [(False, "valid"), (True, "valid"), (False, "rejected")]):
                cur.execute(
                    "INSERT INTO creative_candidates (topic_id, run_id, stage, title, "
                    "fingerprint, selected, validation, raw) "
                    "VALUES (%s,%s,'concept',%s,%s,%s,%s,'{}'::jsonb)",
                    (topic_id, run_id, f"Concept {i}", f"fp-{run_id}-{i}",
                     selected, validation))
    try:
        assert rec.pending_for_run(str(run_id)) == 1
        assert rec.pending_for_run(None) == 0
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM creative_candidates WHERE run_id = %s", (run_id,))
                cur.execute("DELETE FROM topics WHERE id = %s", (topic_id,))
