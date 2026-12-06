"""Skill runtime: ``run(name, inputs, ctx)``.

Every call validates its input and output against the manifest's JSON
schemas, checks the declared evidence requirement, mediates tool use and the
provider-call/token budget through the context, and records one execution
row (version, outcome, duration, model, usage, error).

Two modes:

- ``strict`` (default): an invalid input/output raises; the skill's own
  failure is re-raised after it is recorded.
- ``observe``: for call sites that already existed before skills were
  executable. An invalid input or output is recorded as such but the
  function's behaviour is unchanged (it still runs; its output is still
  returned). Exceptions from the implementation are still re-raised, exactly
  as the direct call would have.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import jsonschema

from . import recorder, registry

OUTCOMES = ("ok", "error", "invalid_input", "invalid_output",
            "insufficient_evidence", "budget_exceeded", "permission_denied",
            "interrupted")
# Control flow, not failure: a run parked for a local worker, cancelled by
# the owner or out of run budget resumes or stops by design.
INTERRUPTS = ("RemotePending", "RunCancelled", "RunBudgetSpent")
PURPOSES = ("production", "evaluation", "test", "manual")


class SkillError(RuntimeError):
    outcome = "error"


class SkillUnavailable(SkillError):
    outcome = "error"


class SkillInputError(SkillError):
    outcome = "invalid_input"


class SkillOutputError(SkillError):
    outcome = "invalid_output"


class SkillBudgetExceeded(SkillError):
    outcome = "budget_exceeded"


class SkillPermissionError(SkillError):
    outcome = "permission_denied"


class SkillInsufficientEvidence(SkillError):
    outcome = "insufficient_evidence"


@dataclass
class SkillContext:
    """What a skill implementation may use. Built by ``run``."""
    user_id: str | None = None
    channel_id: str | None = None
    run_id: str | None = None
    purpose: str = "production"
    mode: str = "strict"
    params_override: dict | None = None
    record: bool = True
    # Filled by the runtime:
    skill: Any = None
    version: str = ""
    params: dict = field(default_factory=dict)
    model: str | None = None
    provider_calls: int = 0
    tokens: int = 0
    metrics: dict = field(default_factory=dict)
    started: float = 0.0
    tools_used: list = field(default_factory=list)

    @property
    def deadline(self) -> float:
        """Monotonic deadline from the manifest's time budget."""
        return self.started + float(self.skill.budget.get("max_seconds") or 0)

    def remaining(self) -> float:
        return max(0.0, self.deadline - time.monotonic())

    def use_tool(self, tool: str) -> None:
        """Declare a tool use. Refused unless the manifest allows it."""
        if tool not in self.skill.allowed_tools:
            raise SkillPermissionError(
                f"skill {self.skill.name!r} is not allowed to use {tool!r}")
        if tool not in self.tools_used:
            self.tools_used.append(tool)

    def charge(self, *, provider_calls: int = 0, tokens: int = 0) -> None:
        """Account for usage BEFORE making a call; refuses past the budget."""
        budget = self.skill.budget
        if provider_calls:
            self.use_tool("model")
        calls = self.provider_calls + int(provider_calls)
        toks = self.tokens + int(tokens)
        if budget.get("enforce", "pre_call") == "pre_call":
            if calls > int(budget.get("max_provider_calls") or 0):
                raise SkillBudgetExceeded(
                    f"{self.skill.name}: provider-call budget "
                    f"{budget.get('max_provider_calls')} would be exceeded")
            if toks > int(budget.get("max_tokens") or 0) > 0:
                raise SkillBudgetExceeded(
                    f"{self.skill.name}: token budget {budget.get('max_tokens')} "
                    "would be exceeded")
        self.provider_calls, self.tokens = calls, toks

    def observe_usage(self, *, provider_calls: int = 0, tokens: int = 0) -> None:
        """Usage a wrapped legacy function reports after the fact."""
        self.provider_calls += int(provider_calls)
        self.tokens += int(tokens)

    def model_for(self) -> str | None:
        """The model routing hint resolved against settings (never a secret)."""
        hint = self.skill.manifest.get("model") or {}
        try:
            from ..config import settings
        except Exception:  # noqa: BLE001
            return None
        for key in hint.get("settings") or []:
            value = getattr(settings, key, "") or ""
            if value:
                return value
        if hint.get("required") or "model" in (self.skill.allowed_tools or ()):
            # No stage-specific model configured: the paired device's default
            # model answers (its name is reported by the device, not here).
            return "device default"
        return None


def params_within_bounds(params: dict, bounds: dict) -> list[str]:
    """Problems with ``params`` against declared ``bounds``; empty when fine.

    The only things an improvement candidate may change are these declared,
    bounded parameters: numbers in a range, short text, short string lists and
    a few short examples. Anything else is refused here.
    """
    problems = []
    for key, value in (params or {}).items():
        spec = (bounds or {}).get(key)
        if spec is None:
            problems.append(f"{key}: not a declared parameter")
            continue
        kind = spec.get("type")
        if kind in ("number", "integer"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                problems.append(f"{key}: must be a number")
                continue
            if kind == "integer" and int(value) != value:
                problems.append(f"{key}: must be an integer")
            if value < spec.get("min", float("-inf")) or value > spec.get("max", float("inf")):
                problems.append(f"{key}: {value} outside [{spec.get('min')}, {spec.get('max')}]")
        elif kind == "text":
            if not isinstance(value, str):
                problems.append(f"{key}: must be text")
            elif len(value) > int(spec.get("max_length") or 0):
                problems.append(f"{key}: longer than {spec.get('max_length')} characters")
        elif kind == "string_list":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                problems.append(f"{key}: must be a list of strings")
            elif len(value) > int(spec.get("max_items") or 0):
                problems.append(f"{key}: more than {spec.get('max_items')} items")
            elif any(len(v) > int(spec.get("max_length") or 200) for v in value):
                problems.append(f"{key}: an item is too long")
        elif kind == "examples":
            if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
                problems.append(f"{key}: must be a list of example objects")
            elif len(value) > int(spec.get("max_items") or 0):
                problems.append(f"{key}: more than {spec.get('max_items')} examples")
            elif any(len(str(v)) > int(spec.get("max_length") or 600) for v in value):
                problems.append(f"{key}: an example is too long")
        elif kind == "enum":
            if value not in (spec.get("values") or []):
                problems.append(f"{key}: not one of {spec.get('values')}")
        else:
            problems.append(f"{key}: unsupported parameter type {kind!r}")
    return problems


# --- active versions (params) -------------------------------------------------

_ACTIVE_TTL = 60.0
_active_cache: dict[str, tuple[float, dict | None]] = {}
_active_lock = threading.Lock()


def _hermetic() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) or \
        os.environ.get("CLIPDESK_SKILL_RECORDING", "on").lower() in ("off", "0", "false")


def active_version(name: str) -> dict | None:
    """The owner-approved active version row, if any (cached briefly)."""
    if _hermetic():
        return None
    now = time.monotonic()
    with _active_lock:
        hit = _active_cache.get(name)
        if hit and now - hit[0] < _ACTIVE_TTL:
            return hit[1]
    row = None
    try:
        from .. import db

        rows = db.read(
            "SELECT version, params FROM skill_versions WHERE skill = %s "
            "AND status = 'active' ORDER BY activated_at DESC NULLS LAST LIMIT 1",
            (name,))
        if rows:
            row = {"version": rows[0][0], "params": rows[0][1] or {}}
    except Exception:  # noqa: BLE001 - before migration 0096: manifest defaults
        row = None
    with _active_lock:
        _active_cache[name] = (now, row)
    return row


def invalidate_active(name: str | None = None) -> None:
    with _active_lock:
        if name is None:
            _active_cache.clear()
        else:
            _active_cache.pop(name, None)


# --- run -----------------------------------------------------------------------

def _context(ctx) -> SkillContext:
    if isinstance(ctx, SkillContext):
        return ctx
    ctx = dict(ctx or {})
    known = {k: ctx[k] for k in ("user_id", "channel_id", "run_id", "purpose",
                                 "mode", "params_override", "record") if k in ctx}
    for key in ("user_id", "channel_id", "run_id"):
        if known.get(key) is not None:
            known[key] = str(known[key])
    return SkillContext(**known)


def _first_error(schema: dict, value) -> str | None:
    validator = jsonschema.Draft7Validator(schema)
    error = next(iter(validator.iter_errors(value)), None)
    if error is None:
        return None
    where = "/".join(str(p) for p in error.absolute_path) or "(root)"
    return f"{where}: {error.message}"[:300]


def _evidence_ok(skill, inputs: dict) -> bool:
    spec = skill.manifest.get("evidence") or {}
    if not spec.get("required"):
        return True
    items = inputs.get(spec.get("field") or "records") or []
    return len(items) >= int(spec.get("min_items") or 1)


def run(name: str, inputs: dict, ctx=None) -> dict:
    """Execute a registered skill. See the module docstring for modes."""
    skill = registry.get(name)
    if skill is None:
        raise SkillUnavailable(f"skill {name!r} is not registered")
    if skill.runtime != "api" or skill.impl is None:
        raise SkillUnavailable(f"skill {name!r} executes in the {skill.runtime}")
    ctx = _context(ctx)
    if ctx.purpose not in PURPOSES:
        ctx.purpose = "production"
    ctx.skill = skill
    ctx.started = time.monotonic()
    active = None if ctx.params_override is not None else active_version(name)
    params = dict(skill.params)
    if ctx.params_override is not None:
        problems = params_within_bounds(ctx.params_override, skill.param_bounds)
        if problems:
            raise SkillInputError("params out of bounds: " + "; ".join(problems))
        params.update(ctx.params_override)
        ctx.version = str(ctx.params_override.get("__version__") or f"{skill.version}+candidate")
    elif active:
        # An activated version only ever holds params that passed the bounds
        # check at proposal time; re-check so a hand-edited row cannot widen them.
        if not params_within_bounds(active["params"], skill.param_bounds):
            params.update(active["params"])
        ctx.version = str(active["version"])
    else:
        ctx.version = skill.version
    params.pop("__version__", None)
    ctx.params = params
    ctx.model = ctx.model_for()
    observe = ctx.mode == "observe"
    flags: dict = {}

    def finish(outcome: str, error: str | None = None) -> None:
        duration_ms = int((time.monotonic() - ctx.started) * 1000)
        max_s = float(skill.budget.get("max_seconds") or 0)
        quality = dict(ctx.metrics)
        quality.update(flags)
        if max_s and duration_ms > max_s * 1000:
            quality["over_time_budget"] = True
        if ctx.tools_used:
            quality["tools"] = list(ctx.tools_used)
        if ctx.record:
            recorder.record({
                "skill": name, "version": ctx.version, "purpose": ctx.purpose,
                "outcome": outcome, "duration_ms": duration_ms,
                "model": ctx.model if "model" in ctx.tools_used
                or skill.manifest.get("model", {}).get("required") else None,
                "provider_calls": ctx.provider_calls, "tokens": ctx.tokens,
                "error": (error or "")[:500] or None, "quality": quality,
                "run_id": ctx.run_id, "user_id": ctx.user_id,
                "channel_id": ctx.channel_id,
            })

    problem = _first_error(skill.input_schema, inputs)
    if problem:
        if not observe:
            finish("invalid_input", problem)
            raise SkillInputError(f"{name}: {problem}")
        flags["input_schema_violation"] = problem
    if not _evidence_ok(skill, inputs):
        spec = skill.manifest.get("evidence") or {}
        if spec.get("on_missing") == "refuse" and not observe:
            finish("insufficient_evidence", "declared evidence requirement not met")
            raise SkillInsufficientEvidence(
                f"{name}: needs at least {spec.get('min_items') or 1} "
                f"item(s) in {spec.get('field') or 'records'}")
        flags["insufficient_evidence"] = True
    try:
        output = skill.impl(inputs, ctx)
    except SkillError as exc:
        finish(exc.outcome, str(exc))
        raise
    except Exception as exc:
        if type(exc).__name__ in INTERRUPTS:
            finish("interrupted", type(exc).__name__)
        else:
            finish("error", f"{type(exc).__name__}: {exc}")
        raise
    problem = _first_error(skill.output_schema, output)
    if problem:
        if not observe:
            finish("invalid_output", problem)
            raise SkillOutputError(f"{name}: {problem}")
        finish("invalid_output", problem)
        return output
    outcome = "insufficient_evidence" if flags.get("insufficient_evidence") else "ok"
    if outcome == "ok" and flags.get("input_schema_violation"):
        outcome = "invalid_input"
    finish(outcome, flags.get("input_schema_violation"))
    return output


def run_or(name: str, inputs: dict, ctx, direct: Callable[[], dict]) -> dict:
    """For pre-existing call sites: run as a recorded skill in observe mode,
    or call ``direct()`` when the skill is not registered (e.g. manifests not
    deployed). Never runs the work twice."""
    try:
        skill = registry.get(name)
    except Exception:  # noqa: BLE001 - registry failure must not stop a run
        skill = None
    if skill is None or skill.runtime != "api" or skill.impl is None:
        return direct()
    ctx = _context(ctx)
    ctx.mode = "observe"
    return run(name, inputs, ctx)
