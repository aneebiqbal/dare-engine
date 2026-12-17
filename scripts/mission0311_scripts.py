#!/usr/bin/env python3
"""Mission 031.1 — write a concise recording package for each prepared idea.

    DATABASE_URL=... .venv/bin/python scripts/mission0311_scripts.py \
        --ids id1,id2,id3 --out docs/mission-031/evidence/edition3/scripts.json

Uses the same ``scripts.generate_concise_script`` the product uses, validated
against ``scripts.completeness``. The stored script is attached through
``ideas.attach_script`` so the normal readiness path sees it.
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
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import db, ideas, scripts  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out_rows = []
    for idea_id in [x.strip() for x in args.ids.split(",") if x.strip()]:
        idea = ideas.get_idea(idea_id)
        if idea is None:
            out_rows.append({"idea_id": idea_id, "error": "not found"})
            continue
        records, topic_name = ideas.review_records(idea)
        topic = {"id": idea.get("topic_id"), "name": topic_name or idea.get("title")}
        from app import intelligence
        creator = intelligence._creator_context({"id": idea.get("owner_id")},
                                                idea.get("channel_id"))
        package, problem = scripts.generate_concise_script(
            {"id": idea.get("owner_id")}, topic,
            {"title": idea.get("title"), "concept": idea.get("concept") or {},
             "hook": idea.get("hook"), "promise": idea.get("promise")},
            records, creator=creator)
        row = {"idea_id": idea_id, "title": idea.get("title"),
               "problem": problem}
        if package:
            complete, reason = scripts.completeness(package)
            with db.session() as conn:
                with conn.cursor() as cur:
                    attached = ideas.attach_script(
                        cur, idea_id, package, [], creator)
            row.update({"attached": attached, "complete": complete,
                        "reason": reason, "words": scripts.word_count(package),
                        "beats": len(package.get("narrative") or []),
                        "concise": bool(package.get("concise"))})
        out_rows.append(row)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(out_rows, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out_rows, indent=2))
    return 0 if all(r.get("complete") for r in out_rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
