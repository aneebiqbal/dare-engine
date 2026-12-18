"""Daily channel intelligence: one bounded parent job per channel per run.

    refresh context -> audit active interests -> research up to N interests
    -> collect results -> select 3-5 differentiated, qualified ideas -> report

The parent is a durable job on the research queue (kind ``channel_daily.v2``).
It never does heavy work itself and never holds a queue slot while it waits:
each claim runs one short, database-only step and then either finishes or
parks (re-queued 20 s later) while the context audit and the topic runs it
started use the slots. Its checkpoint lives on its ``channel_daily_reports``
row, so a retry, a reaped lease or an API restart resumes at the same stage.

Limits, all enforced here (none is advisory):

- **Hard deadline** ``deadline_minutes`` (default 15). At the deadline the
  pipeline cancels the topic runs it started that are still going (their
  finished ideas are kept) and reports what it has.
- **Concurrency.** At most ``min(2, research_worker.CONCURRENCY)`` of its topic
  runs are live at once; the research queue's own cap (one heavy inference per
  Mac by default) still applies on top.
- **Daily budget.** At most ``daily_run_budget`` topic runs started by daily
  pipelines per channel per day, and ``MAX_MANUAL_PER_DAY`` manual pipelines.
- **Queue limit.** No new topic run while ``QUEUE_LIMIT`` research jobs of this
  deployment are already queued.
- **Quiet hours** (scheduled runs only): no scheduled pipeline starts, and a
  scheduled pipeline starts no topic run, inside the channel's quiet hours.
  "Run now" is the creator's explicit decision and ignores them.

It never pads: if fewer than three ideas qualify (evidence, editorial verdict,
gates, not a repeat), the report says how many and why.

Lightweight hourly monitoring stays in ``trend_radar`` (no scripts there).
"""
from __future__ import annotations

import datetime
import json
import uuid
import zoneinfo

from fastapi import HTTPException

from . import db

STATES = ("queued", "running", "waiting", "done", "partial", "failed", "cancelled")
ACTIVE = ("queued", "running", "waiting")
FINAL = ("done", "partial", "failed", "cancelled")
STAGES = ("context", "await_context", "interests", "research", "select", "opportunities",
          "report")
OPPORTUNITY_WAIT_SECONDS = 600  # how long the parent waits for Today's slate

DEFAULTS = {
    "enabled": False, "run_hour": 7, "timezone": "UTC", "quiet_start": None,
    "quiet_end": None, "max_interests": 3, "max_ideas": 6, "deadline_minutes": 15,
    "daily_run_budget": 4,
}
LIMITS = {
    "run_hour": (0, 23), "max_interests": (1, 5), "max_ideas": (3, 5),
    # A topic run needs MIN_RUN_SECONDS (300) to start; a 5-minute deadline is
    # exactly that, so the pipeline always skipped its only run and reported
    # "0 opportunities". The minimum is one minute above the reserve.
    "deadline_minutes": (6, 60), "daily_run_budget": (0, 12),
}
MAX_PARALLEL = 2              # topic investigations live at once, at most
MAX_MANUAL_PER_DAY = 4
QUEUE_LIMIT = 8               # queued research jobs of this deployment
MIN_RUN_SECONDS = 300         # no new topic run with less time than this left
                              # (first qualified idea measured at ~3.4 min)
DEADLINE_GRACE_SECONDS = 90   # past this, the sweep writes the report itself
AUDIT_WAIT_SECONDS = 240      # how long the pipeline waits for a fresh context
STALE_INTEREST_DAYS = 3
QUALIFIED_VERDICTS = ("PROMISING", "VIABLE")
_LIVE_RUN = ("running", "waiting")
_FINISHED_RUN = ("done", "partially_completed", "budget_exhausted", "completed")


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(value) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _parse(value) -> datetime.datetime | None:
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


def _json(value, default):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return value if value is not None else default


# --- settings -----------------------------------------------------------------

def _zone(name: str | None) -> zoneinfo.ZoneInfo:
    try:
        return zoneinfo.ZoneInfo(str(name or "UTC"))
    except Exception:  # noqa: BLE001 - an unknown zone is treated as UTC
        return zoneinfo.ZoneInfo("UTC")


def clean_settings(payload: dict | None, current: dict | None = None) -> dict:
    """Validated settings; unknown keys are ignored, out-of-range values refused."""
    out = {**DEFAULTS, **(current or {})}
    payload = payload or {}
    if "enabled" in payload:
        out["enabled"] = bool(payload["enabled"])
    for key, (low, high) in LIMITS.items():
        if key in payload:
            try:
                value = int(payload[key])
            except (TypeError, ValueError):
                raise HTTPException(422, f"{key} must be a number")
            if not low <= value <= high:
                raise HTTPException(422, f"{key} must be between {low} and {high}")
            out[key] = value
    for key in ("quiet_start", "quiet_end"):
        if key in payload:
            value = payload[key]
            if value in (None, ""):
                out[key] = None
                continue
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise HTTPException(422, f"{key} must be an hour (0-23) or empty")
            if not 0 <= value <= 23:
                raise HTTPException(422, f"{key} must be an hour (0-23) or empty")
            out[key] = value
    if "timezone" in payload:
        name = str(payload.get("timezone") or "UTC")[:64]
        try:
            zoneinfo.ZoneInfo(name)
        except Exception:  # noqa: BLE001
            raise HTTPException(422, "unknown timezone")
        out["timezone"] = name
    return out


def get_settings(channel_id: str) -> dict:
    try:
        rows = db.read(
            "SELECT enabled, run_hour, timezone, quiet_start, quiet_end, max_interests, "
            "max_ideas, deadline_minutes, daily_run_budget, updated_at "
            "FROM channel_daily_settings WHERE channel_id = %s", (channel_id,))
    except Exception:  # noqa: BLE001 - before migration 0070: the honest default
        return {**DEFAULTS, "configured": False, "migrated": False}
    if not rows:
        return {**DEFAULTS, "configured": False, "migrated": True}
    r = rows[0]
    return {"enabled": bool(r[0]), "run_hour": r[1], "timezone": r[2], "quiet_start": r[3],
            "quiet_end": r[4], "max_interests": r[5], "max_ideas": r[6],
            "deadline_minutes": r[7], "daily_run_budget": r[8], "updated_at": _iso(r[9]),
            "configured": True, "migrated": True}


def save_settings(channel_id: str, payload: dict | None) -> dict:
    current = {k: v for k, v in get_settings(channel_id).items() if k in DEFAULTS}
    s = clean_settings(payload, current)
    db.write_one(
        "INSERT INTO channel_daily_settings (channel_id, enabled, run_hour, timezone, "
        "quiet_start, quiet_end, max_interests, max_ideas, deadline_minutes, "
        "daily_run_budget, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now()) "
        "ON CONFLICT (channel_id) DO UPDATE SET enabled = EXCLUDED.enabled, "
        "run_hour = EXCLUDED.run_hour, timezone = EXCLUDED.timezone, "
        "quiet_start = EXCLUDED.quiet_start, quiet_end = EXCLUDED.quiet_end, "
        "max_interests = EXCLUDED.max_interests, max_ideas = EXCLUDED.max_ideas, "
        "deadline_minutes = EXCLUDED.deadline_minutes, "
        "daily_run_budget = EXCLUDED.daily_run_budget, updated_at = now()",
        (channel_id, s["enabled"], s["run_hour"], s["timezone"], s["quiet_start"],
         s["quiet_end"], s["max_interests"], s["max_ideas"], s["deadline_minutes"],
         s["daily_run_budget"]))
    return get_settings(channel_id)


def in_quiet_hours(hour: int, start: int | None, end: int | None) -> bool:
    """[start, end) in local hours; wraps past midnight (22 -> 7)."""
    if start is None or end is None or start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def local_now(settings: dict, now: datetime.datetime | None = None) -> datetime.datetime:
    return (now or _now()).astimezone(_zone(settings.get("timezone")))


def is_due(settings: dict, has_scheduled_today: bool,
           now: datetime.datetime | None = None) -> tuple[bool, str]:
    """Whether a scheduled pipeline should start now, and why (not)."""
    if not settings.get("enabled"):
        return False, "the daily pipeline is off for this channel"
    local = local_now(settings, now)
    if has_scheduled_today:
        return False, "today's pipeline already ran"
    if local.hour < int(settings.get("run_hour") or 0):
        return False, f"scheduled for {int(settings['run_hour']):02d}:00 {settings.get('timezone')}"
    if in_quiet_hours(local.hour, settings.get("quiet_start"), settings.get("quiet_end")):
        return False, "inside the channel's quiet hours"
    return True, "due"


# --- pure decisions -------------------------------------------------------------

def assess_interests(interests: list[dict], stats: dict, limit: int,
                     now: datetime.datetime | None = None) -> list[dict]:
    """Audit active interests and choose which to research today. Pure.

    ``stats[interest_id]`` = {"run_today": {id, status} | None, "last_run": {...},
    "ideas": n, "rejected": n, "approved": n}. Every interest gets a verdict
    and a plain reason; at most ``limit`` are ``research``/``reuse``.
    """
    now = now or _now()
    scored = []
    for order, interest in enumerate(interests):
        st = stats.get(interest["id"]) or {}
        today = st.get("run_today")
        last = _parse(interest.get("last_researched_at"))
        age_days = (now - last).total_seconds() / 86400 if last else None
        ideas, rejected, approved = (int(st.get(k) or 0) for k in ("ideas", "rejected", "approved"))
        entry = {"interest_id": interest["id"], "label": interest["label"],
                 "topic_id": interest.get("topic_id"),
                 "last_researched_at": interest.get("last_researched_at"),
                 "ideas": ideas, "rejected": rejected, "approved": approved}
        if interest.get("status") != "active":
            scored.append((99, order, {**entry, "verdict": "skip", "reason": "paused"}))
            continue
        if today and today.get("status") in _LIVE_RUN + _FINISHED_RUN:
            reason = ("researched earlier today; its results are reused"
                      if today.get("status") in _FINISHED_RUN
                      else "a research run for it is already going; it is reused")
            scored.append((0, order, {**entry, "verdict": "reuse", "run_id": today.get("id"),
                                      "reason": reason}))
            continue
        if age_days is None:
            rank, reason = 1, "never researched"
        elif age_days >= STALE_INTEREST_DAYS:
            rank, reason = 2, f"last researched {int(age_days)} days ago"
        else:
            rank, reason = 4, f"researched {max(1, round(age_days * 24))} h ago; evidence is recent"
        if rejected >= 3 and rejected > approved * 2 and rank > 1:
            rank, reason = 5, (f"the creator rejected {rejected} of its ideas and approved "
                               f"{approved}; researched last")
        elif approved and rank in (2, 4):
            rank, reason = rank - 1, reason + f"; {approved} approved idea(s) came from it"
        scored.append((rank, order, {**entry, "verdict": "research", "reason": reason}))
    scored.sort(key=lambda t: (t[0], t[1]))
    chosen = 0
    out = []
    for rank, _order, entry in scored:
        if entry["verdict"] in ("research", "reuse"):
            if chosen >= limit:
                entry = {**entry, "verdict": "skip",
                         "reason": entry["reason"] + f"; over today's limit of {limit} topics"}
            else:
                chosen += 1
        out.append(entry)
    return out


def _unresolved_relevance(idea: dict) -> str | None:
    """A relevance defect an edition must never ship unresolved.

    Mission 031.1: an off-channel subject is repairable, but a repair that did
    not land must keep the concept out of the daily edition. A "rescued"
    exploratory idea stays visible on Today and is still never selected as a
    daily opportunity.
    """
    qualification = idea.get("qualification") or {}
    codes = list(qualification.get("repairable") or [])
    codes += list(idea.get("gates") or [])
    codes += [str(d).split(":", 1)[1] for d in
              (qualification.get("deferred_reasons") or [])
              if str(d).startswith("rescued_gate:")]
    if "off_channel_subject" in codes:
        return "off-channel subject is unresolved"
    return None


def qualifies(idea: dict) -> tuple[bool, str | None]:
    """Whether a saved idea is good enough for the report, and why not."""
    if idea.get("status") != "candidate":
        return False, f"already {idea.get('status')}"
    if int(idea.get("evidence") or 0) < 1:
        return False, "no evidence attached"
    if idea.get("gates"):
        return False, "failed a quality gate: " + ", ".join(map(str, idea["gates"]))[:120]
    critic = ((idea.get("qualification") or {}).get("creative_quality") or {}).get(
        "viewer_critic") or {}
    if critic.get("watchable") is False:
        return False, "a viewer would not watch it: " + ", ".join(
            critic.get("critical") or [])[:120]
    relevance = _unresolved_relevance(idea)
    if relevance:
        return False, relevance
    if idea.get("editorial_rejected"):
        return False, "rejected by the editorial score"
    if idea.get("verdict") not in QUALIFIED_VERDICTS:
        return False, f"editorial verdict {idea.get('verdict') or 'missing'}"
    return True, None


def select_ideas(candidates: list[dict], prior: list[dict], limit: int) -> tuple[list[dict], list[dict]]:
    """Up to ``limit`` qualified, mutually different ideas, best first. Pure.

    ``prior`` are ideas the channel already has outside this set and the
    creator's rejected titles: a repeat of any of them is dropped. Ideas from
    one interest are spread out (at most two from the same interest while
    others are available). Never padded.
    """
    from . import playbook
    from .intelligence import dedupe_concepts, dedupe_edition

    rejected: list[dict] = []
    ok = []
    for idea in candidates:
        good, why = qualifies(idea)
        if good:
            ok.append(idea)
        else:
            rejected.append({"idea_id": idea.get("id"), "title": idea.get("title"), "reason": why})
    ok.sort(key=lambda i: (-(float(i.get("score") or 0)), str(i.get("created_at") or "")))
    kept, dupes = dedupe_concepts(ok, prior=prior)
    # Titles differ across interests more often than premises do: two interests
    # can return the same video under different wording. Compare the experience.
    kept, edition_dupes = dedupe_edition(kept, prior=prior)
    dupes = list(dupes) + list(edition_dupes)
    by_title = {i.get("title"): i for i in ok}
    for d in dupes:
        idea = by_title.get(d.get("title")) or {}
        rejected.append({"idea_id": idea.get("id"), "title": d.get("title"),
                         "reason": f"repeats \"{d.get('similar_to')}\""})
    picked: list[dict] = []
    per_interest: dict[str, int] = {}
    per_mechanism: dict[str, int] = {}
    overflow: list[dict] = []
    for idea in kept:
        key = str(idea.get("interest_id") or idea.get("topic_id") or "")
        # Five variations of one mechanism are one video, even under different
        # subjects (Mission 031.1 §6). Two per mechanism while others exist.
        mechanism = playbook.mechanism_id(
            (idea.get("concept") or {}).get("mechanism")) or "unclassified"
        if per_interest.get(key, 0) >= 2 or (
                mechanism != "unclassified" and per_mechanism.get(mechanism, 0) >= 2):
            overflow.append(idea)
            continue
        per_interest[key] = per_interest.get(key, 0) + 1
        per_mechanism[mechanism] = per_mechanism.get(mechanism, 0) + 1
        picked.append(idea)
    for idea in overflow:            # only when no other interest can fill the slot
        if len(picked) >= limit:
            break
        picked.append(idea)
    # A dropped overflow idea is still accounted for: the report must say why
    # an idea is missing, never hide it.
    for idea in overflow:
        if idea not in picked:
            rejected.append({"idea_id": idea.get("id"), "title": idea.get("title"),
                             "reason": f"same interest or mechanism as a stronger idea "
                                       f"(top {limit})"})
    for idea in picked[limit:]:
        rejected.append({"idea_id": idea.get("id"), "title": idea.get("title"),
                         "reason": f"ranked below the top {limit}"})
    return picked[:limit], rejected


# --- persistence ------------------------------------------------------------------

_REPORT_COLS = ("id", "channel_id", "user_id", "report_date", "trigger", "state", "stage",
                "detail", "job_id", "cancel_requested", "checkpoint", "report", "error",
                "deadline_at", "created_at", "started_at", "finished_at", "updated_at")


def _row(r) -> dict:
    out = dict(zip(_REPORT_COLS, r))
    for key in ("id", "channel_id", "user_id", "job_id"):
        out[key] = str(out[key]) if out.get(key) else None
    out["checkpoint"] = _json(out.get("checkpoint"), {}) or {}
    out["report"] = _json(out.get("report"), {}) or {}
    return out


def load_report(report_id: str) -> dict | None:
    rows = db.read(f"SELECT {', '.join(_REPORT_COLS)} FROM channel_daily_reports "
                   "WHERE id = %s", (report_id,))
    return _row(rows[0]) if rows else None


def _save(rep: dict, **changes) -> bool:
    """Persist the report row unless it was cancelled or finished meanwhile."""
    rep.update(changes)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE channel_daily_reports SET state = %s, stage = %s, detail = %s, "
                "checkpoint = %s, report = %s, error = %s, started_at = %s, "
                "finished_at = %s, updated_at = now() "
                "WHERE id = %s AND state <> ALL(%s) AND NOT cancel_requested",
                (rep["state"], rep.get("stage"), rep.get("detail"),
                 json.dumps(rep.get("checkpoint") or {}, default=str),
                 json.dumps(rep.get("report") or {}, default=str), rep.get("error"),
                 rep.get("started_at"), rep.get("finished_at"), rep["id"], list(FINAL)))
            return getattr(cur, "rowcount", 1) != 0


def public_report(rep: dict | None) -> dict | None:
    if not rep:
        return None
    ck = rep.get("checkpoint") or {}
    return {
        "id": rep["id"], "channel_id": rep["channel_id"], "trigger": rep["trigger"],
        "report_date": _iso(rep.get("report_date")), "state": rep["state"],
        "stage": rep.get("stage"), "detail": rep.get("detail"), "error": rep.get("error"),
        "job_id": rep.get("job_id"), "cancel_requested": bool(rep.get("cancel_requested")),
        "deadline_at": _iso(rep.get("deadline_at")), "created_at": _iso(rep.get("created_at")),
        "started_at": _iso(rep.get("started_at")), "finished_at": _iso(rep.get("finished_at")),
        "progress": {
            "audit": ck.get("audit"),
            "interests": ck.get("interests") or [],
            "runs": ck.get("runs") or [],
        },
        "report": rep.get("report") or {},
    }


def _today_for(settings: dict) -> datetime.date:
    return local_now(settings).date()


# --- starting a pipeline ----------------------------------------------------------

def start_pipeline(user: dict, channel_id: str, trigger: str = "manual",
                   settings: dict | None = None) -> dict:
    """Create the report row and its queue job. Idempotent:

    - a pipeline already active for the channel is returned (``already_running``);
    - a scheduled pipeline runs at most once per local day (unique index);
    - a manual one at most ``MAX_MANUAL_PER_DAY`` times a day.
    """
    from . import research_worker

    if trigger not in ("manual", "scheduled"):
        raise ValueError("unknown trigger")
    settings = settings or get_settings(channel_id)
    if settings.get("migrated") is False:
        raise HTTPException(503, "the daily-pipeline migration (0070) is not applied yet")
    report_date = _today_for(settings)
    deadline = _now() + datetime.timedelta(minutes=int(settings["deadline_minutes"]))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                        (f"channel_daily:{channel_id}",))
            cur.execute(f"SELECT {', '.join(_REPORT_COLS)} FROM channel_daily_reports "
                        "WHERE channel_id = %s AND state = ANY(%s) "
                        "ORDER BY created_at DESC LIMIT 1", (channel_id, list(ACTIVE)))
            active = cur.fetchone()
            if active:
                return {**public_report(_row(active)), "already_running": True}
            if trigger == "manual":
                cur.execute("SELECT count(*) FROM channel_daily_reports WHERE channel_id = %s "
                            "AND report_date = %s AND trigger = 'manual'",
                            (channel_id, report_date))
                if int(cur.fetchone()[0]) >= MAX_MANUAL_PER_DAY:
                    raise HTTPException(429, f"the daily pipeline already ran {MAX_MANUAL_PER_DAY} "
                                             "times today for this channel; try tomorrow")
            report_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO channel_daily_reports (id, channel_id, user_id, report_date, "
                "trigger, state, stage, detail, checkpoint, deadline_at) "
                "VALUES (%s, %s, %s, %s, %s, 'queued', 'context', %s, %s, %s) "
                "ON CONFLICT DO NOTHING RETURNING id",
                (report_id, channel_id, user["id"], report_date, trigger,
                 "Waiting for the research queue", json.dumps({
                     "stage": "context",
                     "settings": {k: settings.get(k) for k in DEFAULTS}}),
                 deadline))
            if cur.fetchone() is None:
                return {"state": "done", "already_ran_today": True,
                        "detail": "today's scheduled pipeline already exists"}
            job_id = research_worker.enqueue(
                cur, research_worker.KIND_DAILY,
                {"report_id": report_id, "channel_id": channel_id, "user_id": user["id"]},
                f"channel_daily:{report_id}")
            cur.execute("UPDATE channel_daily_reports SET job_id = %s WHERE id = %s",
                        (job_id, report_id))
    return public_report(load_report(report_id)) or {"id": report_id, "state": "queued"}


def cancel_pipeline(user: dict, channel_id: str, report_id: str) -> dict:
    """Stop the pipeline and the topic runs it started; finished ideas stay."""
    from . import intelligence

    rep = load_report(report_id)
    if rep is None or rep["channel_id"] != channel_id:
        raise HTTPException(404, "report not found")
    if rep["state"] not in ACTIVE:
        return {**public_report(rep), "ok": False}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE channel_daily_reports SET cancel_requested = true, state = 'cancelled', "
                "stage = NULL, detail = 'Cancelled by you. Ideas already saved are kept.', "
                "error = 'cancelled by owner', finished_at = now(), updated_at = now() "
                "WHERE id = %s AND state = ANY(%s)", (report_id, list(ACTIVE)))
            if rep.get("job_id"):
                cur.execute("UPDATE jobs SET state = 'failed', error = 'cancelled by owner', "
                            "updated_at = now() WHERE id = %s AND state = 'queued'",
                            (rep["job_id"],))
    stopped = []
    for run in (rep.get("checkpoint") or {}).get("runs") or []:
        if run.get("started_by_pipeline") and run.get("run_id"):
            try:
                intelligence.cancel_topic_run(run["run_id"], user)
                stopped.append(run["run_id"])
            except ValueError:
                pass          # already finished
    return {**public_report(load_report(report_id)), "ok": True, "stopped_runs": stopped}


def latest(channel_id: str, limit: int = 5) -> list[dict]:
    rows = db.read(f"SELECT {', '.join(_REPORT_COLS)} FROM channel_daily_reports "
                   "WHERE channel_id = %s ORDER BY created_at DESC LIMIT %s",
                   (channel_id, int(limit)))
    return [public_report(_row(r)) for r in rows]


# --- the job ------------------------------------------------------------------------

def _interests(channel_id: str) -> list[dict]:
    from . import channel_research

    return channel_research._list(channel_id, only_active=True)


def _interest_stats(channel_id: str, interests: list[dict]) -> dict:
    """Today's run, idea counts and creator decisions per interest. One query."""
    ids = [i["id"] for i in interests]
    if not ids:
        return {}
    rows = db.read(
        "SELECT ci.id::text, "
        " (SELECT json_build_object('id', r.id::text, 'status', r.status) FROM research_runs r "
        "   WHERE r.channel_id = ci.channel_id AND r.topic_id = ci.topic_id "
        "   AND r.created_at::date = current_date ORDER BY r.created_at DESC LIMIT 1), "
        " count(v.id), count(v.id) FILTER (WHERE v.status = 'rejected'), "
        " count(v.id) FILTER (WHERE v.status = 'approved') "
        "FROM channel_interests ci "
        "LEFT JOIN video_ideas v ON v.channel_id = ci.channel_id AND v.topic_id = ci.topic_id "
        "WHERE ci.channel_id = %s AND ci.id::text = ANY(%s) GROUP BY ci.id",
        (channel_id, ids))
    out = {}
    for interest_id, today, ideas, rejected, approved in rows:
        out[interest_id] = {"run_today": _json(today, None), "ideas": ideas,
                            "rejected": rejected, "approved": approved}
    return out


def _run_states(run_ids: list[str]) -> dict:
    if not run_ids:
        return {}
    rows = db.read("SELECT id::text, status, coalesce(ideas_count, 0), error FROM research_runs "
                   "WHERE id::text = ANY(%s)", (run_ids,))
    return {r[0]: {"status": r[1], "ideas": int(r[2] or 0), "error": r[3]} for r in rows}


def _live_run_jobs(run_ids: list[str]) -> set[str]:
    """Runs that still have a live executor job (a recent heartbeat).

    A terminal status is not proof a run has finished writing: the executor can
    mark a run terminal and then persist one last recovered idea. A live job is
    the honest signal that writes may still be in flight. A job whose heartbeat
    has gone stale is not live, so an orphaned executor cannot stall the report.
    """
    from . import intelligence

    ids = [str(r) for r in run_ids if r]
    if not ids:
        return set()
    rows = db.read(
        "SELECT DISTINCT payload->>'run_id' FROM jobs "
        "WHERE state = 'running' AND kind = ANY(%s) "
        "AND payload->>'run_id' = ANY(%s) "
        "AND coalesce(heartbeat_at, updated_at) > now() - interval '90 seconds'",
        (list(intelligence._current_research_kinds()), ids))
    return {str(r[0]) for r in rows if r and r[0]}


def _runs_settled(runs: list[dict]) -> bool:
    """Whether every run has finished writing and the edition may select.

    An idle ``select`` is idempotent (it re-reads the stored ideas), so parking
    here costs one scheduler tick and never loses work.
    """
    run_ids = [str(r.get("run_id")) for r in runs if r.get("run_id")]
    if not run_ids:
        return True
    states = _run_states(run_ids)
    for run_id in run_ids:
        state = states.get(run_id) or {}
        if state.get("status") in _LIVE_RUN:
            return False
    return not (_live_run_jobs(run_ids) & set(run_ids))


def _queued_research_jobs() -> int:
    from . import research_worker

    rows = db.read("SELECT count(*) FROM jobs WHERE kind = ANY(%s) AND state = 'queued' "
                   "AND payload->>'deployment_id' = %s",
                   ([research_worker.KIND_TOPIC, research_worker.KIND_DEEPEN],
                    research_worker.deployment_id()))
    return int(rows[0][0]) if rows else 0


def _runs_started_today(channel_id: str, report_date) -> int:
    rows = db.read(
        "SELECT coalesce(sum((SELECT count(*) FROM jsonb_array_elements("
        "  CASE WHEN jsonb_typeof(checkpoint->'runs') = 'array' THEN checkpoint->'runs' "
        "  ELSE '[]'::jsonb END) x WHERE x->>'started_by_pipeline' = 'true')), 0) "
        "FROM channel_daily_reports WHERE channel_id = %s AND report_date = %s",
        (channel_id, report_date))
    return int(rows[0][0]) if rows else 0


def _parallel() -> int:
    from . import research_worker

    return max(1, min(MAX_PARALLEL, research_worker.CONCURRENCY))


def _candidate_ideas(channel_id: str, run_ids: list[str], interest_of_topic: dict) -> list[dict]:
    if not run_ids:
        return []
    rows = db.read(
        "SELECT i.id::text, i.title, i.angle, i.concept, i.promise, i.topic_id::text, "
        "i.run_id::text, i.status, i.editorial->>'verdict', "
        "CASE WHEN i.editorial->>'score' ~ '^-?[0-9]+([.][0-9]+)?$' "
        "THEN (i.editorial->>'score')::float8 END, "
        "coalesce(i.editorial->>'rejected', 'false') = 'true', "
        "CASE WHEN jsonb_typeof(i.sources) = 'array' THEN jsonb_array_length(i.sources) ELSE 0 END, "
        "CASE WHEN jsonb_typeof(i.qualification->'gates') = 'array' "
        "THEN i.qualification->'gates' ELSE '[]'::jsonb END, i.created_at, i.why_now, "
        "CASE WHEN jsonb_typeof(i.qualification->'repairable') = 'array' "
        "THEN i.qualification->'repairable' ELSE '[]'::jsonb END, "
        "CASE WHEN jsonb_typeof(i.qualification->'deferred_reasons') = 'array' "
        "THEN i.qualification->'deferred_reasons' ELSE '[]'::jsonb END, "
        "i.qualification->'creative_quality'->'viewer_critic' "
        "FROM video_ideas i WHERE i.channel_id = %s AND i.run_id::text = ANY(%s) "
        "ORDER BY i.created_at", (channel_id, run_ids))
    out = []
    for r in rows:
        out.append({"id": r[0], "title": r[1], "angle": r[2], "concept": _json(r[3], {}) or {},
                    "promise": r[4], "topic_id": r[5], "run_id": r[6],
                    "status": r[7], "verdict": r[8], "score": r[9],
                    "editorial_rejected": bool(r[10]),
                    "evidence": int(r[11] or 0), "gates": _json(r[12], []) or [],
                    "created_at": _iso(r[13]), "why_now": r[14],
                    "qualification": {
                        "gates": _json(r[12], []) or [],
                        "repairable": _json(r[15], []) or [],
                        "deferred_reasons": _json(r[16], []) or [],
                        "creative_quality": {
                            "viewer_critic": _json(r[17], {}) or {},
                        },
                    },
                    "interest_id": interest_of_topic.get(r[5])})
    return out


def _prior_ideas(channel_id: str, exclude: list[str]) -> list[dict]:
    """Titles the report must not repeat: the channel's other ideas (newest
    200) and the creator's rejected/approved titles from channel memory."""
    from . import channel_context

    rows = db.read(
        "SELECT title, angle, concept FROM video_ideas WHERE channel_id = %s "
        "AND NOT (id::text = ANY(%s)) ORDER BY updated_at DESC LIMIT 200",
        (channel_id, exclude or []))
    prior = [{"title": r[0], "angle": r[1], "concept": _json(r[2], {}) or {}}
             for r in rows if r[0]]
    memory = channel_context.memory_slice(channel_id, "selection")
    known = {p["title"] for p in prior}
    prior += [{"title": t} for t in memory.get("titles") or [] if t not in known]
    return prior


def _step_context(rep: dict, ck: dict, user: dict) -> str:
    from . import channel_context

    try:
        channel_context.sync_memory(rep["channel_id"])
    except Exception:  # noqa: BLE001 - memory is an enrichment
        pass
    audit = channel_context.start_audit(user, rep["channel_id"], "daily")
    ck["audit"] = {"state": audit.get("state"), "job_id": audit.get("job_id"),
                   "reused": bool(audit.get("reused")), "detail": audit.get("detail"),
                   "requested_at": _now().isoformat()}
    return "await_context"


def _step_await_context(rep: dict, ck: dict, user: dict) -> str | None:
    from . import channel_context

    row = channel_context._channel_row(user["id"], rep["channel_id"])
    if row is None:
        raise ValueError("channel not found")
    state = channel_context.audit_state(rep["channel_id"], row)
    asked = _parse((ck.get("audit") or {}).get("requested_at")) or _now()
    waited = (_now() - asked).total_seconds()
    if state.get("state") in channel_context.AUDIT_ACTIVE and waited < AUDIT_WAIT_SECONDS:
        rep["detail"] = f"Refreshing the channel context ({state.get('stage') or 'queued'})"
        return None                               # park and look again
    ck["audit"] = {**(ck.get("audit") or {}), "state": state.get("state"),
                   "version": int(row.get("context_version") or 0),
                   "model": state.get("model"), "youtube": state.get("youtube"),
                   "note": None if state.get("state") == "done" else
                   f"the context refresh did not finish in time ({state.get('state')}); "
                   "the last saved context was used"}
    return "interests"


def _step_interests(rep: dict, ck: dict, user: dict) -> str:
    settings = ck.get("settings") or DEFAULTS
    interests = _interests(rep["channel_id"])
    stats = _interest_stats(rep["channel_id"], interests)
    ck["interests"] = assess_interests(interests, stats, int(settings.get("max_interests") or 3))
    ck["runs"] = [{"interest_id": a["interest_id"], "label": a["label"],
                   "run_id": a.get("run_id"), "started_by_pipeline": False,
                   "status": "reused" if a["verdict"] == "reuse" else "pending"}
                  for a in ck["interests"] if a["verdict"] in ("research", "reuse")]
    if not ck["runs"]:
        ck.setdefault("notes", []).append(
            "no active interest to research: add or resume an interest on Topics")
    return "research"


def _start_one(rep: dict, slot: dict, user: dict) -> None:
    from . import channel_research, intelligence

    interest = channel_research._get(rep["channel_id"], slot["interest_id"])
    topic_id = channel_research.ensure_topic(interest, rep["channel_id"], user["id"])
    # force: the pipeline does its own per-topic dedupe (reuse verdicts) and
    # its own concurrency limit; it must not be refused because ANOTHER of its
    # topics is already running for the channel.
    started = intelligence.start_topic_run(topic_id, user, rep["channel_id"], "daily",
                                           force=True, interest_id=interest["id"])
    slot.update(run_id=started.get("run_id"), topic_id=topic_id, status="running",
                started_by_pipeline=not started.get("duplicate"),
                started_at=_now().isoformat())
    db.write_one("UPDATE channel_interests SET last_researched_at = now() WHERE id = %s",
                 (interest["id"],))


def _step_research(rep: dict, ck: dict, user: dict) -> str | None:
    from . import intelligence

    settings = ck.get("settings") or DEFAULTS
    runs = ck.get("runs") or []
    states = _run_states([r["run_id"] for r in runs if r.get("run_id")])
    for slot in runs:
        if slot.get("run_id") in states:
            slot["status"] = states[slot["run_id"]]["status"]
            slot["ideas"] = states[slot["run_id"]]["ideas"]
    remaining = (_parse(rep["deadline_at"]) - _now()).total_seconds()
    live = [s for s in runs if s.get("status") in _LIVE_RUN]
    if remaining <= 0:
        for slot in live:
            if slot.get("started_by_pipeline"):
                try:
                    intelligence.cancel_topic_run(slot["run_id"], user)
                    slot["status"] = "cancelled_at_deadline"
                except ValueError:
                    pass
        ck.setdefault("notes", []).append(
            f"the {settings.get('deadline_minutes')}-minute deadline was reached; unfinished "
            "topic runs were stopped and their finished ideas kept")
        ck["deadline_hit"] = True
        return "select"
    pending = [s for s in runs if s.get("status") == "pending"]
    room = _parallel() - len(live)
    for slot in pending:
        if room <= 0:
            break
        why = None
        local = local_now(settings)
        if rep["trigger"] == "scheduled" and in_quiet_hours(
                local.hour, settings.get("quiet_start"), settings.get("quiet_end")):
            why = "quiet hours began"
        elif remaining < MIN_RUN_SECONDS:
            why = f"only {int(remaining)} s were left before the deadline"
        elif _runs_started_today(rep["channel_id"], rep["report_date"]) >= int(
                settings.get("daily_run_budget") or 0):
            why = f"today's budget of {settings.get('daily_run_budget')} topic runs is spent"
        elif _queued_research_jobs() >= QUEUE_LIMIT:
            why = f"the research queue already holds {QUEUE_LIMIT} jobs"
        if why:
            slot.update(status="skipped", reason=why)
            continue
        try:
            _start_one(rep, slot, user)
            room -= 1
        except Exception as exc:  # noqa: BLE001 - one topic never stops the others
            slot.update(status="not_started", reason=f"{type(exc).__name__}: {str(exc)[:160]}")
        # Persist after every start: a crash must not start the same run twice.
        _save(rep, checkpoint=ck)
    if any(s.get("status") in _LIVE_RUN + ("pending",) for s in runs):
        live_labels = [s["label"] for s in runs if s.get("status") in _LIVE_RUN]
        rep["detail"] = ("Researching " + ", ".join(live_labels[:3])) if live_labels else \
            "Waiting for the research queue"
        return None
    if not _runs_settled(runs):
        # A run can read as terminal while it is still writing a last idea;
        # parking one tick lets the write land before the selection reads it.
        rep["detail"] = "Waiting for the research runs to finish writing"
        return None
    return "select"


def _step_select(rep: dict, ck: dict, user: dict) -> str:
    settings = ck.get("settings") or DEFAULTS
    runs = ck.get("runs") or []
    if not _runs_settled(runs):
        # Never select from a half-written run: park and re-read on the next
        # tick. The selection is a pure function of the stored ideas, so a
        # retry is idempotent and cannot double-count.
        return None
    run_ids = [r["run_id"] for r in runs if r.get("run_id")]
    topic_to_interest = {}
    for interest in ck.get("interests") or []:
        if interest.get("topic_id"):
            topic_to_interest[interest["topic_id"]] = interest["interest_id"]
    for slot in runs:
        if slot.get("topic_id"):
            topic_to_interest[slot["topic_id"]] = slot["interest_id"]
    candidates = _candidate_ideas(rep["channel_id"], run_ids, topic_to_interest)
    prior = _prior_ideas(rep["channel_id"], [c["id"] for c in candidates])
    limit = int(settings.get("max_ideas") or 5)
    picked, dropped = select_ideas(candidates, prior, limit)
    labels = {r["interest_id"]: r["label"] for r in runs}
    ck["selection"] = {
        "ideas": [{"idea_id": i["id"], "title": i["title"], "angle": i.get("angle"),
                   "score": i.get("score"), "verdict": i.get("verdict"),
                   "evidence": i.get("evidence"), "why_now": i.get("why_now"),
                   "run_id": i.get("run_id"), "interest_id": i.get("interest_id"),
                   "interest": labels.get(i.get("interest_id"))} for i in picked],
        "dropped": dropped[:30], "candidates": len(candidates),
    }
    return "opportunities"


def _step_opportunities(rep: dict, ck: dict, user: dict) -> str | None:
    """Today's Best Opportunities: one slate from the evidence this pipeline's
    runs just stored (shared, not retrieved again), one bounded model call,
    5-6 cards. The parent parks while the computer writes it and never waits
    past the deadline or ``OPPORTUNITY_WAIT_SECONDS``: an unfinished slate is
    finished later by whoever opens Today (``opportunities.view``)."""
    from . import opportunities

    state = ck.get("opportunities") or {}
    try:
        if not state.get("slate_id"):
            slate = opportunities.start_slate(user, rep["channel_id"], report_id=rep["id"])
            state = {"slate_id": slate["id"], "requested_at": _now().isoformat()}
            ck["opportunities"] = state
        slate = opportunities.load_slate(state["slate_id"])
        slate = opportunities.advance(slate) if slate else None
    except Exception as exc:  # noqa: BLE001 - the report never fails on its cards
        ck["opportunities"] = {**state, "state": "failed",
                               "detail": f"{type(exc).__name__}: {str(exc)[:160]}"}
        return "report"
    if slate is None:
        return "report"
    state.update(state=slate["state"], detail=slate.get("detail"),
                 reason_fewer=slate.get("reason_fewer"))
    ck["opportunities"] = state
    if slate["state"] in ("done", "failed"):
        return "report"
    waited = (_now() - (_parse(state.get("requested_at")) or _now())).total_seconds()
    past = (_parse(rep.get("deadline_at")) or _now()) <= _now()
    if past or waited >= OPPORTUNITY_WAIT_SECONDS:
        ck.setdefault("notes", []).append(
            "today's opportunities were still being written when the report closed; "
            "they appear on Today as soon as the computer finishes")
        return "report"
    rep["detail"] = "Proposing today's opportunities"
    return None


def _step_report(rep: dict, ck: dict, user: dict) -> str:
    settings = ck.get("settings") or DEFAULTS
    selection = ck.get("selection") or {"ideas": [], "dropped": [], "candidates": 0}
    ideas = selection["ideas"]
    runs = ck.get("runs") or []
    notes = list(ck.get("notes") or [])
    if len(ideas) < 3:
        notes.append(
            f"{len(ideas)} idea(s) qualified out of {selection['candidates']} saved by this "
            "pipeline's runs; the report is not padded to three")
    started = _parse(rep.get("started_at")) or _parse(rep.get("created_at")) or _now()
    partial = len(ideas) < 3 or bool(ck.get("deadline_hit")) or any(
        r.get("status") in ("failed", "interrupted", "not_started") for r in runs)
    rep["report"] = {
        "ideas": ideas,
        "dropped": selection["dropped"],
        "interests": ck.get("interests") or [],
        "runs": runs,
        "context": ck.get("audit"),
        "notes": notes,
        "limits": {k: settings.get(k) for k in ("max_interests", "max_ideas",
                                                "deadline_minutes", "daily_run_budget")}
                  | {"parallel": _parallel(), "queue_limit": QUEUE_LIMIT},
        "opportunities": ck.get("opportunities"),
        "elapsed_seconds": int((_now() - started).total_seconds()),
        "generated_at": _now().isoformat(),
    }
    rep["state"] = "partial" if partial else "done"
    rep["detail"] = (f"{len(ideas)} opportunit{'y' if len(ideas) == 1 else 'ies'} selected"
                     + (" (fewer than three qualified)" if len(ideas) < 3 else ""))
    rep["finished_at"] = _now().isoformat()
    # Mission 031: the strongest qualified ideas are prepared automatically, so
    # the creator opens Today to a concept that already has a demonstration and
    # recording direction rather than a subject to research. Bounded to the
    # report's own picks; the runner's resource admission still applies.
    try:
        from . import production_actions

        queued = production_actions.auto_prepare(
            {"id": rep["user_id"]}, [i["idea_id"] for i in ideas])
        if queued:
            rep["report"]["preparation_queued"] = [q["id"] for q in queued]
            notes.append(f"{len(queued)} idea(s) queued for automatic preparation")
    except Exception as exc:  # noqa: BLE001 - preparation is never a report failure
        notes.append(f"automatic preparation was not queued: {type(exc).__name__}")
    return "finished"


_STEPS = {"context": _step_context, "await_context": _step_await_context,
          "interests": _step_interests, "research": _step_research,
          "select": _step_select, "opportunities": _step_opportunities,
          "report": _step_report}
_STAGE_DETAIL = {"context": "Refreshing the channel context",
                 "await_context": "Refreshing the channel context",
                 "interests": "Auditing the channel's interests",
                 "research": "Researching", "select": "Selecting the best opportunities",
                 "opportunities": "Proposing today's opportunities",
                 "report": "Writing the report"}


def execute_job(job_id: str, payload: dict) -> str:
    """One claim of a ``channel_daily.v2`` job: run stages until one must wait
    ("park") or the report is written ("done"). Database-only and short."""
    rep = load_report(str((payload or {}).get("report_id") or ""))
    if rep is None or rep.get("job_id") != job_id or rep["state"] in FINAL:
        return "done"
    if rep.get("cancel_requested"):
        return "done"
    user = {"id": rep["user_id"]}
    ck = rep["checkpoint"]
    if not rep.get("started_at"):
        rep["started_at"] = _now().isoformat()
    stage = ck.get("stage") or "context"
    past = (_parse(rep["deadline_at"]) or _now()) <= _now()
    if past and stage in ("context", "await_context", "interests"):
        ck.setdefault("notes", []).append("the deadline passed before research could start")
        ck["deadline_hit"] = True
        if stage != "interests":
            stage = "interests"     # still audit interests, then research stops at once
    try:
        for _ in range(len(STAGES) + 1):
            ck["stage"] = stage
            step = _STEPS[stage]
            if not _save(rep, state="running", stage=stage,
                         detail=rep.get("detail") if stage in ("research", "opportunities")
                         else _STAGE_DETAIL[stage],
                         checkpoint=ck):
                return "done"                 # cancelled meanwhile
            nxt = step(rep, ck, user)
            if nxt is None:
                _save(rep, state="waiting", checkpoint=ck)
                return "park"
            if nxt == "finished":
                ck["stage"] = "finished"
                _save(rep, checkpoint=ck)
                return "done"
            stage = nxt
        return "park"
    except Exception as exc:
        # The queue retries from this checkpoint; when retries are spent the
        # report is failed by the sweep below (job failed => report failed).
        rep["error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
        try:
            _save(rep, checkpoint=ck)
        except Exception:  # noqa: BLE001
            pass
        raise


def reconcile() -> int:
    """Close reports whose job can no longer move them (retries spent, or the
    job vanished). Called by the scheduler's minute sweep. Never raises."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE channel_daily_reports r SET state = 'failed', "
                    "finished_at = now(), updated_at = now(), "
                    "error = coalesce(r.error, j.error, 'the pipeline job stopped') "
                    "FROM jobs j WHERE j.id = r.job_id AND r.state = ANY(%s) "
                    "AND j.state IN ('failed', 'done') "
                    "AND r.updated_at < now() - interval '2 minutes'",
                    (list(ACTIVE),))
                return getattr(cur, "rowcount", 0) or 0
    except Exception:  # noqa: BLE001 - pre-migration or a brief outage
        return 0


def enforce_deadlines() -> int:
    """Make the hard deadline hold even when the queue cannot run the parent.

    With one queue slot, a topic run waiting on the device holds the slot for
    up to ``remote_worker_wait_seconds``; the parked parent cannot be claimed
    to notice its own deadline. The scheduler's minute sweep calls this: past
    the deadline it stops the topic runs the pipeline started (their finished
    ideas are kept) and wakes the parent; past ``DEADLINE_GRACE_SECONDS`` more
    it selects and writes the report itself (database-only). Never raises.
    """
    from . import intelligence

    try:
        rows = db.read("SELECT id::text, deadline_at < now() - make_interval(secs => %s) "
                       "FROM channel_daily_reports WHERE state = ANY(%s) AND deadline_at < now() "
                       "ORDER BY deadline_at LIMIT 20", (DEADLINE_GRACE_SECONDS, list(ACTIVE)))
    except Exception:  # noqa: BLE001 - pre-migration or a brief outage
        return 0
    handled = 0
    for report_id, overdue in rows:
        try:
            rep = load_report(report_id)
            if rep is None or rep["state"] not in ACTIVE:
                continue
            user = {"id": rep["user_id"]}
            ck = rep["checkpoint"]
            states = _run_states([r["run_id"] for r in ck.get("runs") or [] if r.get("run_id")])
            for slot in ck.get("runs") or []:
                state = states.get(slot.get("run_id") or "", {}).get("status")
                if slot.get("started_by_pipeline") and state in _LIVE_RUN:
                    try:
                        intelligence.cancel_topic_run(slot["run_id"], user)
                        slot["status"] = "cancelled_at_deadline"
                    except ValueError:
                        pass
            if rep.get("job_id"):
                db.write_one("UPDATE jobs SET available_at = now() WHERE id = %s "
                             "AND state = 'queued'", (rep["job_id"],))
            if overdue:
                if not _runs_settled(ck.get("runs") or []):
                    # A cancelled run may still be writing its last ideas. Leave
                    # the report active and write it on the next sweep rather
                    # than select a set that is still arriving.
                    _save(rep, checkpoint=ck)
                    handled += 1
                    continue
                ck.setdefault("notes", []).append(
                    "the deadline passed while the research queue was busy; the report was "
                    "written by the scheduler")
                ck["deadline_hit"] = True
                if not rep.get("started_at"):
                    rep["started_at"] = rep.get("created_at")
                _step_select(rep, ck, user)
                _step_report(rep, ck, user)
                ck["stage"] = "finished"
                if _save(rep, checkpoint=ck) and rep.get("job_id"):
                    db.write_one("UPDATE jobs SET state = 'done', updated_at = now() "
                                 "WHERE id = %s AND state = 'queued'", (rep["job_id"],))
            else:
                _save(rep, checkpoint=ck)
            handled += 1
        except Exception:  # noqa: BLE001 - one report never stops the others
            continue
    return handled


# --- scheduling -------------------------------------------------------------------

def scan_due() -> list[dict]:
    """Start today's scheduled pipeline for every opted-in channel that is due.

    Called from the existing scheduler loop (``research.py``); one query, then
    one guarded insert per due channel. Never raises into the loop.
    """
    try:
        rows = db.read(
            "SELECT s.channel_id::text, p.user_id::text, s.enabled, s.run_hour, s.timezone, "
            "s.quiet_start, s.quiet_end, s.max_interests, s.max_ideas, s.deadline_minutes, "
            "s.daily_run_budget, "
            # Days that already have a pipeline: the scheduled one, or a
            # manual one that is going or succeeded (no second run that day).
            "ARRAY(SELECT DISTINCT r.report_date::text FROM channel_daily_reports r "
            "      WHERE r.channel_id = s.channel_id AND (r.trigger = 'scheduled' "
            "      OR r.state <> ALL('{failed,cancelled}')) "
            "      AND r.report_date >= current_date - 2) "
            "FROM channel_daily_settings s JOIN creator_channels c ON c.id = s.channel_id "
            "JOIN creator_profiles p ON p.id = c.profile_id WHERE s.enabled = true")
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in rows:
        settings = {"enabled": r[2], "run_hour": r[3], "timezone": r[4], "quiet_start": r[5],
                    "quiet_end": r[6], "max_interests": r[7], "max_ideas": r[8],
                    "deadline_minutes": r[9], "daily_run_budget": r[10], "migrated": True}
        today = _today_for(settings).isoformat()
        due, why = is_due(settings, today in (r[11] or []))
        if not due:
            continue
        try:
            started = start_pipeline({"id": r[1]}, r[0], "scheduled", settings)
            if started.get("already_running") or started.get("already_ran_today"):
                continue
            out.append({"channel_id": r[0], "report_id": started.get("id"),
                        "state": started.get("state")})
        except Exception as exc:  # noqa: BLE001 - one channel never stops the others
            out.append({"channel_id": r[0], "error": str(exc)[:200]})
    return out
