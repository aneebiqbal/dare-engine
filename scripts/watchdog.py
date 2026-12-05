#!/usr/bin/env python3
"""Independent execution watchdog. Dry run by default.

The API's own scheduler sweeps every minute, but it dies with the API process.
This script is meant to run beside it (PM2, launchd, cron) and apply the same
safe repairs even when the API or the Mac worker is down:

  * stale `waiting` research runs are interrupted with an actionable error
  * runs with a dead lease are interrupted and their queued jobs reclaimed
  * queued inference calls past the admission ceiling are abandoned
  * daily channel pipelines past their deadline are closed
  * the reconciliation service expires workflows, cancels orphaned queued
    children, requeues stale leases, cancels duplicate inference and stale
    model warm-ups

It never deletes research, scripts or evidence. Default is a read-only
inventory plus a dry-run of every action; pass `--apply` to commit.

    .venv/bin/python scripts/watchdog.py                # dry run, once
    .venv/bin/python scripts/watchdog.py --apply        # apply, once
    .venv/bin/python scripts/watchdog.py --apply --interval 60
"""
from __future__ import annotations

import argparse
import contextlib
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import importlib.util as _ilu

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod


def repair_web_assets() -> dict:
    """Keep the serving bundle complete.

    A bare `next build` writes `web/.next/static` but not into
    `.next/standalone`, which is what the web process actually serves — the
    result is a page that renders "Application error" because every
    `/_next/static/*` request 404s. This copies the assets into the serving
    directory whenever they are missing, so a build that skipped the step
    self-heals instead of taking the site down.
    """
    import shutil

    web = ROOT / "web"
    src_static = web / ".next" / "static"
    serving = web / ".next" / "standalone"
    target = serving.resolve() if serving.is_symlink() else serving
    out = {"serving": str(target), "repaired": False, "chunks": None}
    if not target.is_dir():
        out["note"] = "serving directory not found"
        return out
    chunks = target / ".next" / "static" / "chunks"
    have = len(list(chunks.glob("*.js"))) if chunks.is_dir() else 0
    out["chunks"] = have
    # Always sync: a new build changes every chunk hash, so "some chunks exist"
    # is not evidence the bundle matches the HTML that references it.
    if src_static.is_dir() and any(src_static.iterdir()):
        before = have
        shutil.copytree(src_static, target / ".next" / "static", dirs_exist_ok=True)
        out["repaired"] = True
        out["before"] = before
        out["chunks"] = len(list((target / ".next" / "static" / "chunks").glob("*.js")))
        out["copied_from"] = str(src_static)
    src_public = web / "public"
    if src_public.is_dir() and not (target / "public").is_dir():
        shutil.copytree(src_public, target / "public", dirs_exist_ok=True)
        out["repaired"] = True

    # A build that replaces the serving directory leaves the running process
    # pointing at a deleted inode, so it 404s files that exist on disk. Detect
    # the swap by inode and restart the web process.
    state_path = web / ".asset-state.json"
    try:
        inode = target.stat().st_ino
        prev = json.loads(state_path.read_text()).get("inode") if state_path.exists() else None
        state_path.write_text(json.dumps({"inode": inode}))
        out["inode"] = inode
        if prev is not None and prev != inode:
            import subprocess

            subprocess.run(["pm2", "restart", "clipdesk-web"], capture_output=True, check=False)
            out["restarted"] = True
    except Exception as exc:  # noqa: BLE001 - never let the guard break a sweep
        out["restart_check"] = f"{type(exc).__name__}: {exc}"
    return out


def sweeps(apply: bool) -> dict:
    """Run every safe repair once. Returns a JSON-able report.

    Dry run is genuinely read-only: the scheduler sweeps mutate, so they only
    run with ``apply``; the default reports the inventory and what reconciliation
    would change, and writes nothing.
    """
    from app import db, reconcile

    out: dict = {"mode": "apply" if apply else "dry-run"}
    if apply:
        from app import daily_pipeline, intelligence, worker_protocol

        out["expired_waiting"] = intelligence.expire_stale_waiting()
        out["recovered_interrupted"] = intelligence.recover_interrupted()
        out["expired_inference_jobs"] = worker_protocol.expire_overdue_jobs()
        out["enforced_pipeline_deadlines"] = daily_pipeline.enforce_deadlines()
        out["reconciled_pipelines"] = daily_pipeline.reconcile()
    # Direct connection: a standalone watchdog must not depend on the API's
    # pool, and the savepoint/row-lock work belongs on the direct endpoint.
    with db.session(direct=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT watchdog")
            try:
                rec = reconcile.reconcile(cur, dry_run=not apply)
            except Exception:
                cur.execute("ROLLBACK TO SAVEPOINT watchdog")
                raise
            if not apply:
                cur.execute("ROLLBACK TO SAVEPOINT watchdog")
            else:
                cur.execute("RELEASE SAVEPOINT watchdog")
    out["inventory"] = rec["before"]
    out["actions"] = rec["actions"]
    out["web_assets"] = repair_web_assets() if apply else {"mode": "dry-run"}
    return out


def _connect_direct():
    import psycopg

    from app import db
    from app.config import settings

    # A blackholed address family (an IPv6 route with no gateway) must not hold
    # the watchdog for the OS default (~2 min); 10 s moves on to the next.
    return psycopg.connect(settings.direct_url, connect_timeout=10, **db.KEEPALIVE)


def _use_direct_db() -> None:
    """Route the watchdog's DB access through one reused direct connection.

    An independent watchdog must not depend on the API's pool: PgBouncer
    transaction mode breaks the savepoints and row locks these repairs use, and
    a pool timeout must not silence the watchdog while the API is down. One
    connection per thread is reused, so a sweep does not pay a TLS handshake
    per statement.
    """
    import threading

    from app import db

    local = threading.local()

    def conn():
        c = getattr(local, "conn", None)
        if c is None or c.closed:
            c = _connect_direct()
            local.conn = c
        return c

    @contextlib.contextmanager
    def session(direct=False):
        c = conn()
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise

    def read(sql, params=None):
        with conn().cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def write_one(sql, params=None):
        c = conn()
        with c.cursor() as cur:
            cur.execute(sql, params)
        c.commit()

    db.session, db.read, db.write_one = session, read, write_one


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="commit the repairs (default: dry run)")
    ap.add_argument("--interval", type=float, default=0.0,
                    help="loop every N seconds (default: run once)")
    ap.add_argument("--json", action="store_true", help="JSON output only")
    args = ap.parse_args(argv)
    _use_direct_db()
    try:
        while True:
            report = sweeps(args.apply)
            if args.json:
                print(json.dumps(report, indent=1, default=str))
            else:
                print(f"[{report['mode']}] " + json.dumps(report, default=str))
            if args.interval <= 0:
                return 0
            time.sleep(args.interval)
    finally:
        from app import db

        with contextlib.suppress(Exception):
            db.close()


if __name__ == "__main__":
    raise SystemExit(main())
