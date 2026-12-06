"""Admin operations: organization health in one round trip.

``GET /admin/operations`` answers "is everything working, and what needs me?"
for the admin dashboard: integrations, local workers, the job queue with
stuck/expired detection, research runs that are live or failed, provider
budgets and the failures worth acting on.

Every number is read from the database (one statement) or from the same
in-process status the rest of the product already reports. Nothing is
estimated. Every action listed for a row points at an endpoint that already
exists and that the caller is allowed to use; a row with no safe action has
none.
"""
from __future__ import annotations

import datetime
import json

from fastapi import APIRouter, Depends, Request

from . import db
from .users import current_user, require_admin

router = APIRouter(dependencies=[Depends(require_admin)])

# A queued job that could have started this long ago and has not is "waiting
# too long" (shown, never auto-acted on).
STUCK_QUEUED_SECONDS = 15 * 60
# A running job whose heartbeat/update is this old is "silent".
SILENT_RUNNING_SECONDS = 10 * 60
FAILED_WINDOW_HOURS = 24
RUN_PROBLEM_DAYS = 7
# The same kinds the owner-scoped cancel route accepts.
INFERENCE_JOB_KINDS = ("TEXT_INFERENCE", "CREATIVE_INFERENCE")
RESUMABLE_RUN = ("paused", "failed", "interrupted", "budget_exhausted")
CANCELLABLE_RUN = ("running", "waiting")


def _online_window() -> int:
    try:
        from .worker_protocol import ONLINE_WINDOW_SECONDS

        return int(ONLINE_WINDOW_SECONDS)
    except Exception:  # pragma: no cover - defensive; the module always exists
        return 45


_SQL = """
WITH dev AS MATERIALIZED (
  SELECT d.id, d.name, d.status, d.user_id, d.capabilities, d.last_seen_at,
         d.runtime, d.runtime_at, d.shared,
         COALESCE(u.display_name, u.email) AS owner,
         (d.status = 'paired' AND d.last_seen_at IS NOT NULL
          AND d.last_seen_at > now() - make_interval(secs => %(online)s)) AS online
  FROM worker_devices d LEFT JOIN users u ON u.id = d.user_id
  WHERE d.status <> 'revoked'
),
q AS MATERIALIZED (
  SELECT j.id, j.kind, j.state, j.stage, left(j.error, 300) AS error, j.attempts,
         j.capability, j.created_at, j.updated_at, j.available_at,
         j.lease_expires_at, j.heartbeat_at, j.worker_device_id,
         COALESCE(j.user_id::text, j.payload->>'user_id') AS owner_id,
         j.payload->>'run_id' AS run_id
  FROM jobs j
  WHERE j.state IN ('queued', 'running')
     OR (j.state = 'failed'
         AND j.updated_at > now() - make_interval(hours => %(failed_hours)s))
  ORDER BY (j.state = 'failed'), j.updated_at DESC
  LIMIT 60
)
SELECT now(),
 (SELECT json_object_agg(state, n) FROM
    (SELECT state, count(*) AS n FROM jobs GROUP BY state) s) AS job_counts,
 (SELECT count(*) FROM jobs WHERE state = 'failed'
    AND updated_at > now() - make_interval(hours => %(failed_hours)s)) AS failed_recent,
 (SELECT COALESCE(json_agg(x ORDER BY x.online DESC, x.last_seen_at DESC NULLS LAST), '[]')
  FROM (
    SELECT dev.id, dev.name, dev.status, dev.owner, dev.capabilities,
           dev.last_seen_at, dev.online, dev.shared,
           CASE WHEN dev.online AND dev.runtime_at IS NOT NULL
                AND dev.runtime_at > now() - make_interval(secs => %(online)s)
                THEN dev.runtime END AS runtime,
           (SELECT json_build_object('id', j.id, 'kind', j.kind, 'stage', j.stage,
                                     'since', j.updated_at)
              FROM jobs j WHERE j.worker_device_id = dev.id AND j.state = 'running'
              ORDER BY j.updated_at DESC LIMIT 1) AS job
    FROM dev LIMIT 50) x) AS devices,
 (SELECT COALESCE(json_agg(x), '[]') FROM (
    SELECT q.id, q.kind, q.state, q.stage, q.error, q.attempts, q.capability,
           q.created_at, q.updated_at, q.lease_expires_at, q.heartbeat_at,
           q.owner_id, q.run_id, COALESCE(ou.display_name, ou.email) AS owner,
           dv.name AS device,
           (q.state = 'running' AND q.lease_expires_at IS NOT NULL
            AND q.lease_expires_at < now()) AS lease_expired,
           (q.state = 'running'
            AND COALESCE(q.heartbeat_at, q.updated_at)
                < now() - make_interval(secs => %(silent)s)) AS silent,
           (q.state = 'queued' AND q.available_at <= now()
            AND q.created_at < now() - make_interval(secs => %(stuck)s)) AS waiting_long,
           (q.state = 'queued' AND q.capability IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM dev WHERE dev.online
                            AND dev.capabilities ? q.capability)) AS no_worker
    FROM q
    LEFT JOIN users ou ON ou.id::text = q.owner_id
    LEFT JOIN worker_devices dv ON dv.id = q.worker_device_id) x) AS queue,
 (SELECT COALESCE(json_agg(x ORDER BY x.active DESC, x.created_at DESC), '[]') FROM (
    SELECT r.id, r.status, r.stage, left(r.detail, 200) AS detail,
           left(r.error, 300) AS error, r.mode, r.created_at, r.finished_at,
           r.channel_id, cc.display_name AS channel,
           pu.id AS owner_id, COALESCE(pu.display_name, pu.email) AS owner,
           (r.status IN ('running', 'waiting', 'paused')) AS active,
           rj.state AS job_state,
           (rj.state = 'running' AND rj.lease_expires_at IS NOT NULL
            AND rj.lease_expires_at < now()) AS lease_expired,
           (SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id) AS ideas
    FROM research_runs r
    LEFT JOIN creator_channels cc ON cc.id = r.channel_id
    LEFT JOIN creator_profiles cp ON cp.id = cc.profile_id
    LEFT JOIN users pu ON pu.id = cp.user_id
    LEFT JOIN jobs rj ON rj.id = r.job_id
    WHERE r.status IN ('running', 'waiting', 'paused')
       OR (r.status IN ('failed', 'interrupted', 'budget_exhausted')
           AND r.created_at > now() - make_interval(days => %(run_days)s))
    ORDER BY r.created_at DESC LIMIT 25) x) AS runs,
 (SELECT COALESCE(json_agg(x ORDER BY x.provider), '[]') FROM (
    SELECT provider,
           COALESCE(SUM(requests) FILTER (WHERE day = current_date), 0) AS requests_today,
           COALESCE(SUM(units) FILTER (WHERE day = current_date), 0) AS units_today,
           COALESCE(SUM(requests), 0) AS requests_7d,
           COALESCE(SUM(units), 0) AS units_7d
    FROM provider_usage WHERE day > current_date - 7 GROUP BY provider) x) AS usage,
 (SELECT row_to_json(s) FROM (
    SELECT enabled, daily_budget, per_run_budget FROM socialcrawl_settings
    WHERE id = 1) s) AS sc_settings,
 (SELECT row_to_json(t) FROM (
    SELECT credits_used, requests FROM socialcrawl_daily
    WHERE day = current_date) t) AS sc_today,
 (SELECT row_to_json(b) FROM (
    SELECT credits_remaining, created_at FROM socialcrawl_requests
    WHERE credits_remaining IS NOT NULL ORDER BY created_at DESC LIMIT 1) b) AS sc_balance,
 (SELECT count(*) FROM socialcrawl_requests
    WHERE created_at > now() - interval '24 hours'
      AND (status NOT IN ('ok', 'reserved') OR error IS NOT NULL)) AS sc_failed
"""


def _json(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return None
    return v


def _iso(v) -> str | None:
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


def _device(d: dict) -> dict:
    runtime = d.get("runtime") if isinstance(d.get("runtime"), dict) else None
    ollama = (runtime or {}).get("ollama") or {}
    models = [m.get("name") for m in ollama.get("models") or []
              if isinstance(m, dict) and m.get("name")
              and not str(m.get("name")).endswith(":cloud")]
    loaded = [m.get("name") for m in ollama.get("loaded") or []
              if isinstance(m, dict) and m.get("name")]
    rt_job = (runtime or {}).get("job") if runtime else None
    db_job = d.get("job") if isinstance(d.get("job"), dict) else None
    memory = (runtime or {}).get("memory") or None
    client = (runtime or {}).get("client") or {}
    gib = 1024 ** 3
    current = None
    if db_job or rt_job:
        current = {
            "id": (db_job or {}).get("id") or (rt_job or {}).get("id"),
            "kind": (db_job or {}).get("kind") or (rt_job or {}).get("kind"),
            "stage": (db_job or {}).get("stage") or (rt_job or {}).get("stage"),
            "model": (rt_job or {}).get("model"),
            "since": (db_job or {}).get("since"),
        }
    return {
        "id": str(d.get("id")),
        "name": d.get("name"),
        "owner": d.get("owner"),
        "status": ("online" if d.get("online")
                   else "pending" if d.get("status") == "pending" else "offline"),
        "last_seen_at": d.get("last_seen_at"),
        "capabilities": list(d.get("capabilities") or []),
        "shared": bool(d.get("shared")),
        # Only what the device itself reported on its last fresh heartbeat.
        "models": models,
        "loaded": loaded,
        "default_model": client.get("default_model"),
        "client_version": client.get("version"),
        "client_commit": client.get("commit"),
        "ollama_reachable": ollama.get("reachable") if runtime else None,
        "memory": ({"used_gb": round(memory["used_bytes"] / gib, 1),
                    "total_gb": round(memory["total_bytes"] / gib, 1)}
                   if isinstance(memory, dict) and memory.get("total_bytes") else None),
        "job": current,
    }


def _job(j: dict, admin_id: str) -> dict:
    state = j.get("state")
    error = j.get("error") or ""
    cancelled = "cancel" in error.lower()
    flags = [name for name in ("lease_expired", "silent", "waiting_long", "no_worker")
             if j.get(name)]
    actions = []
    # Owner-scoped cancel only exists for the caller's own inference jobs.
    if (state in ("queued", "running") and j.get("owner_id") == admin_id
            and j.get("kind") in INFERENCE_JOB_KINDS):
        actions.append({"id": "cancel", "label": "Cancel", "method": "POST",
                        "path": f"/dashboard/jobs/{j['id']}/cancel"})
    # Requeue: a failed job (not one a person cancelled), or a running job
    # whose lease has already expired (its worker is gone).
    if (state == "failed" and not cancelled) or (state == "running" and j.get("lease_expired")):
        actions.append({"id": "requeue", "label": "Requeue", "method": "POST",
                        "path": f"/admin/jobs/{j['id']}/retry"})
    return {
        "id": str(j.get("id")),
        "kind": j.get("kind"),
        "state": state,
        "stage": j.get("stage"),
        "error": j.get("error"),
        "attempts": j.get("attempts"),
        "capability": j.get("capability"),
        "owner": j.get("owner"),
        "mine": j.get("owner_id") == admin_id,
        "device": j.get("device"),
        "run_id": j.get("run_id"),
        "created_at": j.get("created_at"),
        "updated_at": j.get("updated_at"),
        "lease_expires_at": j.get("lease_expires_at"),
        "heartbeat_at": j.get("heartbeat_at"),
        "flags": flags,
        "actions": actions,
    }


def _run(r: dict, admin_id: str) -> dict:
    status = r.get("status")
    mine = r.get("owner_id") is not None and str(r.get("owner_id")) == admin_id
    actions = []
    if status in CANCELLABLE_RUN:
        actions.append({"id": "cancel", "label": "Cancel", "method": "POST",
                        "path": f"/admin/research-runs/{r['id']}/cancel"})
    # Resume re-queues the run under the caller's identity (its local AI jobs
    # go to the caller's computer), so it is offered on the admin's own runs.
    if status in RESUMABLE_RUN and mine:
        actions.append({"id": "resume", "label": "Resume" if status == "paused" else "Retry",
                        "method": "POST",
                        "path": f"/me/research-runs/{r['id']}/resume"})
    flags = ["lease_expired"] if r.get("lease_expired") else []
    return {
        "id": str(r.get("id")),
        "status": status,
        "stage": r.get("stage"),
        "detail": r.get("detail"),
        "error": r.get("error"),
        "mode": r.get("mode"),
        "channel_id": str(r["channel_id"]) if r.get("channel_id") else None,
        "channel": r.get("channel"),
        "owner": r.get("owner"),
        "mine": mine,
        "active": bool(r.get("active")),
        "ideas": int(r.get("ideas") or 0),
        "job_state": r.get("job_state"),
        "created_at": r.get("created_at"),
        "finished_at": r.get("finished_at"),
        "href": f"/channels/{r['channel_id']}" if r.get("channel_id") else None,
        "flags": flags,
        "actions": actions,
    }


def _integrations() -> dict:
    """Key status (names and test results only, never a value) and the
    research sources as research itself sees them."""
    out: dict = {"keys": [], "sources": [], "providers": [], "errors": []}
    try:
        from . import keys

        status = keys.status_list()
        out["keys"] = [
            {k: i.get(k) for k in ("name", "label", "group", "configured", "status",
                                    "status_detail", "tested_at")}
            for i in status.get("integrations") or []
        ]
        out["research_sources_configured"] = bool(status.get("research_sources_configured"))
    except Exception as exc:  # report, never hide
        out["errors"].append(f"keys: {type(exc).__name__}")
    try:
        from . import connectors

        out["sources"] = connectors.source_status()
        out["providers"] = connectors.health()
    except Exception as exc:
        out["errors"].append(f"sources: {type(exc).__name__}")
    return out


def _daily_caps() -> dict:
    caps: dict = {}
    try:
        from . import web_research

        for provider in ("tavily", "exa", "firecrawl"):
            caps[provider] = web_research.daily_cap(provider)
    except Exception:
        pass
    return caps


def build(admin_id: str) -> dict:
    params = {
        "online": _online_window(),
        "failed_hours": FAILED_WINDOW_HOURS,
        "silent": SILENT_RUNNING_SECONDS,
        "stuck": STUCK_QUEUED_SECONDS,
        "run_days": RUN_PROBLEM_DAYS,
    }
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(_SQL, params)
            row = cur.fetchone()
    (now, job_counts, failed_recent, devices, queue, runs, usage,
     sc_settings, sc_today, sc_balance, sc_failed) = row

    job_counts = _json(job_counts) or {}
    devices = [_device(d) for d in _json(devices) or []]
    jobs = [_job(j, admin_id) for j in _json(queue) or []]
    run_rows = [_run(r, admin_id) for r in _json(runs) or []]
    caps = _daily_caps()
    usage_rows = []
    for u in _json(usage) or []:
        cap = caps.get(u.get("provider"))
        usage_rows.append({**u, "daily_cap": cap})
    sc_settings = _json(sc_settings) or None
    sc_today = _json(sc_today) or {"credits_used": 0, "requests": 0}
    sc_balance = _json(sc_balance) or None
    sc_failed = int(sc_failed or 0)

    stuck = [j for j in jobs if j["flags"]]
    failed_jobs = [j for j in jobs if j["state"] == "failed"]
    online = [d for d in devices if d["status"] == "online"]
    active_runs = [r for r in run_rows if r["active"]]
    failed_runs = [r for r in run_rows if not r["active"]]
    integrations = _integrations()

    # The short list of things an admin should act on, most severe first.
    issues: list[dict] = []
    if not online:
        issues.append({
            "id": "no-worker", "severity": "blocker",
            "title": "No local worker is online",
            "detail": "Research and scripts that need local AI wait until a computer is connected.",
            "href": "/admin/local-workers",
        })
    no_worker = [j for j in jobs if "no_worker" in j["flags"]]
    if no_worker and online:
        caps_needed = sorted({j["capability"] for j in no_worker if j["capability"]})
        issues.append({
            "id": "no-capable-worker", "severity": "warning",
            "title": f"{len(no_worker)} queued job{'s' if len(no_worker) != 1 else ''} "
                     "with no online worker that can run them",
            "detail": "Needs: " + ", ".join(caps_needed) if caps_needed else None,
            "href": "/admin/local-workers",
        })
    expired = [j for j in jobs if "lease_expired" in j["flags"]]
    if expired:
        issues.append({
            "id": "lease-expired", "severity": "warning",
            "title": f"{len(expired)} running job{'s' if len(expired) != 1 else ''} "
                     "lost their worker (lease expired)",
            "detail": "Requeue them, or wait for the worker to reconnect.",
            "href": None,
        })
    for k in integrations.get("keys") or []:
        if k.get("configured") and k.get("status") in ("invalid", "unreachable"):
            issues.append({
                "id": f"key:{k['name']}", "severity": "blocker" if k["status"] == "invalid" else "warning",
                "title": f"{k.get('label') or k['name']} key is {k['status']}",
                "detail": k.get("status_detail"),
                "href": "/admin/setup",
            })
    if sc_settings and sc_settings.get("enabled"):
        budget = int(sc_settings.get("daily_budget") or 0)
        used = int(sc_today.get("credits_used") or 0)
        if budget and used >= budget:
            issues.append({
                "id": "socialcrawl-budget", "severity": "warning",
                "title": "SocialCrawl daily credit budget is spent",
                "detail": f"{used} of {budget} credits used today.",
                "href": "/admin/setup",
            })
    for u in usage_rows:
        cap = u.get("daily_cap")
        if cap and int(u.get("units_today") or 0) >= cap:
            issues.append({
                "id": f"usage:{u['provider']}", "severity": "warning",
                "title": f"{u['provider']} daily cap reached",
                "detail": f"{u['units_today']} of {cap} units used today.",
                "href": None,
            })
    if sc_failed > 0:
        issues.append({
            "id": "socialcrawl-failed", "severity": "warning",
            "title": f"{sc_failed} SocialCrawl request{'s' if sc_failed != 1 else ''} failed in 24 h",
            "detail": None, "href": "/admin/setup",
        })
    if failed_runs:
        # One issue per cause (repeated failures are one incident with its fix),
        # not one line for every stopped run.
        from .dashboard import classify_failure

        by_cause: dict[str, dict] = {}
        for r in failed_runs:
            c = classify_failure(r.get("error")) if r.get("status") == "failed" else {
                "key": "stopped", "cause": "Stopped before finishing (cancelled, interrupted "
                "or out of budget).", "fix": {"label": "Resume", "href": None}}
            g = by_cause.setdefault(c["key"], {**c, "runs": []})
            g["runs"].append(r)
        for key, g in by_cause.items():
            n = len(g["runs"])
            channels = sorted({r.get("channel") or "no channel" for r in g["runs"]})
            issues.append({
                "id": f"failed-runs:{key}", "severity": "warning",
                "title": f"{n} research run{'s' if n != 1 else ''} "
                         f"{'stopped' if key == 'stopped' else 'failed'} in the last "
                         f"{RUN_PROBLEM_DAYS} days: {g['cause'].rstrip('.')}",
                "detail": (f"Channels: {', '.join(channels[:4])}"
                           + (f" +{len(channels) - 4}" if len(channels) > 4 else "")
                           + (f". Fix: {g['fix']['label']}." if g["fix"].get("label") else "")),
                "href": g["fix"].get("href"),
                "cause": key, "count": n,
            })

    return {
        "generated_at": _iso(now),
        "thresholds": {
            "stuck_queued_seconds": STUCK_QUEUED_SECONDS,
            "silent_running_seconds": SILENT_RUNNING_SECONDS,
            "failed_window_hours": FAILED_WINDOW_HOURS,
            "online_window_seconds": params["online"],
        },
        "issues": issues,
        "integrations": integrations,
        "workers": {"devices": devices, "online": len(online), "total": len(devices)},
        "jobs": {
            "counts": job_counts,
            "queued": int(job_counts.get("queued", 0)),
            "running": int(job_counts.get("running", 0)),
            "failed_recent": int(failed_recent or 0),
            "stuck": len(stuck),
            "items": jobs,
        },
        "research": {"active": active_runs, "failed": failed_runs},
        "budgets": {
            "providers": usage_rows,
            "socialcrawl": {
                "settings": sc_settings,
                "today": sc_today,
                "balance": sc_balance,
                "failed_24h": sc_failed,
            },
        },
    }


@router.get("/admin/operations")
def operations(request: Request):
    """Organization health for the admin dashboard. Never cached: it is the
    view an admin uses to decide whether to act."""
    user = current_user(request)
    return build(str(user["id"]))
