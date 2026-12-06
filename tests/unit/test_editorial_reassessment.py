"""A stored idea must carry a real editorial verdict, not `{}`.

Recovery used to save ``editorial = {}`` because it had no verdict of its own,
so a genuine stored concept read as "unrated" and the recommendation rule
(``editorial->>'verdict' = 'VIABLE'``) could never select it. The canonical
assessment in ``intelligence.assess_candidates`` is deterministic, so it can be
run after the fact. These tests pin that the verdict is filled, that an
existing verdict is left alone, and that creator decisions are never touched.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import candidate_recovery as rec  # noqa: E402

COLS = ("id", "topic_id", "channel_id", "owner_id", "title", "angle", "audience",
        "why_now", "hook", "promise", "platform", "sources", "concept",
        "qualification", "editorial", "name", "region", "language")


class _Cur:
    def __init__(self, rows):
        self._all = rows
        self._rows = rows
        self.updates: list = []
        self.description = [type("D", (), {"name": n}) for n in COLS]

    def execute(self, sql, params=None):
        if sql.strip().upper().startswith("SELECT"):
            # Emulate the WHERE: only rows with no editorial verdict qualify.
            self._rows = [r for r in self._all
                          if not (r[14] or {}).get("verdict")]
            return
        self.updates.append((sql, params))

    def fetchall(self):
        return self._rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Conn:
    def __init__(self, rows):
        self.cur = _Cur(rows)
        self.committed = False

    def cursor(self):
        return self.cur

    def commit(self):
        self.committed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _idea(id_, editorial, qualification=None, status="candidate"):
    return (id_, "t1", "ch1", "u1", f"Idea {id_}", "angle", "audience", "why",
            "hook", "promise", "youtube_long", ["https://example.test/a"],
            {"premise": "p"}, qualification or {}, editorial, "Topic", "US", "en")


def _fake_db(monkeypatch, rows):
    conn = _Conn(rows)
    monkeypatch.setattr(rec.db, "session", lambda: conn)
    return conn


def test_canonical_read_is_kept_under_the_recovery_provenance():
    canonical = {"qualification": {"classification": "PRACTICAL_PROBLEM",
                                   "gates": [], "defects": ["low_curiosity"]}}
    provenance = {"state": "exploratory", "origin": rec.ORIGIN,
                  "candidate_id": "c1", "note": "recovered"}
    block = rec._with_canonical(provenance, canonical)
    assert block["classification"] == "PRACTICAL_PROBLEM"
    assert block["defects"] == ["low_curiosity"]
    assert block["state"] == "exploratory" and block["origin"] == rec.ORIGIN
    assert block["candidate_id"] == "c1"


def test_reassess_fills_only_the_missing_verdict(monkeypatch):
    rows = [
        _idea("i1", {}),
        _idea("i2", {"verdict": "VIABLE", "score": 80}),
    ]
    conn = _fake_db(monkeypatch, rows)
    monkeypatch.setattr(rec, "_context_for",
                        lambda *a: ([], [], None, [], {"id": "t1", "channel_id": "ch1"}))
    monkeypatch.setattr(rec, "_verdict", lambda *a: {
        "editorial": {"verdict": "PROMISING", "score": 75, "breakdown": {}},
        "qualification": {"classification": "PRACTICAL_PROBLEM", "gates": []},
        "rules_applied": [{"slug": "r", "version": 1}],
    })
    out = rec.reassess_ideas()
    assert out["examined"] == 1 and out["reassessed"] == 1
    assert out["ideas"] == [{"id": "i1", "title": "Idea i1", "verdict": "PROMISING"}]
    assert len(conn.cur.updates) == 1
    sql, params = conn.cur.updates[0]
    assert "UPDATE video_ideas SET editorial" in sql
    assert params[3] == "i1"
    assert conn.committed is True


def test_reassess_preserves_creator_decisions_and_provenance(monkeypatch):
    prior = {"state": "exploratory", "origin": rec.ORIGIN, "candidate_id": "c9",
             "note": "recovered"}
    conn = _fake_db(monkeypatch, [_idea("i1", {}, prior)])
    monkeypatch.setattr(rec, "_context_for",
                        lambda *a: ([], [], None, [], {"id": "t1", "channel_id": "ch1"}))
    monkeypatch.setattr(rec, "_verdict", lambda *a: {
        "editorial": {"verdict": "VIABLE"},
        "qualification": {"classification": "EMERGING_TOPIC", "gates": []},
        "rules_applied": [],
    })
    rec.reassess_ideas()
    _, params = conn.cur.updates[0]
    qualification = json.loads(params[1])
    assert qualification["candidate_id"] == "c9"
    assert qualification["origin"] == rec.ORIGIN
    assert qualification["classification"] == "EMERGING_TOPIC"
    # The UPDATE names only the evaluation columns: status and editorial_review
    # are not in it, so a creator's decision cannot be overwritten.
    assert "status" not in conn.cur.updates[0][0]
    assert "editorial_review" not in conn.cur.updates[0][0]


def test_reassess_dry_run_writes_nothing(monkeypatch):
    conn = _fake_db(monkeypatch, [_idea("i1", {})])
    monkeypatch.setattr(rec, "_context_for",
                        lambda *a: ([], [], None, [], {"id": "t1", "channel_id": "ch1"}))
    monkeypatch.setattr(rec, "_verdict", lambda *a: {
        "editorial": {"verdict": "WEAK"}, "qualification": {}, "rules_applied": []})
    out = rec.reassess_ideas(dry_run=True)
    assert out["reassessed"] == 1
    assert conn.cur.updates == [] and conn.committed is False
