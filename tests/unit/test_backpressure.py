"""Admission backpressure: an account cannot stack unlimited inference jobs."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import remote_inference  # noqa: E402


class _Cur:
    def __init__(self, count):
        self.count = count
        self.inserts = 0

    def execute(self, sql, params=()):
        if sql.lstrip().startswith("SELECT count(*)"):
            self._row = (self.count,)
        elif sql.lstrip().startswith("INSERT"):
            self.inserts += 1
            self._row = ("job-new",)
        else:
            self._row = ("job-new",)

    def fetchone(self):
        return self._row


def test_enqueue_refuses_past_the_cap(monkeypatch):
    monkeypatch.setattr(remote_inference.settings,
                        "max_pending_inference_per_user", 20)
    cur = _Cur(20)
    try:
        remote_inference._enqueue(cur, "u1", "TEXT_INFERENCE", "k", {})
    except remote_inference.Backpressure as exc:
        assert "20" in str(exc)
    else:
        raise AssertionError("expected Backpressure at the cap")
    assert cur.inserts == 0, "nothing is inserted once the account is at the cap"


def test_enqueue_admits_below_the_cap(monkeypatch):
    monkeypatch.setattr(remote_inference.settings,
                        "max_pending_inference_per_user", 20)
    cur = _Cur(3)
    assert remote_inference._enqueue(cur, "u1", "TEXT_INFERENCE", "k", {}) == "job-new"
    assert cur.inserts == 1


def test_backpressure_is_a_remote_unavailable():
    assert issubclass(remote_inference.Backpressure,
                      remote_inference.RemoteUnavailable)
