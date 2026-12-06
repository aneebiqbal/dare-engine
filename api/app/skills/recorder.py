"""Execution records, written off the hot path.

``record()`` never blocks the caller and never raises: a research run must
not wait on (or fail because of) a bookkeeping INSERT. Rows go to
``skill_executions`` (migration 0096) from one background thread; the last
few hundred also stay in memory so a process without the table (or a unit
test, which never touches a database) can still report what ran.

Unit tests are hermetic: under pytest (``PYTEST_CURRENT_TEST``) or with
``CLIPDESK_SKILL_RECORDING=off`` nothing is written to any database.
"""
from __future__ import annotations

import collections
import datetime
import json
import os
import queue
import threading

RECENT = collections.deque(maxlen=500)
_queue: "queue.Queue[dict]" = queue.Queue(maxsize=2000)
_thread: threading.Thread | None = None
_thread_lock = threading.Lock()
_state = {"written": 0, "dropped": 0, "failed": 0, "last_error": None,
          "table_missing": False}

INSERT = (
    "INSERT INTO skill_executions (skill, version, purpose, outcome, duration_ms, "
    "model, provider_calls, tokens, error, quality, run_id, user_id, channel_id) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
    "%s::uuid, %s::uuid)"
)


def _uuid_or_none(value):
    import uuid

    try:
        return str(uuid.UUID(str(value))) if value else None
    except (ValueError, TypeError, AttributeError):
        return None


def enabled() -> bool:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return os.environ.get("CLIPDESK_SKILL_RECORDING", "on").lower() not in ("off", "0", "false")


def _params(row: dict) -> tuple:
    return (
        row["skill"], row["version"], row.get("purpose") or "production",
        row["outcome"], int(row.get("duration_ms") or 0), row.get("model"),
        int(row.get("provider_calls") or 0), int(row.get("tokens") or 0),
        row.get("error"), json.dumps(row.get("quality") or {}, default=str),
        row.get("run_id"), _uuid_or_none(row.get("user_id")),
        _uuid_or_none(row.get("channel_id")),
    )


def write_now(row: dict) -> bool:
    """Synchronous write (used by the writer thread and by tools that need
    the row stored before they read statistics back)."""
    if not enabled() or _state["table_missing"]:
        return False
    try:
        from .. import db

        db.write_one(INSERT, _params(row))
        _state["written"] += 1
        return True
    except Exception as exc:  # noqa: BLE001 - bookkeeping never fails a run
        text = f"{type(exc).__name__}: {exc}"
        if "skill_executions" in text and "does not exist" in text:
            _state["table_missing"] = True
        _state["failed"] += 1
        _state["last_error"] = text[:300]
        return False


def _worker() -> None:
    while True:
        row = _queue.get()
        try:
            write_now(row)
        finally:
            _queue.task_done()


def _ensure_thread() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    with _thread_lock:
        if _thread and _thread.is_alive():
            return
        _thread = threading.Thread(target=_worker, name="skill-recorder", daemon=True)
        _thread.start()


def record(row: dict) -> None:
    row = dict(row)
    row["at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    RECENT.appendleft(row)
    if not enabled():
        return
    _ensure_thread()
    try:
        _queue.put_nowait(row)
    except queue.Full:
        _state["dropped"] += 1


def flush(timeout: float = 10.0) -> bool:
    """Wait until queued rows are written (bounded)."""
    import time

    end = time.monotonic() + timeout
    while _queue.unfinished_tasks and time.monotonic() < end:
        time.sleep(0.05)
    return not _queue.unfinished_tasks


def status() -> dict:
    return {**_state, "queued": _queue.qsize(), "enabled": enabled()}
