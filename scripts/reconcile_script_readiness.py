#!/usr/bin/env python3
"""Correct `script_state` records that disagree with the stored script body.

The readiness gate is the body (see `app.dashboard._HAS_SCRIPT`, which mirrors
`app.scripts.completeness`). A marker left on the idea can still contradict it:
a recovered concept was stored at `script_state = 'ready'` with a placeholder
body, and a script that finished while the marker said `generating` was shown as
still writing.

This script only ever rewrites the marker. It never touches a script body, a
version row, a claim or a creator edit. Dry run by default; pass `--apply` to
commit. Every run prints the same report, so it is safe to re-run.

    .venv/bin/python scripts/reconcile_script_readiness.py
    .venv/bin/python scripts/reconcile_script_readiness.py --apply
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    _spec = _ilu.spec_from_file_location(_name, _src)
    _mod = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    sys.modules[_name] = _mod

from app import dashboard  # noqa: E402

# The marker means "a recordable script is stored". Anything else is a claim
# about a body that is not there.
COMPLETE_TO_READY = "ready"
NOT_COMPLETE_TO_NONE = "none"

_SELECT = (
    "SELECT i.id, i.title, i.script_state, "
    "(i.script IS NOT NULL AND jsonb_typeof(i.script) = 'object' "
    "AND i.script <> '{}'::jsonb) AS has_body, "
    f"({dashboard._HAS_SCRIPT}) AS complete "
    "FROM video_ideas i ORDER BY i.created_at"
)


def _classify(rows: list[tuple]) -> dict:
    """Bucket every idea by its marker and its stored body.

    `recordable` is the gate; `placeholder` is a non-empty body that is not a
    script (the recovered-candidate shape); `absent` is no body at all.
    """
    out = {"recordable": [], "placeholder": [], "absent": [], "writing": []}
    for idea_id, _title, state, has_body, complete in rows:
        if complete:
            out["recordable"].append(idea_id)
        elif (state or "none").lower() == "generating":
            out["writing"].append(idea_id)
        elif has_body:
            out["placeholder"].append(idea_id)
        else:
            out["absent"].append(idea_id)
    return out


def _actions(cur, rows: list[tuple]) -> list[tuple[str, str, str, str]]:
    """(idea_id, from_state, to_state, reason) for every row that disagrees."""
    actions = []
    for idea_id, _title, state, _has_body, complete in rows:
        state = (state or "none").lower()
        if complete and state == "generating":
            actions.append((idea_id, state, COMPLETE_TO_READY,
                            "the stored body is a recordable script"))
        elif complete and state == "failed":
            # Reported, not changed: a later failure may be the real story.
            continue
        elif not complete and state in ("ready", "done", "complete"):
            actions.append((idea_id, state, NOT_COMPLETE_TO_NONE,
                            "the stored body is not a recordable script"))
    return actions


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="commit the marker corrections (default: dry run)")
    ap.add_argument("--limit", type=int, default=12,
                    help="how many ids to print per action")
    args = ap.parse_args()

    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(_SELECT)
            rows = cur.fetchall()
            buckets = _classify(rows)
            actions = _actions(cur, rows)

    print(f"ideas: {len(rows)}")
    print(f"  recordable script : {len(buckets['recordable'])}")
    print(f"  being written     : {len(buckets['writing'])}")
    print(f"  placeholder body  : {len(buckets['placeholder'])}"
          "  (a body that is not a script)")
    print(f"  no body           : {len(buckets['absent'])}")
    print()
    if not actions:
        print("no marker disagrees with its script body")
        return 0
    print(f"{'idea':10} {'from':10} {'to':10} reason")
    for idea_id, old, new, reason in actions[:args.limit]:
        print(f"{idea_id[:8]:10} {old:10} {new:10} {reason}")
    if len(actions) > args.limit:
        print(f"... and {len(actions) - args.limit} more")
    print()
    if not args.apply:
        print("dry run: nothing written (pass --apply to commit)")
        return 0

    from app import db

    changed = 0
    with db.session() as conn:
        with conn.cursor() as cur:
            for idea_id, _old, new, _reason in actions:
                cur.execute(
                    "UPDATE video_ideas SET script_state = %s, script_error = NULL, "
                    "script_updated_at = now(), updated_at = now() WHERE id = %s",
                    (new, idea_id))
                changed += cur.rowcount
    print(f"applied: {changed} marker(s) corrected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
