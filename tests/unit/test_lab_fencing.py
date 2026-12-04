"""Lab invention worker: attempt_id fencing mirrors research_worker."""
import contextlib
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import invention, research_worker  # noqa: E402


def test_lab_claim_issues_attempt_id_and_refuses_poison():
    sql = " ".join(invention._LAB_CLAIM_SQL.split())
    assert "attempt_id = gen_random_uuid()" in sql
    assert "j.attempts < %s" in sql
    assert "RETURNING id, kind, payload, attempt_id" in sql
    assert research_worker.POISON_ATTEMPTS > research_worker.MAX_RETRIES


def test_lab_finish_is_fenced(monkeypatch):
    log = []

    class Cur:
        def execute(self, sql, params=()):
            log.append((" ".join(sql.split()), params))

        def fetchone(self):
            return ("job-lab",)

    class Conn:
        def cursor(self):
            return contextlib.nullcontext(Cur())

        def commit(self):
            pass

    monkeypatch.setattr(invention.db, "session",
                        lambda direct=False: contextlib.nullcontext(Conn()))
    invention._hold("job-lab", "bbbbbbbb-0000-0000-0000-000000000001")
    invention._finish("job-lab")
    sql, params = log[-1]
    assert "attempt_id = %s::uuid" in sql
    assert params[-2:] == ("bbbbbbbb-0000-0000-0000-000000000001",) * 2
    invention._hold("job-lab", None)


def test_lab_lease_lost_skips_write(monkeypatch, capsys):
    class Cur:
        def execute(self, sql, params=()):
            pass

        def fetchone(self):
            return None

    class Conn:
        def cursor(self):
            return contextlib.nullcontext(Cur())

        def commit(self):
            pass

    monkeypatch.setattr(invention.db, "session",
                        lambda direct=False: contextlib.nullcontext(Conn()))
    invention._hold("job-lost", "cccccccc-0000-0000-0000-000000000002")
    invention._finish("job-lost")
    assert "lease lost on job job-lost" in capsys.readouterr().out
    invention._hold("job-lost", None)


def test_competitor_claim_is_deployment_scoped():
    sql = " ".join(__import__("app.competitor_intel", fromlist=["x"])._CLAIM_SQL.split())
    assert "deployment_id" in sql
    assert "contract" in sql
    assert "attempt_id = gen_random_uuid()" in sql
    assert "attempts < %s" in sql
