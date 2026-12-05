#!/usr/bin/env python3
"""Regenerate docs/ui/screenshots/<phase>/manifest.json from the PNGs on disk.

Index rows are slug/theme/size/file. Extra fields (final_url, errors,
auth_fail) are preserved from an existing manifest when the same file is
already indexed, so re-running never loses the capture evidence.

    scripts/ui_manifest.py docs/ui/screenshots/after
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

dir_ = pathlib.Path(sys.argv[1])
manifest = dir_ / "manifest.json"
previous: dict[str, dict] = {}
if manifest.exists():
    try:
        for row in json.loads(manifest.read_text()):
            previous[row.get("file", "")] = row
    except Exception:
        previous = {}

entries = []
for f in sorted(dir_.glob("*.png")):
    m = re.match(r"(.+)-(light|dark)-(\d+x\d+)\.png$", f.name)
    if not m:
        continue
    slug, theme, size = m.groups()
    path = str(f.resolve())
    row = previous.get(path, {})
    row.update({"slug": slug, "theme": theme, "size": size, "file": path})
    entries.append(row)
manifest.write_text(json.dumps(entries, indent=2))
print(f"{dir_}: {len(entries)} entries")
