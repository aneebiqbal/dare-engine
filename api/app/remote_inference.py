"""Durable remote inference through the authenticated worker protocol.

In ``REMOTE_WORKER`` mode the cloud does not run a model. It enqueues a typed
job on the canonical queue, waits for an authorized local device, and returns
only real output. A call that cannot finish inside the wait budget raises
``RemotePending`` so the research orchestrator can park the run at a checkpoint
and resume the same job later instead of enqueueing a duplicate or fabricating
a fallback.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import db
from .config import settings
from .scheduler import current_park_policy, job_priority

# Bookkeeping writes that nothing on the run's path reads back (live-timeline
# events, usage rows) go through ONE background thread, in order. Each was a
# pooled session (BEGIN + INSERT + COMMIT, ~0.95 s against the managed
# database, measured 2026-12-03) paid inline: four per model call, ~4 s of
# every call's critical path.
_background = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clipdesk-bookkeeping")


def later(fn, *args, **kwargs) -> None:
    """Run ``fn`` on the ordered background writer; never raises."""
    def run():
        try:
            fn(*args, **kwargs)
        except Exception:  # noqa: BLE001 - bookkeeping never fails a call
            pass
    try:
        _background.submit(run)
    except RuntimeError:  # interpreter shutting down: write inline
        run()


def _event(run_id: str | None, event_type: str, message: str, **kwargs) -> None:
    """A live-timeline event for the run, written in the background."""
    if not run_id:
        return

    def emit():
        from . import research_events

        research_events.emit(str(run_id), event_type, message, **kwargs)
    later(emit)


@contextlib.contextmanager
def _trip():
    """A cursor whose statements each run in autocommit: one round trip each.

    A pooled session is BEGIN + statement + COMMIT (three round trips); every
    statement here is atomic on its own."""
    with db.session() as conn:
        with contextlib.suppress(Exception):
            conn.autocommit = True
        try:
            with conn.cursor() as cur:
                yield cur
        finally:
            if not getattr(conn, "closed", False):
                with contextlib.suppress(Exception):
                    conn.autocommit = False

# Stages that carry the creative burden; they go to the larger model when the
# device advertises the capability. Everything else is plain text inference.
# The kinds a local device should run on the creative model. Derived from
# shared/model_registry.json, not listed here: a hardcoded set silently drifted
# and left 21 creative kinds (topic_candidates, production_package_fill,
# story_treatment, video_script_part, …) routing as TEXT_INFERENCE. The router
# then picked a different model for each stage and the Mac reloaded the 27B and
# 35B around every research run and script (measured 2026-12-06: a 162-token
# package fill took 114 s, essentially all model load).
_FALLBACK_CREATIVE_KINDS = {
    "video_script", "ideate", "original_angles", "creative_critique",
    "concept", "script", "deepen", "evidence_plan", "claim_review",
}
_CREATIVE_KINDS: set[str] | None = None


def creative_kinds() -> set[str]:
    global _CREATIVE_KINDS
    if _CREATIVE_KINDS is None:
        try:
            from . import model_router

            reg = model_router.registry()
            _CREATIVE_KINDS = {
                kind for kind, cap in (reg.get("kind_capability") or {}).items()
                if cap == "creative"
            }
        except Exception:  # noqa: BLE001 - the explicit set still routes
            _CREATIVE_KINDS = set(_FALLBACK_CREATIVE_KINDS)
    return _CREATIVE_KINDS


# The model call a run was waiting on when it parked (Agent A, scheduler). On
# the resumed segment the first call with the same request is answered from
# that job, done or still running, instead of being asked again: the device
# overwrites a job's idempotency key on completion, so without this a call
# that finished while its run was parked was generated a second time.
_resume_job: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_resume_job", default=None)


def set_resume_job(job_id: str | None) -> None:
    _resume_job.set(str(job_id) if job_id else None)


def _resumed_job(user_id: str, key: str) -> str | None:
    """The parked call's job when this call asks the same thing (one read)."""
    job_id = _resume_job.get()
    if not job_id:
        return None
    try:
        with _trip() as cur:
            cur.execute(
                "SELECT state FROM jobs WHERE id = %s AND user_id = %s "
                "AND payload->>'request_key' = %s",
                (job_id, user_id, key),
            )
            row = cur.fetchone()
    except Exception:  # noqa: BLE001 - fall back to a normal enqueue
        return None
    if row is None:
        return None
    _resume_job.set(None)  # matched once; a later identical ask is a new call
    return job_id if row[0] in ("running", "done") else None


class RemotePending(Exception):
    """The job is still waiting for a worker; safe to resume later.

    ``claimed`` says whether a device had started the job when the wait ended,
    so a caller can tell "no device picked it up" from "still generating"."""

    def __init__(self, job_id: str, claimed: bool = False, reason: str | None = None):
        super().__init__(job_id)
        self.job_id = job_id
        self.claimed = claimed
        # Why the wait ended early (scheduler.ParkPolicy): "no_device" (no
        # paired computer online) or "device_busy" (the computer is working on
        # other jobs and another run needs this slot). None: the wait budget
        # itself ran out, as before.
        self.reason = reason


class RemoteUnavailable(Exception):
    pass


class Backpressure(RemoteUnavailable):
    """The account already has more queued/running inference than the device can
    reasonably finish. Raised at admission so the run parks instead of stacking
    another impossible job."""


class RunCancelled(Exception):
    """The owner cancelled the research run this call belongs to. Raised at
    enqueue and within one poll of the cancel, so a cancel never waits for a
    generation to finish."""


class RunBudgetSpent(Exception):
    """The research run's own deadline passed before or while an inference
    call ran. Not a worker problem — the run is out of time — so it must not
    be reported as "waiting for a worker" (it used to be, and the run then sat
    parked forever with a false explanation)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _capability(kind: str) -> str:
    return "CREATIVE_INFERENCE" if kind in creative_kinds() else "TEXT_INFERENCE"


def worker_model(kind: str, requested: str | None = None) -> str:
    """The model name to stamp on a job for a local device ("" = device picks).

    ``LLM_MODEL`` is the cloud provider's model id. A device cannot run it, and
    a device that receives it either fails the job or silently substitutes, so
    it is never sent unless ``LLM_BASE_URL`` is itself a local endpoint (the
    owner pointed the provider at Ollama, so the id is a local model name).
    """
    cloud_only = (settings.llm_model or "").strip()
    if settings.llm_is_local:
        cloud_only = ""
    name = (requested or "").strip()
    if name and name == cloud_only:
        name = ""
    if name and _capability(kind) == "CREATIVE_INFERENCE":
        # A stage override (SCRIPT_MODEL, CREATIVE_MODEL, …) cannot carry a
        # creative stage on a model that does not declare it: the device would
        # substitute a light model or fail the job. Let the creative policy win.
        from . import model_router

        entry = model_router.registry().get("models", {}).get(name) or {}
        caps = entry.get("capabilities") or []
        if caps and "creative" not in caps:
            name = ""
    if not name and _capability(kind) == "CREATIVE_INFERENCE":
        name = (settings.worker_creative_model or "").strip()
    if not name:
        name = (settings.worker_text_model or "").strip()
    if not name and settings.llm_is_local:
        name = (settings.llm_model or "").strip()
    if not name:
        # No explicit stage/config model: choose from the verified registry by
        # capability, profile and the memory that is actually available.
        from . import model_router

        resident = tuple(m.strip() for m in
                         (settings.worker_resident_models or "").split(",") if m.strip())
        name = model_router.select_for_kind(
            kind, profile=settings.model_profile,
            available_gb=settings.model_available_gb, resident=resident) or ""
    return name


def _key(user_id: str, kind: str, model: str, system: str, prompt: str,
         schema: dict | None = None) -> str:
    # The schema is part of the question: a stored answer that satisfied an
    # older, looser schema (an empty candidate list) must not be replayed
    # against a stricter one forever.
    raw = json.dumps([user_id, kind, model or "", system, prompt,
                      schema or None], ensure_ascii=False, sort_keys=True)
    return "infer:" + hashlib.sha256(raw.encode()).hexdigest()[:24]


def decode_schema(schema: dict | None) -> dict | None:
    """The schema the device decodes against: every object property required.

    Schema-constrained decoding writes only what the grammar forces, so each
    optional field was silently skipped: the hook of every idea (12 of 12
    concepts rejected, run 8b3251e9), the hook and beat visuals of every
    outline (script failed "no hook", run fad5a8e1). Requiring every property
    makes the model write each field — empty when it does not apply. The
    answer is still validated against the original, looser ``schema``.
    """
    if not isinstance(schema, dict):
        return schema
    out = {k: v for k, v in schema.items() if k != "x-optional"}
    props = out.get("properties")
    if isinstance(props, dict) and props:
        # A property marked "x-optional" stays optional: nothing downstream
        # reads it, and forcing it only adds tokens (verification_note doubled
        # the evidence plan, 444 -> 1008 tokens, run 98b3c8f5).
        out["properties"] = {k: decode_schema(v) for k, v in props.items()}
        out["required"] = [k for k, v in props.items()
                           if not (isinstance(v, dict) and v.get("x-optional"))]
    items = out.get("items")
    if isinstance(items, dict):
        out["items"] = decode_schema(items)
    return out


def _run_state(run_id: str | None) -> tuple[bool, float | None]:
    """(cancel requested, run created epoch) for the call's research run."""
    if not run_id:
        return False, None
    try:
        rows = db.read(
            "SELECT cancel_requested, extract(epoch from created_at) "
            "FROM research_runs WHERE id = %s", (str(run_id),),
        )
    except Exception:  # noqa: BLE001 - a missing row is not a cancel
        return False, None
    if not rows:
        return False, None
    return bool(rows[0][0]), (float(rows[0][1]) if rows[0][1] is not None else None)


def _extend_job_deadline(job_id: str, seconds: float) -> None:
    try:
        with _trip() as cur:  # one autocommit statement
            cur.execute(
                "UPDATE jobs SET payload = jsonb_set(payload, '{deadline_epoch}', "
                "to_jsonb(round((COALESCE((payload->>'deadline_epoch')::numeric, "
                "extract(epoch from now())::numeric) + %s)::numeric, 3))) "
                "WHERE id = %s AND state = 'queued'",
                (round(float(seconds), 3), job_id),
            )
    except Exception:  # noqa: BLE001 - best effort; the device also has its own cap
        pass


def _fail_cancelled(job_id: str) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state = 'failed', error = 'cancelled by owner', "
                "lease_expires_at = NULL, updated_at = now() "
                "WHERE id = %s AND state IN ('queued', 'running')", (job_id,),
            )


def _enqueue(cur, user_id: str, capability: str, key: str, body: dict) -> str:
    """Insert the job, or reuse the identical one (same user, kind, model and
    prompt). A reused job carries the new caller's deadline: a still-queued job
    has it refreshed, and a failed one — typically a device that refused or
    abandoned it on an earlier, expired deadline — is re-queued with it instead
    of failing every later retry of the same prompt forever. A running or done
    job is left alone; its answer is what the caller wants.

    Backpressure: an account at ``max_pending_inference_per_user`` queued or
    running inference jobs is refused, so a burst of runs cannot accumulate
    hundreds of jobs no device could finish in their deadlines."""
    cur.execute(
        "SELECT count(*) FROM jobs WHERE user_id = %s "
        "AND kind LIKE '%%INFERENCE%%' AND state IN ('queued','running')",
        (user_id,),
    )
    row = cur.fetchone()
    if row and int(row[0]) >= max(1, int(settings.max_pending_inference_per_user)):
        raise Backpressure(
            f"{row[0]} inference jobs already queued for this account")
    cur.execute(
        "INSERT INTO jobs (kind, capability, payload, user_id, state, available_at, "
        "idempotency_key) VALUES (%s, %s, %s, %s, 'queued', now(), %s) "
        "ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
        (capability, capability, json.dumps(body), user_id, key),
    )
    row = cur.fetchone()
    if row:
        return str(row[0])
    cur.execute(
        "UPDATE jobs SET payload = %s, "
        "state = 'queued', error = NULL, available_at = now(), updated_at = now(), "
        "lease_expires_at = NULL, locked_by = NULL, worker_device_id = NULL "
        "WHERE idempotency_key = %s AND user_id = %s AND state IN ('queued', 'failed') "
        "RETURNING id",
        (json.dumps(body), key, user_id),
    )
    row = cur.fetchone()
    if row:
        return str(row[0])
    cur.execute("SELECT id FROM jobs WHERE idempotency_key = %s AND user_id = %s",
                (key, user_id))
    return str(cur.fetchone()[0])


def _fetch(cur, job_id: str, run_id: str | None = None) -> dict | None:
    """The job's state, and (with ``run_id``) whether its run was cancelled,
    in ONE statement: a poll used to be a session plus a separate cancel read
    (four round trips, ~1.3 s, every poll)."""
    if run_id:
        cur.execute(
            "SELECT state, result, error, attempt_id, worker_device_id::text, "
            "(SELECT cancel_requested FROM research_runs WHERE id = %s) "
            "FROM jobs WHERE id = %s",
            (str(run_id), job_id),
        )
    else:
        cur.execute(
            "SELECT state, result, error, attempt_id, worker_device_id::text "
            "FROM jobs WHERE id = %s",
            (job_id,),
        )
    row = cur.fetchone()
    if row is None:
        return None
    result = row[1] if isinstance(row[1], dict) else {}
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    if result.get("model"):
        usage = {"model": result["model"], **usage}
    return {
        "state": row[0], "result": result, "error": row[2],
        "attempt_id": row[3], "worker_device_id": row[4],
        "usage": usage or None,
        "cancel_requested": bool(row[5]) if run_id and len(row) > 5 else False,
    }


def _parse_output(raw: str) -> dict:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    start = text.find("{")
    if start == -1:
        raise RemoteUnavailable("the worker returned no JSON object")
    try:
        # raw_decode reads one object and tolerates trailing prose, which a
        # chat model often adds after the JSON body.
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as exc:
        raise RemoteUnavailable(f"the worker returned invalid JSON: {exc}")
    if not isinstance(obj, dict):
        raise RemoteUnavailable("the worker returned a non-object JSON value")
    return obj


def _late_grace(kind: str | None) -> float:
    """Extra seconds a device may spend finishing a reply nobody is waiting for."""
    from .ai import LATE_REPLY_KINDS

    if kind not in LATE_REPLY_KINDS:
        return 0.0
    return float(getattr(settings, "ideation_grace_seconds", 0) or 0)


def complete_json(user_id: str, kind: str, system: str, prompt: str,
                  schema: dict | None = None, model: str | None = None,
                  wait_seconds: int | None = None,
                  on_wait=None, run_id: str | None = None,
                  on_partial=None, parkable: bool = False,
                  max_tokens: int | None = None,
                  think: bool | None = None,
                  text: bool = False) -> dict | str:
    """Run one inference job remotely and return ``(result, usage)``.

    ``usage`` carries the device-reported model, token counts and latency, or
    ``None`` when the device did not report them. ``on_wait`` is called with the
    elapsed seconds on each poll so the caller can heartbeat its own durable
    job; no HTTP request is held open. ``on_partial`` is called with the text
    the device has written so far (its live output) whenever a poll brings
    more, while the whole reply is still being written; never with a tail
    whose head was cut off.

    ``text=True`` returns the device's raw reply. A schema-less call asks for an
    artifact (a demonstration page), and parsing that as JSON discards a real
    generation — the local path has always returned it verbatim.
    """
    capability = _capability(kind)
    # The stamped model is part of the question: a registry or config change
    # that moves a kind to a different model must not replay the old answer.
    stamped = worker_model(kind, model) or None
    # Keyed on what the device is asked to produce, so an answer decoded
    # under an older, looser contract is never replayed.
    key = _key(user_id, kind, stamped, system, prompt, decode_schema(schema))
    wait = settings.remote_worker_wait_seconds if wait_seconds is None else wait_seconds
    cancelled, run_epoch = _run_state(run_id)
    if cancelled:
        raise RunCancelled(f"the run was cancelled before the '{kind}' call")
    body = {
        "system": system, "prompt": prompt,
        "schema": decode_schema(schema),
        # Optional generation bounds; an older device simply ignores them.
        "max_tokens": max_tokens, "think": think,
        "kind": kind, "model": worker_model(kind, model) or None,
        "deployment_id": settings.resolved_deployment_id,
        # Claim class: an interactive call (hook rewrite, Studio beat, claim
        # check, suggestions) is claimed before queued bulk research and
        # script calls (scheduler.priority_sql also derives it from `kind`
        # for jobs older code creates without this stamp).
        "priority": job_priority(kind),
        # The device takes the oldest run's calls first, so one run finishes
        # instead of every queued run advancing one slow step at a time.
        "order_epoch": round(run_epoch if run_epoch is not None else time.time(), 3),
        # Wall-clock end of this caller's wait. The device stops generating at
        # it (and refuses to start past it), so an abandoned call cannot hold
        # the Mac's single heavy slot after the cloud has stopped listening.
        # An ideation call may finish a bounded grace past the caller's wait:
        # the run stops listening, the reply is read back by response_recovery.
        "deadline_epoch": round(time.time() + max(0, wait) + _late_grace(kind), 3),
        # The generation window the device gets once it actually starts. Kept
        # in the payload so a claim can restart it: time spent queued behind
        # other work is waiting, not writing, and must not consume the model's
        # budget (that mismatch is what failed whole runs with "its deadline
        # passed before a device could start it").
        "budget_seconds": round(float(max(0, wait)) + _late_grace(kind), 3),
        "enqueued_epoch": round(time.time(), 3),
    }
    if run_id:
        body["run_id"] = str(run_id)
    # Stable request identity (the idempotency key is replaced on completion).
    body["request_key"] = key
    job_id = _resumed_job(user_id, key) if run_id else None
    if job_id is None:
        _event(run_id, "model_loading", f"Queued {capability} for local worker",
               stage="inference", model=body.get("model"))
        with _trip() as cur:
            try:
                job_id = _enqueue(cur, user_id, capability, key, body)
            except Backpressure:
                # Admission refused: park the run (free its slot) instead of
                # stacking another job the device cannot finish in time.
                raise RemotePending(None, claimed=False, reason="backpressure")
    deadline = time.monotonic() + wait
    started = time.monotonic()
    poll = max(0.25, float(settings.remote_worker_poll_seconds))
    # Cooperative parking (scheduler.ParkPolicy, bound only while a research
    # runner executes a topic run): a call no device has picked up after
    # `after_seconds` ends the wait when no device is online or another run is
    # waiting for this run's slot, so the run frees its slot at a checkpoint
    # instead of holding it for the whole wait (D1).
    policy = current_park_policy() if (run_id and parkable) else None
    # No computer online at all: park after a short grace (a reconnecting
    # device wakes parked runs). Online but busy: after `after_seconds`.
    next_park_check = started + (min(policy.after_seconds, policy.no_device_grace)
                                 if policy else 0)
    saw_running = False
    last_poll = time.monotonic()
    pending_credit = 0.0
    last_partial = ""
    while True:
        with _trip() as cur:
            # One statement per poll: the job and (for a run) its cancel flag.
            job = _fetch(cur, job_id, run_id) if run_id else _fetch(cur, job_id)
        if job is None:
            raise RemoteUnavailable("the inference job disappeared")
        if job["state"] == "running" and run_id and not saw_running:
            saw_running = True
            _event(run_id, "model_running", "Local model is executing",
                   stage="inference", model=body.get("model"), worker_id=None)
            _event(run_id, "device_lease_acquired",
                   "Device heavy lease acquired for inference", stage="inference")
        if job["state"] == "done":
            result = job["result"] or {}
            output = result.get("output")
            if output is None:
                raise RemoteUnavailable("the worker returned no output")
            _event(run_id, "model_idle", "Inference finished; model returning to idle",
                   stage="inference", model=body.get("model"),
                   duration_ms=int((time.monotonic() - started) * 1000))
            if text:
                return output, job.get("usage")
            parsed = _parse_output(output)
            # A chat model occasionally returns a bare array for a schema that
            # wraps the array in one required property. Normalise that one shape
            # rather than discarding a real result.
            if (
                isinstance(parsed, list)
                and schema
                and schema.get("type") == "object"
                and len(schema.get("required") or []) == 1
            ):
                parsed = {schema["required"][0]: parsed}
            if schema is not None:
                import jsonschema

                jsonschema.validate(parsed, schema)
            return parsed, job.get("usage")
        if job["state"] == "failed":
            if (job["error"] or "").startswith("cancelled by owner"):
                raise RunCancelled(job["error"])
            raise RemoteUnavailable(job["error"] or "the inference job failed")
        if run_id and job.get("cancel_requested"):
            _fail_cancelled(job_id)
            raise RunCancelled(f"the run was cancelled during the '{kind}' call")
        if on_partial is not None and job["state"] == "running":
            live = (job.get("result") or {}).get("live") or {}
            text = live.get("text") if isinstance(live, dict) else None
            if (isinstance(text, str) and text and text != last_partial
                    and int(live.get("chars") or len(text)) <= len(text)):
                last_partial = text
                try:
                    on_partial(text)
                except (RunCancelled, RunBudgetSpent):
                    raise
                except Exception:  # noqa: BLE001 - a reader never breaks the call
                    pass
        now = time.monotonic()
        if job["state"] == "queued":
            # Waiting behind other work on the computer is not this call's
            # generation budget: credit it back (capped) and keep the
            # device-side deadline in step. Applies to research runs and to
            # standalone regenerates — without this, Retry all burns the
            # 360s script deadline while fifteen jobs sit behind one Mac.
            from .ai import add_queue_credit

            applied = add_queue_credit(now - last_poll)
            deadline += applied
            pending_credit += applied
            if pending_credit >= 10:
                _extend_job_deadline(job_id, pending_credit)
                pending_credit = 0.0
        last_poll = now
        if (policy is not None and job["state"] == "queued" and not saw_running
                and now >= next_park_check):
            next_park_check = now + policy.check_every
            reason = policy.verdict(user_id)
            if reason == "device_busy" and now - started < policy.after_seconds:
                reason = None
            if reason:
                if pending_credit:
                    _extend_job_deadline(job_id, pending_credit)
                # The run records the park (status, detail, timeline event).
                raise RemotePending(job_id, claimed=False, reason=reason)
        if time.monotonic() >= deadline:
            raise RemotePending(job_id, claimed=saw_running or job["state"] == "running")
        if on_wait is not None:
            on_wait(int(time.monotonic() - started))
        time.sleep(poll)


# --- model pre-warm -----------------------------------------------------------
#
# Measured 2026-12-03 on the owner's Mac (jobs table, runs e8fe7bf2, c18113f0,
# 8b87acfd, 98b3c8f5): every ideation call paid 6.9-10.0 s of model load
# (`load_ms`) on its critical path, because the 14B script model had evicted
# the 27B creative model (or keep-alive had expired) since the last run. The
# run spends ~20-45 s on retrieval before the first model call, so the load
# can happen then, on an idle device, instead of in front of the first idea.

WARM_SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}},
               "required": ["ok"]}
WARM_SECONDS = 120


def prewarm(user_id: str, kind: str, model: str | None = None,
            run_id: str | None = None, prefix: tuple[str, str] | None = None) -> str | None:
    """Ask the device to load the model a later ``kind`` call will use.

    Fire-and-forget: one INSERT, never waited on, never an error. A current
    worker sees ``warm`` and only loads the model (plus, with ``prefix``,
    evaluates that prompt head for runners that cache one); an older worker
    answers the tiny ``{"ok": true}`` contract in a few tokens. Returns the
    job id, or None when nothing was queued."""
    try:
        name = worker_model(kind, model) or None
        cancelled, run_epoch = _run_state(run_id)
        if cancelled:
            return None
        body = {
            "system": "Reply with JSON only.",
            "prompt": 'Reply with {"ok": true}.',
            "schema": WARM_SCHEMA, "kind": "warmup", "warm": True,
            "model": name, "deployment_id": settings.resolved_deployment_id,
            "order_epoch": round(run_epoch if run_epoch is not None else time.time(), 3),
            "deadline_epoch": round(time.time() + WARM_SECONDS, 3),
            # Same claim-time restart as a model call: a warm-up queued behind
            # a long run must not expire before it is ever started.
            "budget_seconds": WARM_SECONDS,
            "enqueued_epoch": round(time.time(), 3),
        }
        if prefix:
            body["prefix"] = {"system": prefix[0], "prompt": prefix[1]}
        if run_id:
            body["run_id"] = str(run_id)
        # One warm-up per run and model: a resumed run does not queue another.
        # A run without an id (standalone regenerate) uses a stable "any" scope
        # so repeated calls cannot mint a fresh key every time.
        key = "warm:" + hashlib.sha256(
            json.dumps([user_id, str(run_id or "any"), name or ""]).encode()
        ).hexdigest()[:24]
        with _trip() as cur:
            # Golden period: if this device already has a warm-up queued or
            # running for the same model, reuse it instead of stacking another
            # model-loading request (the owner saw repeated qwen3.8:27b-mlx
            # loads). A finished warm-up is not reused: the model may have been
            # evicted since.
            cur.execute(
                "SELECT id FROM jobs WHERE state IN ('queued','running') "
                "AND payload->>'warm' = 'true' AND user_id = %s "
                "AND payload->>'model' IS NOT DISTINCT FROM %s LIMIT 1",
                (user_id, name or ""),
            )
            row = cur.fetchone()
            if row:
                return str(row[0])
            cur.execute(
                "INSERT INTO jobs (kind, capability, payload, user_id, state, "
                "available_at, idempotency_key) VALUES (%s, %s, %s, %s, 'queued', "
                "now(), %s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
                (_capability(kind), _capability(kind), json.dumps(body), user_id, key),
            )
            row = cur.fetchone()
        return str(row[0]) if row else None
    except Exception:  # noqa: BLE001 - a warm-up is an optimisation only
        return None
