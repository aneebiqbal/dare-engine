"""Mission 023 — the Brain's next action is real, durable, idempotent work.

These tests pin the boundary the mission cares about: the Brain may prepare
work, but it may never approve, record or publish for the creator; a repeated
dispatch returns the same action; a blocked action says why instead of pretending.
"""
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

from app import production_actions as pa  # noqa: E402

needs_db = pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                              reason="needs the isolated database")


def _seed():
    from app import db

    user_id, idea_id = str(uuid.uuid4()), str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (%s)", (user_id,))
            cur.execute(
                "INSERT INTO video_ideas (id,fingerprint,title,angle,audience,why_now,"
                "hook,promise,status,current_version,script,concept,owner_id) "
                "VALUES (%s,%s,'The build','a','dev','why','h','p','approved',1,%s,%s,%s)",
                (idea_id, "fp-" + idea_id[:8], json.dumps({"narrative": []}),
                 json.dumps({"premise": "A button that sends meetings.",
                             "demonstration": "Press the button on screen.",
                             "visible_result": "A calendar full of meetings."}), user_id))
            conn.commit()
    return user_id, idea_id


def _cleanup(user_id, idea_id):
    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM production_actions WHERE user_id = %s", (user_id,))
            cur.execute("DELETE FROM jobs WHERE payload->>'user_id' = %s", (user_id,))
            cur.execute("DELETE FROM video_ideas WHERE id = %s", (idea_id,))
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.commit()


@needs_db
def test_enqueue_is_idempotent_for_the_same_revision():
    user_id, idea_id = _seed()
    try:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                r = cur.fetchone()
        idea = {"id": str(r[0]), "title": r[1], "concept": r[2], "script": r[3]}
        user = {"id": user_id}
        first = pa.enqueue(user, idea, "prepare_recording")
        second = pa.enqueue(user, idea, "prepare_recording")
        assert first["id"] == second["id"]
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM jobs WHERE kind = %s",
                            ("production_action.v2",))
                assert int(cur.fetchone()[0]) == 1
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_the_brain_will_not_approve_or_record_for_the_creator():
    user_id, idea_id = _seed()
    try:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                r = cur.fetchone()
        idea = {"id": str(r[0]), "title": r[1], "concept": r[2], "script": r[3]}
        with pytest.raises(Exception) as exc:
            pa.enqueue({"id": user_id}, idea, "approve_demonstration")
        assert "needs the creator" in str(exc.value)
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_validate_reports_the_real_gates_of_the_stored_version():
    user_id, idea_id = _seed()
    try:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO workshop_versions (id, idea_id, user_id, html, kind, approved, preview_token) "
                    "VALUES (%s,%s,%s,%s,'generate',false,%s)",
                    (str(uuid.uuid4()), idea_id, user_id, "<html><body>no control</body></html>",
                     uuid.uuid4().hex))
                conn.commit()
        result = pa._validate_demonstration({"id": user_id}, {"id": idea_id}, {})
        assert result["ok"] is False
        assert "no_control" in result["gates"]
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_execute_records_a_real_result_and_a_real_block():
    user_id, idea_id = _seed()
    try:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                r = cur.fetchone()
        idea = {"id": str(r[0]), "title": r[1], "concept": r[2], "script": r[3]}
        user = {"id": user_id}
        action = pa.enqueue(user, idea, "prepare_recording")
        assert pa.execute(action["job_id"], {"action_id": action["id"]}) is True
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT state, result FROM production_actions WHERE id = %s",
                            (action["id"],))
                state, result = cur.fetchone()
        assert state == "done" and result["package"]

        # A runner that cannot proceed records the reason, never a fake success.
        blocked = pa.enqueue(user, idea, "prepare_narration")
        assert pa.execute(blocked["job_id"], {"action_id": blocked["id"]}) is True
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT state, error FROM production_actions WHERE id = %s",
                            (blocked["id"],))
                state, error = cur.fetchone()
        assert state == "blocked" and "transcript" in error
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_cancel_queued_action_also_cancels_the_job():
    user_id, idea_id = _seed()
    try:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                r = cur.fetchone()
        idea = {"id": str(r[0]), "title": r[1], "concept": r[2], "script": r[3]}
        action = pa.enqueue({"id": user_id}, idea, "prepare_recording")
        out = pa.cancel({"id": user_id}, action["id"])
        assert out["state"] == "cancelled"
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT state FROM jobs WHERE id = %s", (action["job_id"],))
                assert cur.fetchone()[0] == "cancelled"
    finally:
        _cleanup(user_id, idea_id)


def test_the_production_pool_is_part_of_the_existing_runner():
    from app import research_worker

    assert research_worker.KIND_PRODUCTION in research_worker.KINDS
    assert research_worker.POOLS["production"][0] == (research_worker.KIND_PRODUCTION,)

@needs_db
def test_completion_first_holds_discovery_while_production_runs():
    user_id, idea_id = _seed()
    try:
        from app import db, research_worker as rw

        # The runner opens its own direct connection; point it at the isolated
        # database this session owns, never the host's.
        import psycopg

        dsn = os.environ.get("DATABASE_URL_DIRECT") or os.environ["DATABASE_URL"]
        rw._connect = lambda: psycopg.connect(dsn)
        rw._local.conn = None

        with db.session() as conn:
            with conn.cursor() as cur:
                rw.enqueue(cur, rw.KIND_TOPIC,
                           {"run_id": str(uuid.uuid4()), "topic_id": str(uuid.uuid4()),
                            "user_id": user_id}, "m023-topic-1")
                conn.commit()
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM jobs WHERE idempotency_key = %s",
                            ("m023-topic-1",))
                job_id = str(cur.fetchone()[0])

        # The exact completion-first predicate the claim uses, tested directly:
        # the global claim also has a live-lease cap, which other tests in the
        # same session can legitimately reach.
        def claimable() -> bool:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT NOT (j.kind = ANY(%s) AND EXISTS ("
                        "  SELECT 1 FROM production_actions pa"
                        "   WHERE pa.user_id = NULLIF(j.payload->>'user_id','')::uuid"
                        "     AND pa.state IN ('queued','running')))"
                        " FROM jobs j WHERE j.id = %s",
                        (list(rw.AUTONOMOUS_KINDS), job_id))
                    return bool(cur.fetchone()[0])

        assert claimable(), "discovery is claimable with no production work"

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                r = cur.fetchone()
        idea = {"id": str(r[0]), "title": r[1], "concept": r[2], "script": r[3]}
        pa.enqueue({"id": user_id}, idea, "prepare_recording")
        assert not claimable(), "discovery must wait for the creator's active video"
    finally:
        _cleanup(user_id, idea_id)


def test_the_production_pool_is_part_of_the_existing_runner():
    from app import research_worker

    assert research_worker.KIND_PRODUCTION in research_worker.KINDS
    assert research_worker.POOLS["production"][0] == (research_worker.KIND_PRODUCTION,)


@needs_db
def test_the_production_dispatch_finishes_the_job(monkeypatch):
    """A production job must not stay 'running' after its action completes.

    The dispatch returned before the generic finish(), so the reaper re-claimed
    the same job forever and the UI showed a step that was already done.
    """
    user_id, idea_id = _seed()
    try:
        from app import db, research_worker as rw

        import psycopg

        dsn = os.environ.get("DATABASE_URL_DIRECT") or os.environ["DATABASE_URL"]
        rw._connect = lambda: psycopg.connect(dsn)
        rw._local.conn = None
        # The ownership fence is tested elsewhere; this test is about the finish.
        monkeypatch.setattr(rw, "owns", lambda payload: True)
        finished = []
        monkeypatch.setattr(rw, "finish", lambda job_id: finished.append(job_id))

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                r = cur.fetchone()
        idea = {"id": str(r[0]), "title": r[1], "concept": r[2], "script": r[3]}
        action = pa.enqueue({"id": user_id}, idea, "prepare_recording")

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT payload FROM jobs WHERE id = %s", (action["job_id"],))
                payload = cur.fetchone()[0]
        rw._execute_claimed(action["job_id"], rw.KIND_PRODUCTION, payload)
        assert finished == [action["job_id"]], "the dispatch must finish the job"
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT state FROM production_actions WHERE id = %s",
                            (action["id"],))
                assert cur.fetchone()[0] == "done"
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_preparing_a_demonstration_stores_a_usable_preview_token(monkeypatch):
    """Measured 2026-12-17: the automatic preparation inserted a workshop version
    without ``preview_token`` (NOT NULL) and the action failed, so the creator's
    concept never got its demonstration."""
    user_id, idea_id = _seed()
    try:
        from app import db, workshop

        monkeypatch.setattr(workshop, "generate",
                            lambda *a, **k: ("<html><body>demo</body></html>",
                                             {"gates": []}))
        out = pa._prepare_demonstration({"id": user_id},
                                        {"id": idea_id, "concept": {}}, {})
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT preview_token, html FROM workshop_versions WHERE id = %s",
                    (out["version_id"],))
                token, html = cur.fetchone()
        assert token and len(token) >= 16
        assert "demo" in html
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_auto_prepare_queues_the_demonstration_once_and_only_for_its_owner():
    """Mission 031: the strongest qualified ideas are prepared automatically.

    The Brain may prepare; it never approves, records or publishes. An idea that
    already has a demonstration is skipped, and another owner's idea is never
    prepared.
    """
    user_id, idea_id = _seed()
    try:
        from app import db

        queued = pa.auto_prepare({"id": user_id}, [idea_id])
        assert len(queued) == 1 and queued[0]["action"] == "prepare_demonstration"
        # Idempotent at the same revision: the same action row, no second job.
        again = pa.auto_prepare({"id": user_id}, [idea_id])
        assert [row["id"] for row in again] == [queued[0]["id"]]
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM production_actions WHERE idea_id = %s",
                            (idea_id,))
                assert int(cur.fetchone()[0]) == 1
                cur.execute(
                    "INSERT INTO workshop_versions "
                    "(id, idea_id, user_id, html, kind, preview_token) "
                    "VALUES (%s,%s,%s,'<html></html>','generate',%s)",
                    (str(uuid.uuid4()), idea_id, user_id, uuid.uuid4().hex))
        assert pa.auto_prepare({"id": user_id}, [idea_id]) == []
        assert pa.auto_prepare({"id": str(uuid.uuid4())}, [idea_id]) == []
    finally:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM workshop_versions WHERE idea_id = %s", (idea_id,))
        _cleanup(user_id, idea_id)


@needs_db
def test_readiness_requires_an_approved_demonstration_and_narration():
    """Mission 031.1 §12: script_state=ready alone is not ready. The canonical
    contract names every missing asset; the Brain queues the automatic ones."""
    user_id, idea_id = _seed()
    try:
        from app import db, production_brain

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                title, concept, script = cur.fetchone()
                idea = {"id": idea_id, "title": title, "concept": concept, "script": script}
                state = production_brain.state_for_idea(cur, idea)
        # Narration is empty and there is no demonstration: two missing assets.
        assert state["preparation"]["ready"] is False
        assert set(state["preparation"]["missing"]) == {
            "recording_direction", "demonstration"}
        assert state["next_action"]["id"] == "prepare_demonstration"

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE video_ideas SET script = %s WHERE id = %s",
                            (json.dumps({"narrative": [
                                {"beat": "1", "narration": "Open the app."}]}), idea_id))
                cur.execute(
                    "INSERT INTO workshop_versions "
                    "(id, idea_id, user_id, html, kind, approved, preview_token) "
                    "VALUES (%s,%s,%s,'<html></html>','generate',true,%s)",
                    (str(uuid.uuid4()), idea_id, user_id, uuid.uuid4().hex))
                cur.execute("SELECT title, concept, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                title, concept, script = cur.fetchone()
                idea = {"id": idea_id, "title": title, "concept": concept, "script": script}
                state = production_brain.state_for_idea(cur, idea)
        assert state["preparation"]["ready"] is True
        assert state["preparation"]["state"] == "READY_TO_RECORD"
        # The creator's own step remains theirs: the Brain does not queue it.
        assert state["next_action"]["id"] == "record"
        assert state["next_action"]["automatic"] is False
        assert pa.auto_prepare({"id": user_id}, [idea_id]) == []
    finally:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM workshop_versions WHERE idea_id = %s", (idea_id,))
        _cleanup(user_id, idea_id)
