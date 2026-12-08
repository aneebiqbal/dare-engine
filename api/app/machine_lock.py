"""One model call at a time on one computer.

The paired worker (`local/worker_client.py`) holds an exclusive ``flock`` on
``~/.clipdesk/heavy.lock`` while it runs a job, so two workers on one Mac take
turns. An API process in ``LOCAL_DIRECT`` mode calls Ollama itself and used to
ignore that lock: on 2026-12-06 three development APIs on the production Mac
ran model calls next to the production worker, on a machine already deep in
swap. Here the direct path waits for the same lock, bounded, and gives up with
a plain reason instead of competing.

Only ``LOCAL_DIRECT`` takes it. ``REMOTE_WORKER`` calls are run by the worker,
which already holds the lock, and taking it here as well would deadlock.
"""
from __future__ import annotations

import contextlib
import os
import pathlib
import time

LOCK_PATH = pathlib.Path(
    os.environ.get("CLIPDESK_HEAVY_LOCK",
                   pathlib.Path.home() / ".clipdesk" / "heavy.lock")
)

# A direct call waits at most this long for the machine's model lock. The
# paired worker takes the lock only for the model call itself (never while it
# is idle), so a wait this long means a genuine heavy job is running; failing
# fast lets the run retry instead of stalling for the whole inference budget.
MAX_WAIT_SECONDS = float(
    os.environ.get("CLIPDESK_MACHINE_LOCK_WAIT", "120") or 120)


class MachineBusy(RuntimeError):
    """Another process on this computer is running a model call."""


@contextlib.contextmanager
def held(wait_seconds: float, path: pathlib.Path | None = None, poll: float = 0.5):
    """Hold the computer's model lock for the duration of the block.

    Waits at most ``min(wait_seconds, MAX_WAIT_SECONDS)``; raises
    :class:`MachineBusy` after that. A lock file that cannot be opened
    (read-only home, a container without the host's home) does not block the
    call: the lock is a courtesy between processes that share it, never a
    reason a call fails.
    """
    import fcntl

    wait_seconds = min(max(0.0, float(wait_seconds)), MAX_WAIT_SECONDS)
    target = pathlib.Path(path or LOCK_PATH)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        handle = open(target, "a+", encoding="utf-8")
    except OSError:
        yield
        return
    deadline = time.monotonic() + max(0.0, float(wait_seconds))
    try:
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise MachineBusy(
                        "this computer is busy with another model call") from None
                time.sleep(poll)
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(f"pid={os.getpid()} api\n")
            handle.flush()
        except OSError:
            pass
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()
