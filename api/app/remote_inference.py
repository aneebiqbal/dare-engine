"""Durable remote inference through the authenticated worker protocol.

In ``REMOTE_WORKER`` mode the cloud does not run a model. It enqueues a typed
job on the canonical queue, waits for an authorized local device, and returns
only real output. A call that cannot finish inside the wait budget raises
``RemotePending`` so the research orchestrator can park the run at a checkpoint
and resume the same job later instead of enqueueing a duplicate or fabricating
a fallback.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid

from . import db
from .config import settings

# Stages that carry the creative burden; they go to the larger model when the
# device advertises the capability. Everything else is plain text inference.
CREATIVE_KINDS = {
    "video_script", "ideate", "original_angles", "creative_critique",
    "concept", "script", "deepen", "evidence_plan", "claim_review",
}


class RemotePending(Exception):
    """The job is still waiting for a worker; safe to resume later.

    ``claimed`` says whether a device had started the job when the wait ended,
    so a caller can tell "no device picked it up" from "still generating"."""

    def __init__(self, job_id: str, claimed: bool = False):
        super().__init__(job_id)
        self.job_id = job_id
        self.claimed = claimed


class RemoteUnavailable(Exception):
    pass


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
    return "CREATIVE_INFERENCE" if kind in CREATIVE_KINDS else "TEXT_INFERENCE"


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
    if not name and _capability(kind) == "CREATIVE_INFERENCE":
        name = (settings.worker_creative_model or "").strip()
    if not name:
        name = (settings.worker_text_model or "").strip()
    if not name and settings.llm_is_local:
        name = (settings.llm_model or "").strip()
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
        with db.session() as conn:
            with conn.cursor() as cur:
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
    job is left alone; its answer is what the caller wants."""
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


def _fetch(cur, job_id: str) -> dict | None:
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


def complete_json(user_id: str, kind: str, system: str, prompt: str,
                  schema: dict | None = None, model: str | None = None,
                  wait_seconds: int | None = None,
                  on_wait=None, run_id: str | None = None) -> dict:
    """Run one inference job remotely and return ``(result, usage)``.

    ``usage`` carries the device-reported model, token counts and latency, or
    ``None`` when the device did not report them. ``on_wait`` is called with the
    elapsed seconds on each poll so the caller can heartbeat its own durable
    job; no HTTP request is held open.
    """
    capability = _capability(kind)
    # Keyed on what the device is asked to produce, so an answer decoded
    # under an older, looser contract is never replayed.
    key = _key(user_id, kind, model, system, prompt, decode_schema(schema))
    wait = settings.remote_worker_wait_seconds if wait_seconds is None else wait_seconds
    cancelled, run_epoch = _run_state(run_id)
    if cancelled:
        raise RunCancelled(f"the run was cancelled before the '{kind}' call")
    body = {
        "system": system, "prompt": prompt,
        "schema": decode_schema(schema),
        "kind": kind, "model": worker_model(kind, model) or None,
        "deployment_id": settings.resolved_deployment_id,
        # The device takes the oldest run's calls first, so one run finishes
        # instead of every queued run advancing one slow step at a time.
        "order_epoch": round(run_epoch if run_epoch is not None else time.time(), 3),
        # Wall-clock end of this caller's wait. The device stops generating at
        # it (and refuses to start past it), so an abandoned call cannot hold
        # the Mac's single heavy slot after the cloud has stopped listening.
        "deadline_epoch": round(time.time() + max(0, wait), 3),
    }
    if run_id:
        body["run_id"] = str(run_id)
    if run_id:
        try:
            from . import research_events

            research_events.emit(
                str(run_id), "model_loading",
                f"Queued {capability} for local worker",
                stage="inference",
                model=body.get("model"),
            )
        except Exception:
            pass
    with db.session() as conn:
        with conn.cursor() as cur:
            job_id = _enqueue(cur, user_id, capability, key, body)
    deadline = time.monotonic() + wait
    started = time.monotonic()
    poll = max(1, settings.remote_worker_poll_seconds)
    saw_running = False
    last_poll = time.monotonic()
    pending_credit = 0.0
    while True:
        with db.session() as conn:
            with conn.cursor() as cur:
                job = _fetch(cur, job_id)
        if job is None:
            raise RemoteUnavailable("the inference job disappeared")
        if job["state"] == "running" and run_id and not saw_running:
            saw_running = True
            try:
                from . import research_events

                research_events.emit(
                    str(run_id), "model_running",
                    "Local model is executing",
                    stage="inference",
                    model=body.get("model"),
                    worker_id=None,
                )
                research_events.emit(
                    str(run_id), "device_lease_acquired",
                    "Device heavy lease acquired for inference",
                    stage="inference",
                )
            except Exception:
                pass
        if job["state"] == "done":
            result = job["result"] or {}
            output = result.get("output")
            if output is None:
                raise RemoteUnavailable("the worker returned no output")
            if run_id:
                try:
                    from . import research_events

                    research_events.emit(
                        str(run_id), "model_idle",
                        "Inference finished; model returning to idle",
                        stage="inference",
                        model=body.get("model"),
                        duration_ms=int((time.monotonic() - started) * 1000),
                    )
                except Exception:
                    pass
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
        if run_id and _run_state(run_id)[0]:
            _fail_cancelled(job_id)
            raise RunCancelled(f"the run was cancelled during the '{kind}' call")
        now = time.monotonic()
        if job["state"] == "queued" and run_id:
            # Waiting behind other work on the computer is not this run's
            # execution: credit it back (capped) and keep the device-side
            # deadline in step, so the job is not refused on arrival.
            from .ai import add_queue_credit

            applied = add_queue_credit(now - last_poll)
            deadline += applied
            pending_credit += applied
            if pending_credit >= 10:
                _extend_job_deadline(job_id, pending_credit)
                pending_credit = 0.0
        last_poll = now
        if time.monotonic() >= deadline:
            raise RemotePending(job_id, claimed=saw_running or job["state"] == "running")
        if on_wait is not None:
            on_wait(int(time.monotonic() - started))
        time.sleep(poll)
