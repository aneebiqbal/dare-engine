"""The heavy model lock must protect a model call, not the worker's idle loop.

Measured 2026-12-08: the production worker held ``~/.clipdesk/heavy.lock``
continuously while idle, so a co-located ``LOCAL_DIRECT`` API call waited ~667 s
for a machine that was doing nothing. The worker now claims and sleeps without
the lock and takes it only for the model call itself. These tests pin that
contract behaviourally (a subprocess running the real loop) and at the unit
level, so a future edit cannot quietly re-introduce an idle hold.
"""
from __future__ import annotations

import fcntl
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
LOCAL = ROOT / "local"

_DRIVER = r"""
import http.server, json, sys, threading
sys.path.insert(0, sys.argv[1])
import worker_client

class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        self.rfile.read(n)
        body = json.dumps({"items": []}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
worker_client.run(f'http://127.0.0.1:{srv.server_port}', 'tok', None,
                  loop=True, interval=0.2)
"""


def _held(path: pathlib.Path) -> bool:
    handle = open(path, "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        handle.close()


def _import_worker_client():
    sys.path.insert(0, str(LOCAL))
    import worker_client

    return worker_client


def test_wait_heavy_lock_times_out_and_succeeds() -> None:
    wc = _import_worker_client()
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "heavy.lock"
        wc.HEAVY_LOCK_PATH = path
        holder = wc._try_heavy_lock()
        assert holder is not None
        try:
            assert wc._wait_heavy_lock(0.2) is None
        finally:
            wc._release_heavy_lock(holder)
        assert wc._wait_heavy_lock(1.0) is not None


def test_idle_worker_does_not_hold_the_lock() -> None:
    wc = _import_worker_client()
    with tempfile.TemporaryDirectory() as tmp:
        lock = pathlib.Path(tmp) / "heavy.lock"
        driver = pathlib.Path(tmp) / "driver.py"
        driver.write_text(_DRIVER, encoding="utf-8")
        env = dict(
            os.environ,
            CLIPDESK_HEAVY_LOCK=str(lock),
            CLIPDESK_KEEP_AWAKE="0",
            CLIPDESK_TELEMETRY="0",
            CLIPDESK_WORKER_TOKEN_FILE=str(pathlib.Path(tmp) / "tok"),
            # Never let a swap-heavy host defer admission during the test.
            CLIPDESK_SWAP_SATURATED_RATIO="2.0",
            CLIPDESK_SWAP_EMERGENCY_RATIO="2.0",
        )
        proc = subprocess.Popen(
            [sys.executable, str(driver), str(LOCAL)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(1.0)  # let the loop reach its idle path
            samples = 200
            free = 0
            for _ in range(samples):
                if not _held(lock):
                    free += 1
                time.sleep(0.005)
            assert free == samples, (
                f"the idle worker held the heavy lock in "
                f"{samples - free}/{samples} samples; it must claim the lock "
                f"only around a model call"
            )
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def test_direct_lock_wait_is_bounded(monkeypatch) -> None:
    """A direct call fails fast rather than waiting out its inference budget."""
    from app import machine_lock

    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "heavy.lock"
        monkeypatch.setattr(machine_lock, "MAX_WAIT_SECONDS", 0.2)
        holder = machine_lock.held(9999, path=path)
        with holder:  # hold the lock for the duration of the block
            started = time.monotonic()
            try:
                with machine_lock.held(9999, path=path):
                    raise AssertionError("should have raised MachineBusy")
            except machine_lock.MachineBusy:
                pass
            assert time.monotonic() - started < 2.0
