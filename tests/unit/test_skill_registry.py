"""Validate `skills/registry.json` against the 2026-12-04 build manifest schema.

The manifest (docs/build-manifest-2026-12-04.md, Agent 2) fixes the shape:
`{"version": 1, "skills": [{id, name, version, summary, model, code, evidence,
budget, validation, failure, fixtures, metrics}]}` and requires `code` to point
at a real file/function under `api/app/`. The Pipeline Center
(`api/app/pipeline_catalog.py`) is the other honest projection; this file pins
the two together so neither can claim a capability the code does not have.

Agent 2 owns `skills/registry.json`; while it is absent these tests skip with a
clear reason rather than passing against nothing.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / "worker"))

REGISTRY = ROOT / "skills" / "registry.json"
REQUIRED_FIELDS = ("id", "name", "version", "summary", "model", "code")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")

# Kinds a queue producer really enqueues (research_worker, opportunities,
# onboarding). A catalog entry may not invent a kind.
_REAL_JOB_KINDS: set[str] = set()


def _real_job_kinds() -> set[str]:
    if _REAL_JOB_KINDS:
        return _REAL_JOB_KINDS
    from app import (competitor_intel, invention, onboarding, opportunities,
                     research_worker, worker_protocol)

    kinds = set(research_worker.KINDS)
    kinds.add(opportunities.KIND_SLATE)
    kinds.add(opportunities.KIND_ANGLE)
    # Creative lab and competitor refresh are queue producers in their own
    # modules; a catalog entry may only name a kind one of them enqueues.
    kinds.add(invention.KIND_LAB)
    kinds.add(competitor_intel.KIND)
    # Onboarding's four AI kinds are enqueued by onboarding.enqueue_ai.
    kinds.update(("onboarding_niches", "onboarding_questions",
                  "onboarding_scenarios", "onboarding_persona"))
    kinds.update(worker_protocol.CAPABILITIES)
    _REAL_JOB_KINDS.update(kinds)
    return _REAL_JOB_KINDS


needs_registry = pytest.mark.skipif(
    not REGISTRY.is_file(),
    reason="skills/registry.json has not landed yet (Agent 2)",
)


def _load_registry() -> dict:
    assert REGISTRY.is_file(), f"{REGISTRY} is missing"
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def _entries() -> list[dict]:
    data = _load_registry()
    items = data.get("skills")
    assert isinstance(items, list), "registry 'skills' must be a list"
    return items


@needs_registry
def test_registry_version_and_shape():
    data = _load_registry()
    assert isinstance(data.get("version"), int) and data["version"] >= 1
    items = _entries()
    assert items, "registry lists no skills"
    for item in items:
        for field in REQUIRED_FIELDS:
            assert field in item and isinstance(item[field], str) and item[field].strip(), (
                f"skill {item.get('id')!r} is missing a non-empty {field!r}"
            )
        for field in ("evidence", "budget", "validation", "failure", "fixtures", "metrics"):
            assert field in item, f"skill {item['id']!r} is missing {field!r}"


@needs_registry
def test_skill_ids_are_unique():
    ids = [item["id"] for item in _entries()]
    assert len(ids) == len(set(ids)), "duplicate skill ids in registry.json"


@needs_registry
def test_versions_are_semver_ish():
    for item in _entries():
        assert SEMVER.match(item["version"]), (
            f"skill {item['id']!r} version {item['version']!r} is not semver-ish"
        )


@needs_registry
def test_every_code_target_exists():
    """Reuse the app's own resolver so the test and the API agree."""
    from app import skill_registry

    missing = [item["id"] for item in _entries()
               if not skill_registry._code_exists(item["code"])]
    assert not missing, f"registry code targets do not resolve: {missing}"


def test_every_code_symbol_resolves():
    """`module:symbol` must name a real attribute, not just a real file."""
    import importlib

    unresolved = []
    for item in _entries():
        module, _, symbol = item["code"].partition(":")
        if not module or not symbol:
            unresolved.append((item["id"], item["code"], "not module:symbol"))
            continue
        try:
            mod = importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001 - reported, not hidden
            unresolved.append((item["id"], item["code"],
                               f"import failed: {type(exc).__name__}"))
            continue
        if not hasattr(mod, symbol):
            unresolved.append((item["id"], item["code"], "symbol missing"))
    assert not unresolved, f"registry code symbols do not resolve: {unresolved}"


@needs_registry
def test_registry_and_skill_files_agree():
    """Every registry id has a SKILL.md, and every SKILL.md is registered.

    Hermetic on purpose: `skill_registry.registry()` reads the jobs table, so
    the agreement is checked against the directory the manifest also owns.
    """
    skills_dir = ROOT / "skills"
    on_disk = {p.name for p in skills_dir.iterdir()
               if p.is_dir() and (p / "SKILL.md").is_file()}
    declared = {item["id"] for item in _entries()}
    assert declared <= on_disk, f"registry ids with no SKILL.md: {sorted(declared - on_disk)}"
    assert on_disk <= declared, f"SKILL.md dirs missing from the registry: {sorted(on_disk - declared)}"


def test_pipeline_center_exposure_stays_honest():
    """The Pipeline Center may only advertise real capabilities and real kinds."""
    from app import pipeline_catalog, worker_protocol

    capabilities = set(worker_protocol.CAPABILITIES)
    honest_statuses = {"AVAILABLE", "UNIMPLEMENTED", "DISABLED"}
    for entry in pipeline_catalog.CATALOG:
        assert entry["status"] in honest_statuses, entry["id"]
        assert entry.get("trigger"), f"{entry['id']} has no trigger"
        assert entry.get("dependencies"), f"{entry['id']} has no dependencies"
        for token in re.split(r"[/,]", entry.get("required_model") or ""):
            token = token.strip().upper()
            if re.fullmatch(r"[A-Z][A-Z0-9_]*", token) and "_" in token and token != "NONE":
                assert token in capabilities, (
                    f"{entry['id']} claims capability {token} the worker protocol does not have"
                )
        for kind in entry.get("job_kinds") or []:
            assert kind in _real_job_kinds(), (
                f"{entry['id']} advertises job kind {kind!r} no producer enqueues"
            )
