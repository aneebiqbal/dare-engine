#!/usr/bin/env python3
"""Blind comparison of two creative generations (mandate §17).

A reviewer must not know which variant produced which idea, or the result is
worthless. This script takes two idea files — typically the same topic run
before and after a creative change — pairs them, shuffles the order, and writes
a ballot with opaque ids. A second call tallies a filled-in ballot back to the
variants.

    scripts/blind_creative_compare.py ballot before.json after.json \
        --topic "AI probe evaluation" --out /tmp/ballot.json
    scripts/blind_creative_compare.py tally /tmp/ballot.json \
        --votes /tmp/votes.json

Input shape (either works): a list of ideas, or an object with a ``candidates``
/ ``ideas`` list. Each idea needs a ``title``; ``premise`` (or
``concept.premise``), ``hook`` and ``demonstration`` (or
``concept.demonstration``) are included when present.

The ballot records the mapping, so the tally is reproducible; the reviewer never
sees it. Nothing here scores quality on its own — that is a human judgement.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import random
import sys

DIMENSIONS = ("curiosity", "originality", "payoff", "feasibility", "would_watch")


def load_ideas(path: str) -> list[dict]:
    raw = json.loads(pathlib.Path(path).read_text())
    if isinstance(raw, dict):
        for key in ("candidates", "ideas", "items", "results"):
            if isinstance(raw.get(key), list):
                raw = raw[key]
                break
    if not isinstance(raw, list):
        raise SystemExit(f"{path}: expected a list of ideas or an object containing one")
    out = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}
        out.append({
            "title": str(item.get("title") or "").strip(),
            "premise": str(item.get("premise") or concept.get("premise") or "").strip(),
            "hook": str(item.get("hook") or "").strip(),
            "demonstration": str(item.get("demonstration")
                                or concept.get("demonstration") or "").strip(),
            "source": str(item.get("_variant") or ""),
        })
    return [row for row in out if row["title"]]


def make_ballot(before: list[dict], after: list[dict], topic: str,
                seed: int) -> dict:
    rng = random.Random(seed)
    pairs = []
    for index in range(max(len(before), len(after))):
        left = before[index] if index < len(before) else None
        right = after[index] if index < len(after) else None
        entries = []
        for variant, idea in (("before", left), ("after", right)):
            if idea:
                entries.append({"variant": variant, **idea})
        shown = entries[:]
        rng.shuffle(shown)
        pairs.append({
            "pair": index + 1,
            "ideas": [{"id": f"{index + 1}{'ab'[pos]}", **entry}
                      for pos, entry in enumerate(shown)],
        })
    return {
        "topic": topic,
        "seed": seed,
        "variants": {"before": "the earlier generation", "after": "the changed generation"},
        "dimensions": list(DIMENSIONS),
        "pairs": pairs,
    }


def cmd_ballot(args) -> int:
    before = load_ideas(args.before)
    after = load_ideas(args.after)
    if not before or not after:
        raise SystemExit("both files must contain at least one idea")
    ballot = make_ballot(before, after, args.topic, args.seed)
    out = pathlib.Path(args.out)
    out.write_text(json.dumps(ballot, indent=2, ensure_ascii=False) + "\n")
    # The reviewer's copy has no variant labels; the mapping stays in the file
    # the tally reads, under a key the ballot display never shows.
    reviewer = {k: v for k, v in ballot.items() if k != "variants"}
    for pair in reviewer["pairs"]:
        for idea in pair["ideas"]:
            idea.pop("variant", None)
            idea.pop("source", None)
    review_path = out.with_name(out.stem + "-review" + out.suffix)
    review_path.write_text(json.dumps(reviewer, indent=2, ensure_ascii=False) + "\n")
    print(f"ballot: {len(ballot['pairs'])} pair(s) -> {out}")
    print(f"reviewer copy (no variant labels): {review_path}")
    return 0


def cmd_tally(args) -> int:
    ballot = json.loads(pathlib.Path(args.ballot).read_text())
    votes = json.loads(pathlib.Path(args.votes).read_text())
    # votes: {"<pair><id>": {"winner": true, "curiosity": 3, ...}} or
    #        {"<pair><id>": 3} for a single overall score.
    mapping = {}
    for pair in ballot["pairs"]:
        for idea in pair["ideas"]:
            mapping[f"{pair['pair']}{idea['id'][-1]}"] = idea["variant"]
    tally: dict[str, dict] = {}
    for key, vote in votes.items():
        variant = mapping.get(str(key))
        if variant is None:
            continue
        slot = tally.setdefault(variant, {"ideas": 0, "wins": 0,
                                          "scores": {d: [] for d in DIMENSIONS}})
        slot["ideas"] += 1
        if isinstance(vote, dict):
            if vote.get("winner"):
                slot["wins"] += 1
            for dim in DIMENSIONS:
                value = vote.get(dim)
                if isinstance(value, (int, float)):
                    slot["scores"][dim].append(float(value))
        elif isinstance(vote, (int, float)):
            slot["scores"]["would_watch"].append(float(vote))
    print(json.dumps({
        "topic": ballot.get("topic"),
        "variants": ballot.get("variants"),
        "tally": {
            v: {
                "ideas": s["ideas"],
                "wins": s["wins"],
                "win_rate": round(s["wins"] / s["ideas"], 3) if s["ideas"] else None,
                "means": {d: (round(sum(xs) / len(xs), 2) if xs else None)
                          for d, xs in s["scores"].items()},
            } for v, s in sorted(tally.items())
        },
    }, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("ballot", help="build a blind ballot from two idea files")
    b.add_argument("before")
    b.add_argument("after")
    b.add_argument("--topic", default="")
    b.add_argument("--seed", type=int, default=20261205)
    b.add_argument("--out", default="/tmp/blind-ballot.json")
    b.set_defaults(fn=cmd_ballot)
    t = sub.add_parser("tally", help="tally a filled-in ballot")
    t.add_argument("ballot")
    t.add_argument("--votes", required=True)
    t.set_defaults(fn=cmd_tally)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
