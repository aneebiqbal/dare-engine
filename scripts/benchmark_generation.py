"""Long structured-generation benchmark for local models.

Measures the expensive Clipdesk tasks (script writing, angle generation, fact
planning, ranking) on identical inputs across models and prompt variants. Cold
and warm runs are separated; memory is sampled from Ollama's live inventory.

    MODEL=qwen2.5-coder-16k:latest TASK=script VARIANT=full REPEATS=3 \
      .venv/bin/python scripts/benchmark_generation.py

The script never downloads a model. Run one benchmark at a time: Ollama keeps a
single heavy model resident and concurrent loaders distort every number.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import pathlib
import statistics
import subprocess
import sys
import threading
import time
import urllib.request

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

from app import intelligence, scripts  # noqa: E402

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
DATASET = ROOT / "benchmarks" / "datasets" / "generation_v1.json"
RESULTS = ROOT / "benchmarks" / "results"

TASKS = ("script", "angles", "claims", "rank")
VARIANTS = ("full", "compact")

COMPACT_SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "why_now": {"type": "string"},
        "audience": {"type": "string"},
        "angle": {"type": "string"},
        "hook": {"type": "string"},
        "narrative": {
            "type": "array", "minItems": 4, "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "string"},
                    "narration": {"type": "string"},
                    "visual": {"type": "string"},
                    "duration_seconds": {"type": "number"},
                },
                "required": ["beat", "narration", "visual", "duration_seconds"],
            },
        },
        "payoff": {"type": "string"},
        "estimated_minutes": {"type": "integer"},
        "production_effort": {"type": "string"},
        "used_fact_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["why_now", "audience", "angle", "hook", "narrative", "payoff",
                 "estimated_minutes", "production_effort", "used_fact_ids"],
}

RANK_DATASET = [
    {"id": "i1", "title": "Replace three paid tools with free equivalents", "angle": "concrete substitutions"},
    {"id": "i2", "title": "The future of developer tooling", "angle": "broad forecast"},
    {"id": "i3", "title": "I migrated my solo stack in one weekend", "angle": "case study"},
]

# Optional advisory ratings are not part of the required ideation contract and
# are scored deterministically anyway; dropping them from the payload removes a
# large redundant block without changing required output.
COMPACT_CANDIDATE_SCHEMA = json.loads(json.dumps(intelligence.CANDIDATE_SCHEMA))
COMPACT_CANDIDATE_SCHEMA["properties"]["candidates"]["items"]["properties"].pop("ratings")


def load_dataset() -> dict:
    return json.loads(DATASET.read_text())


def build_task(task: str, variant: str, data: dict) -> tuple[str, str, dict, dict | None]:
    """Return (system, user, schema, assembly) for one task/variant."""
    candidate = data["candidate"]
    if task == "script":
        facts = json.dumps(data["facts"], ensure_ascii=False)
        evidence_block = (
            "VALIDATED FACTS — the only factual statements you may use:\n" + facts
        )
        user = (
            f"Creator: {json.dumps(data['creator'], ensure_ascii=False)}\n"
            f"Topic: {data['topic']['name']}\n"
            f"Opportunity: {json.dumps(candidate, ensure_ascii=False)}\n\n"
            + evidence_block
        )
        if variant == "compact":
            return scripts.SYSTEM, user, COMPACT_SCRIPT_SCHEMA, {"assemble": "script"}
        return scripts.SYSTEM, user, scripts.SCRIPT_SCHEMA, None
    if task == "angles":
        labelled = [{"id": e["id"], "title": e["title"], "summary": e["summary"]}
                    for e in data["evidence"]]
        user = (
            f"Topic: {data['topic']['name']}\nCreator: "
            f"{json.dumps(data['creator'], ensure_ascii=False)}\n"
            f"Evidence: {json.dumps(labelled, ensure_ascii=False)}"
        )
        return intelligence.SYSTEM, user, (
            COMPACT_CANDIDATE_SCHEMA if variant == "compact"
            else intelligence.CANDIDATE_SCHEMA
        ), None
    if task == "claims":
        labelled = [{"id": e["id"], "title": e["title"], "summary": e["summary"]}
                    for e in data["evidence"]]
        user = (
            f"Topic: {data['topic']['name']}\nCandidate: "
            f"{json.dumps(candidate, ensure_ascii=False)}\n"
            f"Evidence: {json.dumps(labelled, ensure_ascii=False)}"
        )
        from app.claims import PLAN_SYSTEM, PLAN_SCHEMA

        return PLAN_SYSTEM, user, PLAN_SCHEMA, None
    if task == "rank":
        user = ("Rank these opportunities for the creator from best to worst, with "
                "a 0-10 score and one rationale line each.\n"
                + json.dumps(RANK_DATASET, ensure_ascii=False))
        schema = {
            "type": "object",
            "properties": {
                "ranking": {"type": "array", "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"}, "score": {"type": "number"},
                        "rationale": {"type": "string"},
                    },
                    "required": ["id", "score", "rationale"],
                }},
            },
            "required": ["ranking"],
        }
        return "You are a senior video editor. Return JSON only.", user, schema, None
    raise AssertionError(task)


def assemble_script(raw: dict, data: dict) -> dict:
    """Deterministic domain assembly for the compact variant (experiment B)."""
    candidate = data["candidate"]
    return {
        "title": candidate["title"],
        "why_now": raw["why_now"],
        "audience": raw["audience"],
        "angle": raw["angle"],
        "hook": raw["hook"],
        "alternative_hooks": [raw["hook"], f"{raw['hook']} — try it today"],
        "narrative": raw["narrative"],
        "payoff": raw["payoff"],
        "shot_list": [b["visual"] for b in raw["narrative"]],
        "broll_requirements": [],
        "demo_requirements": [],
        "thumbnail_concept": "Before/after split of the replaced paid tool and its free equivalent",
        "alternative_titles": [
            candidate["title"],
            f"A practical guide: {candidate['angle'][:80]}",
        ],
        "estimated_minutes": raw["estimated_minutes"],
        "production_effort": raw["production_effort"],
        "used_fact_ids": raw.get("used_fact_ids") or [],
    }


def _post(path: str, payload: dict, timeout: float = 1200) -> dict:
    req = urllib.request.Request(
        OLLAMA + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _unload(model: str) -> None:
    try:
        _post("/api/generate", {"model": model, "keep_alive": 0}, timeout=60)
    except Exception:
        pass


class MemorySampler:
    def __init__(self, model: str):
        self.model = model
        self.peak = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            try:
                data = _post("/api/ps", {}, timeout=5)
                for item in data.get("models", []):
                    if item.get("name", "").split(":")[0] == self.model.split(":")[0]:
                        self.peak = max(self.peak, int(item.get("size") or 0))
            except Exception:
                pass
            time.sleep(0.2)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=2)


def run_once(model: str, system: str, user: str, schema: dict) -> tuple[dict, dict]:
    prompt = user + "\n\nSchema: " + json.dumps(schema)
    started = time.monotonic()
    data = _post("/api/generate", {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "format": "json",
        "options": {"num_predict": 2000, "temperature": 0},
    })
    wall = round(time.monotonic() - started, 2)
    text = data.get("response") or ""
    parsed = None
    error = None
    try:
        parsed = json.loads(text)
    except ValueError as exc:
        error = f"invalid JSON: {exc}"
    usage = {
        "prompt_tokens": int(data.get("prompt_eval_count") or 0),
        "output_tokens": int(data.get("eval_count") or 0),
        "prompt_eval_ms": round((data.get("prompt_eval_duration") or 0) / 1e6, 1),
        "generation_ms": round((data.get("eval_duration") or 0) / 1e6, 1),
    }
    quality = {}
    if parsed is not None and schema is not None:
        import jsonschema

        try:
            jsonschema.validate(parsed, schema)
            quality["schema_valid"] = True
        except jsonschema.ValidationError as exc:
            quality["schema_valid"] = False
            quality["schema_error"] = exc.message[:200]
    return {"wall_seconds": wall, "usage": usage, "parsed": parsed,
            "error": error, "quality": quality}, data


def self_check() -> bool:
    data = load_dataset()
    ok = True
    for task in TASKS:
        full = build_task(task, "full", data)
        if task == "script":
            compact = build_task(task, "compact", data)
            full_len = len(full[0]) + len(full[1]) + len(json.dumps(full[2]))
            comp_len = len(compact[0]) + len(compact[1]) + len(json.dumps(compact[2]))
            ok &= comp_len < full_len
            sample = {"why_now": "w" * 20, "audience": "junior developers",
                      "angle": "a" * 20,
                      "hook": "Wait until you see this result", "narrative": [
                          {"beat": "beat one", "narration": "n" * 20,
                           "visual": "screen recording", "duration_seconds": 5} for _ in range(4)],
                      "payoff": "p" * 20, "estimated_minutes": 5,
                      "production_effort": "low", "used_fact_ids": []}
            assembled = assemble_script(sample, data)
            import jsonschema

            jsonschema.validate(assembled, scripts.SCRIPT_SCHEMA)
            ok &= True
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=os.environ.get("MODEL", "qwen2.5-coder-16k:latest"))
    parser.add_argument("--task", default=os.environ.get("TASK", "script"), choices=TASKS)
    parser.add_argument("--variant", default=os.environ.get("VARIANT", "full"), choices=VARIANTS)
    parser.add_argument("--repeats", type=int, default=int(os.environ.get("REPEATS", "3")))
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--dry-run", action="store_true",
                        help="measure prompt components without calling a model")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    if args.self_check:
        return 0 if self_check() else 1

    data = load_dataset()
    if args.dry_run:
        report = {}
        for task in TASKS:
            system, user, schema, _ = build_task(task, "full", data)
            c_system, c_user, c_schema, _ = build_task(task, "compact", data)
            full_total = len(system) + len(user) + len(json.dumps(schema))
            compact_total = len(c_system) + len(c_user) + len(json.dumps(c_schema))
            entry = {
                "system_chars": len(system),
                "user_chars": len(user),
                "schema_chars": len(json.dumps(schema)),
                "total_chars": full_total,
                "compact_total_chars": compact_total,
                "compact_saving": round(1 - compact_total / full_total, 3),
            }
            report[task] = entry
        print(json.dumps(report, indent=2))
        return 0
    system, user, schema, assembly = build_task(args.task, args.variant, data)
    fingerprint = hashlib.sha256(
        (system + user + json.dumps(schema, sort_keys=True)).encode()
    ).hexdigest()[:16]
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True,
                            cwd=str(ROOT)).stdout.strip()
    runs = []
    with MemorySampler(args.model) as sampler:
        for index in range(args.repeats):
            if index == 0:
                _unload(args.model)  # cold: force a fresh load
            started = time.monotonic()
            try:
                result, raw = run_once(args.model, system, user, schema)
                if assembly and result["parsed"] is not None:
                    try:
                        assembled = assemble_script(result["parsed"], data)
                        import jsonschema

                        jsonschema.validate(assembled, scripts.SCRIPT_SCHEMA)
                        result["quality"]["assembled_complete"] = True
                    except Exception as exc:  # noqa: BLE001 - recorded, not fatal
                        result["quality"]["assembled_complete"] = False
                        result["quality"]["assembly_error"] = str(exc)[:200]
            except Exception as exc:  # noqa: BLE001
                result = {"wall_seconds": round(time.monotonic() - started, 2),
                          "usage": {}, "parsed": None,
                          "error": f"{type(exc).__name__}: {exc}", "quality": {}}
            runs.append({
                "label": "cold" if index == 0 else "warm",
                **result,
                "parsed": "omitted" if result["parsed"] is not None else None,
            })
    walls = [r["wall_seconds"] for r in runs]
    out = {
        "experiment_id": f"gen-{args.model}-{args.task}-{args.variant}",
        "git_commit": commit,
        "date": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "hardware": subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                   capture_output=True, text=True).stdout.strip(),
        "os": "macOS",
        "runtime": "ollama",
        "model": args.model,
        "quantization": "as reported by ollama",
        "context_length": "model default",
        "prompt_version": "generation_v1",
        "dataset_version": data["version"],
        "input_fingerprint": fingerprint,
        "seed": None,
        "configuration": {"task": args.task, "variant": args.variant,
                          "repeats": args.repeats, "num_predict": 2000},
        "runs": runs,
        "summary": {
            "median_wall_seconds": round(statistics.median(walls), 2),
            "min_wall_seconds": round(min(walls), 2),
            "max_wall_seconds": round(max(walls), 2),
            "median_output_tokens": statistics.median(
                [r["usage"].get("output_tokens", 0) for r in runs]),
            "json_valid_rate": sum(1 for r in runs if r["parsed"] is not None) / len(runs),
            "schema_valid_rate": sum(
                1 for r in runs if r["quality"].get("schema_valid")
            ) / len(runs),
            "peak_resident_bytes": sampler.peak,
        },
        "decision": None,
    }
    text = json.dumps(out, indent=2)
    if args.out:
        RESULTS.mkdir(parents=True, exist_ok=True)
        path = RESULTS / args.out
        path.write_text(text + "\n")
        print(f"wrote {path}")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
