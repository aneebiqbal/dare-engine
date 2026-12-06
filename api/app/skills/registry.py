"""Skill registry: manifests on disk + the Python function that executes each.

A skill is registered when BOTH exist: a manifest (``skills/<name>/skill.json``
or one passed to ``register``) and an executable implementation. Nothing here
lists a skill that cannot run: a manifest without an implementation is
reported by ``unregistered_manifests()`` as "not built", never as operational.
"""
from __future__ import annotations

import importlib
import json
import os
import pathlib
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

# Where skill directories live. The API image copies the repository's
# ``skills/`` to /app/skills; a checkout reads it from the repository root.
_HERE = pathlib.Path(__file__).resolve()


def skills_dir() -> pathlib.Path | None:
    candidates = [
        os.environ.get("CLIPDESK_SKILLS_DIR") or "",
        str(_HERE.parents[2] / "skills"),   # /app/app/skills -> /app/skills
        str(_HERE.parents[3] / "skills"),   # <repo>/api/app/skills -> <repo>/skills
    ]
    for c in candidates:
        if c and (pathlib.Path(c) / "README.md").exists():
            return pathlib.Path(c)
    for c in candidates:
        if c and pathlib.Path(c).is_dir():
            return pathlib.Path(c)
    return None


RUNTIMES = ("api", "media_worker")

REQUIRED_MANIFEST_KEYS = ("name", "version", "description", "input_schema",
                          "output_schema", "allowed_tools", "evidence", "model",
                          "budget", "failure")

# Tools a skill may be granted. A manifest naming anything else is refused, so
# a skill cannot grant itself a capability the runtime does not mediate.
KNOWN_TOOLS = ("model", "evidence_store", "web_search", "memory_read",
               "memory_write")


class ManifestError(ValueError):
    pass


@dataclass
class Skill:
    name: str
    version: str
    description: str
    manifest: dict
    impl: Callable[[dict, Any], dict] | None
    runtime: str = "api"
    manifest_path: str | None = None
    owner: str = "F"

    @property
    def input_schema(self) -> dict:
        return self.manifest.get("input_schema") or {"type": "object"}

    @property
    def output_schema(self) -> dict:
        return self.manifest.get("output_schema") or {"type": "object"}

    @property
    def allowed_tools(self) -> tuple[str, ...]:
        return tuple(self.manifest.get("allowed_tools") or ())

    @property
    def budget(self) -> dict:
        return dict(self.manifest.get("budget") or {})

    @property
    def params(self) -> dict:
        return dict((self.manifest.get("params") or {}).get("defaults") or {})

    @property
    def param_bounds(self) -> dict:
        return dict((self.manifest.get("params") or {}).get("bounds") or {})

    def public(self) -> dict:
        m = self.manifest
        return {
            "name": self.name, "version": self.version,
            "description": self.description, "runtime": self.runtime,
            "owner": self.owner,
            "implementation": m.get("implementation"),
            "call_sites": m.get("call_sites") or [],
            "allowed_tools": list(self.allowed_tools),
            "evidence": m.get("evidence") or {},
            "model": m.get("model") or {},
            "budget": self.budget,
            "failure": m.get("failure") or {},
            "params": {"defaults": self.params, "bounds": self.param_bounds},
            "validation": m.get("validation") or {},
            "metrics": m.get("metrics") or [],
            "manifest_path": self.manifest_path,
        }


_lock = threading.RLock()
_skills: dict[str, Skill] = {}
_builtins_loaded = False


def validate_manifest(manifest: dict) -> dict:
    missing = [k for k in REQUIRED_MANIFEST_KEYS if k not in manifest]
    if missing:
        raise ManifestError(f"manifest is missing {', '.join(missing)}")
    unknown = [t for t in manifest.get("allowed_tools") or [] if t not in KNOWN_TOOLS]
    if unknown:
        raise ManifestError(f"unknown tools: {', '.join(unknown)}")
    budget = manifest.get("budget") or {}
    for key in ("max_seconds", "max_tokens", "max_provider_calls"):
        if key not in budget:
            raise ManifestError(f"budget.{key} is required")
    if manifest.get("runtime", "api") not in RUNTIMES:
        raise ManifestError("runtime must be one of " + ", ".join(RUNTIMES))
    bounds = (manifest.get("params") or {}).get("bounds") or {}
    defaults = (manifest.get("params") or {}).get("defaults") or {}
    for key in defaults:
        if key not in bounds:
            raise ManifestError(f"param {key!r} has no declared bounds")
    from .runtime import params_within_bounds  # local: avoids an import cycle
    problems = params_within_bounds(defaults, bounds)
    if problems:
        raise ManifestError("default params out of bounds: " + "; ".join(problems))
    try:
        import jsonschema

        jsonschema.Draft7Validator.check_schema(manifest["input_schema"])
        jsonschema.Draft7Validator.check_schema(manifest["output_schema"])
    except Exception as exc:  # noqa: BLE001
        raise ManifestError(f"invalid schema: {exc}") from exc
    return manifest


def load_manifest(name: str) -> tuple[dict, str] | None:
    root = skills_dir()
    if root is None:
        return None
    path = root / name / "skill.json"
    if not path.exists():
        return None
    with open(path) as fh:
        return json.load(fh), str(path)


def _resolve(pointer: str) -> Callable:
    module, _, attr = pointer.partition(":")
    mod = importlib.import_module(module)
    return getattr(mod, attr)


def register(name: str, fn: Callable[[dict, Any], dict] | None = None, *,
             manifest: dict | None = None, owner: str = "F",
             replace: bool = False) -> Skill:
    """Register an executable skill.

    ``fn(inputs: dict, ctx: SkillContext) -> dict``. ``manifest`` defaults to
    ``skills/<name>/skill.json``; when the manifest names an
    ``implementation`` ("module:function") and ``fn`` is None, that is used.
    Raises ``ManifestError`` for an incomplete manifest — a skill without a
    declared schema, budget and failure policy is never registered.
    """
    path = None
    if manifest is None:
        loaded = load_manifest(name)
        if loaded is None:
            raise ManifestError(f"no manifest for skill {name!r}")
        manifest, path = loaded
    manifest = validate_manifest(dict(manifest))
    if manifest["name"] != name:
        raise ManifestError(f"manifest name {manifest['name']!r} != {name!r}")
    runtime = manifest.get("runtime", "api")
    if fn is None and runtime == "api":
        pointer = manifest.get("implementation") or ""
        if not pointer or ":" not in pointer:
            raise ManifestError(f"skill {name!r} has no executable implementation")
        fn = _resolve(pointer)
    skill = Skill(name=name, version=str(manifest["version"]),
                  description=manifest["description"], manifest=manifest,
                  impl=fn, runtime=runtime, manifest_path=path, owner=owner)
    with _lock:
        if name in _skills and not replace:
            existing = _skills[name]
            if existing.impl is not fn or existing.version != skill.version:
                raise ManifestError(f"skill {name!r} is already registered")
        _skills[name] = skill
    return skill


def unregister(name: str) -> None:
    with _lock:
        _skills.pop(name, None)


def _ensure_builtins() -> None:
    global _builtins_loaded
    if _builtins_loaded:
        return
    with _lock:
        if _builtins_loaded:
            return
        _builtins_loaded = True
        from . import builtin

        builtin.register_all()


def get(name: str) -> Skill | None:
    _ensure_builtins()
    return _skills.get(name)


def all_skills() -> list[Skill]:
    _ensure_builtins()
    return sorted(_skills.values(), key=lambda s: s.name)


def load_errors() -> dict[str, str]:
    _ensure_builtins()
    from . import builtin

    return dict(builtin.LOAD_ERRORS)


def unregistered_manifests() -> list[dict]:
    """Skill directories on disk that are not registered: shown as not built."""
    _ensure_builtins()
    root = skills_dir()
    if root is None:
        return []
    out = []
    for path in sorted(root.iterdir()):
        if not path.is_dir() or path.name in _skills:
            continue
        has_manifest = (path / "skill.json").exists()
        out.append({"name": path.name, "status": "not built",
                    "has_manifest": has_manifest,
                    "reason": load_errors().get(path.name)
                    or ("no executable implementation registered" if has_manifest
                        else "documentation only (no skill.json)")})
    return out
