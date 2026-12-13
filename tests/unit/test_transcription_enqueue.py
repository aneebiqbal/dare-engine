"""Mission 017: transcription is a durable worker job, not an API-process model load.

These pin the contract with a stand-in for the database: the API enqueues once
and returns, a duplicate submission reuses the active job, a regeneration
replaces it, and a finished job's transcript is written to the recording by the
server (never by the device).
"""
import contextlib
import pathlib
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import recordings, worker_protocol  # noqa: E402


class _Cursor:
    def __init__(self, store):
        self.store = store
        self._row = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.store["last_sql"] = sql
        self.store["last_params"] = params
        self.store.setdefault("sql", []).append(sql)
        if sql.lstrip().upper().startswith("INSERT"):
            self._row = (self.store["inserted_id"],)
        else:
            self._row = None

    def fetchone(self):
        return self._row


class _Conn:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return _Cursor(self.store)


class _FakeDB:
    def __init__(self, active=()):
        self.active = list(active)
        self.store = {"inserted_id": "job-new"}
        self.sessions = 0

    def read(self, sql, params=None):
        if "FROM jobs" in sql:
            return self.active
        return []

    @contextlib.contextmanager
    def session(self):
        self.sessions += 1
        yield _Conn(self.store)

    def write_one(self, sql, params=None):
        self.store["written"] = (sql, params)


def _user():
    return {"id": "u1", "email": "e", "display_name": "n", "role": "creator"}


@pytest.fixture(autouse=True)
def _no_audit(monkeypatch):
    monkeypatch.setattr(recordings, "audit", lambda *a, **k: None)


def test_an_active_job_is_reused_not_duplicated(monkeypatch):
    active = [("job-active", "queued", None, None)]
    fake = _FakeDB(active)
    monkeypatch.setattr(recordings, "db", fake)
    out = recordings._enqueue_transcription(_user(), "rec1", "key.mp4")
    assert out["job_id"] == "job-active"
    assert out["duplicate"] is True
    assert fake.sessions == 0  # nothing written


def test_a_new_job_is_queued_with_the_real_storage_key(monkeypatch):
    fake = _FakeDB([])
    monkeypatch.setattr(recordings, "db", fake)
    out = recordings._enqueue_transcription(_user(), "rec1", "recordings/u1/raw.mp4")
    assert out["state"] == "queued"
    assert out["duplicate"] is False
    payload = fake.store["last_params"][0]
    assert "rec1" in payload and "recordings/u1/raw.mp4" in payload
    assert fake.store["last_params"][1] == "u1"


def test_regenerate_replaces_the_active_job(monkeypatch):
    fake = _FakeDB([("job-old", "running", None, None)])
    monkeypatch.setattr(recordings, "db", fake)
    out = recordings._enqueue_transcription(_user(), "rec1", "key.mp4", regenerate=True)
    assert out["state"] == "queued" and out["duplicate"] is False
    assert any("DELETE FROM jobs" in s for s in fake.store["sql"])


def test_a_finished_job_writes_the_transcript_onto_the_recording(monkeypatch):
    fake = _FakeDB()
    monkeypatch.setattr(worker_protocol, "db", fake)
    worker_protocol._apply_transcription_result(
        {"recording_id": "rec1"},
        {"transcript": [{"start": 0.0, "end": 0.5, "text": "hi"}], "moments": []})
    sql, params = fake.store["written"]
    assert "UPDATE studio_recordings" in sql
    assert params[2] == "rec1"
    assert "hi" in params[0]


def test_a_result_without_a_transcript_is_rejected(monkeypatch):
    fake = _FakeDB()
    monkeypatch.setattr(worker_protocol, "db", fake)
    with pytest.raises(HTTPException):
        worker_protocol._apply_transcription_result({"recording_id": "rec1"}, {})
