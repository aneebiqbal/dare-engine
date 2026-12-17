#!/usr/bin/env python3
"""Clipdesk-specific comparative model benchmark.

Runs identical, real Clipdesk prompts (system, user prompt and JSON schema)
against several local models and records what actually happened: time to first
token, generation tok/s, wall time, whether the reply parsed as JSON, whether it
validated against the schema the pipeline sent, and how many spoken words a
script-shaped reply carried.

Nothing here is a synthetic capability probe: every task comes from
``benchmarks/datasets/model_router_tasks.json``, which was built from stored
production prompts. Models are loaded one at a time at the context window the
pipeline would request for that job kind (``shared/llm.CONTEXT_BUDGETS``), so
the numbers reflect the memory and speed of the real call.

Usage (run from a directory WITHOUT a .env):

    .venv/bin/python scripts/bench_clipdesk_models.py \
        --models qwen3:4b,qwen3:8b,qwen3.8:27b-mlx \
        --out benchmarks/results/mission031_models.jsonl
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / "local"))

import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

import worker_client as wc  # noqa: E402
from app import model_router  # noqa: E402
from app.remote_inference import _parse_output  # noqa: E402

OLLAMA = wc.OLLAMA_API


def _body(model: str, system: str, prompt: str, schema: dict | None) -> dict:
    """Exactly what the local worker sends."""
    if schema:
        prompt = f"{prompt}\n\nReturn JSON only. Schema: {json.dumps(schema)}"
    body = wc._chat_body(model, system, prompt, schema)
    body["stream"] = True
    return body


def run_task(model: str, task: dict, num_ctx: int) -> dict:
    body = _body(model, task["system"], task["prompt"], task.get("schema"))
    body["options"] = {**body.get("options", {}), "num_ctx": num_ctx}
    req = urllib.request.Request(
        f"{OLLAMA}/api/chat", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    started = time.monotonic()
    first = None
    parts: list[str] = []
    final: dict = {}
    try:
        with urllib.request.urlopen(req, timeout=900) as resp:
            for raw in resp:
                line = raw.strip()
                if not line:
                    continue
                chunk = json.loads(line)
                piece = (chunk.get("message") or {}).get("content") or ""
                if piece and first is None:
                    first = time.monotonic()
                parts.append(piece)
                if chunk.get("done"):
                    final = chunk
                    break
    except Exception as exc:  # noqa: BLE001 - record the failure, keep going
        return {"id": task.get("id"), "model": model, "error": f"{type(exc).__name__}: {exc}"[:200]}
    ns = 1e9
    text = "".join(parts)
    out = {
        "id": task.get("id"),
        "capability": task.get("capability"),
        "kind": task.get("kind"),
        "model": model,
        "num_ctx": num_ctx,
        "load_s": round((final.get("load_duration") or 0) / ns, 2),
        "first_token_s": round(first - started, 2) if first else None,
        "completion_tokens": final.get("eval_count"),
        "tokens_per_s": (round(final["eval_count"] / (final["eval_duration"] / ns), 1)
                         if final.get("eval_count") and final.get("eval_duration") else None),
        "wall_s": round(time.monotonic() - started, 2),
        "done_reason": final.get("done_reason"),
        "text": text,
    }
    try:
        parsed = _parse_output(text)
        out["valid_json"] = True
        if task.get("schema"):
            import jsonschema

            try:
                jsonschema.validate(parsed, task["schema"])
                out["schema_valid"] = True
            except jsonschema.ValidationError as exc:
                out["schema_valid"] = False
                out["schema_error"] = exc.message[:160]
        beats = parsed.get("beats") or parsed.get("candidates") or []
        if isinstance(beats, list) and beats and isinstance(beats[0], dict):
            if "sentences" in beats[0]:
                out["spoken_words"] = sum(
                    len(" ".join(b.get("sentences") or []).split()) for b in beats)
            else:
                out["items"] = len(beats)
    except Exception as exc:  # noqa: BLE001
        out["valid_json"] = False
        out["error"] = str(exc)[:160]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--models", required=True)
    ap.add_argument("--tasks",
                    default=str(ROOT / "benchmarks" / "datasets" / "model_router_tasks.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--capability", default="",
                    help="only tasks with this capability (e.g. creative)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    tasks = json.load(open(args.tasks, encoding="utf-8"))["tasks"]
    if args.capability:
        tasks = [t for t in tasks if t.get("capability") == args.capability]
    if args.limit:
        tasks = tasks[:args.limit]
    rows = []
    with open(args.out, "a", encoding="utf-8") as fh:
        for model in args.models.split(","):
            model = model.strip()
            for task in tasks:
                ctx = model_router.context_budget(task.get("kind")) or 8192
                row = run_task(model, task, int(ctx))
                rows.append(row)
                keep = {k: v for k, v in row.items() if k != "text"}
                print(json.dumps(keep), flush=True)
                fh.write(json.dumps(row) + "\n")
                fh.flush()
    valid = [r for r in rows if r.get("schema_valid")]
    print(f"\n{len(rows)} calls, {len(valid)} schema-valid", file=sys.stderr)


if __name__ == "__main__":
    main()
