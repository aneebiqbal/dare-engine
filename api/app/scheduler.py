"""Execution classes, slot pools and device-claim priority.

Policy (measured and explained in docs/execution-scheduling-2026-12-03.md):

``LIGHTWEIGHT``
    API-side work of a research run: retrieval, metadata, trend refresh,
    deterministic validation, persistence. Runs on the research runner's
    bounded pools (``research_concurrency`` slots, default 4, 1..8;
    channel audits on their own ``audit_concurrency`` pool so a burst of new
    channels cannot starve research). A slot is held only while the run is
    doing API-side work or a device is actively answering it: a run whose
    model call no device picks up parks cooperatively at its checkpoint and
    frees the slot (``ParkPolicy``), and is woken when a device claims or
    finishes that call.
``LIGHT_INFERENCE``
    Small interactive device calls a person is waiting on (hook rewrite,
    Studio beat, claim check, interest suggestions, onboarding, trending).
    Claimed before every queued bulk call (``PRIORITY_INTERACTIVE``).
``HEAVY_INFERENCE``
    Research and script model calls (ideation, plan, outline, narration,
    package). One heavy slot per device: measured, two concurrent requests
    gave no throughput gain (Ollama runs ``parallel=1``), so the device
    claims one job at a time and Ollama never holds more than one request
    from the worker (no unbounded Ollama queue).
``MEDIA``
    Render / transcription jobs (``capability IS NULL`` or media
    capabilities); unchanged, served by the media worker or an
    administrator's device.
"""
from __future__ import annotations

import contextvars
import os
from dataclasses import dataclass

from . import db
from .config import settings

LIGHTWEIGHT = "LIGHTWEIGHT"
LIGHT_INFERENCE = "LIGHT_INFERENCE"
HEAVY_INFERENCE = "HEAVY_INFERENCE"
MEDIA = "MEDIA"

# --- device-claim priority ----------------------------------------------------

PRIORITY_INTERACTIVE = 0
PRIORITY_NORMAL = 1

# Model-call kinds (``payload.kind``) a person waits on in the page. Small,
# bounded by per-user daily limits, so letting them jump the queue cannot
# starve research for long; research waits at most one such call each.
INTERACTIVE_KINDS = (
    "studio_hooks", "studio_beat", "claim_verify", "interest_suggestions",
    "hook_rewrite", "suggest", "help", "editor", "clip_review", "export",
    "results_summary", "pool_review",
)
INTERACTIVE_PREFIXES = ("onboarding_", "trending")


def inference_class(kind: str | None) -> str:
    name = str(kind or "")
    if name in INTERACTIVE_KINDS or name.startswith(INTERACTIVE_PREFIXES):
        return LIGHT_INFERENCE
    return HEAVY_INFERENCE


def job_priority(kind: str | None) -> int:
    """The claim priority stamped on a new inference job (lower first)."""
    return PRIORITY_INTERACTIVE if inference_class(kind) == LIGHT_INFERENCE \
        else PRIORITY_NORMAL


def priority_sql(alias: str = "j") -> str:
    """SQL for a job row's claim priority.

    Derived from the payload's ``kind`` as well as an explicit ``priority``,
    because the older production code that shares this database creates
    inference jobs without the stamp; the device claim (served by the newer
    code) still puts their interactive calls first."""
    kinds = ", ".join(f"'{k}'" for k in INTERACTIVE_KINDS)
    likes = " OR ".join(f"{alias}.payload->>'kind' LIKE '{p}%%'"
                        for p in INTERACTIVE_PREFIXES)
    return (
        f"(CASE WHEN ({alias}.payload->>'priority') ~ '^[0-9]$' "
        f"THEN ({alias}.payload->>'priority')::int "
        f"WHEN {alias}.payload->>'kind' IN ({kinds}) OR {likes} "
        f"THEN {PRIORITY_INTERACTIVE} ELSE {PRIORITY_NORMAL} END)"
    )


# --- residency-aware claiming (round4/G) ----------------------------------------

# A job that names a model the device does not have loaded waits at most this
# long behind jobs that match what is loaded; then it is claimed in plain
# order, so residency can reorder work but never starve it.
RESIDENCY_AGING_SECONDS = 45
MAX_RESIDENT_NAMES = 8


def resident_models(payload: dict | None) -> list[str]:
    """The model names a claiming device reports as loaded (sanitised)."""
    raw = (payload or {}).get("resident")
    if not isinstance(raw, list):
        return []
    out = []
    for name in raw[:MAX_RESIDENT_NAMES]:
        if isinstance(name, str) and 0 < len(name.strip()) <= 120:
            out.append(name.strip())
    return out


def residency_sql(alias: str = "j") -> str:
    """0 = the job can run on what the device already has loaded (or names no
    model, or has waited past the aging bound); 1 = it would load a model.
    Takes THREE parameters, each the device's resident names as a text array
    (``residency_params``). An empty array, from a client that does not
    report them, makes every job 0: exactly the order before."""
    return (
        f"(CASE WHEN cardinality(%s::text[]) = 0 THEN 0 "
        f"WHEN COALESCE({alias}.payload->>'model', '') = '' THEN 0 "
        f"WHEN {alias}.created_at < now() - make_interval(secs => {RESIDENCY_AGING_SECONDS}) "
        f"THEN 0 "
        f"WHEN ({alias}.payload->>'model') = ANY(%s::text[]) "
        f"OR ({alias}.payload->'route'->>'preferred') = ANY(%s::text[]) THEN 0 "
        f"ELSE 1 END)"
    )


def residency_params(names: list[str]) -> tuple:
    return (list(names), list(names), list(names))


# --- research runner pools ----------------------------------------------------

def _bounded(env: str, configured: int, low: int = 1, high: int = 8) -> int:
    raw = os.environ.get(env)
    try:
        value = int(raw) if raw not in (None, "") else int(configured)
    except (TypeError, ValueError):
        value = int(configured)
    return max(low, min(high, value))


def research_concurrency() -> int:
    return _bounded("RESEARCH_CONCURRENCY", getattr(settings, "research_concurrency", 4))


def audit_concurrency() -> int:
    return _bounded("AUDIT_CONCURRENCY", getattr(settings, "audit_concurrency", 1),
                    high=4)


# --- cooperative parking --------------------------------------------------------

# Seconds before a parked research job is offered to the runner again. A park
# is normally ended earlier by a wake (a device claimed or finished the run's
# call, or the device came back online); this is only the fallback.
PARK_DELAY_SECONDS = {"device_busy": 60, "no_device": 60}
LEGACY_PARK_DELAY_SECONDS = 20


def park_delay(reason: str | None) -> int:
    return PARK_DELAY_SECONDS.get(reason or "", LEGACY_PARK_DELAY_SECONDS)


@dataclass
class ParkPolicy:
    """Bound to a research job while it executes (see research_worker)."""

    job_id: str
    kinds: tuple
    deployment_id: str
    contract: str
    after_seconds: float
    check_every: float = 5.0
    no_device_grace: float = 3.0

    def verdict(self, user_id: str) -> str | None:
        """'no_device', 'device_busy' or None (keep waiting in-process).

        One autocommit read. Unknown (an error) means keep waiting, exactly
        the behaviour before cooperative parking."""
        try:
            rows = db.read(_VERDICT_SQL, (
                list(self.kinds), self.deployment_id, self.contract, self.job_id,
                ONLINE_SECONDS, user_id, user_id,
            ))
        except Exception:  # noqa: BLE001 - e.g. sharing columns not migrated
            try:
                rows = db.read(_VERDICT_SQL_PRIVATE, (
                    list(self.kinds), self.deployment_id, self.contract, self.job_id,
                    ONLINE_SECONDS, user_id,
                ))
            except Exception:  # noqa: BLE001
                return None
        if not rows:
            return None
        contended, online = bool(rows[0][0]), bool(rows[0][1])
        if not online:
            return "no_device"
        if contended:
            return "device_busy"
        return None


# Mirrors worker_protocol.ONLINE_WINDOW_SECONDS (3 heartbeats + grace).
ONLINE_SECONDS = 45

_CONTENDED = (
    "EXISTS (SELECT 1 FROM jobs q WHERE q.kind = ANY(%s) AND q.state = 'queued' "
    "AND q.available_at <= now() AND q.payload->>'deployment_id' = %s "
    "AND q.payload->>'contract' = %s AND q.id <> %s::uuid)"
)
_VERDICT_SQL = (
    f"SELECT {_CONTENDED}, EXISTS (SELECT 1 FROM worker_devices d "
    "WHERE d.status = 'paired' "
    "AND d.last_seen_at > now() - make_interval(secs => %s) "
    "AND (d.user_id = %s::uuid OR (d.shared AND d.organization_id IN ("
    "SELECT m.organization_id FROM organization_members m WHERE m.user_id = %s::uuid))))"
)
_VERDICT_SQL_PRIVATE = (
    f"SELECT {_CONTENDED}, EXISTS (SELECT 1 FROM worker_devices d "
    "WHERE d.status = 'paired' "
    "AND d.last_seen_at > now() - make_interval(secs => %s) AND d.user_id = %s::uuid)"
)

_park_policy: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_park_policy", default=None)


def set_park_policy(policy: ParkPolicy | None):
    return _park_policy.set(policy)


def reset_park_policy(token) -> None:
    _park_policy.reset(token)


def current_park_policy() -> ParkPolicy | None:
    return _park_policy.get()


def park_after_seconds() -> float:
    try:
        return max(0.0, float(getattr(settings, "research_park_after_seconds", 15.0)))
    except (TypeError, ValueError):
        return 15.0


# --- waking a parked run ----------------------------------------------------------

WAKE_SQL = (
    "UPDATE jobs SET available_at = now(), updated_at = now() "
    "WHERE state = 'queued' AND available_at > now() "
    "AND kind LIKE 'research\\_topic.%%' AND payload->>'run_id' = %s"
)


def wake_run(run_id: str | None) -> None:
    """Make a parked run's research job claimable now. One autocommit
    statement; never raises. Called when a device claims or completes one of
    the run's model calls, so the run resumes without waiting out its park."""
    if not run_id:
        return
    try:
        db.write_one(WAKE_SQL, (str(run_id),))
    except Exception:  # noqa: BLE001 - the fallback park delay still resumes it
        pass


# --- the ten-minute creative research budget (round4/G) ------------------------
#
# A run's active time is split into five phases with CUMULATIVE CEILINGS
# (seconds of active time from the run's start, for the 600 s budget; other
# budgets scale proportionally). A ceiling is a bound, never a wait: a phase
# that finishes early hands its time to the next one at once, and work done
# is persisted as it completes (each stage checkpoint, each idea, each script)
# so it renders before the run ends. The parent deadline is never extended in
# secret: the only extension is the visible, capped queue credit
# (``counters.queue_credit_seconds``) for time spent waiting behind other work.
# Scripts not finished inside the budget continue as an explicit, visible
# background continuation (intelligence.hand_off_from), never on the run's clock.
PHASES = (
    ("context", "Context, plan and first evidence", ("plan", "retrieve", "verify")),
    ("audience", "Audience problems and coverage", ("demand", "cluster", "gap", "qualify")),
    ("invention", "Inventing concepts", ("ideate", "critique")),
    ("selection", "Qualifying and selecting", ("gate",)),
    ("script", "Strongest script and saving", ("script", "angle", "validate", "save")),
)
DEFAULT_CEILINGS = {"context": 90, "audience": 210, "invention": 330,
                    "selection": 420, "script": 600}
_PHASE_OF = {stage: key for key, _label, stages in PHASES for stage in stages}


def phase_of(stage: str | None) -> str | None:
    return _PHASE_OF.get(str(stage or ""))


def stage_ceilings(budget_seconds: float, spec: str | None = None) -> dict[str, float]:
    """Cumulative phase ceilings for a run budget. ``spec`` (settings
    ``research_stage_ceilings``) is "context=90,audience=210,..." for the
    600 s budget; a malformed or non-increasing spec falls back to the
    defaults. The last phase always ends at the budget itself."""
    raw = dict(DEFAULT_CEILINGS)
    if spec:
        try:
            parsed = {k.strip(): float(v) for k, v in
                      (part.split("=", 1) for part in spec.split(",") if part.strip())}
            ordered = [parsed.get(k) for k, _l, _s in PHASES]
            if (set(parsed) == set(DEFAULT_CEILINGS) and ordered[0] > 0
                    and all(b > a for a, b in zip(ordered, ordered[1:]))):
                raw = parsed
        except (ValueError, TypeError):
            pass
    base = raw["script"]
    scale = float(budget_seconds) / base if base else 1.0
    out = {k: round(raw[k] * scale, 1) for k, _l, _s in PHASES}
    out["script"] = float(budget_seconds)
    return out


def configured_ceilings_spec() -> str | None:
    return getattr(settings, "research_stage_ceilings", None) or None


class StageBudget:
    """Which phase a run is in, against its ceilings. Pure: the run persists
    ``snapshot()`` in ``counters['stage_budget']``, which the live dashboard
    (execution_center) and a resumed segment both read."""

    def __init__(self, budget_seconds: float, prior: dict | None = None,
                 spec: str | None = None):
        self.budget = float(budget_seconds)
        self.ceilings = stage_ceilings(self.budget, spec)
        prior_phases = {p.get("key"): p for p in (prior or {}).get("phases") or []
                        if isinstance(p, dict)}
        self.phases = []
        start = 0.0
        for key, label, _stages in PHASES:
            old = prior_phases.get(key) or {}
            self.phases.append({
                "key": key, "label": label, "start_s": start,
                "ceiling_s": self.ceilings[key],
                "entered_s": old.get("entered_s"), "left_s": old.get("left_s"),
                "state": old.get("state") or "pending",
            })
            start = self.ceilings[key]
        self.current = (prior or {}).get("current")

    def enter(self, stage: str | None, active_s: float) -> None:
        key = phase_of(stage)
        if key is None or key == self.current:
            return
        at = round(max(0.0, float(active_s)), 1)
        keys = [p["key"] for p in self.phases]
        target = keys.index(key)
        for index, p in enumerate(self.phases):
            if index >= target:
                break
            if p["state"] in ("pending", "running"):
                if p["entered_s"] is None:
                    p["state"] = "skipped"      # resumed past it, or nothing to do
                    continue
                p["left_s"] = p["left_s"] if p["left_s"] is not None else at
                p["state"] = "over" if p["left_s"] > p["ceiling_s"] else "done"
        phase = self.phases[target]
        if phase["entered_s"] is None:
            phase["entered_s"] = at
        phase["state"] = "running"
        self.current = key

    def finish(self, active_s: float) -> None:
        """Close the running phase (the run ended or parked for good)."""
        at = round(max(0.0, float(active_s)), 1)
        for p in self.phases:
            if p["state"] == "running":
                p["left_s"] = at
                p["state"] = "over" if at > p["ceiling_s"] else "done"
        self.current = None

    def remaining(self, key: str, active_s: float) -> float:
        """Seconds of active time left before ``key``'s ceiling (may be < 0)."""
        return round(self.ceilings[key] - float(active_s), 1)

    def over(self, key: str, active_s: float) -> bool:
        return self.remaining(key, active_s) <= 0

    def snapshot(self, active_s: float | None = None) -> dict:
        out = {"budget_seconds": self.budget, "current": self.current,
               "phases": [dict(p) for p in self.phases]}
        if active_s is not None:
            out["active_s"] = round(float(active_s), 1)
            if self.current:
                out["current_remaining_s"] = self.remaining(self.current, active_s)
        return out
