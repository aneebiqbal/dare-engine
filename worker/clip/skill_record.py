"""Execution records for the `clip-scoring` skill, written by the media worker.

The API's skill runtime (api/app/skills) cannot run this skill — it executes
here, next to the model — so the worker writes the same `skill_executions`
row (migration 0096) itself: version from skills/clip-scoring/skill.json,
outcome, duration, model. Best effort and off the scoring path: a failed
INSERT (e.g. the migration is not applied yet) never affects a clip.
Hermetic in unit tests (``PYTEST_CURRENT_TEST``) and with
``CLIPDESK_SKILL_RECORDING=off``.
"""
from __future__ import annotations

import json
import os
import pathlib
import threading

_version_cache: dict[str, str] = {}

SQL = ("INSERT INTO skill_executions (skill, version, purpose, outcome, duration_ms, model, "
       "provider_calls, tokens, error, quality) VALUES ('clip-scoring', %s, 'production', %s, "
       "%s, %s, 1, 0, %s, %s)")


def enabled() -> bool:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return os.environ.get("CLIPDESK_SKILL_RECORDING", "on").lower() not in ("off", "0", "false")


def version(skill_dir: str | os.PathLike | None) -> str:
    key = str(skill_dir)
    if key not in _version_cache:
        try:
            data = json.loads((pathlib.Path(skill_dir) / "skill.json").read_text())
            _version_cache[key] = str(data.get("version") or "unversioned")
        except (OSError, ValueError, TypeError):
            _version_cache[key] = "unversioned"
    return _version_cache[key]


def row(skill_dir, outcome: str, duration_ms: int, model: str | None,
        error: str | None = None, quality: dict | None = None) -> tuple:
    return (version(skill_dir), outcome, int(duration_ms), model,
            (error or "")[:500] or None, json.dumps(quality or {}))


def record(skill_dir, outcome: str, duration_ms: int, model: str | None,
           error: str | None = None, quality: dict | None = None) -> None:
    if not enabled():
        return
    params = row(skill_dir, outcome, duration_ms, model, error, quality)

    def write() -> None:
        try:
            from worker_app import db

            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(SQL, params)
        except Exception:  # noqa: BLE001 - bookkeeping never affects a clip
            pass

    threading.Thread(target=write, name="clip-skill-record", daemon=True).start()
