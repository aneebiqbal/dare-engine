"""A failing scheduled topic is retried once a day at most, not every tick."""
import contextlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


class _Cur:
    def __init__(self):
        self.calls = 0

    def execute(self, sql, params=None):
        self.calls += 1

    def fetchall(self):
        if self.calls == 1:
            return [("u1", "UTC", 0)]                 # profile: hour 0 = always due
        return [("t1", "c1", "u1")]                   # one bound topic


def _session():
    cur = _Cur()

    class Conn:
        def cursor(self):
            return contextlib.nullcontext(cur)
    return contextlib.nullcontext(Conn())


def test_a_failing_topic_is_not_restarted_every_tick(monkeypatch):
    starts, created = [], []
    monkeypatch.setattr(intelligence.db, "session", _session)
    monkeypatch.setattr(intelligence, "scheduled_attempts_since",
                        lambda topic, channel, since: len(created))

    def start(topic_id, user, channel_id=None):
        starts.append(topic_id)
        created.append(topic_id)          # every start creates a run that then fails
        return {"duplicate": False}
    monkeypatch.setattr(intelligence, "start_topic_run", start)
    for _tick in range(12):               # an hour of 5-minute scheduler ticks
        intelligence.daily_topic_research()
    assert len(starts) == intelligence.MAX_SCHEDULED_ATTEMPTS_PER_DAY


def test_an_unknown_count_does_not_stack_runs(monkeypatch):
    monkeypatch.setattr(intelligence.db, "session", _session)

    def broken(*a):
        raise RuntimeError("database unavailable")
    monkeypatch.setattr(intelligence, "scheduled_attempts_since", broken)
    monkeypatch.setattr(intelligence, "start_topic_run",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("started")))
    assert intelligence.daily_topic_research() == []
