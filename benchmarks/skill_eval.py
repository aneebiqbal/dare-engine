#!/usr/bin/env python3
"""Fixed benchmark of the registry skills' deterministic parts.

The benchmark set is fixed and spans six topics. One topic is held out from
every tuning input: it is evaluated, but no file that tunes a threshold may
mention it. The eval prints a table and exits non-zero if any case fails.

Only the deterministic parts are exercised. A registry skill whose `model` is
not "none" is listed as not exercisable here; that is reported, never scored.

Usage:
    .venv/bin/python benchmarks/skill_eval.py
    .venv/bin/python benchmarks/skill_eval.py --json out.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = importlib.util.spec_from_file_location(_name, _src)
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import intelligence, playbook, qualification, scripts  # noqa: E402

TOPICS = (
    "video editing",
    "artificial intelligence",
    "software engineering",
    "creative tools",
    "gaming technology",
    "broad technology discovery",
)
# Held out from every tuning input below: evaluated, never tuned against.
HELDOUT_TOPICS = {"broad technology discovery"}
TUNING_INPUTS = (
    "skills/clip-scoring/rubric.md",
    "skills/clip-scoring/prompt_score.md",
    "skills/clip-scoring/prompt_rerank.md",
    "api/app/intelligence.py",
    "api/app/creative.py",
    "api/app/qualification.py",
    "api/app/playbook.py",
    "api/app/invention.py",
)

RECORD_AI = {"id": "r1", "title": "Local models transcribe video",
             "summary": "Local models transcribe video on a laptop.",
             "kind": "official", "authority": "official",
             "published_at": "2026-11-01T00:00:00+00:00"}
RECORD_GAME = {"id": "g1", "title": "Studio ships version 12.4",
               "summary": "The studio shipped version 12.4 of the editor.",
               "kind": "official", "authority": "official",
               "published_at": "2026-10-01T00:00:00+00:00"}


def _case(cid, topic, skill, expect, fn):
    return {"id": cid, "topic": topic, "skill": skill, "expect": expect, "fn": fn}


def _cases() -> list[dict]:
    return [
        _case("curiosity-rejects-sensational", "video editing", "curiosity-check",
              lambda kept, rejected: bool(rejected),
              lambda: intelligence.curiosity_gate(
                  [{"title": "You won't believe this video editing trick", "angle": ""}])),
        _case("freshness-version-drift", "video editing", "freshness-check",
              lambda out: out["label"] == "OUTDATED_IN_PART",
              lambda: intelligence.classify_freshness([
                  {"id": "a", "title": "Kdenlive v24.12", "summary": ""},
                  {"id": "b", "title": "Kdenlive v25.04", "summary": ""},
                  {"id": "c", "title": "Kdenlive v25.04", "summary": ""},
                  {"id": "d", "title": "Kdenlive v25.04", "summary": ""}])),
        _case("claim-uncited", "artificial intelligence", "evidence-verification",
              lambda out: out[0]["status"] == "UNSUPPORTED",
              lambda: scripts.validate_claims(
                  [{"text": "Local models transcribe video", "source_ids": []}], [RECORD_AI])),
        _case("originality-near-duplicate", "artificial intelligence", "originality-check",
              lambda out: out == 0,
              lambda: qualification._distinctiveness(
                  {"title": "Can you edit a video with only keyboard shortcuts", "angle": ""},
                  ["Can you edit a video with only keyboard shortcuts"])),
        _case("claim-supported", "software engineering", "evidence-verification",
              lambda out: out[0]["status"] == "SUPPORTED",
              lambda: scripts.validate_claims(
                  [{"text": "Local models transcribe video", "source_ids": ["r1"]}],
                  [RECORD_AI])),
        _case("effort-heavy", "software engineering", "feasibility-check",
              lambda out: out["effort"] == "heavy",
              lambda: playbook.estimate_effort(
                  {"title": "A multi-day edit of a full documentary",
                   "archetype": "USEFUL_EXPERIMENT"})),
        _case("curiosity-keeps-substance", "creative tools", "curiosity-check",
              lambda kept, rejected: bool(kept) and not rejected,
              lambda: intelligence.curiosity_gate(
                  [{"title": "Why a local model transcribes video on a laptop", "angle": ""}])),
        _case("originality-distinct", "creative tools", "originality-check",
              lambda out: out == 4,
              lambda: qualification._distinctiveness(
                  {"title": "Why your captions drift on every export", "angle": ""},
                  ["Can you edit a video with only keyboard shortcuts"])),
        _case("freshness-insufficient", "gaming technology", "freshness-check",
              lambda out: out["label"] == "INSUFFICIENT_EVIDENCE",
              lambda: intelligence.classify_freshness(
                  [{"id": "g1", "title": "Studio v12.4", "summary": ""}])),
        _case("effort-baseline", "gaming technology", "feasibility-check",
              lambda out: out["effort"] == "moderate",
              lambda: playbook.estimate_effort(
                  {"title": "Cut a clip", "archetype": "USEFUL_EXPERIMENT"})),
        # Held-out topic: evaluated, never tuned against.
        _case("claim-first-person", "broad technology discovery", "evidence-verification",
              lambda out: out[0]["status"] == "CREATOR_VERIFICATION_REQUIRED",
              lambda: scripts.validate_claims(
                  [{"text": "I trained the model myself", "source_ids": ["r1"]}],
                  [RECORD_AI])),
        _case("originality-distinct-heldout", "broad technology discovery", "originality-check",
              lambda out: out == 4,
              lambda: qualification._distinctiveness(
                  {"title": "How a small radio finds a station nobody built", "angle": ""},
                  ["Can you edit a video with only keyboard shortcuts"])),
    ]


def _load_registry() -> list[dict]:
    path = ROOT / "skills" / "registry.json"
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("skills") or []


def _is_deterministic(entry: dict) -> bool:
    return (entry.get("model") or "").strip().lower().startswith("none")


def _check_holdout() -> list[str]:
    """Tuning inputs must not mention a held-out topic."""
    leaks = []
    for rel in TUNING_INPUTS:
        path = ROOT / rel
        if not path.is_file():
            leaks.append(f"{rel} (missing)")
            continue
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        for topic in sorted(HELDOUT_TOPICS):
            if topic.lower() in text:
                leaks.append(f"{rel} mentions held-out topic {topic!r}")
    return leaks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", type=pathlib.Path, default=None)
    args = ap.parse_args(argv)

    registry = _load_registry()
    if not registry:
        print("skill_eval: skills/registry.json is missing; cannot run.", file=sys.stderr)
        return 2
    by_id = {s["id"]: s for s in registry}
    deterministic = {s["id"] for s in registry if _is_deterministic(s)}

    leaks = _check_holdout()
    if leaks:
        print("skill_eval: holdout violation: " + "; ".join(leaks), file=sys.stderr)
        return 2

    rows = []
    failures = []
    exercised: set[str] = set()
    for case in _cases():
        skill = by_id.get(case["skill"])
        if skill is None:
            failures.append(f"{case['id']}: skill {case['skill']!r} is not in the registry")
            continue
        exercised.add(case["skill"])
        started = time.monotonic()
        try:
            outcome = case["fn"]()
            passed = bool(case["expect"](*outcome) if isinstance(outcome, tuple)
                          else case["expect"](outcome))
            detail = ""
        except Exception as exc:  # noqa: BLE001 - a crashing case is a failure
            passed, detail = False, f"{type(exc).__name__}: {exc}"
        elapsed = time.monotonic() - started
        rows.append({"id": case["id"], "topic": case["topic"], "skill": case["skill"],
                     "passed": passed, "ms": round(elapsed * 1000, 2), "detail": detail})
        if not passed:
            failures.append(f"{case['id']} ({case['topic']}/{case['skill']}) "
                            f"failed: {detail or 'expectation not met'}")

    # Report the deterministic skills no case exercises, honestly.
    unexercised = sorted(deterministic - exercised)

    print("== skill_eval: deterministic registry skills ==")
    print(f"topics: {', '.join(TOPICS)}")
    print(f"held out from tuning inputs: {', '.join(sorted(HELDOUT_TOPICS))}")
    print()
    print(f"{'topic':28} {'skill':22} {'case':30} {'result':7} {'ms':>8}")
    for row in rows:
        print(f"{row['topic']:28} {row['skill']:22} {row['id']:30} "
              f"{'PASS' if row['passed'] else 'FAIL':7} {row['ms']:>8.2f}")
    print()
    passed = sum(1 for r in rows if r["passed"])
    print(f"cases: {passed}/{len(rows)} passed")
    if unexercised:
        print("deterministic skills with no harness (reported, not scored): "
              + ", ".join(unexercised))
    model_skills = sorted(s["id"] for s in registry if not _is_deterministic(s))
    print("model skills (not exercisable here): " + ", ".join(model_skills))

    report = {"topics": list(TOPICS), "held_out": sorted(HELDOUT_TOPICS),
              "rows": rows, "passed": passed, "total": len(rows),
              "unexercised_deterministic": unexercised,
              "model_skills": model_skills,
              "failures": failures}
    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
