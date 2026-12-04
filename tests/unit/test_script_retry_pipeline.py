"""Sequential failed-script recovery: queue wait must not burn the deadline,
and Retry all must hand work to continue_scripts one at a time."""
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ai, ideas, remote_inference, scripts  # noqa: E402


def test_queue_wait_is_credited_without_a_research_run_id(monkeypatch):
    """Standalone regenerates used to die while queued because credit needed run_id."""
    ai.reset_queue_credit(0)
    ai.set_research_deadline(time.time() + 60)
    base = ai.current_research_deadline()
    assert ai.add_queue_credit(30) == 30
    assert ai.current_research_deadline() == pytest.approx(base + 30, abs=0.5)
    # raise_if_deadline_spent must honour that credit
    scripts.raise_if_deadline_spent("video_script_part")  # must not raise


def test_raise_if_deadline_spent_ignores_queue_wait(monkeypatch):
    ai.reset_queue_credit(0)
    # Base deadline already past, but credit keeps the call alive.
    ai.set_research_deadline(time.time() - 5)
    ai.add_queue_credit(60)
    scripts.raise_if_deadline_spent("video_script")
    ai.reset_queue_credit(0)
    ai.set_research_deadline(time.time() - 5)
    with pytest.raises(remote_inference.RunBudgetSpent):
        scripts.raise_if_deadline_spent("video_script")


def test_retry_failed_scripts_endpoint_queues_sequentially(monkeypatch):
    from starlette.datastructures import Headers
    from starlette.requests import Request as StarletteRequest

    seen: list[list[str]] = []

    def fake_continue(user, topic, items, records, **kw):
        assert kw.get("background") is True
        ids = [str(i["idea_id"]) for i in items]
        seen.append(ids)
        return ids

    monkeypatch.setattr(ideas, "current_user", lambda request: {"id": "u1", "role": "creator"})
    monkeypatch.setattr("app.user_limits.enforce", lambda *a, **k: None)
    monkeypatch.setattr(ideas.db, "read", lambda sql, params=None: _fake_read(sql, params))
    monkeypatch.setattr(ideas, "load_script_progress", lambda iid: None)
    monkeypatch.setattr("app.intelligence.rank_evidence", lambda topic, records: records)
    monkeypatch.setattr("app.intelligence.continue_scripts", fake_continue)
    monkeypatch.setattr(ideas, "audit", lambda *a, **k: None)

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "POST", "scheme": "http", "path": "/", "raw_path": b"/",
        "query_string": b"", "headers": Headers().raw, "client": ("127.0.0.1", 0),
        "server": ("test", 80),
    }
    request = StarletteRequest(scope)
    out = ideas.retry_failed_scripts("chan-1", request, {"idea_ids": ["i1", "i2"]})
    assert out["queued"] == 2
    assert out["mode"] == "sequential"
    assert out["idea_ids"] == ["i1", "i2"]
    assert seen == [["i1", "i2"]]


def _fake_read(sql, params=None):
    text = " ".join(str(sql).split()).lower()
    if "from creator_channels" in text:
        return [("chan-1",)]
    if "from video_ideas" in text:
        return [
            ("i1", "t1", "Title one", "angle", "aud", "why", "hook", "promise",
             "youtube_long", [], {}, "failed"),
            ("i2", "t1", "Title two", "angle", "aud", "why", "hook", "promise",
             "youtube_long", [], {}, "failed"),
        ]
    if "from topics" in text:
        return [("t1", "slug", "Topic", None, "en")]
    return []
