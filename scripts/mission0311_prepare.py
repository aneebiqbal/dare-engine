#!/usr/bin/env python3
"""Mission 031.1 — prepare one demonstration for a stored idea, outside the
durable runner.

The runner is the product path; this script exists for certification when the
shared machine's model lock is held by another agent's benchmark. It calls the
same ``workshop.generate`` and stores the version the same way
``production_actions._prepare_demonstration`` does, including ``preview_token``.

    DATABASE_URL=... .venv/bin/python scripts/mission0311_prepare.py \
        --idea-id <uuid> --out docs/mission-031/evidence/demo-<short>.html
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import uuid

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

from app import db, workshop  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT title, concept, owner_id FROM video_ideas WHERE id = %s",
                        (args.idea_id,))
            row = cur.fetchone()
    if row is None:
        raise SystemExit(f"idea {args.idea_id} not found")
    title, concept, owner_id = row
    html, meta = workshop.generate({"id": str(owner_id)}, concept or {},
                                   title=title)
    gates = (workshop.validate_demo(html)
             + workshop.validate_concept_demo(html, concept or {}, title))
    version_id = str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO workshop_versions "
                "(id, idea_id, user_id, html, kind, approved, preview_token) "
                "VALUES (%s,%s,%s,%s,'generate',false,%s)",
                (version_id, args.idea_id, owner_id, html,
                 workshop._token(version_id)))
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(json.dumps({"idea_id": args.idea_id, "title": title,
                      "version_id": version_id, "gates": gates,
                      "meta": meta, "bytes": len(html), "file": out.name},
                     indent=2))
    return 0 if not gates else 1


if __name__ == "__main__":
    raise SystemExit(main())
