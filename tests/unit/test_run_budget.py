"""A scheduled run's budget must bound its own model calls.

The shared client's socket timeout is per attempt and it retries once, so a
slow provider could otherwise chain attempts past the run deadline and quietly
overrun the bounded research experience.
"""
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ai  # noqa: E402


class FakeLLM:
    provider = "fake"
    model = "fake-model"

    def __init__(self, timeout=300):
        self.timeout = timeout
        self.last_usage = {}
        self.seen_timeout = None

    def complete_json(self, system, prompt, schema=None, kind=None, model=None,
                      max_tokens=None, think=None, timeout=None, **kwargs):
        # The bound is a call parameter now; the shared client is never mutated.
        self.seen_timeout = self.timeout if timeout is None else timeout
        return {"ok": True}


class FakeCursor:
    def __execute__(self, *a, **k):  # pragma: no cover - never used
        pass

    def execute(self, *a, **k):
        self.last = a

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConn:
    def __init__(self):
        self.cursor_instance = FakeCursor()

    def cursor(self):
        return self.cursor_instance

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _patch(monkeypatch, fake, deadline_in=2.0):
    conn = FakeConn()
    monkeypatch.setattr(ai, "get_llm", lambda: fake)
    monkeypatch.setattr(ai, "_schema", lambda kind: None)
    monkeypatch.setattr(ai, "db", type("Db", (), {"session": staticmethod(lambda: conn)})(),
                        raising=False)
    monkeypatch.setattr(ai, "current_research_deadline",
                        lambda: time.time() + deadline_in)
    # The local-provider path, not remote-worker queueing.
    from app import execution

    monkeypatch.setattr(execution, "is_remote", lambda: False)


def test_the_run_budget_clamps_the_model_call(monkeypatch):
    fake = FakeLLM(timeout=300)
    _patch(monkeypatch, fake, deadline_in=2.0)
    result, fallback = ai.run_ai({"id": "u"}, "lab", "pool", "s", "p")
    assert fallback is False and result == {"ok": True}
    assert fake.seen_timeout is not None and fake.seen_timeout <= 2


def test_the_shared_client_is_left_as_it_was(monkeypatch):
    fake = FakeLLM(timeout=300)
    _patch(monkeypatch, fake, deadline_in=2.0)
    ai.run_ai({"id": "u"}, "lab", "pool", "s", "p")
    assert fake.timeout == 300


def test_a_spent_budget_fails_honestly_before_calling(monkeypatch):
    fake = FakeLLM(timeout=300)
    _patch(monkeypatch, fake, deadline_in=-1.0)
    result, fallback = ai.run_ai({"id": "u"}, "lab", "pool", "s", "p")
    assert fallback is True and result is None
    assert fake.seen_timeout is None, "no call may start once the budget is spent"


def test_interactive_calls_keep_the_configured_timeout(monkeypatch):
    fake = FakeLLM(timeout=120)
    _patch(monkeypatch, fake, deadline_in=0.0)
    monkeypatch.setattr(ai, "current_research_deadline", lambda: None)
    ai.run_ai({"id": "u"}, "assistant", "chat", "s", "p")
    assert fake.seen_timeout == 120


def test_a_budget_stop_tells_the_truth_when_the_computer_was_busy():
    """A run that queued behind a busy device did not spend its generation
    budget; the reason must send the creator to the right fix."""
    from app.intelligence import budget_stop_reason

    parked = {"parked_seconds": 642.0, "active_seconds": 546.0, "parks": 21}
    reason, busy = budget_stop_reason(parked, 600, "ideate")
    assert busy is True
    assert "your computer was busy" in reason
    assert "21 queues" in reason and "642s" in reason


def test_a_real_overrun_is_still_reported_as_an_exhausted_budget():
    from app.intelligence import budget_stop_reason

    reason, busy = budget_stop_reason(
        {"parked_seconds": 4.0, "active_seconds": 590.0, "parks": 1}, 600, "gate"
    )
    assert busy is False
    assert reason == "the run's 600s execution budget was exhausted at the 'gate' checkpoint"


def test_one_short_wait_is_not_mistaken_for_a_busy_computer():
    from app.intelligence import budget_stop_reason

    reason, busy = budget_stop_reason(
        {"parked_seconds": 30.0, "active_seconds": 570.0, "parks": 2}, 600, "gate"
    )
    assert busy is False
    assert "execution budget was exhausted" in reason


def test_the_quick_budget_fits_one_measured_ideation_call():
    """Measured 2026-12-05 on a real 13-topic batch: the ideate stage alone took
    134-172 s and retrieval 3-22 s. A 90 s budget could never fit one idea, so
    9 of 13 topics died `budget_exhausted` at ideate having stored nothing."""
    from app import intelligence

    assert intelligence.run_budget_for_mode("quick") >= 200
    assert intelligence.run_budget_for_mode("quick") >= 90 + 134


def test_a_park_keeps_the_credit_accrued_while_the_call_was_queued(monkeypatch):
    """Regression: the 2026-12-07 starvation incident.

    Queue credit accrues in ``ai``'s contextvar while a model call waits behind
    other work, and only ``progress()`` copies it into ``counters`` at a stage
    boundary. A park, a budget stop or a failure persisted the raw dict, so the
    accrued credit was discarded and the resumed run found its deadline already
    spent: one run parked 1809 s with 362 s credited, another 805 s with 20 s.
    That is what ended 74 runs as `attention_required`. `execute_topic_run`
    now persists the credit on every exit, so the stored value must be the
    accrued one, not the last stage-boundary snapshot.
    """
    from app import intelligence

    writes = []
    monkeypatch.setattr(
        intelligence, "_one_trip",
        lambda sql, params=None, fetch=None: writes.append((sql, params)),
    )
    ai.reset_queue_credit(362.2)
    intelligence._persist_credit("00000000-0000-0000-0000-000000000000")

    sql, params = writes[-1]
    assert "jsonb_build_object" in sql and "deadline_base_epoch" in sql
    assert float(params[0]) == 362.2            # the accrued credit
    assert abs(params[1] - 362.2) < 1e-6        # deadline = base + credit


def test_queue_waiting_does_not_starve_a_later_stage():
    """Regression: run b5f07617 (2026-12-07).

    It parked 310 s behind other work, did 65.6 s of execution and 0.0 s of
    inference, and was still refused its creative stage as though its whole
    600 s generation budget had been spent. Waiting for an unavailable computer
    must not consume the active execution budget.
    """
    from app import intelligence

    counters = {
        "active_seconds": 65.6,
        "parked_seconds": 310.4,
        "parks": 3,
        "started_epoch": time.time() - 1260.0,   # alive a long time, still bounded
    }
    # The old wall-clock deadline has already passed; that alone must not stop it.
    intelligence._check_stage("ideate", time.time() - 60.0, 600, counters)


def test_indefinite_waiting_is_still_bounded_by_the_mission_lifetime():
    """The wait is free but not infinite: past the mission lifetime the run stops
    and keeps its checkpoints."""
    from app import intelligence

    counters = {"active_seconds": 65.6,
                "started_epoch": time.time() - intelligence.MISSION_LIFETIME_SECONDS - 60}
    with pytest.raises(intelligence.BudgetExhausted):
        intelligence._check_stage("ideate", time.time() + 500, 600, counters)
