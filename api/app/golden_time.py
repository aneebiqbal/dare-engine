"""Golden Time: resource-aware admission for background work.

The mandate: when the authorized computer is on and autonomy is enabled, its
spare capacity is an opportunity to produce useful creator intelligence — but
only when the machine can actually do it. This module is the gate.

It observes real resources (available memory, swap, load, resident models, power
source, user idle time), maps every queued job to a priority class, and decides
which classes the current operating mode may start. It never kills a job, never
terminates another application, and never invents a resource reading: a probe
that cannot be taken is ``None`` and is reported as such.

Operating modes (§7):

``interactive``   a person is using the app; only their own request runs
``balanced``      background research and light generation in spare capacity
``maximum``       substantial background work, still inside resource limits
``overnight``     everything, including the quality/benchmark sweep
``paused``        admit nothing new; active work finishes and checkpoints

The mode is deployment-wide (``global_settings``) and defaults to ``balanced``.
"""
from __future__ import annotations

import json
import os
import subprocess
import time

from . import db
from .settings_store import get as stored, set as store

OPERATING_MODES = (
    # Understandable creator-facing policies (Mission 030.3).
    "battery_saver", "balanced", "performance", "hybrid", "manual",
    # Legacy internal modes, kept so an existing install's stored value still
    # resolves. ``interactive``/``maximum``/``overnight``/``paused`` predate the
    # creator-facing names and behave as they always did.
    "interactive", "maximum", "overnight", "paused",
)
DEFAULT_MODE = "balanced"

# Creator-facing names and one-line explanations for the Autonomous controls.
MODE_LABELS = {
    "battery_saver": "Battery Saver — small local models only; larger work waits",
    "balanced": "Balanced — full work on power, light work on battery",
    "performance": "Performance — more background work, still inside limits",
    "hybrid": "Hybrid — local work, authorized remote for the heavy stages",
    "manual": "Manual — you asked for this run; memory and thermal limits still apply",
    "interactive": "Interactive — only your own request runs",
    "maximum": "Maximum — substantial background work",
    "overnight": "Overnight — everything, including benchmarks",
    "paused": "Paused — nothing new starts",
}

# Priority classes (§6). Lower runs first and is admitted in more modes.
P0_INTERACTIVE = 0   # the current user's own request
P1_RECOVERY = 1      # resuming previously interrupted useful work
P2_DEVELOP = 2       # an approved idea waiting for its script
P3_RESEARCH = 3      # pending research across favorite topics
P4_SCHEDULED = 4     # scheduled channel research and new opportunities
P5_INTELLIGENCE = 5  # competitor intel, audience observation, references
P6_MAINTENANCE = 6   # persona refresh, memory organization, indexing
P7_EVALUATION = 7    # controlled quality evaluation and benchmarks

CLASS_LABELS = {
    P0_INTERACTIVE: "your current request",
    P1_RECOVERY: "interrupted work resuming",
    P2_DEVELOP: "approved ideas awaiting scripts",
    P3_RESEARCH: "pending topic research",
    P4_SCHEDULED: "scheduled channel research",
    P5_INTELLIGENCE: "competitor and reference intelligence",
    P6_MAINTENANCE: "persona and memory maintenance",
    P7_EVALUATION: "quality evaluation and benchmarks",
}

# Which classes each mode admits. ``interactive`` still blocks new research
# (P3+), but it must finish selected videos: recovery and script development
# are the creator's own unfinished work, not spare-capacity missions.
MODE_CLASSES = {
    "paused": (),
    "interactive": (P0_INTERACTIVE, P1_RECOVERY, P2_DEVELOP),
    # Battery Saver still runs the creator's own daily feed and recovery: the
    # parent is database-only and its heavy stages defer individually, so the
    # feed is never dead. New topic research (P3) waits for better conditions.
    "battery_saver": (P0_INTERACTIVE, P1_RECOVERY, P2_DEVELOP,
                      P4_SCHEDULED, P6_MAINTENANCE),
    # P6 is retrieval-only upkeep (refreshing extracted pages): cheap, and it
    # keeps the knowledge index from going stale on a machine used daily. It is
    # still resource-gated and always below a creator's own request.
    # P4_SCHEDULED is the creator's own daily recommendation. It was excluded
    # from the default mode, so "scheduled discovery" never ran unless the owner
    # manually raised the mode to maximum — the feature was dead by default.
    "balanced": (P0_INTERACTIVE, P1_RECOVERY, P2_DEVELOP, P3_RESEARCH,
                 P4_SCHEDULED, P6_MAINTENANCE),
    "performance": (P0_INTERACTIVE, P1_RECOVERY, P2_DEVELOP, P3_RESEARCH,
                    P4_SCHEDULED, P5_INTELLIGENCE, P6_MAINTENANCE),
    "hybrid": (P0_INTERACTIVE, P1_RECOVERY, P2_DEVELOP, P3_RESEARCH,
               P4_SCHEDULED, P5_INTELLIGENCE, P6_MAINTENANCE),
    "manual": tuple(range(8)),
    "maximum": (P0_INTERACTIVE, P1_RECOVERY, P2_DEVELOP, P3_RESEARCH,
                P4_SCHEDULED, P5_INTELLIGENCE, P6_MAINTENANCE),
    "overnight": tuple(range(8)),
}

# Background job kinds (research_worker) → class. Interactive calls are never
# enqueued on this queue, so a missing kind is research rather than a guess.
KIND_CLASS = {
    "research_deepen.v2": P2_DEVELOP,
    "script_write.v2": P2_DEVELOP,
    "script_package.v2": P2_DEVELOP,
    "research_topic.v2": P3_RESEARCH,
    "channel_daily.v2": P4_SCHEDULED,
    "channel_audit.v2": P5_INTELLIGENCE,
    # Knowledge upkeep is retrieval-only, but it still spends the network and
    # the disk: it belongs with maintenance, not ahead of a creator's research.
    "knowledge.refresh": P6_MAINTENANCE,
}

# Resource gates for background *inference*. Retrieval and deterministic work
# are cheap and always allowed when the mode admits them.
_HEAVY_MIN_FREE_GB = {
    "battery_saver": 8.0,
    "balanced": 6.0,
    "hybrid": 6.0,
    "manual": 6.0,
    "performance": 4.0,
    "maximum": 4.0,
    "overnight": 2.0,
}
_SWAP_USED_LIMIT_GB = {
    "battery_saver": 20.0,
    "balanced": 24.0,
    "hybrid": 24.0,
    "manual": 24.0,
    "performance": 28.0,
    "maximum": 28.0,
    "overnight": 32.0,
}
_LOAD_LIMIT = {
    "battery_saver": 8.0,
    "balanced": 12.0,
    "hybrid": 12.0,
    "manual": 12.0,
    "performance": 16.0,
    "maximum": 16.0,
    "overnight": 24.0,
}

# --- capability-aware inference policy (Mission 030.3) ------------------------
# Which modes allow a heavyweight model call in each power state, and whether a
# small local model may run on battery. Memory, swap and load safety are always
# enforced separately and are never bypassed.
_MODE_POWER = {
    # mode:            heavy on AC  heavy on battery  small on battery  remote heavy
    "battery_saver": (True,       False,             True,             False),
    "balanced":      (True,       False,             True,             False),
    "performance":   (True,       False,             True,             False),
    "hybrid":        (True,       False,             True,             True),
    "manual":        (True,       True,              True,             True),
    "interactive":   (True,       False,             True,             False),
    "maximum":       (True,       False,             True,             False),
    "overnight":     (True,       True,              True,             False),
    "paused":        (False,      False,             False,            False),
}

# A model whose weights are at or below this is "small": safe to run on battery
# under a policy that permits it. The KV-cache allocation is checked separately
# by the router against the memory actually free.
_BATTERY_SMALL_MODEL_GB = 4.0

# A lightweight call (a small model serving a fast/reasoning/embedding
# capability) does not need the heavy memory floor; it still must fit and the
# swap/load limits still apply.
_LIGHT_MIN_FREE_GB = 2.0
# A resident model's weights are already in memory; only KV growth is new.
_WARM_MIN_FREE_GB = 2.0

# Capabilities that a small model can serve. Everything else is heavyweight.
_LIGHTWEIGHT_CAPABILITIES = ("fast", "embedding", "reasoning")

_SETTING_KEY = "golden_time:mode"


# --- operating mode -----------------------------------------------------------

def normalise_mode(mode: str | None) -> str:
    text = (mode or "").strip().lower()
    return text if text in OPERATING_MODES else DEFAULT_MODE


def mode() -> str:
    return normalise_mode(stored(_SETTING_KEY))


def set_mode(mode: str | None) -> str:
    chosen = normalise_mode(mode)
    store(_SETTING_KEY, chosen)
    return chosen


# --- resource probe -----------------------------------------------------------

def _swap_used_gb() -> float | None:
    try:
        out = subprocess.run(["sysctl", "-n", "vm.swapusage"],
                             capture_output=True, text=True, timeout=5).stdout
        for token in out.replace("=", " ").split():
            if token.endswith("M") and token[:-1].replace(".", "").isdigit():
                return round(float(token[:-1]) / 1024.0, 1)
    except Exception:  # noqa: BLE001 - a probe must never break admission
        pass
    return None


def _power_source() -> str | None:
    """'ac', 'battery' or None. A laptop on battery is not a Golden Time host."""
    try:
        out = subprocess.run(["pmset", "-g", "batt"],
                             capture_output=True, text=True, timeout=5).stdout
        if "AC Power" in out:
            return "ac"
        if "Battery Power" in out:
            return "battery"
    except Exception:  # noqa: BLE001
        pass
    return None


def _idle_seconds() -> float | None:
    """Seconds since the last human input, or None when it cannot be read."""
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem"],
                             capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if "HIDIdleTime" in line:
                digits = "".join(ch for ch in line.split("=", 1)[-1]
                                 if ch.isdigit())
                if digits:
                    return round(int(digits) / 1e9, 1)
    except Exception:  # noqa: BLE001
        pass
    return None


def probe() -> dict:
    """One honest sample of the machine. ``None`` means "could not be read"."""
    from . import model_router

    available = model_router.measure_available_gb()
    try:
        load = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):  # pragma: no cover - non-POSIX
        load = None
    return {
        "available_gb": available,
        "swap_used_gb": _swap_used_gb(),
        "load": load,
        "power": _power_source(),
        "idle_seconds": _idle_seconds(),
        "resident_models": list(model_router.resident_models()),
        # The actual per-model allocation: context window and resident memory.
        # A model held at an unbounded window is the difference between a free
        # machine and swap, so Activity shows it rather than only its name.
        "model_memory": [dict(row) for row in model_router.resident_model_details()],
        "taken_at": int(time.time()),
    }


def _machine_blockers(sample: dict, floor_gb: float | None = None) -> list[str]:
    """Memory, swap and load reasons only. The power source is a policy input,
    not a machine limit, so a mode that permits work on battery can still refuse
    a call the machine cannot carry."""
    current = mode()
    reasons: list[str] = []
    free_min = floor_gb if floor_gb is not None \
        else _HEAVY_MIN_FREE_GB.get(current, 6.0)
    avail = sample.get("available_gb")
    if avail is None:
        reasons.append("Available memory could not be measured.")
    elif float(avail) < free_min:
        reasons.append(f"Only {avail} GB of memory is free; this call needs "
                       f"{free_min} GB.")
    swap_limit = _SWAP_USED_LIMIT_GB.get(current, 24.0)
    swap = sample.get("swap_used_gb")
    if swap is not None and float(swap) >= swap_limit:
        reasons.append(f"Swap is {swap} GB in use (limit {swap_limit} GB); "
                       "the machine is already under memory pressure.")
    load_limit = _LOAD_LIMIT.get(current, 12.0)
    load = sample.get("load")
    if load is not None and float(load) >= load_limit:
        reasons.append(f"Load average is {load} (limit {load_limit}).")
    return reasons


def resource_limit_blockers(sample: dict | None = None) -> list[str]:
    """Why the machine cannot carry a model call now, ignoring the mode.

    The mode (paused/interactive) is an operator decision, not a resource
    reading, and a creator's own admitted work must not be parked by it. A run
    that is already executing uses this to decide whether its next *heavy*
    stage may start, so it defers only the model call and keeps the retrieval it
    already persisted.
    """
    sample = sample if sample is not None else probe()
    reasons: list[str] = []
    if sample.get("power") == "battery":
        reasons.append("The computer is on battery power.")
    return reasons + _machine_blockers(sample)


def resource_blockers(sample: dict | None = None) -> list[str]:
    """Why heavy background inference cannot start now, in plain language."""
    sample = sample if sample is not None else probe()
    current = mode()
    if current == "paused":
        return ["Autonomous execution is paused."]
    if current == "interactive":
        return ["Interactive mode: background work waits for your request."]
    return resource_limit_blockers(sample)


# --- priority classification --------------------------------------------------

def job_class(kind: str | None, payload: dict | None = None) -> int:
    """The priority class of a queued job.

    ``payload.priority`` is the producer's own claim: 0 is work a person is
    waiting for, 2 is work the scheduler started. Background work is then
    refined by kind, so a deepen of an approved idea outranks a trend sweep.

    ``payload.class_hint`` lets a producer reclassify a job whose *purpose*
    differs from its kind's default: the daily pipeline's channel audit is
    scheduled feed work (P4), not competitor intelligence (P5), so a fresh
    channel gets its context instead of waiting a day for it.
    """
    body = payload or {}
    hint = body.get("class_hint")
    if isinstance(hint, int) and not isinstance(hint, bool) \
            and 0 <= int(hint) <= P7_EVALUATION:
        return int(hint)
    try:
        stamped = int(body.get("priority"))
    except (TypeError, ValueError):
        stamped = 1
    if stamped <= 0:
        return P0_INTERACTIVE
    if stamped >= 2:
        return KIND_CLASS.get(str(kind or ""), P3_RESEARCH)
    return P1_RECOVERY


def admitted_classes() -> tuple[int, ...]:
    return MODE_CLASSES.get(mode(), MODE_CLASSES[DEFAULT_MODE])


def unreviewed_ready_scripts() -> int:
    """Ready scripts the creator has not archived, rejected or approved yet.

    Finish-first rule: once a small slate of finished videos is waiting, new
    research missions yield so the machine spends capacity on packaging and
    review, not on more ideas.
    """
    try:
        from .config import settings

        rows = db.read(
            "SELECT count(*) FROM video_ideas "
            "WHERE script_state = 'ready' "
            "AND status NOT IN ('archived', 'rejected') "
            "AND approved_version IS NULL",
        )
        return int((rows[0][0] if rows else 0) or 0)
    except Exception:  # noqa: BLE001 - admission must not crash on a read miss
        return 0


def admit(kind: str | None, payload: dict | None = None,
          *, lightweight: bool = False) -> tuple[bool, str | None]:
    """May this job start now? Returns (allowed, reason-when-not).

    ``lightweight=True`` is the retrieval-only class: it still respects the
    operator's mode (paused/interactive) and the machine's class policy, but it
    does not require the spare memory a model call needs. Scheduled daily
    discovery uses it, so an unfinished video or a laptop on battery never
    starves the daily feed; the heavy model calls inside the run are deferred by
    this same gate when the resources are not there.
    """
    current = mode()
    if current == "paused":
        return False, "Autonomous execution is paused."
    job_class_id = job_class(kind, payload)
    if job_class_id not in admitted_classes():
        return False, (f"{current} mode does not admit "
                       f"{CLASS_LABELS[job_class_id]}.")
    if job_class_id < P2_DEVELOP:
        return True, None
    # New *topic* research yields while finished videos wait. Scheduled daily
    # discovery is deliberately exempt (P4+): an unreviewed script or an
    # unfinished video must not indefinitely starve the daily feed, which is the
    # owner's standing requirement. It still respects the resource policy below.
    if job_class_id == P3_RESEARCH:
        try:
            from .config import settings

            cap = int(getattr(settings, "unreviewed_script_slate", 3) or 3)
        except Exception:  # noqa: BLE001
            cap = 3
        waiting = unreviewed_ready_scripts()
        if waiting >= cap:
            return False, (f"{waiting} finished videos are waiting for your review; "
                           "new research waits until you archive, approve or record.")
    if lightweight:
        return True, None
    blockers = resource_blockers()
    if blockers:
        return False, " ".join(blockers)
    return True, None


def inference_policy(capability: str | None = None, *, kind: str | None = None,
                     sample: dict | None = None,
                     model: str | None = None) -> dict:
    """One capability-aware decision for a single model call.

    Every inference path consults this: research planning, creative development,
    opportunities, claim verification, workshop generation, narration and the
    director's proposals. It answers what a job-class gate cannot:

    - which **capability** the call needs (from the job kind);
    - whether that capability is **lightweight** (a small model can serve it) or
      **heavyweight**;
    - whether the active mode and the machine's real state allow it now, and if
      not, whether a small model may run instead or the call must defer.

    Memory, swap and load safety are always enforced. Battery alone is a policy
    input: a mode that permits it may run a small model, and ``manual`` may run
    a large one, but neither bypasses a machine that cannot carry the call.
    """
    from . import model_router

    sample = sample if sample is not None else probe()
    current = mode()
    cap = capability or model_router.capability_for_kind(kind)
    workload = "lightweight" if cap in _LIGHTWEIGHT_CAPABILITIES else "heavyweight"
    available = sample.get("available_gb")
    context = model_router.context_budget(kind)
    if model:
        # An owner's explicit stage model (CREATIVE_MODEL, SCRIPT_MODEL) is a
        # deliberate choice; it is still checked against the memory that is free.
        selected = model
        details = model_router.models().get(model) or {}
    else:
        selected = model_router.select(
            cap, available_gb=float(available or 0.0), context=context,
            headroom_gb=model_router.headroom_gb(),
            resident=model_router.resident_models())
        details = (model_router.models().get(selected) or {}) if selected else {}
    resident = float(details.get("resident_gb") or details.get("size_gb") or 0.0)
    footprint = model_router.footprint_gb(details, context) if details else None
    # Admission uses the resident footprint plus the measured generation
    # working-set margin, so a model is never admitted on its base size alone.
    needed = model_router.admission_gb(details, context) if details else None
    on_battery = sample.get("power") == "battery"
    heavy_ac, heavy_battery, small_battery, remote_heavy = _MODE_POWER.get(
        current, _MODE_POWER["balanced"])
    result = {"capability": cap, "workload": workload, "model": selected,
              "resident_gb": resident, "footprint_gb": footprint,
              "on_battery": on_battery,
              "allowed": False, "reason": None, "remote": False}
    if current == "paused":
        result["reason"] = "Autonomous execution is paused."
        return result
    warm = selected in model_router.resident_models() if selected else False
    # A resident model has already paid its weight; the call only needs room
    # for KV growth. Requiring the full cold-start floor blocked every heavy
    # call on a machine whose free memory was low *because* the model was
    # already loaded (measured 2026-12-18: a resident 35B, 5.4 GB free, every
    # creative call deferred as "only 5.4 GB is free").
    floor = (_LIGHT_MIN_FREE_GB if workload == "lightweight"
             else (_WARM_MIN_FREE_GB if warm else None))
    machine = _machine_blockers(sample, floor)
    if machine:
        result["reason"] = " ".join(machine)
        return result
    if available is not None and needed is not None and not warm \
            and float(available) < needed + model_router.headroom_gb():
        result["reason"] = (f"the {selected} model needs about {needed} GB plus "
                            f"{model_router.headroom_gb():g} GB of headroom but only "
                            f"{available} GB is free")
        return result
    if selected is None:
        result["reason"] = ("no installed model fits the memory that is free; "
                            "free memory or choose a smaller model")
        return result
    if workload == "lightweight":
        result["allowed"] = True
        return result
    if on_battery:
        if heavy_battery:
            result["allowed"] = True
            return result
        if small_battery and resident <= _BATTERY_SMALL_MODEL_GB:
            result["allowed"] = True
            return result
        if small_battery:
            # The strongest model that fits may still be too large for battery.
            # A capability whose chain includes a small model (coding, vision)
            # serves it with that; creative has no smaller model in its chain, so
            # it correctly keeps deferring rather than degrading the work.
            small_model = model_router.select(
                cap,
                profile=model_router._CAPABILITY_PROFILE.get(cap, "automatic"),
                available_gb=float(available or 0.0), context=context,
                headroom_gb=model_router.headroom_gb(),
                max_resident_gb=_BATTERY_SMALL_MODEL_GB)
            if small_model:
                small_details = model_router.models().get(small_model) or {}
                result["model"] = small_model
                result["resident_gb"] = float(
                    small_details.get("resident_gb")
                    or small_details.get("size_gb") or 0.0)
                result["footprint_gb"] = model_router.footprint_gb(
                    small_details, context)
                result["allowed"] = True
                return result
        if remote_heavy:
            from .ai import longcat_available

            if longcat_available():
                result["allowed"] = True
                result["remote"] = True
                result["model"] = None
                return result
            result["reason"] = ("on battery power and no authorized remote "
                               "provider is configured for the heavy stage")
            return result
        result["reason"] = ("on battery power; this stage needs a larger model. "
                            "Plug in, or choose Hybrid/Manual if that is your "
                            "decision.")
        return result
    if heavy_ac:
        result["allowed"] = True
        return result
    result["reason"] = f"{current} mode does not run a heavy model call."
    return result


# --- deferral -----------------------------------------------------------------

DEFER_SECONDS = 60.0
DEFER_KEY = "golden_time:last_defer"


def defer(job_id: str, seconds: float | None = None) -> None:
    """Put a claimed job back without spending an attempt or counting a park.

    Used when the claim succeeded but admission says now is not the time: the
    job returns to ``queued``, stays visible, and becomes claimable later. The
    attempt is not counted — nothing failed.
    """
    delay = DEFER_SECONDS if seconds is None else max(1.0, float(seconds))
    try:
        db.write_one(
            "UPDATE jobs SET state = 'queued', locked_by = NULL, "
            "attempts = GREATEST(attempts - 1, 0), "
            "available_at = now() + make_interval(secs => %s), "
            "updated_at = now() WHERE id = %s",
            (delay, str(job_id)),
        )
    except Exception:  # noqa: BLE001 - a deferral must never lose the job
        pass


def note_defer(reason: str) -> None:
    try:
        store(DEFER_KEY, f"{int(time.time())}:{reason[:200]}")
    except Exception:  # noqa: BLE001
        pass


def last_defer() -> dict | None:
    raw = stored(DEFER_KEY) or ""
    stamp, _, reason = raw.partition(":")
    if not stamp.isdigit():
        return None
    return {"at": int(stamp), "reason": reason}


# --- status -------------------------------------------------------------------

def _queue_counts() -> list[dict]:
    """Queued jobs by class, for the UI. One read, no per-row work."""
    try:
        rows = db.read(
            "SELECT j.kind, j.payload->>'priority', count(*) "
            "FROM jobs j WHERE j.state = 'queued' GROUP BY 1, 2", ()) or []
    except Exception:  # noqa: BLE001
        return []
    counts: dict[int, int] = {}
    for kind, priority, n in rows:
        try:
            payload = {"priority": int(priority)}
        except (TypeError, ValueError):
            payload = {"priority": 1}
        counts[job_class(kind, payload)] = counts.get(job_class(kind, payload), 0) + int(n)
    return [{"class": c, "label": CLASS_LABELS[c], "queued": counts.get(c, 0)}
            for c in sorted(CLASS_LABELS)]


def _active_counts() -> list[dict]:
    try:
        rows = db.read(
            "SELECT j.kind, j.payload->>'priority', count(*) FROM jobs j "
            "WHERE j.state = 'running' GROUP BY 1, 2", ()) or []
    except Exception:  # noqa: BLE001
        return []
    counts: dict[int, int] = {}
    for kind, priority, n in rows:
        try:
            payload = {"priority": int(priority)}
        except (TypeError, ValueError):
            payload = {"priority": 1}
        counts[job_class(kind, payload)] = counts.get(job_class(kind, payload), 0) + int(n)
    return [{"class": c, "label": CLASS_LABELS[c], "active": counts.get(c, 0)}
            for c in sorted(counts)]


def _hardware_summary() -> dict:
    """The machine tier and what fits now; never raises into the status call."""
    try:
        from . import model_router

        return model_router.hardware_report()
    except Exception:  # noqa: BLE001 - a summary is informational
        return {}


def status() -> dict:
    """Everything the Autonomous controls show, in one read-only call."""
    sample = probe()
    current = mode()
    classes = admitted_classes()
    return {
        "mode": current,
        "modes": list(OPERATING_MODES),
        "resources": sample,
        # What the machine is and what fits on it now, so a creator is told
        # "waiting for available memory" in ordinary words rather than having to
        # read model names and gigabytes.
        "hardware": _hardware_summary(),
        "blockers": resource_blockers(sample),
        "admitted": [{"class": c, "label": CLASS_LABELS[c]} for c in classes],
        "queued": _queue_counts(),
        "active": _active_counts(),
        "last_defer": last_defer(),
        "last_recovery": last_recovery(),
    }


# --- recovery -----------------------------------------------------------------

RECOVERY_KEY = "golden_time:last_recovery"


def _active_total() -> int:
    return sum(row["active"] for row in _active_counts())


def _free_models() -> str | None:
    """Ask the local engine bridge to unload its models. Never raises.

    This is the one resource Clipdesk actually owns: the models it asked Ollama
    to load. The bridge may be absent (a remote deployment), in which case there
    is nothing to release and the honest answer is None.
    """
    try:
        import urllib.request

        from . import model_router
        from .config import settings

        base = settings.model_bridge_url.rstrip("/")
        req = urllib.request.Request(base + "/models/free", data=b"{}",
                                     method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read() or b"{}")
        model_router.invalidate_resident_cache()
        return "unloaded" if body.get("ok", True) else str(body.get("error"))[:200]
    except Exception:  # noqa: BLE001 - a release is best-effort, never a blocker
        return None


def note_recovery(summary: dict) -> None:
    try:
        store(RECOVERY_KEY, json.dumps(summary, ensure_ascii=False)[:400])
    except Exception:  # noqa: BLE001
        pass


def last_recovery() -> dict | None:
    raw = stored(RECOVERY_KEY) or ""
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def recover() -> dict:
    """The full lifecycle: observe, diagnose, release what we own, reassess.

    Refusal alone is not a recovery. When heavy inference is blocked and no
    Clipdesk job is running, the models Clipdesk loaded are the resource it can
    give back, so they are released and the machine is reassessed. The result is
    persisted so the Activity surface can show what happened rather than only
    what is blocked.
    """
    before = probe()
    blockers_before = resource_blockers(before)
    released = None
    current = mode()
    if blockers_before and current not in ("paused", "interactive"):
        if _active_total() == 0:
            released = _free_models()
    after = probe()
    blockers_after = resource_blockers(after)
    summary = {
        "at": int(time.time()),
        "blockers_before": blockers_before,
        "released": released,
        "available_gb_before": before.get("available_gb"),
        "available_gb_after": after.get("available_gb"),
        "blockers_after": blockers_after,
        "recovered": bool(blockers_before) and not blockers_after,
    }
    note_recovery(summary)
    return summary
