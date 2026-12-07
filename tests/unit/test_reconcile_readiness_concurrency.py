"""Concurrency and idempotency cover for the script-readiness reconciler.

The reconciler only rewrites the `script_state` marker. These tests prove it:
  * never touches a row an active script lease still owns;
  * compare-and-swaps on the row it read, so a concurrent creator edit or a
    concurrent completion aborts the write instead of overwriting it;
  * keeps a meaningful `script_error` when a false "ready" marker is lowered;
  * is idempotent (a second run changes nothing).
"""
from __future__ import annotations

import json
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import db  # noqa: E402
import scripts.reconcile_script_readiness as reconcile  # noqa: E402


def _beat(words: int) -> dict:
    lines, remaining = [], words
    while remaining > 0:
        take = min(20, remaining)
        lines.append(" ".join(["word"] * take))
        remaining -= take
    return {"beat": "b", "narration": "\n".join(lines), "visual": "v",
            "duration_seconds": 20}


def _script(beats: list[dict], hook: str = "A hook") -> dict:
    return {"hook": hook, "narrative": beats, "production_effort": "medium",
            "title": "T", "payoff": "p", "shot_list": [], "alternative_titles": [],
            "thumbnail_concept": "t", "estimated_minutes": 3, "used_fact_ids": []}


PLACEHOLDER = {"hook": "Why does it break?", "narrative": [],
               "production_effort": "quick"}


def _channel_id(cur) -> str:
    cur.execute("SELECT id FROM creator_channels LIMIT 1")
    row = cur.fetchone()
    if row:
        return str(row[0])
    # The reconciler only looks at ideas with a channel; a fresh unit database
    # has none, so create the minimum user -> profile -> channel.
    cur.execute("INSERT INTO users (role) VALUES ('creator') RETURNING id")
    user_id = str(cur.fetchone()[0])
    cur.execute("INSERT INTO creator_profiles (user_id) VALUES (%s) RETURNING id",
                (user_id,))
    profile_id = str(cur.fetchone()[0])
    cur.execute(
        "INSERT INTO creator_channels (profile_id, platform, channel_ref, "
        "connection_method, verified_ownership, scopes, persona, strategy, "
        "persona_version, strategy_version) VALUES "
        "(%s,'youtube','ref','public_reference',false,%s,'{}'::jsonb,'{}'::jsonb,1,1) "
        "RETURNING id",
        (profile_id, []),
    )
    return str(cur.fetchone()[0])


def _insert_idea(cur, *, state: str, body: dict, error: str | None = None,
                 channel_id: str | None = None) -> str:
    cur.execute(
        "INSERT INTO video_ideas (fingerprint, title, angle, audience, why_now, "
        "hook, promise, status, current_version, script, script_state, script_error, "
        "channel_id, qualification) VALUES (%s, 'T', 'a', 'developers', 'why', 'h', 'p', "
        "'candidate', 1, %s::jsonb, %s, %s, %s, %s::jsonb) RETURNING id",
        (f"test-reconcile-{state}-{uuid.uuid4().hex[:8]}", json.dumps(body), state,
         error, channel_id or _channel_id(cur), json.dumps({"origin": "test"})),
    )
    return str(cur.fetchone()[0])


def _insert_script_job(cur, idea_id: str, lease_seconds: int) -> str:
    job_id = str(uuid.uuid4())
    cur.execute(
        "INSERT INTO jobs (id, kind, capability, payload, state, available_at, "
        "lease_expires_at) VALUES (%s, %s, 'API_RESEARCH', %s::jsonb, 'running', "
        "now(), now() + make_interval(secs => %s))",
        (job_id, reconcile._SCRIPT_KIND, json.dumps({"idea_id": idea_id}), lease_seconds),
    )
    return job_id


def _rows(cur, idea_id: str) -> list[dict]:
    cur.execute(reconcile._SELECT, {"scope_kind": "idea", "scope_value": idea_id})
    return [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]


def _state(cur, idea_id: str) -> tuple[str, str | None]:
    cur.execute("SELECT script_state, script_error FROM video_ideas WHERE id = %s",
                (idea_id,))
    return cur.fetchone()


def test_active_lease_blocks_the_correction():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT s")
            try:
                idea_id = _insert_idea(cur, state="ready", body=PLACEHOLDER)
                _insert_script_job(cur, idea_id, lease_seconds=120)
                rows = _rows(cur, idea_id)
                assert rows[0]["active_lease"] is True
                audit: list[dict] = []
                changed = reconcile.reconcile(cur, rows, apply=True, audit=audit)
                assert changed == 0
                assert audit[-1]["action"] == "unchanged"
                assert _state(cur, idea_id)[0] == "ready"
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT s")


def test_an_expired_lease_does_not_block_the_correction():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT s")
            try:
                idea_id = _insert_idea(cur, state="ready", body=PLACEHOLDER)
                _insert_script_job(cur, idea_id, lease_seconds=-5)
                rows = _rows(cur, idea_id)
                assert rows[0]["active_lease"] is False
                audit: list[dict] = []
                assert reconcile.reconcile(cur, rows, apply=True, audit=audit) == 1
                assert _state(cur, idea_id)[0] == "none"
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT s")


def test_compare_and_swap_aborts_when_the_row_moved():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT s")
            try:
                idea_id = _insert_idea(cur, state="ready", body=PLACEHOLDER)
                rows = _rows(cur, idea_id)
                # A concurrent writer lands between the read and the write.
                cur.execute(
                    "UPDATE video_ideas SET script_state = 'generating', "
                    "current_version = current_version + 1, updated_at = now() "
                    "WHERE id = %s", (idea_id,))
                audit: list[dict] = []
                assert reconcile.reconcile(cur, rows, apply=True, audit=audit) == 0
                assert audit[-1]["action"] == "lost-race"
                assert _state(cur, idea_id)[0] == "generating"
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT s")


def test_lowering_a_false_ready_marker_keeps_its_error_and_is_idempotent():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT s")
            try:
                idea_id = _insert_idea(cur, state="ready", body=PLACEHOLDER,
                                       error="model returned a placeholder")
                rows = _rows(cur, idea_id)
                audit: list[dict] = []
                assert reconcile.reconcile(cur, rows, apply=True, audit=audit) == 1
                assert _state(cur, idea_id) == ("none", "model returned a placeholder")
                # A second run has nothing to do.
                assert reconcile.reconcile(cur, _rows(cur, idea_id), apply=True,
                                           audit=[]) == 0
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT s")


def test_a_failed_marker_is_left_alone():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT s")
            try:
                idea_id = _insert_idea(cur, state="failed", body=PLACEHOLDER,
                                       error="budget exhausted")
                audit: list[dict] = []
                assert reconcile.reconcile(cur, _rows(cur, idea_id), apply=True,
                                           audit=audit) == 0
                assert _state(cur, idea_id) == ("failed", "budget exhausted")
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT s")


def test_a_recordable_body_is_marked_ready():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT s")
            try:
                idea_id = _insert_idea(
                    cur, state="generating",
                    body=_script([_beat(40), _beat(40), _beat(40), _beat(40)]),
                )
                audit: list[dict] = []
                assert reconcile.reconcile(cur, _rows(cur, idea_id), apply=True,
                                           audit=audit) == 1
                assert _state(cur, idea_id)[0] == "ready"
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT s")
