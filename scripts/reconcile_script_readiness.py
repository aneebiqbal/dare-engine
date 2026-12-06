#!/usr/bin/env python3
"""Correct `script_state` records that disagree with the stored script body.

The readiness gate is the body (see `app.dashboard._HAS_SCRIPT`, which mirrors
`app.scripts.completeness`). A marker left on the idea can still contradict it:
a recovered concept was stored at `script_state = 'ready'` with a placeholder
body, and a script that finished while the marker said `generating` was shown as
still writing.

Safety contract:
  * only `script_state` (and, when it is meaningful, `script_error`) is written;
    a script body, version row, claim or creator edit is never touched;
  * every write is compare-and-swap on the row as it was read
    (`script_state`, `current_version`, `updated_at`), so a creator edit or a
    concurrent completion that landed after the read aborts the write;
  * a row with an active script lease (a running job that still owns it) is
    skipped: the writer is authoritative;
  * `--apply` requires an explicit `--expect-database` fingerprint, so a dry run
    can never be pointed at an unintended database;
  * a full JSON backup of every affected row is written before the transaction;
  * `--audit` records every decision, including the rows that were skipped.

Dry run by default. Safe to re-run: the second run reports no changes.

    .venv/bin/python scripts/reconcile_script_readiness.py
    .venv/bin/python scripts/reconcile_script_readiness.py --scope idea_id=<uuid>
    .venv/bin/python scripts/reconcile_script_readiness.py --expect-database <fp> --apply
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import importlib.util as _ilu  # noqa: E402

# Reuse the copy conftest installed: reloading shared/llm.py here would make a
# second `LLMError` class, and an exception raised by one copy is not an
# instance of the other (order-dependent test failures).
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name in sys.modules:
        continue
    _spec = _ilu.spec_from_file_location(_name, _src)
    _mod = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    sys.modules[_name] = _mod

from app import dashboard, research_worker  # noqa: E402

# The marker means "a recordable script is stored". Anything else is a claim
# about a body that is not there.
COMPLETE_TO_READY = "ready"
NOT_COMPLETE_TO_NONE = "none"

_SCRIPT_KIND = research_worker.KIND_SCRIPT

# One row as the database has it, plus the active-lease flag. `updated_at` and
# `current_version` are the compare-and-swap tokens; `script_sha` fingerprints
# the body so the audit can prove it was not modified.
_SELECT = (
    "SELECT i.id, i.title, i.script_state, i.current_version, i.updated_at, "
    "i.script_error, i.run_id, i.channel_id, "
    "encode(sha256(convert_to(COALESCE(i.script::text, ''), 'UTF8')), 'hex') AS script_sha, "
    f"EXISTS (SELECT 1 FROM jobs j "
    f"        WHERE j.payload->>'idea_id' = i.id::text AND j.kind = '{_SCRIPT_KIND}' "
    f"          AND j.state = 'running' AND j.lease_expires_at IS NOT NULL "
    f"          AND j.lease_expires_at > now()) AS active_lease, "
    "(i.script IS NOT NULL AND jsonb_typeof(i.script) = 'object' "
    " AND i.script <> '{}'::jsonb) AS has_body, "
    f"({dashboard._HAS_SCRIPT}) AS complete "
    "FROM video_ideas i WHERE i.channel_id IS NOT NULL "
    "  AND (%(scope_kind)s::text IS NULL OR "
    "       (%(scope_kind)s = 'idea' AND i.id = %(scope_value)s::uuid) OR "
    "       (%(scope_kind)s = 'channel' AND i.channel_id = %(scope_value)s::uuid)) "
    "ORDER BY i.created_at"
)


def _database_fingerprint(cur) -> str:
    """An identity for the database being changed, for the apply guard."""
    cur.execute("SELECT current_database(), current_user, "
                "coalesce(inet_server_port()::text, '')")
    name, user, port = cur.fetchone()
    return f"{user}@{name}:{port}"


def _row_fingerprint(row: dict) -> str:
    payload = {k: str(row.get(k)) for k in ("id", "script_state", "current_version", "updated_at")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def _decide(row: dict) -> tuple[str, str, str] | None:
    """(new_state, reason, action) or None when the marker already agrees.

    `action` is one of `ready`, `none`, `skip-lease`, `skip-failed-ready`.
    """
    state = (row.get("script_state") or "none").strip().lower()
    complete = bool(row.get("complete"))
    if row.get("active_lease"):
        return None  # an active writer owns the row; never second-guess it
    if complete and state in ("ready", "done", "complete"):
        return None
    if complete and state == "generating":
        return (COMPLETE_TO_READY, "the stored body is a recordable script", "ready")
    if complete and state == "failed":
        # Reported, not changed: a later failure may be the real story.
        return None
    if not complete and state in ("ready", "done", "complete"):
        return (NOT_COMPLETE_TO_NONE, "the stored body is not a recordable script", "none")
    if not complete and state == "failed":
        # A failed marker is a real outcome; only the body is missing. Keep it.
        return None
    return None


def reconcile(cur, rows: list[dict], apply: bool, audit: list[dict]) -> int:
    """Apply the decided marker corrections with compare-and-swap.

    Returns the number of rows actually changed. A row whose CAS token moved
    (a creator edit or a concurrent completion) is recorded as `lost-race` and
    left alone.
    """
    changed = 0
    for row in rows:
        decision = _decide(row)
        base = {
            "id": str(row["id"]),
            "title": row.get("title"),
            "script_sha": row.get("script_sha"),
            "from_state": (row.get("script_state") or "none").lower(),
            "complete": bool(row.get("complete")),
            "active_lease": bool(row.get("active_lease")),
            "cas": {
                "script_state": (row.get("script_state") or "none").lower(),
                "current_version": int(row.get("current_version") or 0),
                "updated_at": row.get("updated_at").isoformat() if row.get("updated_at") else None,
            },
        }
        if decision is None:
            audit.append({**base, "action": "unchanged"})
            continue
        new_state, reason, action = decision
        # Compare-and-swap: the row must still be exactly as it was read, and
        # the body must still satisfy (or fail) the gate at write time. The
        # gate is inlined SQL, not a bound parameter.
        gate = dashboard._HAS_SCRIPT if action == "ready" else f"NOT ({dashboard._HAS_SCRIPT})"
        cur.execute(
            "UPDATE video_ideas i SET script_state = %s, "
            "script_error = COALESCE(%s, script_error), "
            "script_updated_at = now(), updated_at = now() "
            "WHERE i.id = %s AND i.script_state = %s AND i.current_version = %s "
            f"  AND i.updated_at = %s AND ({gate}) RETURNING i.id",
            (
                new_state,
                None,  # a correction never invents an error; an existing one is kept
                row["id"],
                (row.get("script_state") or "none").lower(),
                int(row.get("current_version") or 0),
                row.get("updated_at"),
            ),
        )
        won = cur.fetchone() is not None
        audit.append({
            **base,
            "action": action if won else "lost-race",
            "to_state": new_state if won else None,
            "reason": reason,
            "applied": bool(apply and won),
        })
        if won and apply:
            changed += 1
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="commit the marker corrections (default: dry run)")
    ap.add_argument("--expect-database", default=None,
                    help="required with --apply: USER@DATABASE:PORT to change")
    ap.add_argument("--scope", default=None,
                    help="scope the report: idea_id=<uuid> or channel_id=<uuid>")
    ap.add_argument("--limit", type=int, default=12,
                    help="how many ids to print per action")
    ap.add_argument("--backup", default=None,
                    help="JSON file to write the affected rows to before applying")
    ap.add_argument("--audit", default=None,
                    help="JSON file to write every decision to")
    args = ap.parse_args()

    scope_kind = scope_value = None
    if args.scope:
        if "=" not in args.scope or args.scope.split("=", 1)[0] not in ("idea_id", "channel_id"):
            ap.error("--scope wants idea_id=<uuid> or channel_id=<uuid>")
        key, scope_value = args.scope.split("=", 1)
        scope_kind = "idea" if key == "idea_id" else "channel"

    from app import db

    backup_path = (pathlib.Path(args.backup) if args.backup
                   else ROOT / "backups" / f"script-readiness-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
    audit_path = (pathlib.Path(args.audit) if args.audit
                  else ROOT / "backups" / f"script-readiness-audit-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
    backup_path.parent.mkdir(parents=True, exist_ok=True)

    with db.session() as conn:
        with conn.cursor() as cur:
            fingerprint = _database_fingerprint(cur)
            cur.execute(
                _SELECT,
                {"scope_kind": scope_kind, "scope_value": scope_value},
            )
            rows = [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]

    if args.apply:
        if not args.expect_database:
            ap.error("--apply requires --expect-database USER@DATABASE:PORT")
        if args.expect_database != fingerprint:
            ap.error(f"refusing to apply: database is {fingerprint}, "
                     f"expected {args.expect_database}")

    buckets = {"recordable": [], "being_written": [], "placeholder": [], "absent": [], "writing": []}
    for row in rows:
        if row["complete"]:
            buckets["recordable"].append(row)
        elif (row["script_state"] or "none").lower() == "generating" or row["active_lease"]:
            buckets["writing"].append(row)
        elif row["has_body"]:
            buckets["placeholder"].append(row)
        else:
            buckets["absent"].append(row)

    print(f"database: {fingerprint}")
    print(f"scope: {args.scope or 'all channels'}")
    print(f"ideas: {len(rows)}")
    print(f"  recordable script : {len(buckets['recordable'])}")
    print(f"  being written     : {len(buckets['writing'])}")
    print(f"  placeholder body  : {len(buckets['placeholder'])}"
          "  (a body that is not a script)")
    print(f"  no body           : {len(buckets['absent'])}")

    audit: list[dict] = []
    changed = 0
    if args.apply:
        with db.session() as conn:
            with conn.cursor() as cur:
                # Back up the rows that may change before the transaction.
                backup_path.write_text(json.dumps(rows, default=str, indent=2))
                changed = reconcile(cur, rows, apply=True, audit=audit)
                # `db.session` commits on clean exit; an exception rolls back.
    else:
        # Dry run: decide in a rolled-back transaction so the report is honest.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT dry_run")
                try:
                    reconcile(cur, rows, apply=False, audit=audit)
                finally:
                    cur.execute("ROLLBACK TO SAVEPOINT dry_run")

    actions = [a for a in audit if a["action"] != "unchanged"]
    if not actions:
        print("\nno marker disagrees with its script body")
    else:
        print(f"\n{'idea':10} {'from':10} {'to':10} {'action':10} reason")
        for a in actions[:args.limit]:
            print(f"{a['id'][:8]:10} {a['from_state']:10} "
                  f"{(a.get('to_state') or ''):10} {a['action']:10} {a['reason']}")
        if len(actions) > args.limit:
            print(f"... and {len(actions) - args.limit} more")
        lost = [a for a in actions if a["action"] == "lost-race"]
        if lost:
            print(f"\n{len(lost)} row(s) changed underneath and were left alone")

    audit_path.write_text(json.dumps({
        "database": fingerprint,
        "scope": args.scope,
        "apply": bool(args.apply),
        "changed": changed,
        "buckets": {k: len(v) for k, v in buckets.items()},
        "decisions": audit,
    }, default=str, indent=2))
    print(f"\nbackup: {backup_path}")
    print(f"audit : {audit_path}")
    if not args.apply:
        print("dry run: nothing written (pass --apply with --expect-database to commit)")
    else:
        print(f"applied: {changed} marker(s) corrected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
