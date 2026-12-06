"""A parked script keeps its sections and remembers the call it waited on."""
from __future__ import annotations

import json
import pathlib
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ideas, intelligence  # noqa: E402
from app.remote_inference import RemotePending  # noqa: E402


class _Cur:
    def __init__(self, store):
        self.store = store
        self.row = ("topic-id", "slug", "Name", None, "en")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=()):
        self.store.append((sql, params))

    def fetchone(self):
        return self.row


class _Conn:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def commit(self):
        pass

    def cursor(self):
        return _Cur(self.store)


def test_a_park_persists_sections_and_the_inference_job(monkeypatch):
    idea_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    child = str(uuid.uuid4())
    writes = []
    monkeypatch.setattr(ideas.db, "session", lambda *_a, **_k: _Conn(writes))
    monkeypatch.setattr(ideas, "get_idea", lambda _id: {
        "id": idea_id, "topic_id": str(uuid.uuid4()), "title": "T",
        "script": None, "current_version": 0})
    monkeypatch.setattr(ideas, "_records_for_topic", lambda _t: [])
    monkeypatch.setattr(intelligence, "rank_evidence", lambda *a: [])
    monkeypatch.setattr(ideas, "_set_script_state", lambda *a: None)

    def _write(*_a, **_k):
        raise RemotePending(child, claimed=True, reason="device_busy")

    monkeypatch.setattr(intelligence, "write_script", _write)
    monkeypatch.setattr(ideas, "load_script_progress", lambda _id: None)

    try:
        ideas.execute_script_job(job_id, {"idea_id": idea_id,
                                           "user_id": str(uuid.uuid4()),
                                           "mode": "rewrite"})
        raise AssertionError("the park must re-raise")
    except RemotePending:
        pass

    # The marker's name is in the bound parameter (JSON), not the SQL text.
    marker = [p for _sql, p in writes if "resume_inference_job" in str(p)]
    assert marker and json.loads(marker[0][0]) == {"resume_inference_job": child}
