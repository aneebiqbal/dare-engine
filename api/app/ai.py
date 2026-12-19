"""AI on every page, through one client, with schema validation, one retry,
usage logging and a visible non-AI fallback."""
from __future__ import annotations

import contextlib
import contextvars
import json
import pathlib
import time

from fastapi import APIRouter, HTTPException, Request

from . import db
from .config import settings
from .llm import LLMError, get_llm
from .users import current_user

router = APIRouter()

# A durable background run registers a callback so a long remote-inference wait
# can heartbeat its own job lease. Interactive callers leave it unset.
_on_wait: contextvars.ContextVar = contextvars.ContextVar("clipdesk_on_wait", default=None)
_research_run_id: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_research_run_id", default=None,
)
# Wall-clock deadline of the active research run. A single remote inference call
# must never outlive the run's remaining execution budget.
_research_deadline: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_research_deadline", default=None,
)
# The real reason the most recent run_ai call fell back, so a caller can report
# what actually happened instead of a generic "no valid outline".
_last_error: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_ai_last_error", default=None,
)


def last_error() -> str | None:
    return _last_error.get()


def set_wait_callback(fn) -> None:
    _on_wait.set(fn)


# A research run may read a reply while the device is still writing it: the
# callback gets ``(kind, text_so_far)`` on each poll that brings new text.
_on_partial: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_on_partial", default=None)


def set_partial_callback(fn):
    """Set the partial-output callback for this context; returns the token."""
    return _on_partial.set(fn)


def reset_partial_callback(token) -> None:
    _on_partial.reset(token)


def set_research_run_id(run_id: str | None) -> None:
    """Bind inference jobs to the active research pipeline for live events."""
    _research_run_id.set(run_id)


def set_research_deadline(deadline_epoch: float | None) -> None:
    """Bound every inference call in this run by its remaining wall-clock time."""
    _research_deadline.set(deadline_epoch)


def current_research_run_id() -> str | None:
    return _research_run_id.get()


# Seconds this run's model calls spent queued for the computer behind other
# work (other runs, other users' jobs). The run budget measures this run's
# own execution, so that time is credited back — capped, so a run still can
# never wait without bound (see intelligence.waiting_limit_seconds).
#
# 2026-12-05: a stress batch of 20 topics on one paired computer queued each
# run's model calls for longer than 15 minutes, so the 900 s cap turned "the
# computer is busy" into "budget exhausted" and the runs died having generated
# almost nothing (measured: 15-70 s of active work, 700 s parked). A computer
# that is present and busy is not a stuck run — the wait is credited in full
# (now 1 h). The absent-computer case stays bounded by
# `waiting_limit_seconds`, which interrupts a `waiting` run regardless.
QUEUE_CREDIT_CAP_SECONDS = 3600.0
_queue_credit: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_queue_credit", default=None,
)


def reset_queue_credit(seconds: float = 0.0) -> None:
    _queue_credit.set([max(0.0, float(seconds))])


def add_queue_credit(seconds: float) -> float:
    """Credit queued seconds to the active run; returns the credit applied.

    Only while a run deadline is bound. Credit exists so a run's own budget
    does not pay for time queued behind other work; with no deadline bound
    there is nothing to credit. Without this check a credit box left on a
    reused thread (a pooled runner, the test process's main thread) by a run
    that had already cleared its deadline extended later, unrelated waits by
    up to ``QUEUE_CREDIT_CAP_SECONDS``: the cause of a ~15 minute hang of
    ``test_an_optional_call_never_parks_early`` in the full suite."""
    box = _queue_credit.get()
    if box is None or seconds <= 0 or _research_deadline.get() is None:
        return 0.0
    room = max(0.0, QUEUE_CREDIT_CAP_SECONDS - box[0])
    applied = min(room, float(seconds))
    box[0] += applied
    return applied


def queue_credit() -> float:
    box = _queue_credit.get()
    return box[0] if box else 0.0


def current_research_deadline() -> float | None:
    deadline = _research_deadline.get()
    return None if deadline is None else deadline + queue_credit()

# Docker copies contracts next to the app package; the repo keeps them at the
# root. Resolve whichever exists so the app also runs from a local checkout.
CONTRACTS = pathlib.Path(__file__).resolve().parents[1] / "contracts"
if not CONTRACTS.exists():
    CONTRACTS = pathlib.Path(__file__).resolve().parents[2] / "contracts"
CARD_SCHEMA = json.loads((CONTRACTS / "mission-card.schema.json").read_text())
GUIDE = (pathlib.Path(__file__).resolve().parent / "help_guide.md").read_text()

FALLBACK_NOTICE = "AI is unavailable, so this used a non-AI fallback."


# Calls whose reply is worth more than the deadline: they produce the concepts.
LATE_REPLY_KINDS = ("topic_candidates", "topic_candidates_legacy")


def _schema(kind: str) -> dict | None:
    if kind == "cards":
        return {"type": "object", "properties": {"cards": {"type": "array", "items": CARD_SCHEMA}}, "required": ["cards"]}
    if kind == "suggest":
        return {"type": "object", "properties": {"cards": {"type": "array", "items": CARD_SCHEMA, "maxItems": 3}}, "required": ["cards"]}
    if kind == "editor":
        return {
            "type": "object",
            "properties": {
                "hook_text": {"type": "string"},
                "win_condition": {"type": "string"},
                "title_spoiler": {"type": "boolean"},
            },
            "required": ["hook_text", "win_condition"],
        }
    if kind == "clip_review":
        # `score` is optional: a missing model must never become an invented
        # number. The endpoint reports an explicit assessment state instead.
        return {
            "type": "object",
            "properties": {
                "hook_line": {"type": "string"},
                "score": {"type": "number"},
                "weaknesses": {"type": "array", "items": {"type": "string"}},
                "beats": {"type": "array", "items": {"type": "object"}},
                "rejected": {"type": "boolean"},
            },
            "required": ["hook_line", "weaknesses"],
        }
    if kind == "export":
        return {
            "type": "object",
            "properties": {
                "titles": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
                "description": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["titles", "description", "tags"],
        }
    if kind == "results_summary":
        return {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}
    if kind == "pool_review":
        return {
            "type": "object",
            "properties": {
                "merged": {"type": "array", "items": {"type": "object"}},
                "policy_flags": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["merged", "policy_flags"],
        }
    if kind == "help":
        return {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
    if kind == "research":
        idea = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "question": {"type": "string", "minLength": 10, "maxLength": 200},
                "hook_text": {"type": "string", "minLength": 3, "maxLength": 40},
                "setup": {"type": "string", "minLength": 5, "maxLength": 300},
                "win_condition": {"type": "string", "minLength": 5, "maxLength": 300},
                "result_type": {"type": "string", "enum": ["time_seconds", "star_count", "pass_fail", "distance_meters", "cash_dollars"]},
                "est_minutes": {"type": "integer", "minimum": 1, "maximum": 30},
                "title_options": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "string", "minLength": 5, "maxLength": 100}},
                "mode": {"type": "string", "enum": ["free_roam", "race", "mission_replay"]},
                "source_ids": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string", "minLength": 1}},
            },
            "required": ["question", "hook_text", "setup", "win_condition", "result_type", "est_minutes", "title_options", "mode", "source_ids"],
        }
        return {"type": "object", "properties": {"ideas": {"type": "array", "items": idea, "maxItems": 10}}, "required": ["ideas"]}
    return None


_USAGE_SQL = (
    "INSERT INTO ai_usage (user_id, page, kind, provider, model, "
    "prompt_tokens, completion_tokens, latency_ms, fallback, error) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)


def _record_usage(params: tuple) -> None:
    db.write_one(_USAGE_SQL, params)


def longcat_available() -> bool:
    """LongCat is used only when it is explicitly enabled and a key exists.
    Local-first stays the default; this is the authorized opt-in gate."""
    from .keys import resolve

    return bool(getattr(settings, "longcat_enabled", False) and resolve("longcat"))


def longcat_client():
    from .keys import resolve
    from .llm.openai_compat import OpenAICompatibleLLM

    return OpenAICompatibleLLM(
        settings.longcat_base_url,
        resolve("longcat"),
        settings.longcat_model,
        settings.llm_timeout,
        num_ctx=None,
        native_ollama=False,
    )


def run_longcat(user: dict, page: str, kind: str, system: str, prompt: str,
                schema: dict | None = None, max_tokens: int | None = None,
                think: bool = False, text: bool = False):
    """One LongCat call, with the same usage bookkeeping as a local call.
    Returns ``(result, fallback)``; never raises."""
    if not longcat_available():
        return None, True
    llm = longcat_client()
    started = time.monotonic()
    error = None
    try:
        if text:
            result = llm.complete_text(system, prompt, kind=kind,
                                       max_tokens=max_tokens, think=think)
        else:
            result = llm.complete_json(system, prompt, schema or _schema(kind),
                                       kind=kind, max_tokens=max_tokens, think=think)
        fallback = False
    except Exception as exc:  # noqa: BLE001 - reported, never silent
        result, fallback = None, True
        error = f"{type(exc).__name__}: {exc}"[:500]
    _last_error.set(error)
    usage = getattr(llm, "last_usage", {})
    _record_usage((
        user["id"], page, kind,
        usage.get("provider", "longcat"),
        usage.get("model", settings.longcat_model),
        usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0),
        usage.get("latency_ms", int((time.monotonic() - started) * 1000)),
        fallback, error,
    ))
    return result, fallback


def run_ai(user: dict, page: str, kind: str, system: str, prompt: str,
           schema: dict | None = None, model: str | None = None,
           durable: bool = False, max_tokens: int | None = None,
           think: bool | None = None, text: bool = False,
           provider: str | None = None, fallback_provider: str | None = None):
    """Return (result, fallback). Never raises: a failure is a visible fallback.

    `model` is an explicit per-stage routing override; the default is the
    configured model. In ``REMOTE_WORKER`` mode the call is enqueued for an
    authorized local device. ``durable=True`` lets ``RemotePending`` propagate
    so a background research run can park and resume; interactive callers get a
    normal labelled fallback instead of a hung request.

    ``think`` unset means off: a reasoning model's default is to think, which
    measured 413.6 s / 10,289 completion tokens for one ideation call against
    35-39 s thinking-off with a schema (2026-12-05). Callers that want the
    reasoning pass ``think=True`` explicitly.
    """
    if think is None:
        think = False
    if provider == "longcat":
        return run_longcat(user, page, kind, system, prompt, schema,
                           max_tokens=max_tokens, think=bool(think), text=text)
    from .execution import is_remote

    if is_remote():
        from .remote_inference import (RemotePending, RunBudgetSpent, RunCancelled,
                                       complete_json)

        # Bound the wait by the run's remaining budget, never only by the
        # (much larger) default worker timeout: one slow inference call must not
        # consume the whole run and leave every later stage unfunded.
        wait = settings.remote_worker_wait_seconds
        run_deadline = current_research_deadline()
        clamped_by_run = False
        if run_deadline:
            remaining = int(run_deadline - time.time())
            if remaining <= 0:
                if durable:
                    raise RunBudgetSpent(
                        f"the run's execution budget was spent before the '{kind}' "
                        "call could start"
                    )
                result, fallback = None, True
                usage = {"provider": "remote_worker",
                         "error": "the research run's execution budget was exhausted"}
                with db.session() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO ai_usage (user_id, page, kind, provider, model, "
                            "prompt_tokens, completion_tokens, latency_ms, fallback, error) "
                            "VALUES (%s, %s, %s, %s, %s, 0, 0, 0, true, %s)",
                            (user["id"], page, kind, "remote_worker", "", usage["error"]),
                        )
                _last_error.set(usage["error"])
                return result, fallback
            clamped_by_run = remaining < int(wait)
            wait = max(1, min(int(wait), remaining))
        extra = {}
        partial = _on_partial.get()
        if partial is not None:
            extra["on_partial"] = lambda text, _kind=kind: partial(_kind, text)
        if durable:
            # Agent A (scheduler): only a durable call may end its wait early to
            # park the run (its caller resumes it); optional calls keep waiting.
            extra["parkable"] = True
        try:
            result, device_usage = complete_json(
                user["id"], kind, system, prompt, schema, model=model,
                wait_seconds=wait,
                on_wait=_on_wait.get(),
                run_id=_research_run_id.get(),
                max_tokens=max_tokens, think=think,
                text=text,
                **extra,
            )
            reported = device_usage or {}
            usage = {
                "provider": "remote_worker",
                "model": (reported.get("model") or model
                          or settings.worker_text_model or "device default"),
                "prompt_tokens": reported.get("prompt_tokens", 0),
                "completion_tokens": reported.get("completion_tokens", 0),
                "latency_ms": reported.get("latency_ms", 0),
            }
            fallback = False
        except RemotePending as pending:
            if durable and clamped_by_run and time.time() >= (current_research_deadline() or 0) - 1:
                # The wait ended because the run ran out of time. Say which way:
                # a device still generating (it also stops at this deadline,
                # which is stamped on the job), or no device ever picking it up.
                if pending.claimed:
                    reason = (f"the run's execution budget ran out while the device "
                              f"was still generating the '{kind}' call")
                else:
                    reason = (f"no authorized device picked up the '{kind}' call "
                              f"before the run's execution budget ran out")
                raise RunBudgetSpent(reason) from None
            if durable:
                raise
            result, fallback, usage = None, True, {"provider": "remote_worker"}
        except RunCancelled:
            # A cancel is the owner's decision, not a model failure: it must
            # reach the run (which records it as cancelled), never be turned
            # into a fallback that lets the pipeline queue its next call.
            raise
        except Exception as exc:  # noqa: BLE001 - reported, never silent
            result, fallback = None, True
            usage = {"provider": "remote_worker", "error": str(exc)[:300]}
            _last_error.set(usage["error"])
        # The usage row is bookkeeping nothing on the run's path reads back:
        # written by the ordered background writer in one autocommit trip, not
        # as a pooled session (~0.95 s) in front of the next stage.
        from .remote_inference import later

        later(_record_usage, (
            user["id"], page, kind, usage.get("provider", "remote_worker"),
            usage.get("model", ""), usage.get("prompt_tokens", 0),
            usage.get("completion_tokens", 0), usage.get("latency_ms", 0),
            fallback, usage.get("error")))
        _last_error.set(usage.get("error"))
        return result, fallback

    # Local inference: with no explicit stage model, route by job kind. The
    # router picks the fastest installed model that meets the capability's
    # quality bar and the memory actually available, so a "suggest" or a claim
    # check does not occupy a 23 GB creative model. An explicit model (an
    # owner's CREATIVE_MODEL) is passed through untouched above.
    if not model:
        try:
            from . import model_router

            model = model_router.for_stage(kind)
        except Exception:  # noqa: BLE001 - routing is an optimisation, never a blocker
            model = None
    llm = get_llm()
    # A scheduled run's budget must bound its own model calls. The bound is
    # passed per call, never written onto the shared client: concurrent runs
    # each have their own deadline, and a shared `llm.timeout` let one thread's
    # budget cut another thread's call short (measured 2026-12-06).
    deadline = current_research_deadline()
    call_timeout = None
    if deadline:
        remaining = int(deadline - time.time())
        if remaining > 0:
            per_attempt = int(getattr(llm, "timeout", None) or settings.llm_timeout)
            # The budget is a performance goal, not a reason to throw away a
            # reply that is already being written: an ideation call may run
            # past it by a bounded grace. Its concepts are stored the moment it
            # returns, and the run then stops at its next checkpoint.
            grace = int(getattr(settings, "ideation_grace_seconds", 0) or 0) \
                if kind in LATE_REPLY_KINDS else 0
            call_timeout = max(1, min(per_attempt, remaining + grace))
    error = None
    try:
        if deadline and time.time() >= deadline:
            raise LLMError("the run's execution budget was spent before this call")
        from .execution import LOCAL_DIRECT, mode as _execution_mode

        # A direct call takes the computer's model lock, the same one the
        # paired worker holds, so it never runs beside another model call.
        lock = contextlib.nullcontext()
        if _execution_mode() == LOCAL_DIRECT:
            from . import machine_lock

            lock = machine_lock.held(
                call_timeout or int(getattr(llm, "timeout", None) or settings.llm_timeout))
        with lock:
            if text:
                # A raw artifact (a demonstration page) must not be forced into
                # JSON: the provider returns the artifact itself.
                result = llm.complete_text(
                    system, prompt, kind=kind, model=model,
                    max_tokens=max_tokens, think=think, timeout=call_timeout,
                )
            else:
                result = llm.complete_json(
                    system, prompt, schema or _schema(kind), kind=kind, model=model,
                    max_tokens=max_tokens, think=think, timeout=call_timeout,
                )
        fallback = False
    except LLMError as exc:
        result, fallback = None, True
        error = str(exc)[:500]
    except Exception as exc:
        result, fallback = None, True
        error = f"{type(exc).__name__}: {exc}"[:500]
    # Authorized fallback: only when the caller names LongCat and it is enabled
    # with a stored key. A local failure never silently becomes a cloud call.
    if fallback and fallback_provider == "longcat" and longcat_available():
        alt, alt_fallback = run_longcat(user, page, kind, system, prompt, schema,
                                        max_tokens=max_tokens, think=bool(think),
                                        text=text)
        if not alt_fallback:
            result, fallback = alt, False
    _last_error.set(error)
    usage = getattr(llm, "last_usage", {})
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO ai_usage (user_id, page, kind, provider, model, "
                "prompt_tokens, completion_tokens, latency_ms, fallback, error) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    user["id"], page, kind,
                    usage.get("provider", getattr(llm, "provider", "unknown")),
                    usage.get("model", getattr(llm, "model", "")),
                    usage.get("prompt_tokens", 0),
                    usage.get("completion_tokens", 0),
                    usage.get("latency_ms", 0),
                    fallback,
                    error,
                ),
            )
    return result, fallback


def assessment_state(result: dict | None, fallback: bool) -> tuple[str, float | None]:
    """Map a model result to an honest assessment. No score is ever invented."""
    if fallback or not result:
        return "UNRATED", None
    score = result.get("score")
    if result.get("rejected"):
        return "REJECTED", score if isinstance(score, (int, float)) else None
    if score is None:
        return "PARTIALLY_EVALUATED", None
    return "EVALUATED", float(score)


def _clip_rows(cur, user: dict, clip_id: str | None = None):
    admin = user["role"] == "admin"
    where = "" if admin else "a.user_id = %s"
    params: list = [] if admin else [user["id"]]
    if clip_id:
        where += (" AND " if where else "") + "c.id = %s"
        params.append(clip_id)
    cur.execute(
        "SELECT c.id, c.title, c.transcript, c.state, m.card, c.commentary "
        "FROM clips c LEFT JOIN assignments a ON a.id = c.assignment_id "
        "LEFT JOIN missions m ON m.id = a.mission_id "
        + (f"WHERE {where}" if where else ""),
        params,
    )
    return cur.fetchall()


@router.post("/ai/suggest")
def suggest(request: Request, payload: dict):
    user = current_user(request)
    mission_id = payload.get("mission_id", "")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT card FROM missions WHERE id = %s", (mission_id,))
            liked = cur.fetchone()
            cur.execute(
                "SELECT id, card FROM missions WHERE status = 'unverified' AND id <> %s ORDER BY id",
                (mission_id,),
            )
            pool = [{"id": r[0], "card": r[1]} for r in cur.fetchall()]
    liked_card = liked[0] if liked else None
    if liked_card is None:
        raise HTTPException(404, "mission not found")

    system = (
        "You recommend gameplay missions similar to one a creator liked. "
        "Return JSON only."
    )
    prompt = (
        f"Liked mission: {liked_card.get('question', '')} "
        f"(mode {liked_card.get('mode', '')}). "
        f"Candidate missions: {json.dumps([p['card'].get('question', '') for p in pool])}"
    )
    result, fallback = run_ai(user, "today", "suggest", system, prompt)
    if fallback or not result:
        # Deterministic non-AI fallback: the next three approved missions.
        suggestions = [p["card"] for p in pool[:3]]
        return {"suggestions": suggestions, "fallback": True, "notice": FALLBACK_NOTICE}
    cards = result.get("cards", [])[:3]
    return {"suggestions": cards, "fallback": False}


@router.post("/ai/mission-editor")
def mission_editor(request: Request, payload: dict):
    user = current_user(request)
    card = payload.get("card") or {}
    field = payload.get("field", "hook")
    if field not in ("hook", "win_condition", "title"):
        raise HTTPException(422, "field must be hook, win_condition or title")
    system = (
        "You edit gameplay mission cards. Tighten the hook and the win condition, "
        "and check the title for story spoilers and trademarked names. Return JSON only."
    )
    prompt = f"Card: {json.dumps(card)}\nField to improve: {field}"
    result, fallback = run_ai(user, "mission-editor", "editor", system, prompt)
    if fallback or not result:
        return {
            "hook_text": card.get("hook_text", ""),
            "win_condition": card.get("win_condition", ""),
            "title_spoiler": False,
            "fallback": True,
            "notice": FALLBACK_NOTICE,
        }
    return {**result, "fallback": False}


@router.post("/ai/clip-review")
def clip_review(request: Request, payload: dict):
    user = current_user(request)
    clip_id = payload.get("clip_id")
    with db.session() as conn:
        with conn.cursor() as cur:
            rows = _clip_rows(cur, user, clip_id)
    if not rows:
        raise HTTPException(404, "clip not found")
    _cid, title, transcript, state, card, commentary = rows[0]
    words = [w.get("text", "") for w in (transcript or [])][:400]
    system = (
        "You review a finished gameplay Short. Choose the strongest hook line, "
        "score it out of 100 and name what is weak. Return JSON only."
    )
    prompt = f"Mission: {card.get('question', '')}\nHook: {card.get('hook_text', '')}\nTranscript: {' '.join(words)}"
    result, fallback = run_ai(user, "clips", "clip_review", system, prompt)
    assessment, score = assessment_state(result, fallback)
    if fallback or not result:
        return {
            "hook_line": card.get("hook_text", ""),
            "score": None,
            "assessment": assessment,
            "weaknesses": ["AI review unavailable; this clip was not scored."],
            "beats": [],
            "fallback": True,
            "notice": FALLBACK_NOTICE,
        }
    return {**result, "score": score, "assessment": assessment, "fallback": False}


@router.post("/ai/export")
def export_copy(request: Request, payload: dict):
    user = current_user(request)
    clip_id = payload.get("clip_id")
    with db.session() as conn:
        with conn.cursor() as cur:
            rows = _clip_rows(cur, user, clip_id)
    if not rows:
        raise HTTPException(404, "clip not found")
    _cid, title, transcript, state, card, commentary = rows[0]
    system = (
        "You write YouTube Shorts metadata. Write three title options, a "
        "description and tags. Never use trademarked names in a title. Return JSON only."
    )
    prompt = (
        f"Mission: {card.get('question', '')}\nHook: {card.get('hook_text', '')}\n"
        f"Existing title: {title or ''}\n"
        f"Creator commentary (added value): {commentary or 'none'}"
    )
    result, fallback = run_ai(user, "export", "export", system, prompt)
    if fallback or not result:
        question = card.get("question", "Mission")
        return {
            "titles": [question, card.get("hook_text", ""), f"{question} — mission"],
            "description": f"{question}\n\nMission {card.get('id', '')}.",
            "tags": ["clipdesk", "missions", card.get("mode", "")],
            "fallback": True,
            "notice": FALLBACK_NOTICE,
        }
    return {**result, "fallback": False}


@router.get("/ai/results-summary")
def results_summary(request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT m.card->>'mode', COUNT(c.id), COALESCE(SUM(mm.views), 0) "
                "FROM clips c JOIN assignments a ON a.id = c.assignment_id "
                "JOIN missions m ON m.id = a.mission_id "
                "LEFT JOIN posts p ON p.clip_id = c.id "
                "LEFT JOIN metrics mm ON mm.post_id = p.id "
                "WHERE a.user_id = %s GROUP BY m.card->>'mode'",
                (user["id"],),
            )
            by_type = [{"mode": r[0], "clips": r[1], "views": int(r[2] or 0)} for r in cur.fetchall()]
            cur.execute(
                "SELECT c.title, COALESCE(SUM(m.views), 0) FROM clips c "
                "JOIN assignments a ON a.id = c.assignment_id "
                "LEFT JOIN posts p ON p.clip_id = c.id "
                "LEFT JOIN metrics m ON m.post_id = p.id "
                "WHERE a.user_id = %s GROUP BY c.id, c.title ORDER BY c.created_at DESC LIMIT 5",
                (user["id"],),
            )
            top = [{"title": r[0], "views": int(r[1] or 0)} for r in cur.fetchall()]
    system = (
        "You summarise which mission types and layouts are working for a creator. "
        "Cite the numbers you used. Return JSON only."
    )
    prompt = f"By mission type: {json.dumps(by_type)}\nTop clips: {json.dumps(top)}"
    from .config import settings

    # The recorded provider is a CI stand-in: never present its canned numbers
    # as a real summary. Use the data-driven summary and say so.
    recorded = (settings.llm_provider or "").lower() == "recorded"
    result, fallback = run_ai(user, "results", "results_summary", system, prompt)
    if fallback or not result or recorded:
        best = max(by_type, key=lambda r: r["views"], default=None)
        summary = (
            f"Best performing type: {best['mode']} with {best['views']} views across {best['clips']} clips."
            if best
            else "No results recorded yet."
        )
        return {
            "summary": summary,
            "fallback": True,
            "notice": FALLBACK_NOTICE,
            "by_type": by_type,
            "sample": recorded,
        }
    return {**result, "fallback": False, "by_type": by_type, "sample": False}


@router.post("/ai/pool-review")
def pool_review(request: Request, payload: dict):
    user = current_user(request)
    questions = payload.get("questions") or []
    if not questions:
        raise HTTPException(422, "no questions supplied")
    system = (
        "You merge duplicate audience questions and flag policy problems "
        "(story spoilers, online cheats, unsafe titles). Return JSON only."
    )
    prompt = f"Questions: {json.dumps(questions)}"
    result, fallback = run_ai(user, "admin-pool", "pool_review", system, prompt)
    if fallback or not result:
        merged = [{"question": q, "count": 1} for q in questions]
        return {"merged": merged, "policy_flags": [], "fallback": True, "notice": FALLBACK_NOTICE}
    return {**result, "fallback": False}


@router.get("/help/guide")
def help_guide():
    return {"guide": GUIDE}


@router.post("/ai/help")
def help_answer(request: Request, payload: dict):
    user = current_user(request)
    question = (payload.get("question") or "").strip()
    if not question:
        raise HTTPException(422, "question required")
    system = (
        "You answer 'how do I' questions about Clipdesk using ONLY the guide "
        "below. If the guide does not answer it, say so. Return JSON only.\n\n"
        f"GUIDE:\n{GUIDE}"
    )
    result, fallback = run_ai(user, "help", "help", system, question)
    if fallback or not result:
        return {"answer": "AI help is unavailable right now. Open the guide from the Help page.", "fallback": True, "notice": FALLBACK_NOTICE}
    return {**result, "fallback": False}
