#!/usr/bin/env python3
"""Preflight a runtime before it starts claiming work.

Two deployments pointed at one database is the failure this exists to stop: an
API in a second worktree, a stale copy left running after a branch switch, or a
test stack sharing a developer database all claim and reap each other's jobs.
The claim SQL fences by ``payload->>'deployment_id'``, so two stacks with the
*same* resolved id silently share one queue and one concurrency budget.

    .venv/bin/python scripts/runtime_preflight.py            # human report
    .venv/bin/python scripts/runtime_preflight.py --json     # machine report

Exit codes: 0 clean, 3 conflict (another live deployment owns this database),
2 unreadable configuration. A conflict is only a warning when
``CLIPDESK_ALLOW_SHARED_DB=1`` is set explicitly — the operator then takes
responsibility for two runtimes on one database.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

STATS_SQL = """
SELECT payload->>'deployment_id'        AS deployment,
       payload->>'contract'             AS contract,
       count(*) FILTER (WHERE state = 'running') AS running,
       count(*) FILTER (WHERE state = 'queued')  AS queued,
       count(*) FILTER (WHERE state = 'done')    AS done,
       max(GREATEST(coalesce(heartbeat_at, updated_at), updated_at)) AS last_seen,
       bool_or (state = 'running'
                AND GREATEST(coalesce(heartbeat_at, updated_at), updated_at)
                    > now() - make_interval(secs => %s)) AS live
  FROM jobs
 GROUP BY 1, 2
 ORDER BY 1, 2
"""

STALE_SQL = """
SELECT id, kind, payload->>'deployment_id' AS deployment,
       coalesce(heartbeat_at, updated_at) AS last_seen, attempts, state
  FROM jobs
 WHERE state = 'running'
   AND coalesce(heartbeat_at, updated_at) < now() - make_interval(secs => %s)
 ORDER BY last_seen
 LIMIT 20
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    from app.config import settings

    dsn = settings.direct_url
    current = settings.resolved_deployment_id
    explicit = bool((settings.deployment_id or "").strip())
    try:
        from app.research_worker import LIVE_SECONDS, STALE_SECONDS
    except Exception:  # noqa: BLE001 - worker not importable; use defaults
        LIVE_SECONDS, STALE_SECONDS = 90, 600

    report = {
        "database": f"{settings.database_host}/{settings.database_name}",
        "database_kind": settings.database_kind,
        "deployment_id": current,
        "explicit_deployment_id": explicit,
        "live_seconds": LIVE_SECONDS,
        "stale_seconds": STALE_SECONDS,
        "deployments": [],
        "stale_leases": [],
        "conflicts": [],
        "warnings": [],
    }

    try:
        import psycopg

        with psycopg.connect(dsn, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                cur.execute(STATS_SQL, (LIVE_SECONDS,))
                cols = [d.name for d in cur.description]
                report["deployments"] = [dict(zip(cols, row)) for row in cur.fetchall()]
                cur.execute(STALE_SQL, (STALE_SECONDS,))
                cols = [d.name for d in cur.description]
                report["stale_leases"] = [dict(zip(cols, row)) for row in cur.fetchall()]
    except Exception as exc:  # noqa: BLE001 - no database reachable
        report["warnings"].append(f"database unreadable: {exc}")
        if args.json:
            print(json.dumps(report, indent=2, default=str))
        else:
            print(f"preflight: {report['database']} unreadable: {exc}")
        return 2

    for row in report["deployments"]:
        dep = row.get("deployment") or ""
        running = int(row.get("running") or 0)
        row["live"] = bool(row.get("live")) and running > 0
        if row["live"] and dep and dep != current:
            report["conflicts"].append(
                f"{dep} holds {running} live job(s) on this database "
                f"(contract {row.get('contract')})")

    if len({r.get("deployment") for r in report["deployments"]}) > 1 and not explicit:
        report["warnings"].append(
            "several deployment ids share this database and DEPLOYMENT_ID is unset; "
            "they will contend for one queue unless each sets its own")

    if report["stale_leases"]:
        report["warnings"].append(
            f"{len(report['stale_leases'])} lease(s) older than {STALE_SECONDS}s "
            "will be reaped on the next sweep")

    allowed = os.environ.get("CLIPDESK_ALLOW_SHARED_DB") == "1"
    if args.json:
        report["allowed_shared"] = allowed
        print(json.dumps(report, indent=2, default=str))
    else:
        print(f"preflight: {report['database']} ({report['database_kind']}) "
              f"as {current}")
        for row in report["deployments"]:
            state = "LIVE" if row["live"] else "idle"
            print(f"  {state:4} {row.get('deployment') or '<none>'}  "
                  f"contract={row.get('contract')}  running={row.get('running')} "
                  f"queued={row.get('queued')} done={row.get('done')}")
        for msg in report["conflicts"]:
            print(f"  CONFLICT {msg}")
        for msg in report["warnings"]:
            print(f"  WARN {msg}")
        if not report["deployments"]:
            print("  no jobs recorded on this database")

    if report["conflicts"] and not allowed:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
