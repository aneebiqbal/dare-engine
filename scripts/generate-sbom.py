#!/usr/bin/env python3
"""Generate a reviewable SBOM for the packaged desktop application.

Sources:
- Rust crates (Cargo.lock)
- Python packages actually bundled in runtime-dist/runtime/pysite
- Node dependencies declared by web/ and desktop/
- Bundled native runtimes and their licences (runtime-manifest.json)

Output: docs/cycle-9-SBOM.md
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIST = ROOT / "desktop" / "runtime-dist"


def rust_crates() -> list[tuple[str, str, str]]:
    text = (ROOT / "desktop" / "src-tauri" / "Cargo.lock").read_text()
    out = []
    for block in text.split("[[package]]")[1:]:
        name = re.search(r'name = "([^"]+)"', block)
        version = re.search(r'version = "([^"]+)"', block)
        source = re.search(r'source = "([^"]+)"', block)
        checksum = re.search(r'checksum = "([^"]+)"', block)
        if name and version:
            out.append((name.group(1), version.group(1),
                        (source.group(1) if source else "local")
                        + (f" sha256:{checksum.group(1)[:12]}" if checksum else "")))
    return sorted(out)


def python_packages() -> list[tuple[str, str, str, str]]:
    import importlib.metadata as md

    rows = []
    for dist in md.distributions(path=[str(DIST / "runtime" / "pysite")]):
        name = dist.metadata.get("Name", "?")
        version = dist.version or "?"
        license_ = (dist.metadata.get("License") or "").strip()
        if not license_:
            for classifier in dist.metadata.get_all("Classifier") or []:
                if classifier.startswith("License ::"):
                    license_ = classifier.rsplit("::", 1)[-1].strip()
                    break
        rows.append((name, version, license_ or "see package metadata", "pysite"))
    return sorted(rows)


def npm_deps() -> list[tuple[str, str, str]]:
    out = []
    for pkg in [ROOT / "web" / "package.json", ROOT / "desktop" / "package.json"]:
        data = json.loads(pkg.read_text())
        for section in ("dependencies", "devDependencies"):
            for name, version in (data.get(section) or {}).items():
                out.append((name, version, pkg.parent.name))
    return sorted(set(out))


def main() -> int:
    manifest = {}
    mp = DIST / "runtime-manifest.json"
    if mp.is_file():
        manifest = json.loads(mp.read_text())
    lines = ["# Cycle 9 — software bill of materials", ""]
    lines.append(f"Generated from `{DIST.relative_to(ROOT)}` and the repository manifests.")
    lines.append("")
    lines.append("## Bundled native runtimes")
    lines.append("")
    lines.append("| Component | Version | Source | Licence |")
    lines.append("| --- | --- | --- | --- |")
    for name, info in (manifest.get("runtimes") or {}).items():
        lines.append(f"| {name} | {info.get('version')} | {info.get('source')} | "
                     f"{info.get('license')} |")
    lines += ["", "## Python packages bundled in `runtime/pysite`", "",
              "| Package | Version | Licence | Origin |",
              "| --- | --- | --- | --- |"]
    try:
        for row in python_packages():
            lines.append("| " + " | ".join(row) + " |")
    except Exception as exc:  # pragma: no cover - diagnostic
        lines.append(f"| generation failed | {exc} | | |")
    lines += ["", "## Rust crates", "", "| Crate | Version | Source |",
              "| --- | --- | --- |"]
    for row in rust_crates():
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## Node dependencies", "", "| Package | Declared | App |",
              "| --- | --- | --- |"]
    for row in npm_deps():
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## Notes", "",
              "- Noto Naskh Arabic is bundled under SIL OFL 1.1; `OFL.txt` ships "
              "beside the font.",
              "- FFmpeg is LGPL-2.1-or-later with GPL-2.0 component enablement; "
              "its `LICENSE.md` and `COPYING.*` files are inside the runtime "
              "bundle.",
              "- PostgreSQL is distributed under the PostgreSQL Licence; its "
              "`COPYRIGHT` ships in the bundle.",
              "- Python is PSF-2.0; `COPYRIGHT` ships in the framework bundle.",
              "- This repository's own licence is unchanged pending owner "
              "decision."]
    out = ROOT / "docs" / "cycle-9-SBOM.md"
    out.write_text("\n".join(lines) + "\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
