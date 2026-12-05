#!/usr/bin/env python3
"""Device-side storage maintenance. Dry run by default.

Removes only what is regenerable or abandoned:

  * Hugging Face cache repos with no blobs (an interrupted download)
  * render scratch dirs (``m1-render-*``) older than ``--render-age`` days
  * worker log files older than ``--log-age`` days
  * ``__pycache__`` / ``.pytest_cache`` in this checkout

It never touches model weights, creator files, recordings, databases or
credentials. Pass ``--apply`` to commit; the default prints what it would
remove and the disk that would be reclaimed.

    .venv/bin/python scripts/runtime_maintenance.py            # dry run
    .venv/bin/python scripts/runtime_maintenance.py --apply
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
HF_HUB = pathlib.Path.home() / ".cache" / "huggingface" / "hub"
LOG_DIR = pathlib.Path.home() / "Library" / "Logs" / "Clipdesk"
STATE_PATH = pathlib.Path.home() / ".clipdesk" / "maintenance.json"


def _age_days(path: pathlib.Path) -> float:
    try:
        return (time.time() - path.stat().st_mtime) / 86400.0
    except OSError:
        return 0.0


def _incomplete_hf_repos() -> list[pathlib.Path]:
    """Cached model dirs with no blobs: a download that never completed."""
    if not HF_HUB.is_dir():
        return []
    out = []
    for repo in HF_HUB.glob("models--*"):
        blobs = repo / "blobs"
        if not blobs.is_dir() or not any(blobs.iterdir()):
            out.append(repo)
    return out


def _old(path: pathlib.Path, days: float) -> bool:
    return _age_days(path) >= days


def sweep(apply: bool, render_age: float, log_age: float) -> dict:
    """Return a JSON-able report; mutate only when ``apply``."""
    removed: list[str] = []
    reclaimed = 0

    def drop(path: pathlib.Path) -> None:
        nonlocal reclaimed
        try:
            size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) \
                if path.is_dir() else path.stat().st_size
        except OSError:
            size = 0
        if apply:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        removed.append(str(path))
        reclaimed += size

    # Interrupted Hugging Face downloads.
    for repo in _incomplete_hf_repos():
        drop(repo)

    # Render scratch from a finished or abandoned render.
    for scratch in ROOT.glob("m1-render-*"):
        if scratch.is_dir() and _old(scratch, render_age):
            drop(scratch)

    # Rotated worker logs.
    if LOG_DIR.is_dir():
        for log in list(LOG_DIR.glob("*.log")) + list(LOG_DIR.glob("*.log.*")):
            if _old(log, log_age):
                drop(log)

    # Python caches in this checkout (never the virtualenv or node_modules).
    if apply:
        skip = (".venv", "node_modules")
        caches = [p for p in ROOT.rglob("__pycache__")
                  if not any(part in skip for part in p.parts)]
        caches.append(ROOT / ".pytest_cache")
        for cache in caches:
            if cache.is_dir():
                shutil.rmtree(cache, ignore_errors=True)

    total, used, free = shutil.disk_usage(str(ROOT))
    return {
        "mode": "apply" if apply else "dry-run",
        "removed": removed,
        "reclaimed_bytes": reclaimed,
        "disk": {"total_gb": round(total / 1e9, 1), "used_gb": round(used / 1e9, 1),
                 "free_gb": round(free / 1e9, 1)},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true", help="commit the removals")
    ap.add_argument("--render-age", type=float, default=7.0,
                    help="remove render scratch older than this many days")
    ap.add_argument("--log-age", type=float, default=30.0,
                    help="remove worker logs older than this many days")
    ap.add_argument("--json", action="store_true", help="JSON output only")
    args = ap.parse_args(argv)
    report = sweep(args.apply, args.render_age, args.log_age)
    report["ran_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, indent=1))
        tmp.replace(STATE_PATH)
    except OSError:
        pass
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print(f"[{report['mode']}] would reclaim "
              f"{report['reclaimed_bytes'] / 1e6:.1f} MB from {len(report['removed'])} path(s)")
        for path in report["removed"]:
            print(f"  {path}")
        print(f"disk free: {report['disk']['free_gb']} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
