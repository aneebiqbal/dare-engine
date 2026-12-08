#!/usr/bin/env python3
"""Export a repaired idea's fresh deliverable and PDF from the real API.

    CLIPDESK_API_URL=http://127.0.0.1:8020 .venv/bin/python \
        scripts/mission004_export_repaired.py \
        --user mission003-documentary-847d46 \
        --idea-id 21902dd3-5032-47ac-8805-4995be373618 \
        --out docs/mission-004/documentary-repaired \
        --journey-source docs/mission-003/documentary/journey.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))
from helpers import dev_sign_in  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--journey-source", required=True)
    args = ap.parse_args()

    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    client = dev_sign_in(args.user)
    idea = client.get(f"/ideas/{args.idea_id}")
    (out / "idea-detail.json").write_text(json.dumps(idea, indent=2, default=str))

    journey = json.loads((ROOT / args.journey_source).read_text())
    journey["run_id"] = idea.get("run_id") or journey.get("run_id")
    journey["status"] = "done"
    journey["repaired"] = {
        "readiness": idea.get("readiness"),
        "blocking_claims": idea.get("blocking_claims"),
        "current_version": idea.get("current_version"),
        "delivery": idea.get("delivery"),
    }
    (out / "journey.json").write_text(json.dumps(journey, indent=2, default=str))

    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "mission003_export_deliverable.py"),
         "--journey", str(out)],
        cwd=ROOT, check=True,
    )
    pdf = client.raw_get(f"/ideas/{args.idea_id}/pdf")
    (out / "script.pdf").write_bytes(pdf)
    print(f"wrote {out / 'script.pdf'} ({len(pdf)} bytes)")
    print(f"readiness={idea.get('readiness')} "
          f"blocking={len(idea.get('blocking_claims') or [])} "
          f"delivery={idea.get('delivery')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
