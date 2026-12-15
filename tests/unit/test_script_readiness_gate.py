"""The readiness gate: only a recordable script body counts as a script.

Regression cover for the 2026-12-06 incident: 64 of 75 production ideas showed
"script ready" while their stored body was the placeholder
``{"hook": ..., "narrative": [], "production_effort": ...}`` that
``candidate_recovery`` writes for a recovered concept. A version number, a
generated hook, an idea status or a non-empty JSON object is not a script.
"""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import dashboard, ideas, scripts  # noqa: E402


def _beat(words: int, seconds: int = 10) -> dict:
    """A beat whose narration is broken into teleprompter-sized lines."""
    lines, remaining = [], words
    while remaining > 0:
        take = min(20, remaining)
        lines.append(" ".join(["word"] * take))
        remaining -= take
    return {"beat": "b", "narration": "\n".join(lines), "visual": "v",
            "duration_seconds": seconds}


def _script(beats: list[dict], hook: str = "A hook") -> dict:
    return {"hook": hook, "narrative": beats, "production_effort": "medium",
            "title": "T", "payoff": "p", "shot_list": [], "alternative_titles": [],
            "thumbnail_concept": "t", "estimated_minutes": 3, "used_fact_ids": []}


PLACEHOLDER = {"hook": "Why does it break?", "narrative": [],
               "production_effort": "quick"}


@pytest.mark.parametrize("body,why", [
    (PLACEHOLDER, "the recovered-candidate placeholder"),
    ({}, "an empty object"),
    (None, "no script at all"),
    ({"hook": "A hook", "narrative": []}, "a hook with no beats"),
    ({"hook": "A hook", "narrative": [_beat(20)] * 2}, "two beats"),
    ({"hook": "A hook", "narrative": [_beat(5)] * 4}, "four beats, too few words"),
    ({"narrative": [_beat(40)] * 4}, "no hook"),
    ({"hook": "A hook",
      "narrative": [_beat(20), _beat(20), _beat(20), _beat(200)]},
     "one beat far too long to speak"),
    ({"hook": "A hook",
      "narrative": [_beat(20), _beat(20), _beat(20),
                    {"beat": "b", "narration": " ".join(["word"] * 30), "visual": "v"}]},
     "one spoken line too long for a teleprompter"),
])
def test_a_placeholder_or_partial_body_is_never_a_ready_script(body, why):
    ok, reason = scripts.completeness(body)
    assert ok is False, why
    # The dashboard's derived state must never call these "ready" either, even
    # when the pipeline left a stale "ready" marker or a version number behind.
    assert dashboard.script_state(False, None, "ready") != "ready", why
    assert dashboard.script_state(False, None, None) == "none", why
    assert dashboard.script_state(False, "done", None) == "none", why


def test_a_recordable_body_is_ready():
    body = _script([_beat(88, 45), _beat(88, 45), _beat(88, 45), _beat(88, 45)])
    ok, reason = scripts.completeness(body)
    assert ok is True, reason
    assert dashboard.script_state(True, None, None) == "ready"


def _planned(minutes: int, durations: list[int], words: int) -> dict:
    beats = [_beat(words // 4) for _ in range(4)]
    for beat, seconds in zip(beats, durations):
        beat["duration_seconds"] = seconds
    return {"hook": "A hook", "narrative": beats, "estimated_minutes": minutes}


def test_the_word_floor_follows_the_runtime_the_scenes_plan():
    """A one-minute script is not rejected for not being a five-minute one.

    The old gate demanded 140 spoken words of every script, so a genuinely
    complete 123-word one-minute script was refused and the durable job wrote
    the whole thing again (measured 2026-12-06).
    """
    ok, reason = scripts.completeness(_planned(1, [15, 15, 15, 15], 123))
    assert ok is True, reason
    # The same narration in a five-minute plan is too thin.
    ok, reason = scripts.completeness(_planned(5, [75, 75, 75, 75], 123))
    assert ok is False and "spoken words" in reason
    # No plan at all keeps the absolute floor rather than allowing anything.
    assert scripts.narration_floor({}) == scripts.SCRIPT_MIN_WORDS
    assert scripts.declared_seconds({}) == 0


def test_a_thin_beat_is_not_a_complete_script_even_at_the_right_length():
    body = _script([_beat(60), _beat(60), _beat(60),
                    {"beat": "The twist", "narration": "too short",
                     "visual": "v", "duration_seconds": 10}])
    ok, reason = scripts.completeness(body)
    assert ok is False
    assert "without full narration" in reason and "The twist" in reason


def test_a_short_body_is_not_a_long_video():
    """The format-aware floor: 174 words does not make a ten-minute script.

    The old gate capped the floor at 140 words, so a 174-word body qualified as
    an ordinary long-form video. The floor now follows the runtime.
    """
    ok, reason = scripts.completeness(_planned(10, [150] * 4, 174))
    assert ok is False and "spoken words" in reason
    # A body the runtime can actually speak is complete.
    long_body = {"hook": "A hook", "estimated_minutes": 10,
                 "narrative": [_beat(110, 50) for _ in range(12)]}
    ok, reason = scripts.completeness(long_body)
    assert ok is True, reason


def test_the_ceiling_refuses_padding():
    ok, reason = scripts.completeness(_planned(1, [15, 15, 15, 15], 400))
    assert ok is False and "padding" in reason


def test_the_shape_follows_the_declared_runtime():
    assert scripts.narration_shape(45) == (3, 2, scripts.SHORT_MIN_BEATS)
    assert scripts.narration_shape(180) == (6, 5, scripts.SCRIPT_MIN_BEATS)
    assert scripts.narration_shape(600) == (scripts.MAX_SCRIPT_BEATS, 8,
                                           scripts.SCRIPT_MIN_BEATS)
    assert scripts.target_seconds({"preferred_duration": "6 to 10 minutes"}) == 480
    assert scripts.target_seconds({"preferred_duration": "8 to 14 minutes"}) == 660
    assert scripts.target_seconds({}, {"platform": "youtube_shorts"}) == 45
    assert scripts.target_seconds(None, None) == 360


def test_summary_never_reports_ready_for_a_placeholder():
    row = dict(zip(dashboard._IDEA_COLS, [
        "i1", "T", "c1", "Channel", None, "candidate", "idea", "r1", False,
        False, False, 0, 0, 0, False, None, None, False, "done", False, True,
        None, False, None,
    ]))
    out = dashboard._summary(row)
    assert out["has_script"] is False
    assert out["script_complete"] is False
    assert out["script_state"] == "none"


def test_sql_gate_matches_the_python_gate():
    """`dashboard._HAS_SCRIPT` is the same rule as `scripts.completeness`.

    The dashboard cannot call Python per row, so the rule is written in SQL and
    pinned here. A drift would silently re-open the incident.
    """
    corpus = [
        PLACEHOLDER,
        {},
        {"hook": "A hook", "narrative": []},
        _script([_beat(20)] * 3),
        _script([_beat(5)] * 4),
        _script([_beat(40)] * 4),
        _script([_beat(40), _beat(40), _beat(40), _beat(200)]),
        {"hook": "A hook",
         "narrative": [_beat(20), _beat(20), _beat(20),
                       {"beat": "b", "narration": " ".join(["word"] * 30),
                        "visual": "v"}]},
        # A one-minute plan: 123 spoken words is complete, and the SQL gate must
        # agree (the old fixed floor would call it incomplete).
        _planned(1, [15, 15, 15, 15], 123),
        _planned(5, [75, 75, 75, 75], 123),
    ]
    from app import db

    values = ", ".join("(%s::jsonb)" for _ in corpus)
    expr = dashboard._HAS_SCRIPT.replace("i.script", "v.script")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT v.script, ({expr}) AS complete FROM (VALUES {values}) v(script)",
                [json.dumps(b) for b in corpus],
            )
            rows = cur.fetchall()
    assert len(rows) == len(corpus)
    for (body, sql_complete), original in zip(rows, corpus):
        py_complete, _reason = scripts.completeness(original)
        assert bool(sql_complete) is py_complete, original


def test_advisory_execution_state_never_aborts_the_callers_transaction():
    """A failure while writing advisory filmability state must not poison the
    transaction the real script write runs in.

    2026-12-15: against a database migrated before 0105 the `filmability`
    column does not exist, `_refresh_execution` swallowed the UndefinedColumn
    and left the caller's transaction aborted, so `attach_script` returned True
    and the very next statement failed with InFailedSqlTransaction.
    """
    from unittest import mock

    from app import creator_execution, db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT advisory")
            try:
                cur.execute(
                    "INSERT INTO video_ideas (fingerprint, title, angle, audience, "
                    "why_now, hook, promise, status, current_version, script, "
                    "qualification) VALUES ('test-advisory-gate', 'T', 'a', "
                    "'developers', 'why', 'h', 'p', 'candidate', 1, '{}'::jsonb, "
                    "%s::jsonb) RETURNING id",
                    (json.dumps({"origin": "recovered_candidate"}),),
                )
                idea_id = str(cur.fetchone()[0])
                body = _script([_beat(88, 45)] * 4)
                with mock.patch.object(
                    creator_execution, "filmability",
                    side_effect=RuntimeError("column filmability does not exist"),
                ):
                    assert ideas.attach_script(cur, idea_id, body, []) is True
                # The caller's transaction is still usable after the advisory
                # write failed.
                cur.execute("SELECT current_version FROM video_ideas WHERE id = %s",
                            (idea_id,))
                assert cur.fetchone()[0] == 2
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT advisory")


def test_attach_script_writes_the_next_version_for_a_recovered_idea():
    """A recovered concept sits at version 1 with an empty body.

    `attach_script` used to require version 0, so every regeneration of such an
    idea returned 409 and no script ever landed.
    """
    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT recovered")
            try:
                cur.execute(
                    "INSERT INTO video_ideas (fingerprint, title, angle, audience, why_now, "
                    "hook, promise, status, current_version, script, qualification) VALUES "
                    "('test-readiness-gate', 'T', 'a', 'developers', 'why', 'h', 'p', "
                    "'candidate', 1, '{}'::jsonb, %s::jsonb) RETURNING id",
                    (json.dumps({"origin": "recovered_candidate"}),),
                )
                idea_id = str(cur.fetchone()[0])
                body = _script([_beat(88, 45), _beat(88, 45), _beat(88, 45), _beat(88, 45)])
                assert ideas.attach_script(cur, idea_id, body, []) is True
                cur.execute("SELECT current_version, script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                version, stored = cur.fetchone()
                assert version == 2
                assert scripts.completeness(stored)[0] is True
                # A second write is refused: a complete script is never overwritten.
                assert ideas.attach_script(cur, idea_id, _script([_beat(88, 45)] * 4), []) is False
                cur.execute("SELECT current_version FROM video_ideas WHERE id = %s",
                            (idea_id,))
                assert cur.fetchone()[0] == 2
                # A placeholder body is refused at the write boundary too.
                assert ideas.attach_script(cur, idea_id, PLACEHOLDER, []) is False
                cur.execute("SELECT script_state FROM video_ideas WHERE id = %s",
                            (idea_id,))
                assert cur.fetchone()[0] == "ready"
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT recovered")
