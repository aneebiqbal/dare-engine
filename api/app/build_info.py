"""What code is this process actually running?

Production is deployed by rsync (no ``.git`` on the host), so a commit hash
cannot be read there. Instead the API hashes its own source: every ``*.py``
under the ``app`` package and every migration. The same digest is computed
from a checkout by ``scripts/source_digest.py``, so "did my fix reach
production?" is one comparison:

    python scripts/source_digest.py            # local main
    curl -s https://<host>/healthz/version     # deployed

The digest reveals no source content. Shared shims copied next to the package
(``llm_shared.py`` and friends) and generated files are outside it.
"""
from __future__ import annotations

import functools
import hashlib
import os

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))


def source_files(package_dir: str = PACKAGE_DIR) -> list[str]:
    """Relative paths (POSIX) of the hashed files, sorted."""
    out: list[str] = []
    for root, dirs, files in os.walk(package_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
        rel_root = os.path.relpath(root, package_dir)
        in_migrations = rel_root.split(os.sep)[0] == "migrations"
        for name in files:
            if name.endswith(".py") or (in_migrations and name.endswith(".sql")):
                rel = os.path.normpath(os.path.join(rel_root, name))
                out.append(rel.replace(os.sep, "/"))
    return sorted(out)


def source_digest(package_dir: str = PACKAGE_DIR) -> tuple[str, int]:
    """(sha256 hex of path + content of every source file, file count)."""
    digest = hashlib.sha256()
    files = source_files(package_dir)
    for rel in files:
        with open(os.path.join(package_dir, rel), "rb") as fh:
            body = fh.read()
        digest.update(rel.encode() + b"\0" + hashlib.sha256(body).digest())
    return digest.hexdigest(), len(files)


def latest_migration(package_dir: str = PACKAGE_DIR) -> str | None:
    names = [f for f in source_files(package_dir) if f.startswith("migrations/")]
    return names[-1].split("/", 1)[1] if names else None


@functools.lru_cache(maxsize=1)
def info() -> dict:
    """Computed once per process: the code it loaded at start-up."""
    digest, count = source_digest()
    return {
        "source_digest": digest,
        "source_files": count,
        "latest_migration": latest_migration(),
        # The commit a deploy shipped: CLIPDESK_BUILD_LABEL, else the RELEASE
        # file scripts/deploy-pm2.sh writes next to the package.
        "build_label": release_label(),
    }


def release_label(package_dir: str = PACKAGE_DIR) -> str | None:
    """The deployed commit, or None on a checkout that was never deployed."""
    label = (os.environ.get("CLIPDESK_BUILD_LABEL") or "").strip()
    if not label:
        try:
            with open(os.path.join(os.path.dirname(package_dir), "RELEASE"),
                      encoding="utf-8") as fh:
                label = fh.readline().strip()
        except OSError:
            label = ""
    return label[:80] or None
