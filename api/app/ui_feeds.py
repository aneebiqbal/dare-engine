"""Read-only aggregates the product UI needs and no other route returns.

- ``GET /me/ui/pipelines``: the signed-in owner's daily pipelines (active and
  from the last 36 h) with each child topic run's live state, the channel
  audits in flight (with the model job to watch), and the state of research
  runs the browser asks about (the children of a "Research selected / all /
  again" batch it started). One request for the context rail.
- ``GET /admin/ui/pipelines``: for the operations page, every daily pipeline
  and batch research request of the last 48 h, and the channel audits in
  flight. Channel names only: no user identity leaves this route.

Nothing here writes. Every value is read from the rows the pipelines own;
nothing is estimated.
"""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Request

from . import db
from .users import current_user, require_admin

router = APIRouter()

MAX_RUN_IDS = 30
DAILY_ACTIVE = ("queued", "running", "waiting")
AUDIT_ACTIVE = ("queued", "running", "waiting")
_RUN_COUNTERS = ("queries", "retrieved", "evidence", "clusters", "candidates", "qualified",
                 "angles", "scripts", "stored", "budget_seconds", "budget_remaining_seconds",
                 "active_seconds", "deadline_epoch")

_OWNED = ("SELECT c.id FROM creator_channels c JOIN creator_profiles p "
          "ON p.id = c.profile_id WHERE p.user_id = %s")


def _uuids(raw: str | None) -> list[str]:
    out: list[str] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(str(uuid.UUID(part)))
        except ValueError:
            continue
        if len(out) >= MAX_RUN_IDS:
            break
    return list(dict.fromkeys(out))


def _json(value, default):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return value if value is not None else default


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _run_states(run_ids: list[str], user_id: str) -> dict:
    """Live state of the given runs, only those on the user's own channels."""
    if not run_ids:
        return {}
    rows = db.read(
        "SELECT r.id::text, r.channel_id::text, r.status, r.stage, left(r.detail, 240), "
        "r.counters, r.mode, r.created_at, r.finished_at, left(r.error, 300), t.name, "
        "to_jsonb(r)->>'interest_id', "
        "(SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id), "
        "cc.display_name "
        "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
        "LEFT JOIN creator_channels cc ON cc.id = r.channel_id "
        f"WHERE r.id::text = ANY(%s) AND r.channel_id IN ({_OWNED})",
        (run_ids, user_id))
    out = {}
    for (rid, channel_id, status, stage, detail, counters, mode, created, finished,
         error, topic, interest_id, ideas, channel_name) in rows:
        counters = _json(counters, {}) or {}
        out[rid] = {
            "id": rid, "channel_id": channel_id, "channel_name": channel_name,
            "status": status, "stage": stage, "detail": detail, "mode": mode,
            "created_at": _iso(created), "finished_at": _iso(finished), "error": error,
            "topic_name": topic, "interest_id": interest_id, "ideas": int(ideas or 0),
            "counters": {k: counters[k] for k in _RUN_COUNTERS
                         if isinstance(counters.get(k), (int, float))},
        }
    return out


def _daily_for_user(user_id: str) -> list[dict]:
    from . import daily_pipeline

    try:
        rows = db.read(
            f"SELECT {', '.join('d.' + c for c in daily_pipeline._REPORT_COLS)}, cc.display_name "
            "FROM channel_daily_reports d JOIN creator_channels cc ON cc.id = d.channel_id "
            f"WHERE d.channel_id IN ({_OWNED}) "
            "AND (d.state = ANY(%s) OR d.created_at > now() - interval '36 hours') "
            "ORDER BY d.created_at DESC LIMIT 8",
            (user_id, list(DAILY_ACTIVE)))
    except Exception:  # noqa: BLE001 - before migration 0070 there is no pipeline
        return []
    out = []
    for row in rows:
        rep = daily_pipeline.public_report(daily_pipeline._row(row[:-1]))
        if rep:
            rep["channel_name"] = row[-1]
            out.append(rep)
    return out


def _audits_for_user(user_id: str) -> list[dict]:
    from . import channel_context

    try:
        rows = db.read(
            "SELECT c.id::text, c.display_name, c.context_audit FROM creator_channels c "
            "JOIN creator_profiles p ON p.id = c.profile_id WHERE p.user_id = %s "
            "AND c.context_audit->>'state' = ANY(%s)",
            (user_id, list(AUDIT_ACTIVE)))
    except Exception:  # noqa: BLE001 - before migration 0069
        return []
    out = []
    for channel_id, name, audit in rows:
        try:
            state = channel_context.audit_state(channel_id, {"context_audit": audit})
        except Exception:  # noqa: BLE001
            state = channel_context.public_audit(_json(audit, {}))
        out.append({"channel_id": channel_id, "channel_name": name, "audit": state})
    return out


@router.get("/me/ui/pipelines")
def my_pipelines(request: Request, runs: str | None = None):
    user = current_user(request)
    daily = _daily_for_user(user["id"])
    child_ids = [r.get("run_id") for d in daily for r in (d.get("progress") or {}).get("runs") or []
                 if r.get("run_id")]
    wanted = list(dict.fromkeys(_uuids(runs) + [str(i) for i in child_ids]))[:MAX_RUN_IDS * 2]
    return {"daily": daily, "audits": _audits_for_user(user["id"]),
            "runs": _run_states(wanted, user["id"])}


@router.get("/admin/ui/pipelines", dependencies=[Depends(require_admin)])
def admin_pipelines(request: Request):
    daily: list[dict] = []
    counts: dict[str, int] = {}
    try:
        rows = db.read(
            "SELECT d.id::text, d.channel_id::text, cc.display_name, d.trigger, d.state, d.stage, "
            "left(d.detail, 240), left(d.error, 300), d.created_at, d.finished_at, d.deadline_at, "
            "CASE WHEN jsonb_typeof(d.checkpoint->'runs') = 'array' "
            " THEN jsonb_array_length(d.checkpoint->'runs') ELSE 0 END, "
            "CASE WHEN jsonb_typeof(d.report->'ideas') = 'array' "
            " THEN jsonb_array_length(d.report->'ideas') END, "
            "COALESCE((SELECT count(*) FROM jsonb_array_elements("
            " CASE WHEN jsonb_typeof(d.checkpoint->'runs') = 'array' THEN d.checkpoint->'runs' "
            " ELSE '[]'::jsonb END) e WHERE e->>'status' IN ('running', 'waiting')), 0), "
            "d.cancel_requested "
            "FROM channel_daily_reports d LEFT JOIN creator_channels cc ON cc.id = d.channel_id "
            "WHERE d.state = ANY(%s) OR d.created_at > now() - interval '48 hours' "
            "ORDER BY d.created_at DESC LIMIT 40",
            (list(DAILY_ACTIVE),))
        for (rid, channel_id, name, trigger, state, stage, detail, error, created, finished,
             deadline, runs_n, ideas_n, live_n, cancel) in rows:
            counts[state] = counts.get(state, 0) + 1
            daily.append({
                "id": rid, "channel_id": channel_id, "channel_name": name, "trigger": trigger,
                "state": state, "stage": stage, "detail": detail, "error": error,
                "created_at": _iso(created), "finished_at": _iso(finished),
                "deadline_at": _iso(deadline), "runs": int(runs_n or 0),
                "live_runs": int(live_n or 0),
                "ideas": None if ideas_n is None else int(ideas_n),
                "cancel_requested": bool(cancel),
            })
        migrated = True
    except Exception:  # noqa: BLE001 - before migration 0070
        migrated = False

    batches = []
    for created, channel_id, name, meta in db.read(
            "SELECT a.created_at, a.target_id, cc.display_name, a.meta FROM audit_log a "
            "LEFT JOIN creator_channels cc ON cc.id::text = a.target_id "
            "WHERE a.action = 'channel.research.batch' "
            "AND a.created_at > now() - interval '48 hours' "
            "ORDER BY a.created_at DESC LIMIT 30"):
        meta = _json(meta, {}) or {}
        batches.append({
            "at": _iso(created), "channel_id": channel_id, "channel_name": name,
            "requested": meta.get("requested"), "started": meta.get("started"),
            "again": bool(meta.get("again")), "all": bool(meta.get("all")),
            "mode": meta.get("mode"),
        })

    audits = []
    try:
        for channel_id, name, audit in db.read(
                "SELECT c.id::text, c.display_name, c.context_audit FROM creator_channels c "
                "WHERE c.context_audit->>'state' = ANY(%s) LIMIT 30", (list(AUDIT_ACTIVE),)):
            audit = _json(audit, {}) or {}
            audits.append({"channel_id": channel_id, "channel_name": name,
                           "state": audit.get("state"), "stage": audit.get("stage"),
                           "trigger": audit.get("trigger"),
                           "started_at": audit.get("started_at")})
    except Exception:  # noqa: BLE001 - before migration 0069
        pass
    return {"migrated": migrated, "daily": daily, "daily_counts": counts,
            "batches": batches, "audits": audits}


@router.get("/me/ui/projects/{project_id}/clips")
def project_clips(project_id: str, request: Request):
    """The clips of ONE production project: those rendered from the project's
    recording (the link `projects.project_state` counts them by). `/clips`
    lists every clip of the user, so the project page used to show them all."""
    user = current_user(request)
    try:
        pid = str(uuid.UUID(project_id))
    except ValueError:
        return {"items": [], "recording_id": None}
    rows = db.read("SELECT recording_id::text FROM projects WHERE id = %s AND user_id = %s",
                   (pid, user["id"]))
    if not rows:
        from fastapi import HTTPException

        raise HTTPException(404, "project not found")
    recording_id = rows[0][0]
    if not recording_id:
        return {"items": [], "recording_id": None}
    items = [
        {"id": str(cid), "title": title, "state": state,
         "duration_seconds": float(dur) if dur is not None else None,
         "export_title": export_title, "created_at": _iso(created)}
        for cid, title, state, dur, export_title, created in db.read(
            "SELECT c.id, c.title, c.state, c.duration_seconds, c.export_title, c.created_at "
            "FROM clips c JOIN studio_recordings r ON r.storage_key = c.recording_key "
            "WHERE r.id = %s ORDER BY c.created_at DESC LIMIT 100", (recording_id,))
    ]
    return {"items": items, "recording_id": recording_id}


@router.get("/me/ui/recordings")
def my_recordings(request: Request):
    """The signed-in user's own studio recordings, for "Attach" on a production
    project (`POST /projects/{id}/attach` accepts only the owner's recordings;
    `/studio/recordings` is the admin studio's list)."""
    user = current_user(request)
    rows = db.read(
        "SELECT id::text, filename, duration_seconds, created_at FROM studio_recordings "
        "WHERE user_id = %s ORDER BY created_at DESC LIMIT 50", (user["id"],))
    return {"items": [{"id": rid, "filename": name,
                       "duration_seconds": float(dur) if dur is not None else 0.0,
                       "created_at": _iso(created)} for rid, name, dur, created in rows]}


# --- channel workspace: one read for the channel page -------------------------
#
# `GET /me/ui/channels/{id}/workspace` answers the channel page's five
# questions in one round trip (no waterfall of runs, feed and daily reads):
# what to create (complete recommendations), what is running, what needs
# attention (failures grouped by cause, never one warning per run), what has
# completed, and what to do next. Runs come back grouped into investigations
# (a daily discovery, topics started together, or one topic) with their retry
# lineage folded in. Cached per (user, channel) for a few seconds; every value
# is read from stored rows.

import threading
import time

WORKSPACE_TTL = 3.0
WORKSPACE_RUNS = 80
WORKSPACE_IDEAS = 240
BUCKET_SHOWN = 40
TOGETHER_SECONDS = 20
LIVE_RUN = ("queued", "running", "waiting")
DONE_RUN = ("done", "partially_completed", "completed", "budget_exhausted")
_WS_CACHE: dict[tuple, tuple[float, dict]] = {}
_WS_LOCK = threading.Lock()


def _owned_channel(channel_id: str, user_id: str) -> tuple[str, str | None]:
    from fastapi import HTTPException

    try:
        cid = str(uuid.UUID(channel_id))
    except ValueError:
        raise HTTPException(404, "channel not found")
    rows = db.read(
        "SELECT c.id::text, c.display_name FROM creator_channels c "
        "JOIN creator_profiles p ON p.id = c.profile_id WHERE c.id = %s AND p.user_id = %s",
        (cid, user_id))
    if not rows:
        raise HTTPException(404, "channel not found")
    return rows[0][0], rows[0][1]


def _ws_cached(key: tuple, build):
    hit = _WS_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < WORKSPACE_TTL:
        return hit[1]
    data = build()
    with _WS_LOCK:
        if len(_WS_CACHE) > 256:
            _WS_CACHE.clear()
        _WS_CACHE[key] = (time.monotonic(), data)
    return data


def _evidence(counters: dict, source_counts) -> int | None:
    n = counters.get("evidence")
    if isinstance(n, (int, float)) and not isinstance(n, bool):
        return int(n)
    sc = _json(source_counts, {}) or {}
    if isinstance(sc, dict) and sc:
        return int(sum(v for v in sc.values() if isinstance(v, (int, float))))
    return None


def _channel_runs(channel_id: str) -> list[dict]:
    from . import dashboard

    rows = db.read(
        "SELECT r.id::text, r.status, r.stage, left(r.detail, 240), r.mode, r.created_at, "
        "r.finished_at, left(r.error, 300), r.counters, r.source_counts, "
        "r.resumed_from::text, to_jsonb(r)->>'interest_id', t.name, ci.label, "
        "to_jsonb(r)->'source_plan', "
        "(SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id), "
        "r.result->>'no_new_opportunities', "
        "r.result->>'outcome', "
        "COALESCE((r.counters->>'evidence_reused')::int, 0), "
        "COALESCE((to_jsonb(r)->>'pause_requested')::boolean, false) "
        "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
        "LEFT JOIN channel_interests ci ON ci.id::text = to_jsonb(r)->>'interest_id' "
        "WHERE r.channel_id = %s ORDER BY r.created_at DESC LIMIT %s",
        (channel_id, WORKSPACE_RUNS))
    out = []
    for (rid, status, stage, detail, mode, created, finished, error, counters, sc,
         resumed_from, interest_id, topic, label, plan, ideas, no_new, outcome,
         reused_n, pause_requested) in rows:
        counters = _json(counters, {}) or {}
        out.append({
            "id": rid, "status": status, "stage": stage, "detail": detail, "mode": mode,
            "created_at": _iso(created), "finished_at": _iso(finished), "error": error,
            "resumed_from": resumed_from, "interest_id": interest_id,
            "label": label or topic or "Channel research", "topic_name": topic,
            "ideas": int(ideas or 0), "evidence": _evidence(counters, sc),
            "sources": dashboard.run_sources(counters, _json(plan, None)),
            "no_new": str(no_new).lower() == "true",
            "outcome": outcome or None,
            "evidence_reused": int(reused_n or 0),
            "pause_requested": bool(pause_requested) and status != "paused",
            "_created": created,
        })
    return out


def _daily_reports(channel_id: str) -> list[dict]:
    try:
        rows = db.read(
            "SELECT d.id::text, d.state, d.stage, d.trigger, d.created_at, d.finished_at, "
            "left(d.error, 300), d.checkpoint, "
            "CASE WHEN jsonb_typeof(d.report->'ideas') = 'array' "
            " THEN jsonb_array_length(d.report->'ideas') END "
            "FROM channel_daily_reports d WHERE d.channel_id = %s "
            "ORDER BY d.created_at DESC LIMIT 12", (channel_id,))
    except Exception:  # noqa: BLE001 - before migration 0070
        return []
    out = []
    for rid, state, stage, trigger, created, finished, error, ck, picked in rows:
        ck = _json(ck, {}) or {}
        slots = [r for r in ck.get("runs") or [] if isinstance(r, dict) and r.get("run_id")]
        # Only runs the pipeline started belong to it; a topic it reused
        # (already researched today) stays with the investigation that ran it.
        run_ids = [str(r["run_id"]) for r in slots if r.get("started_by_pipeline") is not False]
        reused = [str(r["run_id"]) for r in slots if r.get("started_by_pipeline") is False]
        out.append({"id": rid, "state": state, "stage": stage, "trigger": trigger,
                    "created_at": _iso(created), "finished_at": _iso(finished),
                    "error": error, "run_ids": run_ids, "reused": len(reused),
                    "picked": None if picked is None else int(picked)})
    return out


def _state_of(statuses: list[str]) -> str:
    if any(s in LIVE_RUN for s in statuses):
        return "running"
    if statuses and all(s == "failed" for s in statuses):
        return "failed"
    if any(s == "failed" for s in statuses):
        return "partial"
    if statuses and all(s in ("cancelled", "interrupted") for s in statuses):
        return "stopped"
    return "done"


# Outcomes that read as a successful discovery. A run that saved no new idea
# must not keep one of these.
_SUCCESS_OUTCOMES = frozenset({"COMPLETE", "PARTIAL", "EXPLORATORY"})


def closed_daily_state(report: dict) -> str:
    """How a daily report with no topic line of its own should be labelled.

    ``done`` only when the pipeline itself picked at least one opportunity and
    did not merely reuse earlier runs. A partial report, a zero-pick report,
    or a report whose every topic was reused is not a new completion.
    """
    state = report.get("state")
    if state in LIVE_RUN:
        return "running"
    if state == "failed":
        return "failed"
    if state == "cancelled":
        return "stopped"
    picked = int(report.get("picked") or 0)
    if state == "done" and picked > 0 and (report.get("run_ids") or not report.get("reused")):
        return "done"
    return "partial"


def topic_outcome(latest: dict) -> str | None:
    """Outcome shown for one topic. Zero new ideas is never Complete."""
    ideas = int(latest.get("ideas") or 0)
    outcome = latest.get("outcome")
    if ideas <= 0 and outcome in (None, *_SUCCESS_OUTCOMES):
        return "NO_QUALIFIED_OPPORTUNITY"
    return outcome


def run_completion_detail(latest: dict, passes: int, new_ideas: int) -> str:
    """One completion line. Earlier passes' ideas are not this pass's result.

    Evidence that was read from storage is named as reused, not as a fresh find.
    """
    if latest.get("no_new") or not latest.get("ideas"):
        idea = "No new qualified ideas"
    elif latest.get("evidence_reused"):
        n = int(latest.get("ideas") or 0)
        idea = f"{n} idea{'s' if n != 1 else ''} from reused evidence"
    else:
        n = new_ideas
        idea = f"{n} idea{'s' if n != 1 else ''}"
    extra = f"{passes} passes" if passes > 1 else None
    return " · ".join(p for p in (idea, extra) if p)


def group_investigations(runs: list[dict], daily: list[dict]) -> list[dict]:
    """Runs -> investigations. A retry (`resumed_from`) is folded into the run
    it continues: one topic line with its attempts. A run whose lineage the
    daily pipeline started belongs to that daily report; other runs created
    within TOGETHER_SECONDS of each other were started together (Research
    selected / all); a run on its own is a single-topic investigation."""
    by_id = {r["id"]: r for r in runs}

    def root(r: dict) -> str:
        seen = set()
        while r.get("resumed_from") and r["resumed_from"] in by_id and r["id"] not in seen:
            seen.add(r["id"])
            r = by_id[r["resumed_from"]]
        return r["id"]

    lines: dict[str, dict] = {}
    for r in runs:  # newest first: the first one met is the latest attempt
        key = root(r)
        line = lines.get(key)
        if line is None:
            lines[key] = {"root": key, "latest": r, "attempts": [r]}
        else:
            line["attempts"].append(r)
    daily_of = {rid: d for d in daily for rid in d["run_ids"]}
    groups: list[dict] = []
    by_daily: dict[str, dict] = {}
    loose: list[dict] = []
    for line in lines.values():
        d = next((daily_of[a["id"]] for a in line["attempts"] if a["id"] in daily_of), None)
        if d:
            g = by_daily.get(d["id"])
            if g is None:
                g = by_daily[d["id"]] = {"kind": "daily", "id": f"daily:{d['id']}",
                                        "report_id": d["id"], "daily": d, "lines": []}
                groups.append(g)
            g["lines"].append(line)
        else:
            loose.append(line)
    # Loose lines, oldest attempt order, clustered by creation time.
    loose.sort(key=lambda ln: ln["attempts"][-1]["_created"])
    cluster: list[dict] = []
    for line in loose:
        first = line["attempts"][-1]["_created"]
        if cluster and (first - cluster[-1]["attempts"][-1]["_created"]).total_seconds() \
                <= TOGETHER_SECONDS:
            cluster.append(line)
            continue
        if cluster:
            groups.append({"kind": "batch" if len(cluster) > 1 else "single",
                           "id": f"run:{cluster[0]['root']}", "lines": cluster})
        cluster = [line]
    if cluster:
        groups.append({"kind": "batch" if len(cluster) > 1 else "single",
                       "id": f"run:{cluster[0]['root']}", "lines": cluster})

    out = []
    for g in groups:
        lines_ = g["lines"]
        latest = [ln["latest"] for ln in lines_]
        created = min(ln["attempts"][-1]["created_at"] or "" for ln in lines_)
        finished = [r["finished_at"] for r in latest if r.get("finished_at")]
        statuses = [r["status"] for r in latest]
        topics = []
        for ln in lines_:
            # Latest attempt only. Summing earlier passes made Research Again
            # look newly productive when it only collided with ideas already saved.
            ideas_n = int(ln["latest"].get("ideas") or 0)
            topics.append({
                "run_id": ln["latest"]["id"], "label": ln["latest"]["label"],
                "interest_id": ln["latest"]["interest_id"], "status": ln["latest"]["status"],
                "stage": ln["latest"]["stage"], "detail": ln["latest"]["detail"],
                "error": ln["latest"]["error"], "ideas": ideas_n,
                "evidence": ln["latest"]["evidence"], "sources": ln["latest"]["sources"],
                "no_new": bool(ln["latest"].get("no_new")) or (
                    ideas_n <= 0 and ln["latest"].get("status") not in LIVE_RUN),
                "created_at": ln["latest"]["created_at"],
                "finished_at": ln["latest"]["finished_at"],
                "outcome": topic_outcome(ln["latest"]),
                "evidence_reused": ln["latest"].get("evidence_reused") or 0,
                "pause_requested": bool(ln["latest"].get("pause_requested")),
                "attempts": [{"run_id": a["id"], "status": a["status"],
                              "created_at": a["created_at"], "error": a["error"]}
                             for a in ln["attempts"]],
            })
        topics.sort(key=lambda t: (t["status"] not in LIVE_RUN, t["status"] != "failed",
                                   t["label"].lower()))
        state = _state_of(statuses)
        # Zero new ideas on every latest attempt is never Done, even when an
        # earlier attempt in the same line saved ideas or the stored outcome
        # still says Complete.
        if state == "done" and topics and all(not t.get("ideas") for t in topics):
            state = "partial"
        if g["kind"] == "daily":
            d = g["daily"]
            label = "Daily discovery" + (" (scheduled)" if d.get("trigger") == "schedule" else "")
            if d["state"] in LIVE_RUN:
                state = "running"
            elif d["state"] == "failed" and state == "done":
                state = "failed"
            created = d["created_at"] or created
        elif g["kind"] == "batch":
            label = f"{len(lines_)} topics researched together"
        else:
            label = lines_[0]["latest"]["label"]
        evid = [t["evidence"] for t in topics if t["evidence"] is not None]
        out.append({
            "id": g["id"], "kind": g["kind"], "label": label, "state": state,
            "report_id": g.get("report_id"),
            "daily_state": g["daily"]["state"] if g["kind"] == "daily" else None,
            "daily_stage": g["daily"]["stage"] if g["kind"] == "daily" else None,
            "picked": g["daily"]["picked"] if g["kind"] == "daily" else None,
            "reused": g["daily"]["reused"] if g["kind"] == "daily" else 0,
            "created_at": created,
            "finished_at": max(finished) if finished and state != "running" else None,
            "topics": topics,
            "counts": {
                "topics": len(topics),
                "running": sum(1 for s in statuses if s in LIVE_RUN),
                "failed": sum(1 for s in statuses if s == "failed"),
                "done": sum(1 for s in statuses if s in DONE_RUN),
                "ideas": sum(t["ideas"] for t in topics),
                "evidence": sum(evid) if evid else None,
                "retries": sum(len(t["attempts"]) - 1 for t in topics),
            },
        })
    # Daily reports with no run yet (still auditing) are investigations too.
    present = {g.get("report_id") for g in groups}
    for d in daily:
        if d["id"] not in present:
            out.append({"id": f"daily:{d['id']}", "kind": "daily", "label": "Daily discovery",
                        "state": closed_daily_state(d),
                        "report_id": d["id"], "daily_state": d["state"],
                        "daily_stage": d["stage"], "picked": d["picked"],
                        "reused": d["reused"], "created_at": d["created_at"],
                        "finished_at": d["finished_at"],
                        "topics": [], "error": d["error"],
                        "counts": {"topics": 0, "running": 0, "failed": 0, "done": 0,
                                   "ideas": 0, "evidence": None, "retries": 0}})
    out.sort(key=lambda g: (g["state"] != "running", -_epoch(g["created_at"])))
    return out


def _epoch(value) -> float:
    import datetime

    if not value:
        return 0.0
    try:
        return datetime.datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return 0.0


def _channel_ideas(user: dict, channel_id: str) -> tuple[list[dict], list[dict]]:
    from . import dashboard as dash

    rows = dash._read(
        "SELECT now(), " + dash._agg(
            dash._IDEA_COLS,
            f"{dash._IDEA_SELECT} WHERE {dash._IDEA_VISIBLE} AND i.status <> 'archived' "
            "AND i.channel_id = %(channel)s::uuid "
            "ORDER BY i.created_at DESC, i.id DESC LIMIT %(limit)s"),
        dash._params(user, channel=channel_id, limit=WORKSPACE_IDEAS))
    now, raw = rows[0]
    raw = dash._rows(dash._IDEA_COLS, raw)
    summaries = []
    for r in raw:
        s = dash._summary(r, now)
        s["production_status"] = r.get("production_status")
        s["in_production"] = (
            (r.get("production_status") or "idea") not in ("idea", "archived")
            or bool(r.get("assigned")) or bool(r.get("has_recording")))
        s["open_claims"] = int(r.get("open_claims") or 0)
        summaries.append(s)
    failed = [s["id"] for s in summaries if s["script_state"] == "failed"]
    if failed:
        # The recorded reason a script failed, for the Scripts tab's recovery.
        why = dict(db.read("SELECT id::text, left(to_jsonb(i)->>'script_error', 300) "
                           "FROM video_ideas i WHERE i.id::text = ANY(%s)", (failed,)))
        for s in summaries:
            if s["id"] in why:
                s["script_error"] = why[s["id"]]
    _attach_card_copy(summaries)
    return summaries, raw


_EFFORT_LEVELS = ("easy", "moderate", "hard")
_READINESS = ("concept_ready", "script_ready")


def card_copy(row: dict) -> dict:
    """The creator-facing card fields of one idea, from its stored JSON.

    Reads the round-4 idea artifact (contract 4: ``premise_sentence``,
    ``production_effort {level, why}``, ``readiness``, ``exploratory`` …) from
    the idea's ``concept`` dict or its top-level JSON, and falls back to the
    older ``concept.premise`` / ``promise`` / ``angle`` and the text
    ``production_effort`` column. Absent fields stay absent: nothing is
    invented, and an idea without a premise shows only its title.
    """
    concept = _json(row.get("concept"), {}) or {}
    if not isinstance(concept, dict):
        concept = {}
    top = _json(row.get("artifact"), {}) or {}
    if not isinstance(top, dict):
        top = {}

    def pick(key):
        for src in (concept, top):
            value = src.get(key)
            if value not in (None, "", [], {}):
                return value
        return None

    def text(value, limit):
        if not isinstance(value, str):
            return None
        value = " ".join(value.split())
        return value[:limit] if value else None

    out: dict = {}
    premise = text(pick("premise_sentence"), 260) or text(concept.get("premise"), 260) \
        or text(row.get("promise"), 260) or text(row.get("angle"), 260)
    if premise:
        out["premise"] = premise
    for key, limit in (("reason_to_watch", 220), ("target_audience", 160),
                       ("mechanism", 80), ("viewer_payoff", 220), ("twist", 220),
                       ("original_contribution", 220)):
        value = text(pick(key), limit)
        if value:
            out[key] = value
    effort = pick("production_effort")
    if isinstance(effort, dict) and effort.get("level") in _EFFORT_LEVELS:
        out["effort"] = {"level": effort["level"], "why": text(effort.get("why"), 200)}
    elif isinstance(row.get("production_effort"), str) and row["production_effort"].strip():
        legacy = row["production_effort"].strip().lower()
        level = {"low": "easy", "medium": "moderate", "high": "hard"}.get(legacy, legacy)
        out["production_effort"] = row["production_effort"].strip()
        if level in _EFFORT_LEVELS:
            out["effort"] = {"level": level, "why": None}
    readiness = pick("readiness")
    if readiness in _READINESS:
        out["readiness"] = readiness
    exploratory = pick("exploratory")
    if isinstance(exploratory, bool):
        out["exploratory"] = exploratory
    resources = pick("required_resources")
    if isinstance(resources, list):
        out["required_resources"] = [text(r, 80) for r in resources if text(r, 80)][:6]
    return out


def _attach_card_copy(summaries: list[dict]) -> None:
    """Premise, effort and readiness for the idea cards (see ``card_copy``).

    Additive only. A database that predates ``concept`` or ``production_effort``
    leaves the cards with a title and no invented sentence.
    """
    ids = [s["id"] for s in summaries if s.get("id")]
    if not ids:
        return
    try:
        rows = db.read(
            "SELECT id::text, concept, promise, angle, production_effort, "
            "jsonb_strip_nulls(jsonb_build_object("
            " 'premise_sentence', to_jsonb(i)->'premise_sentence',"
            " 'production_effort', to_jsonb(i)->'production_effort_detail',"
            " 'readiness', to_jsonb(i)->'readiness',"
            " 'exploratory', to_jsonb(i)->'exploratory')) "
            "FROM video_ideas i WHERE id::text = ANY(%s)",
            (ids,))
    except Exception:  # noqa: BLE001 - older databases lack concept or effort
        return
    by = {}
    for rid, concept, promise, angle, effort, artifact in rows:
        by[rid] = card_copy({"concept": concept, "promise": promise, "angle": angle,
                             "production_effort": effort, "artifact": artifact})
    for s in summaries:
        s.update(by.get(s["id"], {}))


def _archived_count(channel_id: str) -> int:
    try:
        rows = db.read(
            "SELECT count(*) FROM video_ideas WHERE channel_id = %s AND status = 'archived'",
            (channel_id,))
        return int(rows[0][0] or 0)
    except Exception:  # noqa: BLE001
        return 0


def bucket_ideas(ideas: list[dict]) -> dict:
    """Complete recommendations first, then the other candidates, script
    failures and approved ideas. Each idea is in exactly one bucket."""
    out: dict[str, list[dict]] = {"recommended": [], "candidates": [], "failed": [],
                                  "approved": [], "rejected": []}
    for i in ideas:
        status = i.get("status")
        if status in ("rejected", "archived"):
            # Archived concepts stay out of active recommendations. Duplicate
            # detection still reads them (see intelligence._existing_concepts).
            if status == "archived":
                continue
            out["rejected"].append(i)
        elif i.get("script_state") == "failed":
            out["failed"].append(i)
        elif status == "approved":
            out["approved"].append(i)
        elif i.get("recommended") and i.get("script_state") == "ready":
            out["recommended"].append(i)
        else:
            out["candidates"].append(i)
    # Recommendations by editorial score, then newest.
    out["recommended"].sort(key=lambda i: (-(i.get("score") or 0), -_epoch(i.get("created_at"))))
    return out


def _script_buckets(ideas: list[dict]) -> dict:
    live = [i for i in ideas if i.get("status") not in ("rejected", "archived")]
    return {
        "ready": [i for i in live if i.get("script_state") == "ready"],
        "writing": [i for i in live if i.get("script_state") == "generating"],
        "failed": [i for i in live if i.get("script_state") == "failed"],
        "missing": [i for i in live if i.get("script_state") == "none"],
    }


def _channel_incidents(channel_id: str, runs: list[dict], ideas: dict,
                       daily: list[dict], worker: dict) -> list[dict]:
    from . import dashboard

    # Failures still standing: within 72 h and not superseded by a later run of
    # the same topic that finished or is in flight. A failure that was retried
    # successfully is not a warning any more.
    import datetime

    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=72)
    later_ok: dict[str, object] = {}
    for r in runs:
        if r["status"] in DONE_RUN + LIVE_RUN:
            key = r.get("interest_id") or r.get("topic_name") or r["label"]
            if key not in later_ok or r["_created"] > later_ok[key]:
                later_ok[key] = r["_created"]
    failed = []
    for r in runs:
        if r["status"] != "failed" or r["_created"] < cutoff:
            continue
        key = r.get("interest_id") or r.get("topic_name") or r["label"]
        if key in later_ok and later_ok[key] > r["_created"]:
            continue
        failed.append({"id": r["id"], "error": r["error"], "topic_name": r["label"],
                       "channel_id": channel_id})
    out = dashboard.group_failures(failed)
    waiting = [r for r in runs if r["status"] == "waiting"]
    if waiting and worker.get("paired") and not worker.get("online"):
        out.insert(0, {
            "id": "worker_offline", "kind": "worker_offline", "severity": "blocker",
            "title": f"{worker.get('device_name') or 'Your computer'} is offline",
            "detail": f"{len(waiting)} research {'run is' if len(waiting) == 1 else 'runs are'} "
                      "waiting for it. Start the Clipdesk worker to continue.",
            "cause": "device", "count": len(waiting),
            "fix": {"label": "Check your computer", "href": "/settings/devices", "run_ids": []},
            "href": "/settings/devices"})
    elif waiting and not worker.get("paired"):
        out.insert(0, {
            "id": "no_worker", "kind": "waiting_for_worker", "severity": "blocker",
            "title": "No computer is connected",
            "detail": f"{len(waiting)} research {'run waits' if len(waiting) == 1 else 'runs wait'} "
                      "for a computer to run the AI models.",
            "cause": "device", "count": len(waiting),
            "fix": {"label": "Connect your computer", "href": "/settings/devices", "run_ids": []},
            "href": "/settings/devices"})
    if ideas["failed"]:
        n = len(ideas["failed"])
        out.append({
            "id": "scripts_failed", "kind": "scripts_failed", "severity": "warning",
            "title": f"{n} script{' failed' if n == 1 else 's failed'} to write",
            "detail": ", ".join(i["title"] or "Untitled" for i in ideas["failed"][:3])
                      + (f" +{n - 3}" if n > 3 else ""),
            "cause": "script", "count": n,
            "fix": {"label": "Retry " + ("the script" if n == 1 else f"all {n} scripts"),
                    "href": None, "idea_ids": [i["id"] for i in ideas["failed"]]},
            "href": None})
    latest_daily = daily[0] if daily else None
    if latest_daily and latest_daily["state"] == "failed" and _epoch(latest_daily["created_at"]) \
            > cutoff.timestamp():
        out.append({
            "id": f"daily_failed:{latest_daily['id']}", "kind": "daily_failed",
            "severity": "warning", "title": "The last daily discovery failed",
            "detail": latest_daily["error"] or "It stopped without a recorded error.",
            "cause": dashboard.classify_failure(latest_daily["error"])["key"], "count": 1,
            "fix": {"label": "Run discovery again", "href": None, "daily": True},
            "href": None})
    return out


def _completions(runs: list[dict], ideas: list[dict], daily: list[dict]) -> list[dict]:
    import datetime

    since = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(hours=72)).timestamp()
    out = []
    for d in daily:
        picked = int(d.get("picked") or 0)
        # A report that picked nothing, or only reused earlier runs, is not a
        # new completion.
        if (d["state"] == "done" and picked > 0 and _epoch(d["finished_at"]) > since
                and not (d.get("reused") and not d.get("run_ids"))):
            detail = f"{picked} opportunities picked"
            if d.get("reused"):
                n = int(d["reused"])
                detail += f" · {n} topic{'s' if n != 1 else ''} reused, not counted as new"
            out.append({"id": f"daily:{d['id']}", "kind": "daily", "at": d["finished_at"],
                        "title": "Daily discovery finished", "detail": detail, "ref": d["id"]})
    # One line per topic: the latest finished run, with how many passes ran.
    # Ideas from an earlier pass are not added onto a pass that saved nothing.
    by_topic: dict[str, dict] = {}
    for r in runs:  # newest first
        if r["status"] in DONE_RUN and _epoch(r["finished_at"]) > since:
            key = r.get("interest_id") or r["label"]
            fresh = 0 if r.get("no_new") or not r.get("ideas") else int(r["ideas"] or 0)
            if key in by_topic:
                by_topic[key]["passes"] += 1
                by_topic[key]["ideas"] += fresh
                continue
            by_topic[key] = {"run": r, "passes": 1, "ideas": fresh}
    for t in by_topic.values():
        r = t["run"]
        out.append({"id": f"run:{r['id']}", "kind": "run", "at": r["finished_at"],
                    "title": f"Researched {r['label']}",
                    "detail": run_completion_detail(r, t["passes"], t["ideas"]),
                    "ref": r["id"]})
    for i in ideas:
        if i.get("script_state") == "ready" and _epoch(i.get("updated_at")) > since \
                and i.get("status") not in ("rejected", "archived"):
            out.append({"id": f"script:{i['id']}", "kind": "script", "at": i.get("updated_at"),
                        "title": i["title"] or "Untitled idea",
                        "detail": "Script ready" + (" · recommended" if i.get("recommended") else ""),
                        "ref": i["id"]})
    out.sort(key=lambda c: -_epoch(c["at"]))
    return out[:10]


def _next_steps(ideas: dict, scripts: dict, incidents: list[dict], runs: list[dict],
                interests: int, daily: list[dict]) -> list[dict]:
    steps: list[dict] = []
    if interests == 0:
        steps.append({"id": "add_topics", "title": "Add the topics this channel covers",
                      "detail": "Research needs at least one saved topic.",
                      "tab": "topics", "label": "Add topics"})
    review = [i for i in ideas["recommended"] if i.get("status") == "candidate"]
    if review:
        steps.append({"id": "review", "title": f"Review {len(review)} complete recommendation"
                      + ("s" if len(review) != 1 else ""),
                      "detail": review[0]["title"], "href": f"/research/ideas/{review[0]['id']}",
                      "label": "Review the best one"})
    ready_to_produce = [i for i in ideas["approved"] if not i.get("in_production")]
    if ready_to_produce:
        steps.append({"id": "produce", "title": f"Start production on {len(ready_to_produce)} "
                      "approved idea" + ("s" if len(ready_to_produce) != 1 else ""),
                      "detail": ready_to_produce[0]["title"], "href": "/production",
                      "label": "Open production"})
    if scripts["failed"]:
        steps.append({"id": "retry_scripts", "title": "Recover failed scripts",
                      "detail": f"{len(scripts['failed'])} waiting for a retry.",
                      "tab": "scripts", "label": "Open scripts"})
    live = any(r["status"] in LIVE_RUN for r in runs)
    recent = any(_epoch(r["created_at"]) > time.time() - 36 * 3600 for r in runs)
    daily_live = any(d["state"] in LIVE_RUN for d in daily)
    if interests and not live and not daily_live and not recent:
        steps.append({"id": "discover", "title": "Run today's discovery",
                      "detail": "Nothing was researched in the last 36 hours.",
                      "daily": True, "label": "Discover today's ideas"})
    if not steps and interests and not review:
        steps.append({"id": "research_more", "title": "Research a topic in more depth",
                      "detail": "Every recommendation is handled.", "tab": "research",
                      "label": "Open research"})
    return steps[:4]


def _worker_for(user_id: str) -> dict:
    from .worker_protocol import ONLINE_WINDOW_SECONDS

    try:
        rows = db.read(
            "SELECT name, last_seen_at, (last_seen_at > now() - make_interval(secs => %s)) "
            "FROM worker_devices WHERE user_id = %s AND status = 'paired' "
            "ORDER BY last_seen_at DESC NULLS LAST LIMIT 1",
            (ONLINE_WINDOW_SECONDS, user_id))
    except Exception:  # noqa: BLE001 - table shape differs on old servers
        return {"paired": None, "online": None, "device_name": None}
    if not rows:
        return {"paired": False, "online": False, "device_name": None}
    name, seen, online = rows[0]
    return {"paired": True, "online": bool(online), "device_name": name,
            "last_seen_at": _iso(seen)}


def build_workspace(user: dict, channel_id: str, channel_name: str | None) -> dict:
    marks = _marks_for(user["id"], channel_id)
    # round4/H: archived runs leave every active list (a live run never is).
    runs = [r for r in _channel_runs(channel_id)
            if r["id"] not in marks["archived"]["run"] or r["status"] in LIVE_RUN]
    daily = _daily_reports(channel_id)
    ideas, raw = _channel_ideas(user, channel_id)
    favorites = marks["favorite"]["idea"]
    stage_rows = {r["id"]: r for r in raw}
    for i in ideas:
        if i["id"] in favorites:
            i["favorite"] = True
    buckets = bucket_ideas(ideas)
    scripts = _script_buckets(ideas)
    worker = _worker_for(user["id"])
    incidents = _channel_incidents(channel_id, runs, buckets, daily, worker)
    interests = db.read("SELECT count(*) FILTER (WHERE status = 'active'), count(*) "
                        "FROM channel_interests WHERE channel_id = %s", (channel_id,))[0]
    investigations = group_investigations(runs, daily)
    live = [r for r in runs if r["status"] in LIVE_RUN]

    def trim(items: list[dict]) -> list[dict]:
        return items[:BUCKET_SHOWN]

    return {
        "channel_id": channel_id, "channel_name": channel_name,
        "generated_at": _iso(__import__("datetime").datetime.now(
            __import__("datetime").timezone.utc)),
        "worker": worker,
        "interests": {"active": int(interests[0] or 0), "total": int(interests[1] or 0)},
        "running": {
            "runs": [{k: v for k, v in r.items() if not k.startswith("_")} for r in live],
            "daily": next((d for d in daily if d["state"] in LIVE_RUN), None),
        },
        "investigations": investigations,
        "ideas": {"counts": {**{k: len(v) for k, v in buckets.items()},
                             "archived": _archived_count(channel_id)},
                  **{k: trim(v) for k, v in buckets.items()}},
        "scripts": {"counts": {k: len(v) for k, v in scripts.items()},
                    **{k: trim(v) for k, v in scripts.items()}},
        "incidents": incidents,
        "completed": _completions(runs, ideas, daily),
        "next": _next_steps(buckets, scripts, incidents, runs, int(interests[0] or 0), daily),
        "favorites": sorted(favorites),
        "archived": {"topic_ids": sorted(marks["archived"]["topic"]),
                     "runs": len(marks["archived"]["run"]),
                     "topics": len(marks["archived"]["topic"])},
        "journey": journey([{**i, "has_recording": bool(stage_rows.get(i["id"], {}).get("has_recording"))}
                            for i in ideas],
                           int(interests[1] or 0) - len(marks["archived"]["topic"]), favorites),
    }


@router.get("/me/ui/channels/{channel_id}/workspace")
def channel_workspace(channel_id: str, request: Request, fresh: bool = False):
    user = current_user(request)
    cid, name = _owned_channel(channel_id, user["id"])
    key = (user["id"], cid)
    if fresh:
        with _WS_LOCK:
            _WS_CACHE.pop(key, None)
    return _ws_cached(key, lambda: build_workspace(user, cid, name))


# --- channel operations: provider, queue and execution health ------------------

_REASON = {
    "circuit_open": "switched off for a while after repeated errors (circuit breaker)",
    "rate_limited": "rate limited by the provider",
    "timeout": "timed out",
    "no_credentials": "no key",
}


def provider_health(runs: list[dict]) -> list[dict]:
    """Per source, over the channel's recent runs: requests made, evidence
    returned, failures and their recorded reasons, missing credentials."""
    stats: dict[str, dict] = {}
    feeds: dict[str, set] = {}

    def row(name: str) -> dict:
        # "rss:<feed url>" and similar: one row per source family, with its feeds counted.
        family, _, member = name.partition(":")
        if member:
            feeds.setdefault(family, set()).add(member)
            name = family
        return stats.setdefault(name, {"source": name, "runs": 0, "queried": 0, "evidence": 0,
                                       "failures": 0, "last_failure": None,
                                       "missing_credentials": False, "skipped": 0,
                                       "skip_reason": None, "members": 0})

    for r in runs:
        s = r.get("sources") or {}
        for name in s.get("selected") or []:
            row(name)["runs"] += 1
        for name in s.get("queried") or []:
            row(name)["queried"] += 1
        for f in s.get("failed") or []:
            x = row(f.get("source") or "unknown")
            x["failures"] += int(f.get("count") or 1)
            if x["last_failure"] is None:
                x["last_failure"] = f.get("reason") or f.get("detail")
        for f in s.get("skipped") or []:
            x = row(f.get("source") or "unknown")
            x["skipped"] += 1
            if x["skip_reason"] is None:
                x["skip_reason"] = f.get("reason")
        for name in s.get("missing_credentials") or []:
            row(name)["missing_credentials"] = True
        ebs = r.get("_evidence_by_source") or {}
        for name, n in ebs.items():
            if isinstance(n, (int, float)):
                row(name)["evidence"] += int(n)
    out = []
    for x in stats.values():
        x["members"] = len(feeds.get(x["source"], ()))
        if x["missing_credentials"]:
            status = "missing_credentials"
        elif x["failures"] and x["failures"] >= max(1, x["queried"]):
            status = "failing"
        elif x["failures"]:
            status = "degraded"
        elif x["queried"] == 0 and x["skipped"]:
            status = "skipped"
        else:
            status = "ok"
        x["status"] = status
        out.append(x)
    order = {"missing_credentials": 0, "failing": 1, "degraded": 2, "skipped": 3, "ok": 4}
    out.sort(key=lambda x: (order[x["status"]], x["source"]))
    return out


@router.get("/me/ui/channels/{channel_id}/operations")
def channel_operations(channel_id: str, request: Request):
    import statistics

    from . import dashboard

    user = current_user(request)
    cid, _name = _owned_channel(channel_id, user["id"])
    runs = _channel_runs(cid)[:30]
    ebs_rows = dict(db.read(
        "SELECT r.id::text, r.counters->'evidence_by_source' FROM research_runs r "
        "WHERE r.id::text = ANY(%s)", ([r["id"] for r in runs],))) if runs else {}
    for r in runs:
        r["_evidence_by_source"] = _json(ebs_rows.get(r["id"]), {}) or {}
    finished = [r for r in runs if r["status"] in DONE_RUN + ("failed",)]
    durations = [(_epoch(r["finished_at"]) - _epoch(r["created_at"])) for r in finished
                 if r.get("finished_at") and r.get("created_at")]
    durations = [d for d in durations if d > 0]
    causes: dict[str, dict] = {}
    for r in runs:
        if r["status"] == "failed":
            c = dashboard.classify_failure(r["error"])
            e = causes.setdefault(c["key"], {"key": c["key"], "cause": c["cause"],
                                             "fix": c["fix"], "count": 0, "run_ids": []})
            e["count"] += 1
            e["run_ids"].append(r["id"])
    live = [r for r in runs if r["status"] in LIVE_RUN]
    try:
        queue = db.read(
            "SELECT count(*) FILTER (WHERE state = 'queued'), "
            "count(*) FILTER (WHERE state IN ('running', 'leased', 'claimed')), "
            "min(created_at) FILTER (WHERE state = 'queued') "
            "FROM jobs WHERE COALESCE(user_id::text, payload->>'user_id') = %s "
            "AND kind = ANY(%s) AND created_at > now() - interval '2 days'",
            (user["id"], list(dashboard.INFERENCE_JOB_KINDS)))[0]
        queue_info = {"queued": int(queue[0] or 0), "running": int(queue[1] or 0),
                      "oldest_queued_at": _iso(queue[2])}
    except Exception:  # noqa: BLE001 - jobs table shape differs on old servers
        queue_info = {"queued": None, "running": None, "oldest_queued_at": None}
    providers = provider_health(runs)
    diagnostics = []
    worker = _worker_for(user["id"])
    if live and worker.get("paired") is False:
        diagnostics.append({"id": "no_worker", "severity": "blocker",
                            "title": "No computer is connected",
                            "detail": "Research waits for a computer to run the AI models.",
                            "fix": {"label": "Connect your computer", "href": "/settings/devices"}})
    elif live and worker.get("paired") and not worker.get("online"):
        diagnostics.append({"id": "worker_offline", "severity": "blocker",
                            "title": f"{worker.get('device_name') or 'Your computer'} is offline",
                            "detail": f"{len(live)} run(s) cannot continue until it is back.",
                            "fix": {"label": "Check your computer", "href": "/settings/devices"}})
    settings_href = "/admin/setup" if user.get("role") == "admin" else "/settings"
    no_key = [p["source"] for p in providers if p["status"] == "missing_credentials"]
    if no_key:
        diagnostics.append({
            "id": "creds", "severity": "warning",
            "title": (f"{no_key[0]} has no working key" if len(no_key) == 1
                      else f"{len(no_key)} research sources have no working key"),
            "detail": "Research skips them until a key is added: " + ", ".join(no_key) + ".",
            "fix": {"label": "Add keys" if user.get("role") == "admin" else "Open settings",
                    "href": settings_href}})
    failing = [p for p in providers if p["status"] == "failing"]
    if failing:
        reasons = sorted({_REASON.get(p["last_failure"] or "", p["last_failure"] or "no reason recorded")
                          for p in failing})
        diagnostics.append({
            "id": "failing", "severity": "warning",
            "title": (f"{failing[0]['source']} failed on every recent request" if len(failing) == 1
                      else f"{len(failing)} sources failed on every recent request: "
                      + ", ".join(p["source"] for p in failing)),
            "detail": "Recorded reason: " + "; ".join(reasons) + ". Research continues with the "
                      "other sources; the evidence is thinner until they recover.",
            "fix": {"label": "Source settings", "href": settings_href}})
    for c in causes.values():
        diagnostics.append({"id": f"cause:{c['key']}", "severity": "warning",
                            "title": f"{c['count']} recent run{'s' if c['count'] != 1 else ''} "
                                     f"failed: {c['cause']}",
                            "detail": None, "fix": {**c["fix"], "run_ids": c["run_ids"]}})
    ok = sum(1 for r in finished if r["status"] in DONE_RUN)
    return {
        "worker": worker,
        "queue": {**queue_info, "channel_live": len(live),
                  "channel_waiting": sum(1 for r in live if r["status"] == "waiting")},
        "execution": {
            "runs": len(runs), "finished": len(finished), "succeeded": ok,
            "failed": len(finished) - ok,
            "success_rate": round(ok / len(finished), 3) if finished else None,
            "median_seconds": round(statistics.median(durations)) if durations else None,
            "causes": list(causes.values()),
        },
        "providers": providers,
        "diagnostics": diagnostics,
    }


# --- admin: what has completed -------------------------------------------------

@router.get("/admin/ui/completed", dependencies=[Depends(require_admin)])
def admin_completed(request: Request):
    """What finished in the last 24 h across every channel: research runs (with
    the ideas each saved), scripts that became ready, daily pipelines. Channel
    names only: no user identity leaves this route."""
    runs = [{
        "id": rid, "channel_id": cid, "channel_name": name, "topic": topic,
        "status": status, "ideas": int(ideas or 0), "finished_at": _iso(finished),
    } for rid, cid, name, topic, status, ideas, finished in db.read(
        "SELECT r.id::text, r.channel_id::text, cc.display_name, t.name, r.status, "
        "(SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id), r.finished_at "
        "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
        "LEFT JOIN creator_channels cc ON cc.id = r.channel_id "
        "WHERE r.status IN ('done', 'partially_completed', 'completed') "
        "AND r.finished_at > now() - interval '24 hours' "
        "ORDER BY r.finished_at DESC LIMIT 12")]
    counts = db.read(
        "SELECT (SELECT count(*) FROM research_runs WHERE status IN "
        " ('done', 'partially_completed', 'completed') AND finished_at > now() - interval '24 hours'), "
        "(SELECT count(*) FROM video_ideas WHERE created_at > now() - interval '24 hours' "
        " AND status <> 'archived'), "
        "(SELECT count(*) FROM video_ideas WHERE lower(COALESCE(to_jsonb(video_ideas)->>'script_state', '')) "
        " = 'ready' AND COALESCE((to_jsonb(video_ideas)->>'script_updated_at')::timestamptz, updated_at) "
        " > now() - interval '24 hours')")[0]
    try:
        daily_done = int(db.read(
            "SELECT count(*) FROM channel_daily_reports WHERE state = 'done' "
            "AND finished_at > now() - interval '24 hours'")[0][0] or 0)
    except Exception:  # noqa: BLE001 - before migration 0070
        daily_done = None
    return {"runs": runs, "counts": {"runs": int(counts[0] or 0), "ideas": int(counts[1] or 0),
                                     "scripts": int(counts[2] or 0), "daily": daily_done}}


# --- round4/H: marks (archive / favorite), history and the creator journey -----
#
# Archive hides an idea, research run or topic from the active views; History
# lists it with Restore. Nothing is deleted: ideas keep their evidence and
# feedback, runs their results, topics their research. Ideas use the idea's own
# status (PATCH /ideas/{id}: archived <-> candidate) so research keeps reading
# archived concepts for duplicate detection; runs and topics carry a ui_marks
# row. A topic is also paused while archived so daily discovery skips it.

MARK_KINDS = ("idea", "run", "topic")
MAX_MARK_IDS = 100

# The creator journey: Choose topic -> review ideas -> select a favorite ->
# script -> recording -> footage -> edit -> publish and learn.
JOURNEY = (
    ("topic", "Topic chosen"),
    ("ideas", "Ideas ready"),
    ("favorite", "Favorite selected"),
    ("script", "Script ready"),
    ("recording", "Recording"),
    ("footage", "Footage in"),
    ("edit", "Edited"),
    ("published", "Published"),
)
_RECORDING = ("assigned", "preparing", "ready_to_record")
_FOOTAGE = ("recorded",)
_EDIT = ("editing", "review_required", "changes_requested", "ready_to_publish")
_PUBLISHED = ("published", "learning")


def _marks_for(user_id: str, channel_id: str) -> dict[str, dict[str, set]]:
    """{mark: {kind: {ref_id}}}; empty before migration 0102."""
    out: dict[str, dict[str, set]] = {"archived": {k: set() for k in MARK_KINDS},
                                      "favorite": {k: set() for k in MARK_KINDS}}
    try:
        rows = db.read("SELECT kind, ref_id::text, mark FROM ui_marks "
                       "WHERE user_id = %s AND channel_id = %s", (user_id, channel_id))
    except Exception:  # noqa: BLE001 - before migration 0102
        return out
    for kind, ref, mark in rows:
        if mark in out and kind in MARK_KINDS:
            out[mark][kind].add(ref)
    return out


def _stage_of(idea: dict) -> int:
    """The last journey step this idea has reached (index into JOURNEY)."""
    prod = idea.get("production_status") or "idea"
    if prod in _PUBLISHED:
        return 7
    if prod in _EDIT:
        return 6
    if prod in _FOOTAGE or idea.get("has_recording"):
        return 5
    if prod in _RECORDING:
        return 4
    chosen = bool(idea.get("favorite")) or idea.get("status") == "approved"
    if chosen and idea.get("script_state") == "ready":
        return 3
    if chosen:
        return 2
    return 1


def journey(ideas: list[dict], topics: int, favorites: set[str]) -> dict:
    """The channel's place on the creator journey and its one next action.

    ``ideas`` are the channel's idea summaries (archived and rejected ones are
    ignored). The focus is the idea furthest along, a favorite first; each step
    is read from stored state (status, script state, production status,
    recordings), never assumed. ``next`` names the first step not reached.
    """
    live = [dict(i, favorite=i["id"] in favorites) for i in ideas
            if i.get("status") not in ("rejected", "archived")]
    focus = None
    reached = 1 if topics else 0  # number of steps reached
    if live:
        focus = max(live, key=lambda i: (_stage_of(i), bool(i.get("favorite")),
                                         bool(i.get("recommended")), i.get("score") or 0))
        reached = max(_stage_of(focus) + 1, 2)
    steps = [{"id": sid, "label": label, "done": n < reached, "current": n == reached}
             for n, (sid, label) in enumerate(JOURNEY)]
    title = (focus or {}).get("title") or "this idea"
    fid = (focus or {}).get("id")
    nxt = {
        0: ("Choose a topic", "Pick what this channel makes videos about.", None, "topics"),
        1: ("Get today's ideas", "Research a topic to get 4–5 video ideas.", None, "topics"),
        2: ("Pick your favorite idea", "Read the ideas and choose the one to make.", None, "ideas"),
        3: ("Get the script ready", f"“{title}” needs its script.",
            fid and f"/research/ideas/{fid}", "scripts"),
        4: ("Prepare the recording", f"Read the scenes of “{title}” and set up.", None, "recording"),
        5: ("Import your footage", f"Add the takes you recorded for “{title}”.", None, "editing"),
        6: ("Edit and export", f"Cut “{title}” and export it.", None, "editing"),
        7: ("Publish and learn", f"Publish “{title}” and record how it did.", None, "publishing"),
    }
    if reached >= len(JOURNEY):
        action = {"title": "Start the next video", "detail": "This one is published. Pick a new idea.",
                  "href": None, "view": "ideas"}
    else:
        t, d, h, v = nxt[reached]
        action = {"title": t, "detail": d, "href": h, "view": v}
    return {"steps": steps, "reached": reached,
            "stage": JOURNEY[min(reached, len(JOURNEY) - 1)][0],
            "complete": reached >= len(JOURNEY),
            "focus": {"id": fid, "title": focus.get("title"),
                      "favorite": bool(focus.get("favorite"))} if focus else None,
            "next": action}


def _drop_ws_cache(user_id: str, channel_id: str) -> None:
    with _WS_LOCK:
        _WS_CACHE.pop((user_id, channel_id), None)


def _ids(raw) -> list[str]:
    from fastapi import HTTPException

    if not isinstance(raw, list) or not raw:
        raise HTTPException(422, "ids must be a non-empty list")
    if len(raw) > MAX_MARK_IDS:
        raise HTTPException(422, f"at most {MAX_MARK_IDS} ids at a time")
    out = []
    for value in raw:
        try:
            out.append(str(uuid.UUID(str(value))))
        except ValueError:
            raise HTTPException(422, "ids must be uuids")
    return list(dict.fromkeys(out))


def _record_signal(user_id: str, channel_id: str, idea_id: str, signal: str) -> None:
    """Learning signal (contract 2, owner F); a no-op until creative_memory exists."""
    try:
        from . import creative_memory  # type: ignore[attr-defined]

        creative_memory.record_signal(user_id, channel_id, idea_id, signal)
    except Exception:  # noqa: BLE001 - ImportError before F merges; never blocks the action
        pass


def _set_mark(cur, user_id, channel_id, kind, ref, mark, prior=None) -> None:
    cur.execute(
        "INSERT INTO ui_marks (user_id, channel_id, kind, ref_id, mark, prior_status) "
        "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (user_id, kind, ref_id, mark) "
        "DO UPDATE SET created_at = now()",
        (user_id, channel_id, kind, ref, mark, prior))


@router.post("/me/ui/channels/{channel_id}/archive")
def archive_items(channel_id: str, request: Request, payload: dict):
    """Archive (or with ``restore: true`` bring back) ideas, runs or topics.

    Body: ``{kind: idea|run|topic, ids: [uuid, ...] (≤ 100), restore?: bool}``.
    Returns ``{kind, restore, done: [ids], skipped: [{id, reason}]}``. Ideas go
    through the idea's own update route, so every gate and audit entry of
    PATCH /ideas applies; a research run still in flight cannot be archived.
    """
    from fastapi import HTTPException

    user = current_user(request)
    cid, _name = _owned_channel(channel_id, user["id"])
    kind = payload.get("kind")
    if kind not in MARK_KINDS:
        raise HTTPException(422, "kind must be idea, run or topic")
    ids = _ids(payload.get("ids"))
    restore = bool(payload.get("restore"))
    done: list[str] = []
    skipped: list[dict] = []

    if kind == "idea":
        from . import ideas as ideas_mod

        owned = dict(db.read(
            "SELECT id::text, status FROM video_ideas WHERE channel_id = %s AND id::text = ANY(%s)",
            (cid, ids)))
        for iid in ids:
            if iid not in owned:
                skipped.append({"id": iid, "reason": "not an idea of this channel"})
                continue
            if restore and owned[iid] != "archived":
                skipped.append({"id": iid, "reason": "not archived"})
                continue
            if not restore and owned[iid] == "archived":
                done.append(iid)
                continue
            try:
                ideas_mod.patch_idea(iid, request, {"status": "candidate" if restore else "archived"})
            except HTTPException as exc:
                skipped.append({"id": iid, "reason": str(exc.detail)})
                continue
            done.append(iid)
            if not restore:
                _record_signal(user["id"], cid, iid, "archived")
        if done:
            try:
                with db.session() as conn, conn.cursor() as cur:
                    for iid in done:
                        if restore:
                            cur.execute("DELETE FROM ui_marks WHERE user_id = %s AND kind = 'idea' "
                                        "AND ref_id = %s AND mark = 'archived'", (user["id"], iid))
                        else:
                            _set_mark(cur, user["id"], cid, "idea", iid, "archived", owned[iid])
                            cur.execute("DELETE FROM ui_marks WHERE user_id = %s AND kind = 'idea' "
                                        "AND ref_id = %s AND mark = 'favorite'", (user["id"], iid))
            except Exception:  # noqa: BLE001 - before migration 0102 the status is enough
                pass
    else:
        table = "research_runs" if kind == "run" else "channel_interests"
        owned = dict(db.read(f"SELECT id::text, status FROM {table} "
                             "WHERE channel_id = %s AND id::text = ANY(%s)", (cid, ids)))
        try:
            prior = dict(db.read(
                "SELECT ref_id::text, prior_status FROM ui_marks WHERE user_id = %s "
                "AND kind = %s AND mark = 'archived' AND ref_id::text = ANY(%s)",
                (user["id"], kind, ids)))
        except Exception:  # noqa: BLE001
            raise HTTPException(503, "archive needs migration 0102")
        with db.session() as conn, conn.cursor() as cur:
            for rid in ids:
                if rid not in owned:
                    skipped.append({"id": rid, "reason": f"not a {kind} of this channel"})
                    continue
                if restore:
                    if rid not in prior:
                        skipped.append({"id": rid, "reason": "not archived"})
                        continue
                    cur.execute("DELETE FROM ui_marks WHERE user_id = %s AND kind = %s "
                                "AND ref_id = %s AND mark = 'archived'", (user["id"], kind, rid))
                    if kind == "topic" and prior.get(rid) in ("active", "paused"):
                        cur.execute("UPDATE channel_interests SET status = %s, updated_at = now() "
                                    "WHERE id = %s AND channel_id = %s", (prior[rid], rid, cid))
                    done.append(rid)
                    continue
                if kind == "run" and owned[rid] in LIVE_RUN:
                    skipped.append({"id": rid, "reason": "still running — stop it first"})
                    continue
                _set_mark(cur, user["id"], cid, kind, rid, "archived",
                          prior.get(rid) or owned[rid])
                if kind == "topic":
                    cur.execute("UPDATE channel_interests SET status = 'paused', updated_at = now() "
                                "WHERE id = %s AND channel_id = %s", (rid, cid))
                done.append(rid)
    if done:
        from .users import audit

        audit(user["id"], f"ui.{kind}.{'restore' if restore else 'archive'}", "creator_channel",
              cid, {"count": len(done)})
    _drop_ws_cache(user["id"], cid)
    return {"kind": kind, "restore": restore, "done": done, "skipped": skipped}


@router.post("/me/ui/channels/{channel_id}/favorite")
def favorite_idea(channel_id: str, request: Request, payload: dict):
    """Pick (``on: true``) or unpick the channel's favorite idea.

    One favorite per channel: a new pick replaces the previous one. It is the
    journey's "favorite selected" step and a ``liked`` learning signal.
    """
    from fastapi import HTTPException

    user = current_user(request)
    cid, _name = _owned_channel(channel_id, user["id"])
    iid = _ids([payload.get("idea_id")])[0]
    on = payload.get("on", True) is not False
    rows = db.read("SELECT status FROM video_ideas WHERE id = %s AND channel_id = %s", (iid, cid))
    if not rows:
        raise HTTPException(404, "idea not found")
    if on and rows[0][0] in ("archived", "rejected"):
        raise HTTPException(409, "restore the idea before picking it")
    try:
        with db.session() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM ui_marks WHERE user_id = %s AND channel_id = %s "
                        "AND kind = 'idea' AND mark = 'favorite'", (user["id"], cid))
            if on:
                _set_mark(cur, user["id"], cid, "idea", iid, "favorite")
    except Exception:  # noqa: BLE001
        raise HTTPException(503, "favorites need migration 0102")
    if on:
        _record_signal(user["id"], cid, iid, "liked")
    _drop_ws_cache(user["id"], cid)
    return {"idea_id": iid, "favorite": on}


@router.get("/me/ui/channels/{channel_id}/history")
def channel_history(channel_id: str, request: Request):
    """Archived ideas, runs and topics (restorable), and research failures
    older than the 72 h the workspace shows. Read-only."""
    user = current_user(request)
    cid, _name = _owned_channel(channel_id, user["id"])
    archived_at: dict[tuple, str] = {}
    try:
        for kind, ref, at in db.read(
                "SELECT kind, ref_id::text, created_at FROM ui_marks WHERE user_id = %s "
                "AND channel_id = %s AND mark = 'archived'", (user["id"], cid)):
            archived_at[(kind, ref)] = _iso(at)
    except Exception:  # noqa: BLE001 - before migration 0102
        pass
    ideas = [{"id": rid, "title": title or "Untitled idea",
              "archived_at": archived_at.get(("idea", rid)) or _iso(updated)}
             for rid, title, updated in db.read(
                 "SELECT id::text, title, updated_at FROM video_ideas WHERE channel_id = %s "
                 "AND status = 'archived' ORDER BY updated_at DESC LIMIT 200", (cid,))]
    run_ids = [ref for (kind, ref) in archived_at if kind == "run"]
    topic_ids = [ref for (kind, ref) in archived_at if kind == "topic"]
    runs = []
    if run_ids:
        runs = [{"id": rid, "label": label or topic or "Channel research", "status": status,
                 "created_at": _iso(created), "error": error, "ideas": int(n or 0),
                 "archived_at": archived_at.get(("run", rid))}
                for rid, label, topic, status, created, error, n in db.read(
                    "SELECT r.id::text, ci.label, t.name, r.status, r.created_at, left(r.error, 200), "
                    "(SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id) "
                    "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
                    "LEFT JOIN channel_interests ci ON ci.id::text = to_jsonb(r)->>'interest_id' "
                    "WHERE r.channel_id = %s AND r.id::text = ANY(%s) ORDER BY r.created_at DESC",
                    (cid, run_ids))]
    topics = []
    if topic_ids:
        topics = [{"id": rid, "label": label, "archived_at": archived_at.get(("topic", rid))}
                  for rid, label in db.read(
                      "SELECT id::text, label FROM channel_interests WHERE channel_id = %s "
                      "AND id::text = ANY(%s) ORDER BY label", (cid, topic_ids))]
    failures = [{"id": rid, "label": label or topic or "Channel research",
                 "created_at": _iso(created), "error": error,
                 "archived": ("run", rid) in archived_at}
                for rid, label, topic, created, error in db.read(
                    "SELECT r.id::text, ci.label, t.name, r.created_at, left(r.error, 300) "
                    "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
                    "LEFT JOIN channel_interests ci ON ci.id::text = to_jsonb(r)->>'interest_id' "
                    "WHERE r.channel_id = %s AND r.status = 'failed' "
                    "AND r.created_at <= now() - interval '72 hours' "
                    "ORDER BY r.created_at DESC LIMIT 50", (cid,))]
    return {"ideas": ideas, "runs": runs, "topics": topics, "old_failures": failures}
