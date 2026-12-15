#!/usr/bin/env python3
"""Licence gate: fail if a non-allowlisted or copyleft source is recorded.

Checks:
  1. ``LICENSE_ALLOWLIST`` exists and is non-empty.
  2. Every entry in ``docs/mission-018/provenance/upstream-sources.json`` has a
     licence whose components are all allowlisted.
  3. No AGPL/GPL/SSPL/EPL/CDDL/CC-BY-NC identifier appears in the manifest.
  4. First-party files that carry an SPDX header are allowlisted.
  5. ``cargo about`` / ``license-checker`` run when available (advisory).

Exit code 1 means the tree must not ship. See docs/mission-018/license-gate.md.
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ALLOWLIST = ROOT / "LICENSE_ALLOWLIST"
MANIFEST = ROOT / "docs/mission-018/provenance/upstream-sources.json"

FORBIDDEN = re.compile(
    r"AGPL|GPL-2|GPL-3|LGPL-3|SSPL|EPL-|CDDL|CC-BY-NC|BUSL|Elastic-2|Proprietary",
    re.IGNORECASE,
)
SPDX = re.compile(r"SPDX-License-Identifier:\s*([^\s*]+)")
SCAN_DIRS = ["api", "web", "worker", "shared", "desktop/src-tauri/src", "scripts"]


def load_allowlist() -> set[str]:
    if not ALLOWLIST.is_file():
        return set()
    return {line.strip() for line in ALLOWLIST.read_text().splitlines()
            if line.strip() and not line.strip().startswith("#")}


def components(licence: str) -> list[str]:
    return [part.strip() for part in re.split(r"\bOR\b|\bAND\b", licence) if part.strip()]


def main() -> int:
    problems: list[str] = []
    allowed = load_allowlist()
    if not allowed:
        problems.append(f"{ALLOWLIST} is missing or empty")

    if MANIFEST.is_file():
        data = json.loads(MANIFEST.read_text())
        for src in data.get("sources", []):
            licence = str(src.get("licence") or "")
            repo = str(src.get("repository") or "?")
            if FORBIDDEN.search(licence) and str(src.get("use")) != "blocked-reference":
                problems.append(f"{repo}: licence {licence!r} is not allowlisted")
            for part in components(licence):
                if part not in allowed and str(src.get("use")) != "blocked-reference":
                    problems.append(f"{repo}: licence component {part!r} is not in LICENSE_ALLOWLIST")
    else:
        problems.append(f"{MANIFEST} is missing")

    for directory in SCAN_DIRS:
        base = ROOT / directory
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.name == "check_licenses.py":
                continue  # the detector's own pattern is not a source header
            if not path.is_file() or path.stat().st_size > 400_000:
                continue
            try:
                text = path.read_text(errors="ignore")
            except OSError:
                continue
            for match in SPDX.finditer(text):
                if match.group(1) not in allowed:
                    problems.append(f"{path}: SPDX {match.group(1)} is not allowlisted")

    # 6. A packaged runtime must carry its own licence notices. The docs claim
    # these ship inside the bundle; the artefact has to actually contain them.
    dist = ROOT / "desktop" / "runtime-dist"
    if dist.is_dir():
        required = (
            "runtime/ffmpeg/LICENSE.md", "runtime/ffmpeg/COPYING.GPLv2",
            "runtime/ffmpeg/COPYING.LGPLv2.1", "runtime/ffmpeg/SOURCE_OFFER.md",
            "runtime/python/LICENSE", "runtime/postgres/COPYRIGHT",
            "runtime/node/LICENSE",
        )
        for notice in required:
            if not (dist / notice).is_file():
                problems.append(
                    f"desktop/runtime-dist/{notice}: bundled licence notice is missing")

    if problems:
        print("LICENCE GATE FAILED")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print(f"licence gate ok ({len(allowed)} allowlisted licences, manifest checked)")
    # Advisory only: dependency trees are checked when the tools are installed.
    for cmd in (["cargo", "about", "generate"], ["npx", "license-checker", "--summary"]):
        try:
            subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
