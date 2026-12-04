"""The independent watchdog runs the same safe repairs outside the API process."""
from __future__ import annotations

import contextlib
import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

_SPEC = importlib.util.spec_from_file_location(
    "clipdesk_watchdog", ROOT / "scripts" / "watchdog.py")
watchdog = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(watchdog)


class _Cur:
    def __init__(self, statements):
        self.statements = statements

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.statements.append(" ".join(sql.split()))


class _Conn:
    def __init__(self, statements):
        self._cur = _Cur(statements)

    def cursor(self):
        return self._cur


def _run(monkeypatch, apply: bool) -> tuple[dict, list[str]]:
    from app import daily_pipeline, db, intelligence, reconcile, worker_protocol

    monkeypatch.setattr(intelligence, "expire_stale_waiting", lambda: 3)
    monkeypatch.setattr(intelligence, "recover_interrupted", lambda: 1)
    monkeypatch.setattr(worker_protocol, "expire_overdue_jobs", lambda: 2)
    monkeypatch.setattr(daily_pipeline, "enforce_deadlines", lambda: 4)
    monkeypatch.setattr(daily_pipeline, "reconcile", lambda: 5)
    monkeypatch.setattr(reconcile, "reconcile",
                        lambda cur, dry_run=True: {"before": {"orphaned_children": 9},
                                                   "actions": {"cancelled_orphaned_children": 9}})
    statements: list[str] = []

    @contextlib.contextmanager
    def session(*args, **kwargs):
        yield _Conn(statements)

    monkeypatch.setattr(db, "session", session)
    out = watchdog.sweeps(apply=apply)
    return out, statements


def test_dry_run_is_read_only(monkeypatch):
    out, statements = _run(monkeypatch, apply=False)
    assert out["mode"] == "dry-run"
    # The mutating scheduler sweeps are not run at all in dry-run mode.
    assert "expired_waiting" not in out
    assert out["inventory"] == {"orphaned_children": 9}
    assert out["actions"] == {"cancelled_orphaned_children": 9}
    assert "ROLLBACK TO SAVEPOINT watchdog" in statements
    assert "RELEASE SAVEPOINT watchdog" not in statements


def test_apply_runs_the_sweeps_and_releases_the_savepoint(monkeypatch):
    out, statements = _run(monkeypatch, apply=True)
    assert out["mode"] == "apply"
    assert out["expired_waiting"] == 3
    assert out["recovered_interrupted"] == 1
    assert out["expired_inference_jobs"] == 2
    assert out["enforced_pipeline_deadlines"] == 4
    assert out["reconciled_pipelines"] == 5
    assert "RELEASE SAVEPOINT watchdog" in statements
    assert "ROLLBACK TO SAVEPOINT watchdog" not in statements


def test_standalone_db_access_is_direct(monkeypatch):
    from app import db

    commits: list[str] = []

    class _DirectCur:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, *args):
            pass

        def fetchall(self):
            return []

    class _DirectConn:
        closed = False

        def cursor(self):
            return _DirectCur()

        def commit(self):
            commits.append("commit")

        def rollback(self):
            pass

    monkeypatch.setattr(watchdog, "_connect_direct", lambda: _DirectConn())
    watchdog._use_direct_db()
    with db.session():
        pass
    db.read("select 1")
    db.write_one("update jobs set state='queued'")
    # session and write_one commit; a read does not.
    assert commits == ["commit", "commit"], \
        "the watchdog must not depend on the API pool"
