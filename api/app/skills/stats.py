"""Execution statistics from ``skill_executions`` — measured, never estimated.

A skill with no executions reports ``count: 0`` and null percentiles; nothing
is filled in. Statistics are per purpose: production runs are not mixed with
benchmark (evaluation) runs.
"""
from __future__ import annotations

from . import recorder

STATS_SQL = """
SELECT skill, purpose, count(*)::int,
       count(*) FILTER (WHERE outcome = 'ok')::int,
       count(*) FILTER (WHERE outcome NOT IN ('ok', 'insufficient_evidence', 'interrupted'))::int,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms),
       percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms),
       max(created_at),
       sum(provider_calls)::int,
       count(*) FILTER (WHERE outcome = 'insufficient_evidence')::int,
       count(*) FILTER (WHERE (quality->>'weak')::boolean IS TRUE)::int,
       count(*) FILTER (WHERE outcome = 'interrupted')::int
  FROM skill_executions
 WHERE created_at > now() - make_interval(days => %s)
 GROUP BY skill, purpose
"""

LAST_ERROR_SQL = """
SELECT DISTINCT ON (skill) skill, outcome, error, created_at, version
  FROM skill_executions
 WHERE outcome NOT IN ('ok', 'insufficient_evidence', 'interrupted')
 ORDER BY skill, created_at DESC
"""

VERSIONS_SQL = """
SELECT skill, version, status, created_at, activated_at, evaluation
  FROM skill_versions ORDER BY created_at DESC LIMIT 200
"""


def _empty() -> dict:
    return {"count": 0, "ok": 0, "failed": 0, "insufficient_evidence": 0,
            "weak": 0, "success_rate": None, "p50_ms": None, "p95_ms": None,
            "last_run_at": None, "provider_calls": 0}


def _from_memory(days: int) -> tuple[dict, dict]:
    """Fallback for a process without the table: this process's own runs."""
    import statistics

    by: dict[tuple, list[dict]] = {}
    for row in recorder.RECENT:
        by.setdefault((row["skill"], row.get("purpose") or "production"), []).append(row)
    stats: dict = {}
    errors: dict = {}
    for (skill, purpose), rows in by.items():
        durations = sorted(r.get("duration_ms") or 0 for r in rows)
        ok = sum(1 for r in rows if r["outcome"] == "ok")
        failed = sum(1 for r in rows if r["outcome"] not in ("ok", "insufficient_evidence", "interrupted"))
        q = statistics.quantiles(durations, n=20) if len(durations) >= 2 else durations * 19
        stats.setdefault(skill, {})[purpose] = {
            "count": len(rows), "ok": ok, "failed": failed,
            "insufficient_evidence": sum(1 for r in rows if r["outcome"] == "insufficient_evidence"),
            "weak": sum(1 for r in rows if (r.get("quality") or {}).get("weak")),
            "success_rate": round(ok / len(rows), 3),
            "p50_ms": statistics.median(durations), "p95_ms": q[18] if q else None,
            "last_run_at": rows[0].get("at"),
            "provider_calls": sum(r.get("provider_calls") or 0 for r in rows),
        }
        bad = next((r for r in rows if r["outcome"] not in ("ok", "insufficient_evidence", "interrupted")), None)
        if bad:
            errors[skill] = {"outcome": bad["outcome"], "error": bad.get("error"),
                             "at": bad.get("at"), "version": bad.get("version")}
    return stats, errors


def execution_stats(days: int = 30) -> dict:
    """{"source": "database"|"process_memory", "skills": {name: {purpose: {...}}},
    "last_errors": {name: {...}}}"""
    try:
        from .. import db

        rows = db.read(STATS_SQL, (int(days),))
        errs = db.read(LAST_ERROR_SQL)
    except Exception as exc:  # noqa: BLE001 - before migration 0096
        stats, errors = _from_memory(days)
        return {"source": "process_memory", "reason": f"{type(exc).__name__}"[:120],
                "skills": stats, "last_errors": errors}
    stats: dict = {}
    for (skill, purpose, count, ok, failed, p50, p95, last, calls, insuff, weak, intr) in rows:
        stats.setdefault(skill, {})[purpose] = {
            "count": count, "ok": ok, "failed": failed,
            "insufficient_evidence": insuff, "weak": weak, "interrupted": intr,
            # Success rate over finished executions: a run parked for the
            # local worker (interrupted) is neither a success nor a failure.
            "success_rate": round(ok / (count - intr), 3) if count - intr else None,
            "p50_ms": round(float(p50), 1) if p50 is not None else None,
            "p95_ms": round(float(p95), 1) if p95 is not None else None,
            "last_run_at": last.isoformat() if last else None,
            "provider_calls": calls or 0,
        }
    errors = {
        skill: {"outcome": outcome, "error": error, "version": version,
                "at": at.isoformat() if at else None}
        for (skill, outcome, error, at, version) in errs
    }
    return {"source": "database", "skills": stats, "last_errors": errors}


def versions() -> dict:
    try:
        from .. import db

        rows = db.read(VERSIONS_SQL)
    except Exception:  # noqa: BLE001
        return {}
    out: dict = {}
    for skill, version, status, created, activated, evaluation in rows:
        out.setdefault(skill, []).append({
            "version": version, "status": status,
            "created_at": created.isoformat() if created else None,
            "activated_at": activated.isoformat() if activated else None,
            "evaluation": (evaluation or {}).get("summary"),
        })
    return out


def catalog(days: int = 30) -> dict:
    """Registered skills with their real execution statistics."""
    from . import registry, runtime

    ex = execution_stats(days)
    vers = versions()
    items = []
    for skill in registry.all_skills():
        per = ex["skills"].get(skill.name) or {}
        active = runtime.active_version(skill.name)
        items.append({
            **skill.public(),
            "status": "operational",
            "active_version": (active or {}).get("version") or skill.version,
            "stats": {p: per.get(p) or _empty() for p in ("production", "evaluation")}
            | {p: v for p, v in per.items() if p not in ("production", "evaluation")},
            "last_error": ex["last_errors"].get(skill.name),
            "versions": vers.get(skill.name) or [],
        })
    return {
        "items": items, "window_days": days, "stats_source": ex["source"],
        "not_built": registry.unregistered_manifests(),
        "recorder": recorder.status(),
    }
