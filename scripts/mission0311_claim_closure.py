#!/usr/bin/env python3
"""Mission 031.1 — automatic factual verification closure on a real package.

Reads a stored idea's script and its real evidence, runs the same claim review
the product uses (extraction -> retrieval -> relevance -> entailment ->
contradiction -> temporal/numeric checks), then exercises automatic correction
and revalidation on one unsupported claim.

    DATABASE_URL=... .venv/bin/python scripts/mission0311_claim_closure.py \
        --idea-id <uuid> --out docs/mission-031/evidence/claim-closure.json

The distinction between sentence-classification accuracy (the 129-sentence
hand-labelled evaluation) and claim-verification accuracy (this run) is kept:
this file reports what the pipeline did to this package's real sentences, not
an accuracy score.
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

from app import claims, db, ideas  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    idea = ideas.get_idea(args.idea_id)
    if idea is None:
        raise SystemExit(f"idea {args.idea_id} not found")
    script = idea.get("script") or {}
    records, topic_name = ideas.review_records(idea)
    review = claims.review_script(
        script, records, topic_name=topic_name, concept=idea.get("concept") or {})
    rows = []
    for claim in review["claims"]:
        rows.append({
            "sentence": claim.get("sentence") or claim.get("text"),
            "kind": claim.get("kind"),
            "status": claim.get("status"),
            "source_ids": claim.get("source_ids") or [],
            "reason": claim.get("reason"),
            "correction": claim.get("correction"),
            "explanation": claim.get("explanation"),
        })

    # Automatic correction and revalidation on the first unsupported claim.
    corrections = []
    for claim in [c for c in review["claims"]
                  if c.get("status") in ("UNSUPPORTED", "DISPUTED")][:3]:
        text = claim.get("correction") or claim.get("suggested_text")
        if not text:
            corrections.append({"sentence": claim.get("sentence"),
                                "corrected": None,
                                "reason": "no correction was proposed"})
            continue
        again = claims.revalidate_claim(claim, records, text=text,
                                        topic_name=topic_name,
                                        concept=idea.get("concept") or {})
        corrections.append({
            "sentence": claim.get("sentence"),
            "corrected": text,
            "before": claim.get("status"),
            "after": again.get("status"),
            "not_a_claim": bool(again.get("not_a_claim")),
            "reason": again.get("reason"),
        })

    payload = {
        "idea_id": args.idea_id,
        "title": idea.get("title"),
        "script_state": idea.get("script_state"),
        "evidence_records": len(records),
        "topic": topic_name,
        "excluded": review.get("excluded") or {},
        "claims": rows,
        "corrections": corrections,
        "method": "app.claims.review_script on the stored script and its real "
                  "evidence; correction then app.claims.revalidate_claim",
        "note": "This is claim-verification evidence for one real package. It is "
                "not the 129-sentence sentence-classification accuracy score.",
    }
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"claims": len(rows),
                      "unsupported": sum(1 for r in rows
                                         if r["status"] in ("UNSUPPORTED", "DISPUTED")),
                      "excluded": review.get("excluded") or {},
                      "corrections": len(corrections)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
