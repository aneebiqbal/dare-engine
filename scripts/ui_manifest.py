#!/usr/bin/env python3
"""Regenerate docs/ui/screenshots/<phase>/manifest.json from the PNGs on disk.

The capture script appends; this rewrites a clean index so the ledger and any
review can trust it. Usage: ui_manifest.py <phase-dir>
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

dir_ = pathlib.Path(sys.argv[1])
entries = []
for f in sorted(dir_.glob("*.png")):
    m = re.match(r"(.+)-(light|dark)-(\d+x\d+)\.png$", f.name)
    if not m:
        continue
    slug, theme, size = m.groups()
    entries.append({
        "slug": slug,
        "theme": theme,
        "size": size,
        "file": str(f.resolve()),
    })
(dir_ / "manifest.json").write_text(json.dumps(entries, indent=2))
print(f"{dir_}: {len(entries)} entries")
