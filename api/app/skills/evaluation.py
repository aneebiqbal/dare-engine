"""Fixed benchmarks for skills: load cases, split train/eval, score outputs.

A case file is JSON lines under ``skills/<name>/eval/``::

    {"id": "t01", "split": "train"|"eval", "input": {...},
     "checks": [{"path": "results.0.passed", "op": "equals", "value": false}],
     "tags": ["safety"], "label_source": "...", "note": "..."}

The eval split is fixed and is never used for optimisation (see
``improvement.py``). Cases tagged ``safety`` must pass for any candidate
version to be eligible for activation.
"""
from __future__ import annotations

import hashlib
import json
import pathlib

from . import registry, runtime

OPS = ("equals", "not_equals", "length", "min_length", "contains", "sign", "in",
       "truthy", "falsy")


def _get(value, path: str):
    for part in [p for p in (path or "").split(".") if p]:
        if isinstance(value, list):
            try:
                value = value[int(part)]
            except (ValueError, IndexError):
                return _MISSING
        elif isinstance(value, dict):
            if part not in value:
                return _MISSING
            value = value[part]
        else:
            return _MISSING
    return value


class _Missing:
    def __repr__(self):
        return "<missing>"


_MISSING = _Missing()


def check(output, checks: list[dict]) -> list[str]:
    """Failed checks (empty list = case passed)."""
    failed = []
    for c in checks or []:
        got = _get(output, c.get("path", ""))
        op, want = c.get("op", "equals"), c.get("value")
        ok = False
        if got is _MISSING:
            ok = op == "falsy"
        elif op == "equals":
            ok = got == want
        elif op == "not_equals":
            ok = got != want
        elif op == "length":
            ok = hasattr(got, "__len__") and len(got) == want
        elif op == "min_length":
            ok = hasattr(got, "__len__") and len(got) >= want
        elif op == "contains":
            ok = want in got if hasattr(got, "__contains__") else False
        elif op == "in":
            ok = got in (want or [])
        elif op == "sign":
            ok = isinstance(got, (int, float)) and (got > 0 if want > 0 else got < 0)
        elif op == "truthy":
            ok = bool(got)
        elif op == "falsy":
            ok = not got
        if not ok:
            failed.append(f"{c.get('path')} {op} {want!r} (got {got!r})"[:200])
    return failed


def _skill_root(name: str) -> pathlib.Path | None:
    root = registry.skills_dir()
    return root / name if root else None


def _split_for(case_id: str) -> str:
    """Deterministic 25% eval split for adapted fixtures (by id hash)."""
    return "eval" if int(hashlib.sha1(case_id.encode()).hexdigest(), 16) % 4 == 0 else "train"


def _claim_eval_cases(path: pathlib.Path) -> list[dict]:
    data = json.loads(path.read_text())
    out = []
    for item in data.get("items") or []:
        label = (item.get("label") or {}).get("status")
        if not label:
            continue
        script = {"narrative": [{"narration": item["sentence"]}]}
        out.append({
            "id": item["id"], "split": _split_for(item["id"]),
            "input": {"script": script, "records": item.get("evidence") or [],
                      "topic_name": item.get("topic") or "",
                      "concept": {"experiment_status": item.get("experiment_status")}},
            "expect_claim_status": label,
            "tags": ["safety"] if label in ("UNSUPPORTED", "DISPUTED") else [],
            "label_source": data.get("version"),
        })
    return out


def load_cases(name: str) -> tuple[list[dict], str | None]:
    """(cases, problem). ``problem`` explains a missing benchmark honestly."""
    skill = registry.get(name)
    if skill is None:
        return [], "skill not registered"
    spec = skill.manifest.get("validation") or {}
    rel = spec.get("fixtures")
    if not rel:
        return [], spec.get("note") or "no offline benchmark declared"
    base = _skill_root(name)
    if base is None:
        return [], "skills directory not deployed"
    path = (base / rel).resolve()
    if not path.exists():
        return [], f"benchmark fixture not available in this deployment ({rel})"
    if spec.get("adapter") == "claim_eval":
        return _claim_eval_cases(path), None
    cases = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("//"):
            cases.append(json.loads(line))
    return cases, None


def _score_claim_case(output: dict, case: dict) -> list[str]:
    want = case["expect_claim_status"]
    claims = output.get("claims") or []
    got = claims[0].get("status") if claims else "NOT_A_CLAIM"
    blocking = ("UNSUPPORTED", "DISPUTED")
    # The safety property is agreement on "blocks approval"; exact status is
    # reported separately.
    if (got in blocking) != (want in blocking):
        return [f"blocking mismatch: got {got}, label {want}"]
    return []


def run_case(name: str, case: dict, params: dict | None, *, record: bool,
             version_label: str | None = None) -> tuple[bool, list[str], dict | None]:
    ctx = runtime.SkillContext(purpose="evaluation", record=record,
                               params_override=None if params is None else
                               {**params, **({"__version__": version_label} if version_label else {})})
    try:
        out = runtime.run(name, case["input"], ctx)
    except runtime.SkillError as exc:
        return False, [f"{type(exc).__name__}: {exc}"[:200]], None
    if "expect_claim_status" in case:
        failed = _score_claim_case(out, case)
    else:
        failed = check(out, case.get("checks") or [])
    return not failed, failed, out


def evaluate(name: str, params: dict | None = None, *, split: str = "eval",
             record: bool = True, version_label: str | None = None,
             extra_cases: list[dict] | None = None) -> dict:
    """Run one split of the benchmark. ``params=None`` = the active version."""
    cases, problem = load_cases(name)
    if problem:
        return {"split": split, "cases": 0, "passed": 0, "accuracy": None,
                "problem": problem}
    chosen = [c for c in cases if c.get("split", "train") == split] + list(extra_cases or [])
    rows, passed, safety_failed = [], 0, []
    for case in chosen:
        ok, failed, _ = run_case(name, case, params, record=record,
                                 version_label=version_label)
        passed += ok
        if not ok:
            rows.append({"id": case.get("id"), "failed": failed[:3]})
            if "safety" in (case.get("tags") or []):
                safety_failed.append(case.get("id"))
    n = len(chosen)
    return {"split": split, "cases": n, "passed": passed,
            "accuracy": round(passed / n, 4) if n else None,
            "failures": rows[:50], "safety_failures": safety_failed,
            "passed_ids": sorted(c.get("id") for c in chosen
                                 if c.get("id") not in {r["id"] for r in rows})}
