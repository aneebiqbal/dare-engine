"""Inference execution modes.

Four logical modes, resolved once from configuration:

- ``LOCAL_DIRECT``              this process runs the model itself (standalone).
- ``REMOTE_WORKER``             the cloud enqueues typed jobs for an authorized
                                local device and waits durably for the result.
- ``AUTHORIZED_CLOUD_PROVIDER`` a paid/provider endpoint the owner authorized.
- ``UNAVAILABLE``               no inference can run; the app stays usable and
                                every AI surface reports an honest fallback.

A recorded or stub provider is never a valid production mode: it is a test
stand-in, so it resolves to ``UNAVAILABLE`` and the production guard refuses to
boot. Nothing here fabricates a result.

Outside production, ``EXECUTION_MODE_DEFAULT`` (set to ``REMOTE_WORKER`` by
``docker-compose.yml``) is used when no mode is stated and no authorized cloud
provider is fully configured, so a plain ``make up`` routes inference to a
paired local device instead of booting with every AI surface switched off.
The recorded/stub provider still produces nothing in that mode: remote routing
never reaches it. Production ignores the default and must be explicit.
"""
from __future__ import annotations

from .config import settings

LOCAL_DIRECT = "LOCAL_DIRECT"
REMOTE_WORKER = "REMOTE_WORKER"
AUTHORIZED_CLOUD_PROVIDER = "AUTHORIZED_CLOUD_PROVIDER"
UNAVAILABLE = "UNAVAILABLE"
MODES = (LOCAL_DIRECT, REMOTE_WORKER, AUTHORIZED_CLOUD_PROVIDER, UNAVAILABLE)

# Providers that replay or invent output. They are test-only.
NON_PRODUCTION_PROVIDERS = ("recorded", "stub")


def mode() -> str:
    raw = (settings.execution_mode or "").strip().upper()
    if raw in MODES:
        return raw
    provider = (settings.llm_provider or "").lower()
    if provider == "openai" and settings.ai_configured:
        return AUTHORIZED_CLOUD_PROVIDER
    # Recorded/stub, or a provider with missing pieces: nothing can infer here.
    fallback = (settings.execution_mode_default or "").strip().upper()
    if settings.app_env != "production" and fallback in MODES:
        return fallback
    return UNAVAILABLE


def source() -> str:
    """Where the resolved mode came from: explicit | provider | default | none."""
    if (settings.execution_mode or "").strip().upper() in MODES:
        return "explicit"
    resolved = mode()
    if resolved == AUTHORIZED_CLOUD_PROVIDER:
        return "provider"
    return "none" if resolved == UNAVAILABLE else "default"


def is_remote() -> bool:
    return mode() == REMOTE_WORKER


def can_infer() -> bool:
    return mode() in (LOCAL_DIRECT, REMOTE_WORKER, AUTHORIZED_CLOUD_PROVIDER)


def assert_production_safe() -> None:
    """Refuse a configuration that would silently fake production inference."""
    if settings.app_env != "production":
        return
    provider = (settings.llm_provider or "").lower()
    if provider in NON_PRODUCTION_PROVIDERS and not (settings.execution_mode or "").strip():
        raise RuntimeError(
            "LLM_PROVIDER is 'recorded' or 'stub'; recorded providers are "
            "test-only and must never serve production recommendations or scripts"
        )
    if mode() == UNAVAILABLE and not (settings.execution_mode or "").strip():
        # UNAVAILABLE is an honest state only when it is an explicit choice
        # (remote worker offline). An accidental missing key must not boot.
        if not settings.ai_configured:
            raise RuntimeError(
                "no inference execution mode is configured; set EXECUTION_MODE "
                "(LOCAL_DIRECT, REMOTE_WORKER or AUTHORIZED_CLOUD_PROVIDER) "
                "or provide a provider"
            )


# =============================================================================
# Durable pipeline hierarchy (round4/G; migration 0098)
# =============================================================================
#
# A parent pipeline owns ordered child steps with dependencies. A step never
# executes anything itself: its ACTION starts the existing executor (a
# research run, a channel audit job) or attaches to an existing durable record
# (a research run, a job, a media pipeline run, an idea's script), and the
# coordinator reads that record's own state back. Checkpoints, parking and
# lease recovery therefore stay where they already live (research_runs,
# jobs). This module adds only the parent/child bookkeeping: dependencies,
# targeted recovery (retry one step and what depends on it; a research run is
# RESUMED from its checkpoint, not restarted), individual and batch creation,
# and parent-level Pause / Resume / Cancel / Retry / Guide that delegate to the
# running child's existing control.
#
# The coordinator advances a pipeline when it is read (the live dashboard
# polls every 2-4 s), when a control is used, and on POST .../advance. It is
# idempotent under the parent row's lock, so concurrent readers cannot start a
# step twice.

PIPELINE_KINDS = {
    "channel_intelligence": "Channel Intelligence",
    "topic_research": "Topic Research",
    "video_development": "Video Development",
    "editing": "Editing",
    "learning": "Learning",
}
STEP_TERMINAL = ("done", "failed", "skipped", "cancelled", "blocked")
PIPELINE_LIVE = ("running", "paused")


def pipeline_template(kind: str, inp: dict) -> list[dict]:
    """The child steps of a parent pipeline (key, label, action, depends_on,
    params). Inputs name existing records; nothing is invented."""
    inp = inp or {}
    if kind == "channel_intelligence":
        return [
            {"key": "audit", "label": "Channel audit", "action": "channel_audit"},
            {"key": "research", "label": "First topic research", "action": "topic_research",
             "depends_on": ["audit"], "params": {"interest_id": inp.get("interest_id"),
                                                 "mode": inp.get("mode") or "daily"},
             "optional": not inp.get("interest_id")},
        ]
    if kind == "topic_research":
        return [{"key": "research", "label": "Research, concepts and first script",
                 "action": "topic_research",
                 "params": {"interest_id": inp.get("interest_id"),
                            "mode": inp.get("mode") or "daily",
                            "run_id": inp.get("run_id")}}]
    if kind == "video_development":
        return [
            {"key": "script", "label": "Complete script", "action": "idea_script",
             "params": {"idea_id": inp.get("idea_id")}},
            {"key": "recording", "label": "Recording progress", "action": "observe_recording",
             "depends_on": ["script"], "params": {"idea_id": inp.get("idea_id")}},
        ]
    if kind == "editing":
        return [{"key": "edit", "label": "Upload-to-Shorts pipeline", "action": "media_pipeline",
                 "params": {"pipeline_run_id": inp.get("pipeline_run_id")}}]
    if kind == "learning":
        return [{"key": "signals", "label": "Feedback signals", "action": "learning_signals",
                 "params": {"since": inp.get("since")}}]
    raise ValueError(f"unknown pipeline kind {kind!r}")


# --- step adapters: start + observe through the existing executors ------------

class StepBlocked(Exception):
    """The step cannot start (missing input, not wired); the reason is shown."""


def _one(sql: str, params=()) -> tuple | None:
    from . import db

    rows = db.read(sql, params)
    return rows[0] if rows else None


def _start_topic_research(user: dict, pipe: dict, params: dict) -> tuple[str, str]:
    if params.get("run_id"):
        return "research_run", str(params["run_id"])      # attach an existing run
    interest_id, channel_id = params.get("interest_id"), pipe.get("channel_id")
    if not interest_id or not channel_id:
        raise StepBlocked("needs a channel and one of its interests")
    from . import channel_research, intelligence

    interest = channel_research._get(str(channel_id), str(interest_id))
    topic_id = channel_research.ensure_topic(interest, str(channel_id), user["id"])
    started = intelligence.start_topic_run(topic_id, user, str(channel_id),
                                           params.get("mode") or "daily",
                                           interest_id=interest["id"], feedback=None)
    if not started.get("run_id"):
        raise StepBlocked(started.get("reason") or "the research run was not started")
    return "research_run", str(started["run_id"])


def _start_channel_audit(user: dict, pipe: dict, params: dict) -> tuple[str, str]:
    if not pipe.get("channel_id"):
        raise StepBlocked("needs a channel")
    from . import channel_context

    channel_context.start_audit(user, str(pipe["channel_id"]), trigger="pipeline")
    return "channel_audit", str(pipe["channel_id"])


def _attach(ref_type: str, key: str):
    def start(user: dict, pipe: dict, params: dict) -> tuple[str, str]:
        if not params.get(key):
            raise StepBlocked(f"needs {key}")
        return ref_type, str(params[key])
    return start


def _learning_start(user: dict, pipe: dict, params: dict) -> tuple[str, str]:
    return "learning", str(pipe["id"])


START = {
    "topic_research": _start_topic_research,
    "channel_audit": _start_channel_audit,
    "idea_script": _attach("idea_script", "idea_id"),
    "observe_recording": _attach("recording", "idea_id"),
    "media_pipeline": _attach("pipeline_run", "pipeline_run_id"),
    "learning_signals": _learning_start,
}

_RUN_STATE = {"done": "done", "partially_completed": "done", "running": "running",
              "waiting": "running", "paused": "paused", "failed": "failed",
              "interrupted": "failed", "budget_exhausted": "failed",
              "cancelled": "cancelled"}


def observe(ref_type: str, ref_id: str, pipe: dict) -> tuple[str, dict, str | None]:
    """(state, output, error) of a step's durable record. state is one of
    running | paused | done | failed | cancelled."""
    if ref_type == "research_run":
        row = _one("SELECT status, counters, error, "
                   "(SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id) "
                   "FROM research_runs r WHERE r.id = %s", (ref_id,))
        if row is None:
            return "failed", {}, "the research run no longer exists"
        counters = row[1] if isinstance(row[1], dict) else {}
        out = {"run_id": ref_id, "status": row[0], "ideas": int(row[3] or 0),
               **{k: counters.get(k) for k in ("scripts", "evidence", "first_idea_seconds",
                                               "first_script_seconds")}}
        return _RUN_STATE.get(row[0], "running"), out, row[2]
    if ref_type == "channel_audit":
        row = _one("SELECT context_audit FROM creator_channels WHERE id = %s", (ref_id,))
        audit = row[0] if row and isinstance(row[0], dict) else {}
        state = audit.get("state") or "queued"
        mapped = {"done": "done", "failed": "failed", "cancelled": "cancelled"}.get(state,
                                                                                    "running")
        return mapped, {"audit_state": state, "stage": audit.get("stage")}, audit.get("error")
    if ref_type == "idea_script":
        row = _one("SELECT script_state, script_error, title FROM video_ideas WHERE id = %s",
                   (ref_id,))
        if row is None:
            return "failed", {}, "the idea no longer exists"
        mapped = {"ready": "done", "failed": "failed", "generating": "running"}.get(
            row[0] or "", "running")
        if (row[0] or "none") == "none":
            return "failed", {"script_state": "none"}, (
                "this idea has no script yet; write it from the idea, then retry")
        return mapped, {"script_state": row[0], "title": row[2]}, row[1]
    if ref_type == "recording":
        # Recording progress (owner I) is optional: without it the step says so.
        try:
            row = _one("SELECT count(*) FILTER (WHERE status = 'recorded'), count(*) "
                       "FROM recording_scenes WHERE idea_id = %s", (ref_id,))
        except Exception:  # noqa: BLE001 - table not merged yet
            return "done", {"recording": "not tracked on this server"}, None
        done, total = (row or (0, 0))
        return ("done" if total and done >= total else "running"), \
            {"recorded": int(done or 0), "scenes": int(total or 0)}, None
    if ref_type == "pipeline_run":
        row = _one("SELECT state, stage, progress, error FROM pipeline_runs WHERE id = %s",
                   (ref_id,))
        if row is None:
            return "failed", {}, "the media pipeline run no longer exists"
        mapped = {"done": "done", "failed": "failed", "paused": "paused"}.get(row[0], "running")
        return mapped, {"stage": row[1], "progress": row[2]}, row[3]
    if ref_type == "learning":
        since = pipe.get("created_at")
        try:
            row = _one("SELECT count(*) FROM idea_feedback f JOIN video_ideas v ON "
                       "v.id = f.idea_id WHERE v.owner_id = %s AND f.created_at >= %s",
                       (pipe["user_id"], since))
            n = int(row[0]) if row else 0
        except Exception:  # noqa: BLE001 - feedback table shape differs
            n = None
        return "done", {"feedback_signals": n}, None
    return "failed", {}, f"unknown step reference {ref_type}"


# --- the coordinator -------------------------------------------------------------

_PIPE_COLS = ("id", "user_id", "channel_id", "kind", "label", "state", "batch_id",
              "input", "guidance", "error", "created_at", "updated_at", "finished_at")
_STEP_COLS = ("id", "pipeline_id", "position", "key", "label", "action", "depends_on",
              "state", "ref_type", "ref_id", "params", "checkpoint", "output", "attempts",
              "error", "started_at", "finished_at", "updated_at")


def create_pipeline(user: dict, kind: str, channel_id: str | None = None,
                    inp: dict | None = None, batch_id: str | None = None) -> str:
    from . import db

    if kind not in PIPELINE_KINDS:
        raise ValueError(f"unknown pipeline kind {kind!r}")
    steps = pipeline_template(kind, inp or {})
    import json as _json

    label = PIPELINE_KINDS[kind] + (f": {inp.get('label')}" if (inp or {}).get("label") else "")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO execution_pipelines (user_id, channel_id, kind, label, batch_id, "
                "input) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (user["id"], channel_id, kind, label[:200], batch_id,
                 _json.dumps(inp or {})))
            pid = str(cur.fetchone()[0])
            for pos, step in enumerate(steps):
                cur.execute(
                    "INSERT INTO execution_steps (pipeline_id, position, key, label, action, "
                    "depends_on, params, checkpoint) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (pid, pos, step["key"], step["label"], step["action"],
                     list(step.get("depends_on") or []),
                     _json.dumps({k: v for k, v in (step.get("params") or {}).items()
                                  if v is not None}),
                     _json.dumps({"optional": bool(step.get("optional"))})))
    return pid


def _rows(cur, cols) -> list[dict]:
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def next_actions(steps: list[dict]) -> list[str]:
    """Keys of pending steps whose dependencies are all done (pure)."""
    by_key = {s["key"]: s for s in steps}
    ready = []
    for s in steps:
        if s["state"] != "pending":
            continue
        deps = [by_key.get(d) for d in (s.get("depends_on") or [])]
        if all(d is not None and d["state"] in ("done", "skipped") for d in deps):
            ready.append(s["key"])
    return ready


def blocked_by_failure(steps: list[dict]) -> dict[str, str]:
    """Pending steps a failed/cancelled/blocked dependency can never unblock."""
    by_key = {s["key"]: s for s in steps}
    out = {}
    for s in steps:
        if s["state"] != "pending":
            continue
        for d in s.get("depends_on") or []:
            dep = by_key.get(d)
            if dep is not None and dep["state"] in ("failed", "cancelled", "blocked"):
                out[s["key"]] = f"depends on '{d}', which is {dep['state']}"
    return out


def parent_state(steps: list[dict], current: str) -> str:
    if current in ("paused", "cancelled"):
        return current
    if any(s["state"] in ("pending", "running", "paused") for s in steps):
        return "running"
    if all(s["state"] in ("done", "skipped") for s in steps):
        return "done"
    return "failed"


def advance(pipeline_id: str, user: dict) -> dict | None:
    """Observe running steps, start ready ones, settle the parent. Idempotent
    under the parent row's lock (FOR UPDATE ... SKIP LOCKED: a concurrent
    reader skips instead of waiting)."""
    import json as _json

    from . import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {', '.join(_PIPE_COLS)} FROM execution_pipelines "
                        "WHERE id = %s AND user_id = %s FOR UPDATE SKIP LOCKED",
                        (pipeline_id, user["id"]))
            got = _rows(cur, _PIPE_COLS)
            if not got:
                return None
            pipe = got[0]
            cur.execute(f"SELECT {', '.join(_STEP_COLS)} FROM execution_steps "
                        "WHERE pipeline_id = %s ORDER BY position", (pipeline_id,))
            steps = _rows(cur, _STEP_COLS)
            if pipe["state"] not in PIPELINE_LIVE:
                return {"pipeline": pipe, "steps": steps}
            changed = []
            for s in steps:
                if s["state"] in ("running", "paused") and s["ref_id"]:
                    state, output, error = observe(s["ref_type"], s["ref_id"], pipe)
                    if state != s["state"] or output != s["output"]:
                        s.update(state=state, output=output,
                                 error=error if state == "failed" else None)
                        changed.append(s)
            for key, why in blocked_by_failure(steps).items():
                s = next(x for x in steps if x["key"] == key)
                optional = (s.get("checkpoint") or {}).get("optional")
                s.update(state="skipped" if optional else "blocked", error=why)
                changed.append(s)
            if pipe["state"] == "running":
                for key in next_actions(steps):
                    s = next(x for x in steps if x["key"] == key)
                    s["attempts"] = int(s["attempts"] or 0) + 1
                    try:
                        ref_type, ref_id = START[s["action"]](user, pipe, s["params"] or {})
                        s.update(state="running", ref_type=ref_type, ref_id=ref_id, error=None,
                                 _started=True)
                    except StepBlocked as exc:
                        optional = (s.get("checkpoint") or {}).get("optional")
                        s.update(state="skipped" if optional else "blocked", error=str(exc))
                    except Exception as exc:  # noqa: BLE001 - recorded, never silent
                        s.update(state="failed", error=f"{type(exc).__name__}: {exc}"[:400])
                    changed.append(s)
            for s in changed:
                cur.execute(
                    "UPDATE execution_steps SET state = %s, ref_type = %s, ref_id = %s, "
                    "output = %s, error = %s, attempts = %s, updated_at = now(), "
                    "started_at = CASE WHEN %s THEN now() ELSE started_at END, "
                    "finished_at = CASE WHEN %s THEN now() ELSE NULL END WHERE id = %s",
                    (s["state"], s["ref_type"], s["ref_id"], _json.dumps(s["output"] or {}),
                     s["error"], s["attempts"], bool(s.pop("_started", False)),
                     s["state"] in STEP_TERMINAL, s["id"]))
            new_state = parent_state(steps, pipe["state"])
            if new_state != pipe["state"] or changed:
                cur.execute(
                    "UPDATE execution_pipelines SET state = %s, updated_at = now(), "
                    "finished_at = CASE WHEN %s THEN now() ELSE finished_at END "
                    "WHERE id = %s", (new_state, new_state in ("done", "failed"), pipeline_id))
                pipe["state"] = new_state
    return {"pipeline": pipe, "steps": steps}


def _running_research(steps: list[dict]) -> list[str]:
    return [s["ref_id"] for s in steps
            if s["ref_type"] == "research_run" and s["state"] in ("running", "paused")]


def control(pipeline_id: str, user: dict, action: str, step: str | None = None,
            text: str | None = None) -> dict:
    """Parent-level Pause / Resume / Cancel / Retry / Guide. Each delegates to
    the running child's existing control (research runs: pause at the next
    checkpoint, resume from it, cancel keeping finished work, live guidance)."""
    import json as _json

    from . import db, intelligence

    current = advance(pipeline_id, user)
    if current is None:
        raise LookupError("pipeline not found")
    steps = current["steps"]
    notes = []
    if action == "pause":
        for run_id in _running_research(steps):
            intelligence.pause_topic_run(run_id, user)
            notes.append(f"pause requested for run {run_id[:8]}")
        db.write_one("UPDATE execution_pipelines SET state = 'paused', updated_at = now() "
                     "WHERE id = %s AND state = 'running'", (pipeline_id,))
    elif action == "resume":
        db.write_one("UPDATE execution_pipelines SET state = 'running', updated_at = now() "
                     "WHERE id = %s AND state = 'paused'", (pipeline_id,))
        for s in steps:
            if s["ref_type"] == "research_run" and s["state"] == "paused":
                intelligence.resume_topic_run(s["ref_id"], user)
                notes.append(f"run {s['ref_id'][:8]} resumes from its checkpoint")
    elif action == "cancel":
        for run_id in _running_research(steps):
            intelligence.cancel_topic_run(run_id, user)
            notes.append(f"run {run_id[:8]} cancelled; finished work kept")
        db.write_one("UPDATE execution_steps SET state = 'cancelled', updated_at = now(), "
                     "finished_at = now() WHERE pipeline_id = %s AND state IN "
                     "('pending', 'running', 'paused')", (pipeline_id,))
        db.write_one("UPDATE execution_pipelines SET state = 'cancelled', updated_at = now(), "
                     "finished_at = now() WHERE id = %s", (pipeline_id,))
    elif action == "retry":
        # Targeted recovery: the named step (or every failed/blocked one) and
        # the steps that depend on it go back to pending. A failed research run
        # is RESUMED from its checkpoint, not started again.
        targets = {step} if step else {s["key"] for s in steps
                                       if s["state"] in ("failed", "blocked")}
        grew = True
        while grew:
            more = {s["key"] for s in steps
                    if set(s.get("depends_on") or []) & targets} - targets
            grew = bool(more)
            targets |= more
        for s in steps:
            if s["key"] not in targets:
                continue
            if s["ref_type"] == "research_run" and s["state"] == "failed":
                try:
                    intelligence.resume_topic_run(s["ref_id"], user)
                    db.write_one("UPDATE execution_steps SET state = 'running', error = NULL, "
                                 "attempts = attempts + 1, finished_at = NULL, "
                                 "updated_at = now() WHERE id = %s", (s["id"],))
                    notes.append(f"run {s['ref_id'][:8]} resumed from its checkpoint")
                    continue
                except ValueError as exc:
                    notes.append(f"run {s['ref_id'][:8]} cannot resume ({exc}); a new run starts")
            db.write_one("UPDATE execution_steps SET state = 'pending', error = NULL, "
                         "ref_type = CASE WHEN action IN ('topic_research', 'channel_audit') "
                         "THEN NULL ELSE ref_type END, ref_id = CASE WHEN action IN "
                         "('topic_research', 'channel_audit') THEN NULL ELSE ref_id END, "
                         "finished_at = NULL, updated_at = now() WHERE id = %s", (s["id"],))
        db.write_one("UPDATE execution_pipelines SET state = 'running', finished_at = NULL, "
                     "updated_at = now() WHERE id = %s AND state <> 'cancelled'", (pipeline_id,))
    elif action == "guide":
        note = (text or "").strip()[:300]
        if not note:
            raise ValueError("guidance text is required")
        for run_id in _running_research(steps):
            intelligence.add_run_instruction(run_id, user["id"], note)
            notes.append(f"guidance sent to run {run_id[:8]}")
        db.write_one("UPDATE execution_pipelines SET guidance = guidance || %s::jsonb, "
                     "updated_at = now() WHERE id = %s",
                     (_json.dumps([{"text": note, "applied_to": _running_research(steps)}]),
                      pipeline_id))
    elif action != "advance":
        raise ValueError(f"unknown action {action!r}")
    out = advance(pipeline_id, user) or current
    return {**out, "notes": notes}


def list_pipelines(user: dict, limit: int = 20, advance_live: bool = True) -> list[dict]:
    """The caller's recent parents with their steps; live ones are advanced."""
    from . import db

    rows = db.read(f"SELECT {', '.join(_PIPE_COLS)} FROM execution_pipelines "
                   "WHERE user_id = %s ORDER BY (state IN ('running', 'paused')) DESC, "
                   "created_at DESC LIMIT %s", (user["id"], int(limit)))
    out = []
    for row in rows:
        pipe = dict(zip(_PIPE_COLS, row))
        if advance_live and pipe["state"] in PIPELINE_LIVE:
            got = advance(str(pipe["id"]), user)
            if got is not None:
                out.append(got)
                continue
        steps = [dict(zip(_STEP_COLS, r)) for r in db.read(
            f"SELECT {', '.join(_STEP_COLS)} FROM execution_steps WHERE pipeline_id = %s "
            "ORDER BY position", (pipe["id"],))]
        out.append({"pipeline": pipe, "steps": steps})
    return out
