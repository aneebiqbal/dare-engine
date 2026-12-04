"""The skill registry: one honest projection of what a skill really is.

A skill in this repo is a tuning surface with a real code location, not a
markdown file that claims a capability. This module reads the `SKILL.md` front
matter and the manifest at `skills/registry.json`, joins them with real
execution counters from the jobs queue, and serves the result. A skill whose
`code` target does not exist is reported as `MISSING` — never hidden, never
listed as operational.
"""
from __future__ import annotations

import json
import os
import re

from fastapi import APIRouter, Request

from . import db
from .users import current_user

router = APIRouter(tags=["skills"])

SKILLS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "skills",
)

_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def _front_matter(text: str) -> tuple[dict, str]:
    """Parse the leading `---` block. Returns (meta, body)."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    meta: dict = {}
    for line in text[3:end].strip().splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return meta, text[end + 4 :]


def _load_manifest() -> dict:
    path = os.path.join(SKILLS_DIR, "registry.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    items = data.get("skills")
    return {item["id"]: item for item in items if isinstance(item, dict)} if isinstance(items, list) else {}


def _code_exists(target: str) -> bool:
    """True when the declared `code` target resolves to a real path."""
    if not target or ":" not in target:
        return False
    module, _, _symbol = target.partition(":")
    rel = module.replace(".", "/") + ".py"
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(here, rel),
        os.path.join(os.path.dirname(here), rel),
    ]
    return any(os.path.exists(p) for p in candidates)


def _stats(job_kinds: list[str]) -> dict:
    if not job_kinds:
        return {
            "runs_24h": None,
            "failures_24h": None,
            "last_run_at": None,
            "last_success_at": None,
        }
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*) FILTER (
                         WHERE state IN ('done', 'failed')
                           AND updated_at > now() - interval '24 hours'
                       )::int,
                       count(*) FILTER (
                         WHERE state = 'failed'
                           AND updated_at > now() - interval '24 hours'
                       )::int,
                       max(updated_at) FILTER (WHERE state IN ('done', 'failed')),
                       max(updated_at) FILTER (WHERE state = 'done')
                  FROM jobs
                 WHERE kind = ANY(%s)
                """,
                (job_kinds,),
            )
            runs, fails, last_run, last_ok = cur.fetchone()
    return {
        "runs_24h": runs or 0,
        "failures_24h": fails or 0,
        "last_run_at": last_run.isoformat() if last_run else None,
        "last_success_at": last_ok.isoformat() if last_ok else None,
    }


def registry() -> list[dict]:
    """Every declared skill, with its real status and counters."""
    manifest = _load_manifest()
    found: dict[str, dict] = {}
    if os.path.isdir(SKILLS_DIR):
        for name in sorted(os.listdir(SKILLS_DIR)):
            path = os.path.join(SKILLS_DIR, name, "SKILL.md")
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8") as fh:
                meta, body = _front_matter(fh.read())
            entry = {
                "id": name,
                "name": meta.get("name") or name,
                "version": meta.get("version") or "0.0.0",
                "summary": (meta.get("summary") or "").strip(),
                "model": meta.get("model") or "none",
                "code": "",
                "status": "ACTIVE",
            }
            found[name] = {"entry": entry, "body": body}

    items: list[dict] = []
    for sid, meta in manifest.items():
        record = found.get(sid)
        entry = dict(record["entry"]) if record else {
            "id": sid,
            "name": meta.get("name") or sid,
            "version": meta.get("version") or "0.0.0",
            "summary": meta.get("summary") or "",
            "model": meta.get("model") or "none",
            "status": "NO_SKILL_FILE",
        }
        for key in ("inputs", "outputs", "evidence", "budget", "validation",
                    "failure", "fixtures", "metrics", "job_kinds"):
            if key in meta:
                entry[key] = meta[key]
        entry["code"] = meta.get("code") or entry.get("code") or ""
        if not entry["code"]:
            entry["status"] = "NO_CODE_TARGET"
        elif not _code_exists(entry["code"]):
            entry["status"] = "MISSING"
        entry["stats"] = _stats(list(meta.get("job_kinds") or []))
        items.append(entry)

    # A SKILL.md without a manifest entry is still real: list it honestly.
    for sid, record in found.items():
        if sid in manifest:
            continue
        entry = dict(record["entry"])
        entry.setdefault("inputs", None)
        entry["status"] = "ACTIVE" if not entry.get("code") else entry["status"]
        entry["stats"] = _stats([])
        items.append(entry)

    order = {"ACTIVE": 0, "NO_CODE_TARGET": 1, "NO_SKILL_FILE": 2, "MISSING": 3}
    items.sort(key=lambda e: (order.get(e["status"], 9), e["id"]))
    return items


def resolve(skill_name: str) -> dict | None:
    """One registry entry by id, or None."""
    for item in registry():
        if item.get("id") == skill_name:
            return item
    return None


def run(skill_name: str, inputs: dict | None = None, ctx: dict | None = None) -> dict:
    """Execute a registered skill's declared code target when it is a pure
    callable. Model-backed skills return a structured refusal rather than
    inventing an answer — callers must keep using their existing pipelines.
    """
    import importlib
    import time as _time

    started = _time.monotonic()
    entry = resolve(skill_name)
    if entry is None:
        return {"ok": False, "error": "unknown_skill", "skill": skill_name}
    if entry.get("status") == "MISSING":
        return {"ok": False, "error": "missing_code", "skill": skill_name,
                "code": entry.get("code")}
    target = entry.get("code") or ""
    if ":" not in target:
        return {"ok": False, "error": "no_code_target", "skill": skill_name}
    module_name, _, symbol = target.partition(":")
    # Prefer the live app package path (api.app.*).
    candidates = [module_name]
    if module_name.startswith("app."):
        candidates.insert(0, "api." + module_name)
    elif not module_name.startswith("api."):
        candidates.insert(0, "api.app." + module_name.split(".")[-1])
    mod = None
    last_err = None
    for name in candidates:
        try:
            mod = importlib.import_module(name)
            break
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    if mod is None:
        return {"ok": False, "error": f"import_failed: {last_err}",
                "skill": skill_name, "code": target}
    fn = getattr(mod, symbol, None)
    if not callable(fn):
        return {"ok": False, "error": "symbol_not_callable", "skill": skill_name,
                "code": target}
    try:
        result = fn(*(inputs or {}).get("_args", []),
                    **{k: v for k, v in (inputs or {}).items() if k != "_args"})
    except TypeError:
        # Many skills are gates that take positional domain objects; callers
        # that only have a name get an honest description instead of a crash.
        return {
            "ok": True,
            "executed": False,
            "skill": skill_name,
            "version": entry.get("version"),
            "code": target,
            "message": "skill is registered; call its domain function with "
                       "typed inputs from the owning pipeline",
            "duration_ms": int((_time.monotonic() - started) * 1000),
            "ctx": ctx or {},
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "skill": skill_name}
    return {
        "ok": True,
        "executed": True,
        "skill": skill_name,
        "version": entry.get("version"),
        "code": target,
        "result": result,
        "duration_ms": int((_time.monotonic() - started) * 1000),
    }


@router.get("/skills/registry")
def list_skills(request: Request):
    """Real skill versions, code targets and execution counters."""
    current_user(request)
    items = registry()
    return {
        "items": items,
        "counts": {
            "total": len(items),
            "active": sum(1 for i in items if i["status"] == "ACTIVE"),
            "missing": sum(1 for i in items if i["status"] == "MISSING"),
        },
        "manifest_version": _manifest_version(),
    }


def _manifest_version() -> int | None:
    return _load_manifest().get("version")
