"""Opening an idea is one statement: no per-claim query, no validator, no model.

The detail read resolves the session, the visibility rule and the idea together.
Repair suggestions (the only read that re-runs the validator) and old script
versions are separate on-demand reads. A generated PDF is audited.
"""
import datetime
import pathlib
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import db, ideas, scripts  # noqa: E402
from app.config import settings  # noqa: E402

IDEA_ID = "11111111-1111-4111-8111-111111111111"
USER_ID = "22222222-2222-4222-8222-222222222222"
COLUMNS = [c.strip() for c in ideas.IDEA_COLUMNS.split(",")]
NOW = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
CLAIMS = [
    {"text": "Claim one is unsupported.", "source_ids": [], "status": "UNSUPPORTED"},
    {"text": "Claim two is unsupported.", "source_ids": [], "status": "UNSUPPORTED"},
    {"text": "Claim three holds.", "source_ids": ["e1"], "status": "SUPPORTED"},
]


class Request:
    def __init__(self, token="tok"):
        self.cookies = {settings.session_cookie: token} if token else {}


def _row(role="creator", idea=True, **over):
    values = {c: None for c in COLUMNS}
    values.update({
        "id": IDEA_ID, "title": "A title", "status": "candidate",
        "current_version": 2, "claims": CLAIMS, "script": {"hook": "h"},
        "created_at": NOW, "updated_at": NOW, "owner_id": USER_ID,
        "topic_id": "33333333-3333-4333-8333-333333333333",
        "rules_applied": [{"slug": "r", "version": 1}], "priority": "medium",
    })
    values.update(over)
    idea_part = [values[c] for c in COLUMNS] if idea else [None] * len(COLUMNS)
    extras = (
        ["My channel", [{"id": "v1", "version": 1}, {"id": "v2", "version": 2}],
         [{"slug": "r", "version": 1, "statement": "s"}]]
        if idea else [None, None, None]
    )
    return tuple([USER_ID, "x@example.invalid", "Someone", role] + idea_part + extras)


@pytest.fixture
def reads(monkeypatch):
    """Record every autocommit read; forbid transactions, validation and models."""
    calls = []
    state = {"row": _row(), "evidence": [
        ("youtube", "search", "https://e/1", "x1", "Evidence one", "summary",
         NOW, "f1"),
    ]}

    def read(sql, params=None):
        calls.append(sql)
        if "FROM me" in sql:
            return [state["row"]] if state["row"] is not None else []
        if "FROM evidence_items" in sql and "jsonb_build_object" not in sql:
            return state["evidence"]
        if "creator_profiles" in sql:
            return [(None, None, [])]
        return []

    def forbidden(*args, **kwargs):
        raise AssertionError("a read endpoint opened a transaction")

    monkeypatch.setattr(db, "read", read)
    monkeypatch.setattr(db, "session", forbidden)
    monkeypatch.setattr(ideas, "run_ai", lambda *a, **k: pytest.fail("model called"))
    calls_state = type("S", (), {"calls": calls, "state": state})
    return calls_state


def test_detail_is_one_statement_without_validation(reads, monkeypatch):
    monkeypatch.setattr(
        scripts, "validate_claims",
        lambda *a, **k: pytest.fail("claims were re-validated on open"),
    )
    out = ideas.idea_detail(IDEA_ID, Request())
    assert len(reads.calls) == 1, "idea + session + versions + rules in one statement"
    assert out["id"] == IDEA_ID and out["script"] == {"hook": "h"}
    assert out["channel_name"] == "My channel"
    assert [v["version"] for v in out["versions"]] == [1, 2]
    assert "script" not in out["versions"][0], "old scripts load on demand"
    assert len(out["blocking_claims"]) == 2
    assert out["readiness"] == "NEEDS_FACT_CHECK"
    assert out["rules"][0]["statement"] == "s"
    assert out["viewer"] == {"role": "creator"}
    assert "repair_hints" not in out
    assert "email" not in str(out["viewer"])


def test_detail_sql_enforces_the_same_isolation_rule():
    sql = " ".join(ideas._VIEWER_IDEA_SQL.split())
    assert "s.expires_at > now()" in sql
    assert "me.role = 'admin' OR v.owner_id = me.id OR v.assignee_id = me.id" in sql


def test_hidden_or_missing_idea_is_404_and_dead_session_is_401(reads):
    reads.state["row"] = _row(idea=False)
    with pytest.raises(HTTPException) as hidden:
        ideas.idea_detail(IDEA_ID, Request())
    assert hidden.value.status_code == 404
    reads.state["row"] = None
    with pytest.raises(HTTPException) as expired:
        ideas.idea_detail(IDEA_ID, Request())
    assert expired.value.status_code == 401
    with pytest.raises(HTTPException) as anonymous:
        ideas.idea_detail(IDEA_ID, Request(token=None))
    assert anonymous.value.status_code == 401
    assert len(reads.calls) == 2, "no statement is issued without a cookie"


def test_repair_hints_read_evidence_once_for_all_claims(reads):
    out = ideas.idea_repair_hints(IDEA_ID, Request())
    assert [h["text"] for h in out["items"]] == [c["text"] for c in CLAIMS[:2]]
    assert len(reads.calls) == 2, "viewer+idea, then the evidence once (not per claim)"


def test_repair_hints_skip_the_evidence_read_when_nothing_blocks(reads):
    reads.state["row"] = _row(claims=[CLAIMS[2]])
    assert ideas.idea_repair_hints(IDEA_ID, Request()) == {"items": []}
    assert len(reads.calls) == 1


def test_pdf_reads_twice_audits_and_invalidates(reads, monkeypatch):
    from app import dashboard, pdf as pdf_store

    audited, invalidated = [], []
    monkeypatch.setattr(pdf_store, "render", lambda dossier, **kw: b"%PDF-fake")
    monkeypatch.setattr(ideas, "audit", lambda *a: audited.append(a))
    monkeypatch.setattr(dashboard, "invalidate", lambda uid=None: invalidated.append(uid))
    response = ideas.idea_pdf(IDEA_ID, Request())
    assert response.body == b"%PDF-fake"
    assert response.headers["X-Clipdesk-Script-Version"] == "2"
    assert len(reads.calls) == 2, "the idea is not loaded again for the dossier"
    actor, action, target_type, target_id, meta = audited[0]
    assert (actor, action, target_type, target_id) == (
        USER_ID, "idea.dossier.pdf", "video_idea", IDEA_ID,
    )
    assert meta["version"] == 2 and meta["draft"] is True
    assert invalidated == [USER_ID]


def test_pdf_download_survives_an_audit_or_cache_failure(reads, monkeypatch):
    from app import dashboard, pdf as pdf_store

    def boom(*args, **kwargs):
        raise RuntimeError("down")

    monkeypatch.setattr(pdf_store, "render", lambda dossier, **kw: b"%PDF-fake")
    monkeypatch.setattr(ideas, "audit", boom)
    monkeypatch.setattr(dashboard, "invalidate", boom)
    assert ideas.idea_pdf(IDEA_ID, Request()).body == b"%PDF-fake"


def _complete_script(pending=None):
    line = " ".join(["word"] * 20)
    beat = f"{line}\n{line}"
    return {
        "hook": "A hook that is long enough.",
        "narrative": [
            {"beat": f"Beat {i}", "narration": beat, "visual": "v"}
            for i in range(scripts.SCRIPT_MIN_BEATS)
        ],
        "package_pending": list(pending or []),
    }


def test_delivery_state_keeps_narration_package_and_recordable_apart():
    none = ideas.delivery_state({"script": None})
    assert none == {"narration": "none", "package": "none",
                    "recordable": False, "pending_fields": []}
    writing = ideas.delivery_state({"script": {"hook": "h"}})
    assert writing["narration"] == "generating" and not writing["recordable"]
    pending = ideas.delivery_state(
        {"script": _complete_script(["thumbnail_concept"])})
    assert pending["narration"] == "ready" and pending["package"] == "pending"
    assert pending["recordable"] is False and pending["pending_fields"] == [
        "thumbnail_concept"]
    done = ideas.delivery_state({"script": _complete_script()})
    assert done["package"] == "complete" and done["recordable"] is True
