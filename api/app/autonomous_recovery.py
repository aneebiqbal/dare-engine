"""Background recovery: no model calls, only reading back what already exists.

Runs from the research worker's maintenance thread. While automation is not
paused it (1) reads back model replies that outlived their run and (2) develops
one flagship script from the strongest stored concept. Script-first Clipdesk 3.0
does **not** auto-flood the Ideas desk with exploratory candidates — those stay
in ``creative_candidates`` until a creator or admin asks. Both steps are
idempotent and bounded; a failure in one never stops the other or the worker.
"""
from __future__ import annotations

import time

INTERVAL_SECONDS = 120
# Off for the automatic sweep. Manual /admin recover and creator "show more"
# still call candidate_recovery.recover directly.
PER_TOPIC = 0

_last = 0.0
last_result: dict = {}


def enabled() -> bool:
    try:
        from . import golden_time

        return golden_time.mode() != "paused"
    except Exception:  # noqa: BLE001 - an unreadable mode is not permission to run
        return False


def run_once() -> dict:
    """One pass, whatever the clock says. Returns what each step did."""
    out: dict = {"at": time.time()}
    try:
        from . import response_recovery

        out["replies"] = response_recovery.sweep()
    except Exception as exc:  # noqa: BLE001
        out["replies_error"] = f"{type(exc).__name__}: {exc}"[:200]
    # Do not mint exploratory ideas in the background. The desk shows scripts.
    out["concepts"] = {"skipped": "script_first", "delivered": 0}
    # One flagship developed and scripted per pass, only when Golden Time admits
    # script work: research that produced a strong concept should finish the
    # video without waiting for a manual request.
    try:
        from . import candidate_recovery, golden_time

        if golden_time.admit("script_package.v2", {"priority": 2})[0]:
            out["developed"] = candidate_recovery.auto_develop(limit=1)
        else:
            out["developed_skipped"] = True
    except Exception as exc:  # noqa: BLE001
        out["developed_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


def tick(now: float | None = None) -> dict | None:
    """Called often; does work at most once per INTERVAL_SECONDS. Never raises."""
    global _last, last_result
    now = time.time() if now is None else now
    if now - _last < INTERVAL_SECONDS:
        return None
    _last = now
    if not enabled():
        last_result = {"at": now, "skipped": "automation is paused"}
        return last_result
    last_result = run_once()
    return last_result
