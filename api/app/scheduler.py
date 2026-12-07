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
PRIORITY_SCRIPT = 1
PRIORITY_RESEARCH = 2
PRIORITY_NORMAL = 1

# Model-call kinds (``payload.kind``) a person waits on in the page. Small,
# bounded by per-user daily limits, so letting them jump the queue cannot
# starve research for long; research waits at most one such call each.
CREATOR_KINDS = (
    "studio_hooks", "studio_beat", "claim_verify", "interest_suggestions",
    "hook_rewrite", "suggest", "help", "editor", "clip_review", "export",
    "results_summary", "pool_review",
)
# Work on a video the creator already selected: its narration, package and
# treatment. This is the second tier, ahead of any fresh research, so an
# unfinished selected video is finished before a mission starts a new one.
SCRIPT_KINDS = (
    "video_script", "video_script_part", "production_package",
    "production_package_fill", "story_treatment", "narration",
)
# Fresh research and ideation. Background by nature: it must yield to a
# creator's own requests and to a video that is already in flight.
RESEARCH_KINDS = (
    "topic_candidates", "topic_candidates_legacy", "evidence_plan",
    "ideate", "original_angles", "concept", "concept_refine", "plan", "angle",
    "premise_tournament", "opportunity_slate",
)
INTERACTIVE_KINDS = CREATOR_KINDS + SCRIPT_KINDS + RESEARCH_KINDS
INTERACTIVE_PREFIXES = ("onboarding_", "trending")


def inference_class(kind: str | None) -> str:
    name = str(kind or "")
    if name in INTERACTIVE_KINDS or name.startswith(INTERACTIVE_PREFIXES):
        return LIGHT_INFERENCE
    return HEAVY_INFERENCE


def job_priority(kind: str | None) -> int:
    """The claim priority stamped on a new inference job (lower first).

    A creator's own request wins, then the script/package of a video already in
    flight, then fresh research. Anything unlisted keeps the middle tier.
    """
    name = str(kind or "")
    if name in CREATOR_KINDS or name.startswith(INTERACTIVE_PREFIXES):
        return PRIORITY_INTERACTIVE
    if name in SCRIPT_KINDS:
        return PRIORITY_SCRIPT
    if name in RESEARCH_KINDS:
        return PRIORITY_RESEARCH
    return PRIORITY_NORMAL


def priority_sql(alias: str = "j") -> str:
    """SQL for a job row's claim priority.

    Derived from the payload's ``kind`` as well as an explicit ``priority``,
    because the older production code that shares this database creates
    inference jobs without the stamp; the device claim (served by the newer
    code) still puts a creator's own calls first."""
    def listed(kinds):
        return ", ".join(f"'{k}'" for k in kinds)

    likes = " OR ".join(f"{alias}.payload->>'kind' LIKE '{p}%%'"
                        for p in INTERACTIVE_PREFIXES)
    return (
        f"(CASE WHEN ({alias}.payload->>'priority') ~ '^[0-9]$' "
        f"THEN ({alias}.payload->>'priority')::int "
        f"WHEN {alias}.payload->>'kind' IN ({listed(CREATOR_KINDS)}) OR {likes} "
        f"THEN {PRIORITY_INTERACTIVE} "
        f"WHEN {alias}.payload->>'kind' IN ({listed(SCRIPT_KINDS)}) "
        f"THEN {PRIORITY_SCRIPT} "
        f"WHEN {alias}.payload->>'kind' IN ({listed(RESEARCH_KINDS)}) "
        f"THEN {PRIORITY_RESEARCH} ELSE {PRIORITY_NORMAL} END)"
    )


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


def script_concurrency() -> int:
    """Scripts run one at a time: the paired computer runs one heavy call at a
    time, so a second concurrent script only parks on the device and dies."""
    return _bounded("SCRIPT_CONCURRENCY", getattr(settings, "script_concurrency", 1),
                    high=2)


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
                ONLINE_SECONDS, DEVICE_JOB_ONLINE_SECONDS, user_id, user_id,
            ))
        except Exception:  # noqa: BLE001 - e.g. sharing columns not migrated
            try:
                rows = db.read(_VERDICT_SQL_PRIVATE, (
                    list(self.kinds), self.deployment_id, self.contract, self.job_id,
                    ONLINE_SECONDS, DEVICE_JOB_ONLINE_SECONDS, user_id,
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
# A running inference job proves its device is alive even when the between-jobs
# heartbeat is older than ONLINE_SECONDS. The worker renews it during a call;
# the lease is 90 s, so 180 s is one full missed renewal cycle plus margin.
DEVICE_JOB_ONLINE_SECONDS = 180

_CONTENDED = (
    "EXISTS (SELECT 1 FROM jobs q WHERE q.kind = ANY(%s) AND q.state = 'queued' "
    "AND q.available_at <= now() AND q.payload->>'deployment_id' = %s "
    "AND q.payload->>'contract' = %s AND q.id <> %s::uuid)"
)
_VERDICT_SQL = (
    f"SELECT {_CONTENDED}, EXISTS (SELECT 1 FROM worker_devices d "
    "WHERE d.status = 'paired' "
    # A device heartbeats between jobs; a long generation (up to the call
    # deadline) legitimately goes quiet, so a device holding a live running
    # job is online even when its last_seen is older than the poll window.
    "AND (d.last_seen_at > now() - make_interval(secs => %s) "
    "     OR EXISTS (SELECT 1 FROM jobs b WHERE b.worker_device_id = d.id "
    "                 AND b.state = 'running' "
    "                 AND b.heartbeat_at > now() - make_interval(secs => %s))) "
    "AND (d.user_id = %s::uuid OR (d.shared AND d.organization_id IN ("
    "SELECT m.organization_id FROM organization_members m WHERE m.user_id = %s::uuid))))"
)
_VERDICT_SQL_PRIVATE = (
    f"SELECT {_CONTENDED}, EXISTS (SELECT 1 FROM worker_devices d "
    "WHERE d.status = 'paired' "
    "AND (d.last_seen_at > now() - make_interval(secs => %s) "
    "     OR EXISTS (SELECT 1 FROM jobs b WHERE b.worker_device_id = d.id "
    "                 AND b.state = 'running' "
    "                 AND b.heartbeat_at > now() - make_interval(secs => %s))) "
    "AND d.user_id = %s::uuid)"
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
