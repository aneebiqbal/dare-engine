"""The proactive production Brain derives its chain from persisted rows only."""
from __future__ import annotations

import datetime
import uuid

from app import production_brain

TS = datetime.datetime(2026, 12, 15, tzinfo=datetime.timezone.utc)


class FakeCur:
    """Answers the four queries state_for_idea issues, from canned rows."""

    def __init__(self, *, workshop=None, recordings=None, draft=None, voiceovers=0):
        self._workshop = workshop
        self._recordings = recordings or []
        self._draft = draft
        self._voiceovers = voiceovers

    def execute(self, sql, params=()):
        sql = " ".join(sql.split())
        if "workshop_versions" in sql:
            self._row = self._workshop
        elif "idea_recordings" in sql:
            self._row = None
            self._rows = self._recordings
        elif "FROM drafts" in sql:
            self._row = self._draft
        elif "idea_voiceovers" in sql:
            self._row = (self._voiceovers,)
        else:  # pragma: no cover - the projection issues no other query
            raise AssertionError(sql)

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


def _idea():
    return {"id": str(uuid.uuid4()), "title": "The build"}


def _ws(approved=True, revised=False):
    return (str(uuid.uuid4()), "generate", approved, revised, TS)


def _rec(transcript=False, moments=False):
    return (str(uuid.uuid4()), 6.0, transcript, moments, "capture", TS)


def _draft(state="ready", exported=False):
    return (str(uuid.uuid4()), state, 6.0, exported, TS)


def test_no_workshop_asks_to_prepare_the_demonstration():
    state = production_brain.state_for_idea(FakeCur(), _idea())
    assert state["chain"]["demonstration_prepared"] is False
    assert state["next_action"]["id"] == "prepare_demonstration"
    assert state["next_action"]["automatic"] is True


def test_unapproved_demonstration_needs_the_creator():
    state = production_brain.state_for_idea(FakeCur(workshop=_ws(approved=False)), _idea())
    assert state["chain"]["demonstration_approved"] is False
    assert state["next_action"]["id"] == "approve_demonstration"
    assert state["next_action"]["automatic"] is False


def test_approved_demonstration_without_footage_asks_to_record():
    state = production_brain.state_for_idea(FakeCur(workshop=_ws()), _idea())
    assert state["next_action"]["id"] == "record"


def test_footage_without_analysis_asks_for_analysis():
    state = production_brain.state_for_idea(
        FakeCur(workshop=_ws(), recordings=[_rec()]), _idea())
    assert state["chain"]["footage_recorded"] is True
    assert state["chain"]["footage_analysed"] is False
    assert state["next_action"]["id"] == "analyse_footage"


def test_analysed_footage_without_a_draft_asks_for_a_proposal():
    state = production_brain.state_for_idea(
        FakeCur(workshop=_ws(), recordings=[_rec(transcript=True)]), _idea())
    assert state["next_action"]["id"] == "editing_proposal"


def test_a_pending_draft_needs_review_before_export():
    state = production_brain.state_for_idea(
        FakeCur(workshop=_ws(), recordings=[_rec(transcript=True)],
                draft=_draft(state="pending")), _idea())
    assert state["next_action"]["id"] == "review_draft"


def test_a_ready_draft_asks_to_export():
    state = production_brain.state_for_idea(
        FakeCur(workshop=_ws(), recordings=[_rec(transcript=True)],
                draft=_draft(state="ready")), _idea())
    assert state["next_action"]["id"] == "export"


def test_an_exported_draft_is_finished():
    state = production_brain.state_for_idea(
        FakeCur(workshop=_ws(), recordings=[_rec(transcript=True)],
                draft=_draft(state="ready", exported=True)), _idea())
    assert state["chain"]["exported"] is True
    assert state["next_action"]["id"] == "published"


def test_moments_alone_count_as_analysis():
    state = production_brain.state_for_idea(
        FakeCur(workshop=_ws(), recordings=[_rec(moments=True)]), _idea())
    assert state["chain"]["footage_analysed"] is True
