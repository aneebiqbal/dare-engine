"""Record a human clip verdict into the review queue.

    .venv/bin/python scripts/record_clip_review.py --id <candidate-id> \
        --label publish_after_edit --flags weak_opening,incorrect_boundaries \
        --note "needs two seconds of context"

Labels and flags are validated; an unknown value is refused rather than silently
written. The queue stays a human record, never a model-generated score.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
QUEUE = ROOT / "fixtures" / "clip_eval" / "review_queue_v1.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--flags", default="")
    parser.add_argument("--note", default="")
    args = parser.parse_args()

    data = json.loads(QUEUE.read_text())
    if args.label not in data["labels"]:
        raise SystemExit(f"unknown label; expected one of {data['labels']}")
    flags = [f.strip() for f in args.flags.split(",") if f.strip()]
    unknown = sorted(set(flags) - set(data["flags"]))
    if unknown:
        raise SystemExit(f"unknown flags: {unknown}; allowed: {data['flags']}")
    for item in data["items"]:
        if item["id"] == args.id:
            item["label"] = args.label
            item["flags"] = flags
            item["review_note"] = args.note[:500]
            item["reviewed_at"] = datetime.datetime.now(
                datetime.timezone.utc
            ).isoformat()
            break
    else:
        raise SystemExit(f"candidate {args.id} not in queue")
    QUEUE.write_text(json.dumps(data, indent=2) + "\n")
    reviewed = sum(1 for i in data["items"] if i.get("label"))
    print(f"recorded {args.id} as {args.label}; {reviewed}/{len(data['items'])} reviewed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
