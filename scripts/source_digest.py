#!/usr/bin/env python3
"""Print the API source digest of a checkout, to compare with a deployment.

    python scripts/source_digest.py                 # working tree
    python scripts/source_digest.py --rev main      # a commit, without checking it out
    python scripts/source_digest.py --compare https://clipdesk.example/healthz/version

The digest matches ``GET /healthz/version`` (api/app/build_info.py) when the
deployed ``api/app`` package is byte-identical to the one hashed here.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api" / "app"))

import build_info  # noqa: E402  (stdlib-only module, imported standalone)


def digest_of_rev(rev: str) -> tuple[str, int]:
    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "-C", str(ROOT), "archive", rev, "api/app"],
                                 check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", tmp], input=archive, check=True)
        return build_info.source_digest(str(pathlib.Path(tmp) / "api" / "app"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rev", help="hash a git revision instead of the working tree")
    parser.add_argument("--compare", help="a deployed /healthz/version URL to compare with")
    args = parser.parse_args()
    if args.rev:
        digest, count = digest_of_rev(args.rev)
    else:
        digest, count = build_info.source_digest(str(ROOT / "api" / "app"))
    out = {"source_digest": digest, "source_files": count, "rev": args.rev or "working tree"}
    if args.compare:
        with urllib.request.urlopen(args.compare, timeout=15) as response:  # noqa: S310 - operator URL
            remote = json.load(response)
        out["deployed"] = remote
        out["match"] = remote.get("source_digest") == digest
    print(json.dumps(out, indent=2))
    return 0 if out.get("match", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
