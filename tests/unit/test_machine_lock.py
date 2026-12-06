"""A direct model call takes turns with the paired worker on one computer."""
import fcntl
import threading
import time

import pytest

from app import machine_lock


def test_the_lock_waits_for_the_holder_and_then_runs(tmp_path):
    path = tmp_path / "heavy.lock"
    holder = open(path, "a+")
    fcntl.flock(holder.fileno(), fcntl.LOCK_EX)
    threading.Timer(0.4, lambda: fcntl.flock(holder.fileno(), fcntl.LOCK_UN)).start()
    start = time.monotonic()
    with machine_lock.held(5, path=path, poll=0.05):
        waited = time.monotonic() - start
    holder.close()
    assert waited >= 0.3, "it waited for the worker's call to finish"


def test_a_busy_computer_is_reported_not_competed_with(tmp_path):
    path = tmp_path / "heavy.lock"
    holder = open(path, "a+")
    fcntl.flock(holder.fileno(), fcntl.LOCK_EX)
    try:
        with pytest.raises(machine_lock.MachineBusy):
            with machine_lock.held(0.2, path=path, poll=0.05):
                pass
    finally:
        holder.close()


def test_an_unwritable_lock_never_blocks_the_call(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("x")
    with machine_lock.held(0, path=blocked / "heavy.lock"):
        ran = True
    assert ran


def test_only_direct_mode_takes_the_lock(monkeypatch):
    """REMOTE_WORKER calls run inside the worker, which already holds it."""
    from app import ai, execution

    taken = []
    monkeypatch.setattr(machine_lock, "held",
                        lambda *a, **k: taken.append(a) or __import__("contextlib").nullcontext())

    class FakeLLM:
        timeout = 5
        last_usage = {}

        def complete_json(self, *a, **k):
            return {"ok": True}

    monkeypatch.setattr(ai, "get_llm", lambda: FakeLLM())
    monkeypatch.setattr(ai, "current_research_deadline", lambda: None, raising=False)
    monkeypatch.setattr(execution, "mode", lambda: execution.LOCAL_DIRECT)
    monkeypatch.setattr(execution, "is_remote", lambda: False)
    ai.run_ai({"id": None}, "test", "topic_candidates", "s", "p", {"type": "object"})
    assert len(taken) == 1
