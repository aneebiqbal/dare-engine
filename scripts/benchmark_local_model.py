"""Local inference certification against Ollama.

Measures cold/warm wall time, tokens/s and JSON validity for an installed model.
Never downloads a model. Usage:

    MODEL=qwen2.5-coder:14b .venv/bin/python scripts/benchmark_local_model.py
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request

URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
PS_URL = os.environ.get("OLLAMA_PS_URL", "http://127.0.0.1:11434/api/ps")
MODEL = os.environ.get("MODEL", "qwen2.5-coder:14b")


def _sample_memory(stop: threading.Event, model: str) -> dict:
    """Sample Ollama's reported resident size; a snapshot series, not a guess."""
    peak = 0
    while not stop.is_set():
        try:
            with urllib.request.urlopen(PS_URL, timeout=2) as resp:
                data = json.load(resp)
            for item in data.get("models", []):
                if item.get("name", "").split(":")[0] == model.split(":")[0]:
                    peak = max(peak, int(item.get("size") or 0))
        except Exception:
            pass
        time.sleep(0.2)
    return {"peak_resident_bytes": peak}
PROMPT = (
    'Return JSON only with keys topic (string), angles (array of 2 strings), '
    "claims (array of {text:string,status:string})."
)


def call(payload: dict) -> tuple[dict, float]:
    req = urllib.request.Request(
        URL, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.load(resp), time.monotonic() - started


def main() -> int:
    out = {"model": MODEL, "runs": []}
    stop = threading.Event()
    sampler = threading.Thread(target=lambda: out.update(_sample_memory(stop, MODEL)))
    sampler.start()
    for label in ("cold", "warm"):
        try:
            data, wall = call({
                "model": MODEL, "prompt": PROMPT, "stream": False,
                "format": "json", "options": {"num_predict": 160},
            })
        except Exception as exc:
            out["runs"].append({"label": label, "error": f"{type(exc).__name__}: {exc}"})
            continue
        tokens = data.get("eval_count") or 0
        duration = data.get("eval_duration") or 0
        body = data.get("response", "")
        valid = False
        try:
            parsed = json.loads(body)
            valid = isinstance(parsed, dict) and "topic" in parsed
        except ValueError:
            valid = False
        out["runs"].append({
            "label": label,
            "wall_seconds": round(wall, 2),
            "eval_tokens": tokens,
            "tokens_per_second": round(tokens / (duration / 1e9), 2) if duration else 0,
            "json_valid": valid,
        })
    stop.set()
    sampler.join(timeout=2)
    print(json.dumps(out, indent=2))
    return 0 if all(r.get("json_valid") for r in out["runs"] if "json_valid" in r) else 1


if __name__ == "__main__":
    sys.exit(main())
