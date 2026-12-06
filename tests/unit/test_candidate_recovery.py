"""Stored concepts reach the creator: validated one by one, never regenerated."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import candidate_recovery as rec  # noqa: E402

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
    assert rec.deliver_for_run("r1") is None
    assert rec.deliver_for_run(None) is None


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
