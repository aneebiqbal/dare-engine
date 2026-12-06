"""Admin command center: the platform's measured output and its channels.

``GET /admin/command`` answers the questions ``/admin/operations`` does not:
who is using the platform, what the Brain produced, how often research
succeeds, how long a first idea takes and why runs fail. ``GET
/admin/command/channels`` lists every channel with its owner, persona and
strategy versions, research readiness and pipeline counts.

Read-only. Every number is counted from the database in one statement; a rate
or a duration with nothing behind it is ``null``, never zero or a guess. No
persona, strategy, script or idea text leaves through these routes: only
names, versions, states and counts.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from . import db
from .dashboard import _HAS_SCRIPT
from .users import require_admin

router = APIRouter(dependencies=[Depends(require_admin)])

WINDOW_DAYS = 7
TERMINAL_OK = ("done",)
TERMINAL_BAD = ("failed", "interrupted", "budget_exhausted")

_SQL = """
WITH runs AS MATERIALIZED (
  SELECT r.id, r.status, r.created_at, r.finished_at, r.resumed_from, r.error,
         (SELECT min(vi.created_at) FROM video_ideas vi WHERE vi.run_id = r.id) AS first_idea_at
  FROM research_runs r
  WHERE r.channel_id IS NOT NULL
    AND r.created_at > now() - make_interval(days => %(days)s)
)
SELECT
 (SELECT json_build_object(
    'total', count(*),
    'active_7d', count(*) FILTER (WHERE last_login_at > now() - interval '7 days'),
    'admins', count(*) FILTER (WHERE role = 'admin'),
    'locked', count(*) FILTER (WHERE locked_until IS NOT NULL AND locked_until > now()))
  FROM users),
 (SELECT json_build_object(
    'total', count(*),
    'with_persona', count(*) FILTER (WHERE COALESCE(persona_version, 0) > 0),
    'with_strategy', count(*) FILTER (WHERE COALESCE(strategy_version, 0) > 0),
    'verified', count(*) FILTER (WHERE verified_ownership))
  FROM creator_channels),
 (SELECT json_build_object(
    'ideas_today', count(*) FILTER (WHERE created_at::date = current_date),
    'ideas_24h', count(*) FILTER (WHERE created_at > now() - interval '24 hours'),
    'ideas_7d', count(*) FILTER (WHERE created_at > now() - interval '7 days'),
    'scripts_today', count(*) FILTER (WHERE __HAS_SCRIPT__
                                      AND script_updated_at::date = current_date),
    'scripts_24h', count(*) FILTER (WHERE __HAS_SCRIPT__
                                    AND script_updated_at > now() - interval '24 hours'),
    'scripts_7d', count(*) FILTER (WHERE __HAS_SCRIPT__
                                   AND script_updated_at > now() - interval '7 days'),
    'scripts_failed_7d', count(*) FILTER (WHERE script_state = 'failed'
                                          AND script_updated_at > now() - interval '7 days'))
  FROM video_ideas i WHERE i.channel_id IS NOT NULL),
 (SELECT COALESCE(json_object_agg(status, n), '{}') FROM
    (SELECT status, count(*) AS n FROM runs GROUP BY status) s),
 (SELECT json_build_object(
    'measured', count(*) FILTER (WHERE first_idea_at IS NOT NULL),
    'median_seconds', percentile_cont(0.5) WITHIN GROUP (
        ORDER BY extract(epoch FROM first_idea_at - created_at))
        FILTER (WHERE first_idea_at IS NOT NULL))
  FROM runs),
 (SELECT json_build_object(
    'resumed', count(*),
    'recovered', count(*) FILTER (WHERE status = 'done'))
  FROM runs WHERE resumed_from IS NOT NULL),
 (SELECT COALESCE(json_agg(x), '[]') FROM (
    SELECT kind, count(*) AS done,
           percentile_cont(0.5) WITHIN GROUP (
             ORDER BY extract(epoch FROM updated_at - created_at)) AS median_seconds
    FROM jobs
    WHERE state = 'done' AND updated_at > now() - make_interval(days => %(days)s)
    GROUP BY kind ORDER BY count(*) DESC LIMIT 12) x),
 (SELECT COALESCE(json_agg(x), '[]') FROM (
    SELECT COALESCE(model, 'unknown') AS model, count(*) AS calls,
           count(*) FILTER (WHERE error IS NOT NULL) AS errors,
           sum(COALESCE(completion_tokens, 0)) AS completion_tokens,
           sum(COALESCE(latency_ms, 0)) AS latency_ms
    FROM ai_usage
    WHERE created_at > now() - make_interval(days => %(days)s)
    GROUP BY 1 ORDER BY count(*) DESC LIMIT 8) x),
 (SELECT COALESCE(json_agg(left(error, 300)), '[]') FROM (
    SELECT error FROM runs WHERE status = ANY(%(bad)s) AND error IS NOT NULL
    ORDER BY created_at DESC LIMIT 200) e),
 (SELECT COALESCE(json_agg(x), '[]') FROM (
    SELECT a.action, a.target_type, a.created_at,
           COALESCE(u.display_name, u.email) AS actor
    FROM audit_log a LEFT JOIN users u ON u.id = a.actor_id
    ORDER BY a.created_at DESC LIMIT 8) x)
"""


def _num(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number == int(number) else round(number, 1)


def success_rate(by_status: dict) -> dict:
    """Finished-well over everything that finished. ``rate`` is ``None`` until
    at least one run has reached a terminal state."""
    ok = sum(int(by_status.get(s) or 0) for s in TERMINAL_OK)
    bad = sum(int(by_status.get(s) or 0) for s in TERMINAL_BAD)
    total = ok + bad
    return {"succeeded": ok, "failed": bad, "finished": total,
            "rate": round(ok / total, 3) if total else None}


def failure_causes(errors: list) -> list[dict]:
    """Recorded run errors grouped by the same causes creators are shown."""
    from .dashboard import classify_failure

    groups: dict[str, dict] = {}
    for error in errors or []:
        found = classify_failure(error)
        slot = groups.setdefault(found["key"], {"key": found["key"],
                                                 "cause": found["cause"], "count": 0})
        slot["count"] += 1
    return sorted(groups.values(), key=lambda g: -g["count"])[:6]


def throughput(rows: list) -> list[dict]:
    """Tokens per second per model, from the calls that actually ran."""
    out = []
    for row in rows or []:
        seconds = (row.get("latency_ms") or 0) / 1000
        tokens = row.get("completion_tokens") or 0
        out.append({
            "model": row.get("model"),
            "calls": int(row.get("calls") or 0),
            "errors": int(row.get("errors") or 0),
            "tokens_per_second": round(tokens / seconds, 1) if seconds > 0 and tokens > 0 else None,
        })
    return out


def build() -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(_SQL.replace("__HAS_SCRIPT__", _HAS_SCRIPT), {"days": WINDOW_DAYS, "bad": list(TERMINAL_BAD)})
            (users, channels, output, by_status, first_idea, recovery, job_times,
             models, errors, audit) = cur.fetchone()
    by_status = by_status or {}
    first_idea = first_idea or {}
    return {
        "window_days": WINDOW_DAYS,
        "creators": users or {},
        "channels": channels or {},
        "output": output or {},
        "research": {"by_status": by_status, **success_rate(by_status)},
        "first_idea": {"measured": int(first_idea.get("measured") or 0),
                       "median_seconds": _num(first_idea.get("median_seconds"))},
        "recovery": recovery or {"resumed": 0, "recovered": 0},
        "job_times": [{"kind": j.get("kind"), "done": int(j.get("done") or 0),
                       "median_seconds": _num(j.get("median_seconds"))}
                      for j in (job_times or [])],
        "models": throughput(models or []),
        "failure_causes": failure_causes(errors or []),
        "audit": [{"action": a.get("action"), "target_type": a.get("target_type"),
                   "actor": a.get("actor"), "at": a.get("created_at")}
                  for a in (audit or [])],
    }


_CHANNELS_SQL = """
SELECT c.id, COALESCE(c.display_name, c.resolved_handle, c.channel_ref) AS name,
       c.resolved_handle, c.platform, c.avatar_url, c.avatar_color,
       c.connection_method, c.verified_ownership, c.ownership_state,
       COALESCE(c.persona_version, 0), COALESCE(c.strategy_version, 0),
       c.onboarding_done, c.created_at,
       u.id AS owner_id, COALESCE(u.display_name, p.display_name, u.email) AS owner,
       (SELECT count(*) FROM channel_interests i
          WHERE i.channel_id = c.id AND i.status = 'active') AS interests,
       (SELECT count(*) FROM channel_interests i
          WHERE i.channel_id = c.id AND i.favorite) AS favorites,
       (SELECT count(*) FROM reference_channels rc
          WHERE rc.channel_id = c.id AND NOT rc.archived) AS reference_count,
       (SELECT count(*) FROM research_runs r
          WHERE r.channel_id = c.id AND r.status IN ('running', 'waiting', 'paused')) AS active_runs,
       (SELECT json_build_object('status', r.status, 'at', r.created_at)
          FROM research_runs r WHERE r.channel_id = c.id
          ORDER BY r.created_at DESC LIMIT 1) AS last_run,
       (SELECT json_build_object(
          'total', count(*),
          'to_review', count(*) FILTER (WHERE vi.status = 'candidate'),
          'approved', count(*) FILTER (WHERE vi.status = 'approved'),
          'scripts_ready', count(*) FILTER (WHERE vi.script_state = 'ready'),
          'scripts_pending', count(*) FILTER (WHERE vi.script_state = 'generating'),
          'in_production', count(*) FILTER (WHERE vi.production_status IS NOT NULL
              AND vi.production_status NOT IN ('idea', 'published')),
          'published', count(*) FILTER (WHERE vi.production_status = 'published'))
          FROM video_ideas vi WHERE vi.channel_id = c.id) AS ideas
FROM creator_channels c
JOIN creator_profiles p ON p.id = c.profile_id
LEFT JOIN users u ON u.id = p.user_id
ORDER BY active_runs DESC, c.updated_at DESC NULLS LAST
LIMIT 200
"""


def readiness(persona_version: int, strategy_version: int, interests: int) -> dict:
    """Whether research can produce useful work for this channel, and what is missing."""
    missing = []
    if persona_version <= 0:
        missing.append("persona")
    if strategy_version <= 0:
        missing.append("approved strategy")
    if interests <= 0:
        missing.append("topics")
    return {"ready": not missing, "missing": missing}


def build_channels(admin_id: str) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(_CHANNELS_SQL)
            rows = cur.fetchall()
    items = []
    for r in rows:
        last_run = r[19] or None
        items.append({
            "id": str(r[0]), "name": r[1], "handle": r[2], "platform": r[3],
            "avatar_url": r[4], "avatar_color": r[5],
            "connection": "verified" if r[7] else ("public" if r[6] else "planned"),
            "ownership_state": r[8],
            "persona_version": int(r[9]), "strategy_version": int(r[10]),
            "onboarding_done": bool(r[11]),
            "created_at": r[12].isoformat() if r[12] else None,
            "owner_id": str(r[13]) if r[13] else None, "owner": r[14],
            "mine": bool(r[13]) and str(r[13]) == str(admin_id),
            "interests": int(r[15]), "favorites": int(r[16]), "references": int(r[17]),
            "active_runs": int(r[18]),
            "last_run": {"status": last_run.get("status"), "at": last_run.get("at")}
            if last_run else None,
            "ideas": {k: int(v or 0) for k, v in (r[20] or {}).items()},
            "readiness": readiness(int(r[9]), int(r[10]), int(r[15])),
        })
    return {"items": items, "total": len(items)}


@router.get("/admin/command")
def command(request: Request):
    return build()


@router.get("/admin/command/channels")
def command_channels(request: Request):
    user = require_admin(request)
    return build_channels(str(user["id"]))
