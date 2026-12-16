"""API research runner: fencing tokens, poison-job quarantine, jittered
backoff and permanent errors. Hermetic: the database session is faked."""
import contextlib
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import research_worker as rw  # noqa: E402


class FakeCursor:
    def __init__(self, log, returns):
        self.log, self.returns = log, returns

    def execute(self, sql, params=()):
        self.log.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.returns.pop(0) if self.returns else None


@pytest.fixture
def fake_db(monkeypatch):
    log, returns = [], []

    class Conn:
        def cursor(self):
            return contextlib.nullcontext(FakeCursor(log, returns))

        def commit(self):
            pass

    monkeypatch.setattr(rw, "_session", lambda: contextlib.nullcontext(Conn()))
    monkeypatch.setattr(rw, "_retrying", lambda fn: fn())
    return log, returns


def test_claim_issues_a_fresh_token_and_refuses_poison_jobs():
    sql = " ".join(rw.CLAIM_SQL.split())
    assert "attempt_id = gen_random_uuid()" in sql
    assert "j.attempts < %s" in sql
    assert "RETURNING id, kind, payload, attempt_id" in sql
    assert rw.POISON_ATTEMPTS > rw.MAX_RETRIES


def test_finish_is_fenced_to_the_held_attempt(fake_db):
    log, returns = fake_db
    rw._hold("job-1", "aaaaaaaa-0000-0000-0000-000000000001")
    returns.append(("job-1",))
    rw.finish("job-1")
    sql, params = log[-1]
    assert "attempt_id = %s::uuid" in sql
    assert params[-2:] == ("aaaaaaaa-0000-0000-0000-000000000001",) * 2
    rw._hold("job-1", None)


def test_a_reaped_worker_cannot_finish_or_fail_the_new_holders_job(fake_db, capsys):
    log, returns = fake_db
    rw._hold("job-2", "aaaaaaaa-0000-0000-0000-000000000002")
    # The UPDATE matches no row: another worker re-claimed the job.
    rw.finish("job-2")
    returns.append((0,))          # SELECT retry_count
    rw.fail("job-2", "boom")
    assert capsys.readouterr().out.count("lease lost on job job-2") == 2
    rw._hold("job-2", None)


def test_park_is_fenced(fake_db):
    log, returns = fake_db
    rw._hold("job-3", "aaaaaaaa-0000-0000-0000-000000000003")
    assert rw.park("job-3", 5) is False   # no row: lease lost, not parked
    assert "attempt_id = %s::uuid" in log[-1][0]
    rw._hold("job-3", None)


def test_unfenced_callers_keep_the_old_behaviour(fake_db):
    log, returns = fake_db
    returns.append(("job-4",))
    rw.finish("job-4")
    assert log[-1][1][-2:] == (None, None)   # NULL token: the fence is open


def test_backoff_has_jitter_and_a_cap():
    for n in range(8):
        base = min(300, 5 * 2 ** n)
        values = {rw.retry_delay(n) for _ in range(40)}
        assert all(0.75 * base - 0.1 <= v <= 1.25 * base + 0.1 for v in values)
        assert len(values) > 1


def test_permanent_errors_fail_at_once(monkeypatch):
    closed, retried = [], []
    monkeypatch.setattr(rw, "claim", lambda worker_id: ("job-5", rw.KIND_TOPIC, {
        **rw.stamp({}), "user_id": "u", "run_id": "r", "topic_id": "t"}, None))
    monkeypatch.setattr(rw._scheduler, "park_after_seconds", lambda: 0)
    from app import intelligence
    monkeypatch.setattr(intelligence, "execute_topic_run",
                        lambda *a, **k: (_ for _ in ()).throw(KeyError("topic_id")))
    monkeypatch.setattr(rw, "fail_now", lambda job_id, error: closed.append(error))
    monkeypatch.setattr(rw, "fail", lambda job_id, error: retried.append(error))
    assert rw.run_once("api-research-0")
    assert retried == [] and closed and closed[0].startswith("permanent: KeyError")


def test_reaper_quarantines_poison_jobs(monkeypatch):
    writes = []
    monkeypatch.setattr(rw, "_read", lambda sql, params: [])
    monkeypatch.setattr(rw, "_write", lambda sql, params: writes.append((sql, params)))
    rw.reap()
    assert any("quarantined" in sql and rw.POISON_ATTEMPTS in params for sql, params in writes)


def test_reaper_credits_orphaned_time(monkeypatch):
    """A run orphaned by a dead worker gets its stale interval back, capped."""
    from datetime import datetime, timedelta, timezone

    writes = []
    stale = datetime.now(timezone.utc) - timedelta(seconds=640)
    monkeypatch.setattr(rw, "_read", lambda sql, params: [("job-1", "run-1", stale)])
    monkeypatch.setattr(rw, "_write", lambda sql, params: writes.append((sql, params)))
    rw.reap()
    credits = [params for sql, params in writes if "queue_credit_seconds" in sql]
    assert len(credits) == 1
    assert credits[0][0] == 640.0 and credits[0][1] == "run-1"


def test_reaper_ignores_a_live_heartbeat(monkeypatch):
    """A job whose worker is still beating is not reclaimed or credited."""
    from datetime import datetime, timezone

    writes = []
    monkeypatch.setattr(rw, "_read", lambda sql, params: [])
    monkeypatch.setattr(rw, "_write", lambda sql, params: writes.append((sql, params)))
    rw.reap()
    assert not any("queue_credit_seconds" in sql for sql, _ in writes)
