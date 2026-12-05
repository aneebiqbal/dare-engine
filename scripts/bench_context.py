"""Benchmark context windows against the work Clipdesk actually sends.

Ollama's OpenAI-compatible endpoint ignores ``num_ctx`` and allocates the
model's full window (qwen3:4b: 12.56 GB resident at 65,536 against 3.88 GB at
8,192). The native ``/api/chat`` honours it, and ``shared/llm.py`` now bounds
every job kind with ``CONTEXT_BUDGETS``. This script measures those windows so
the table is chosen from data, not guesswork:

* ``detect``  — read-only: which models are resident, at what context, and
  whether any is held at a window larger than Clipdesk's largest budget.
* ``run``    — per model and per window: what the model keeps resident, and
  what one real stored job costs in prompt evaluation and output.

It reuses ``bench_models``' device guard (heavy lock + abort when a real job
appears) and its ``ps``/``load_only`` helpers, so a benchmark can never run
underneath production work.

Usage (run from a directory WITHOUT a .env, e.g. a scratch folder):

    python scripts/bench_context.py detect
    python scripts/bench_context.py run --models qwen3:4b --contexts 4096,8192,16384
    python scripts/bench_context.py run --payloads payloads.json --kind ideate \
        --models qwen3:4b --contexts 4096,8192,16384 --out ctx.jsonl
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_models as bm  # noqa: E402

# The largest window Clipdesk's own table allows. A model held above this was
# loaded by something other than a bounded Clipdesk call.
try:
    from llm_shared import CONTEXT_BUDGETS  # type: ignore
except Exception:  # noqa: BLE001 - the detect view is informational
    CONTEXT_BUDGETS = {}
MAX_CLIPDESK_CTX = max(CONTEXT_BUDGETS.values()) if CONTEXT_BUDGETS else 16384


def _installed() -> list[str]:
    try:
        with urllib.request.urlopen(f"{bm.OLLAMA}/api/tags", timeout=5) as resp:
            data = json.load(resp)
    except Exception:  # noqa: BLE001
        return []
    return [m.get("name") for m in data.get("models", []) if m.get("name")]


def _resident() -> list[dict]:
    return bm.ps()


def detect() -> None:
    """Report residency and any window larger than Clipdesk's own ceiling."""
    rows = _resident()
    if not rows:
        print(json.dumps({"resident": [], "oversized": [],
                          "note": "no model is resident (or Ollama is unreachable)"}))
        return
    oversized = [r for r in rows if int(r.get("context") or 0) > MAX_CLIPDESK_CTX]
    print(json.dumps({
        "clipdesk_max_context": MAX_CLIPDESK_CTX,
        "resident": rows,
        "oversized": oversized,
        "note": ("a model is held above Clipdesk's largest budget; it was loaded "
                 "by another client. Clipdesk does not unload it."
                 if oversized else
                 "every resident model is within Clipdesk's budgets."),
    }, indent=2))


def _chat(model: str, system: str, prompt: str, *, num_ctx: int,
          num_predict: int | None = None) -> dict:
    """One streaming native call at an explicit window (the worker's shape)."""
    options = {"num_ctx": int(num_ctx)}
    if num_predict:
        options["num_predict"] = int(num_predict)
    body = {"model": model, "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}],
            "stream": True, "options": options}
    req = urllib.request.Request(
        f"{bm.OLLAMA}/api/chat", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    started = time.monotonic()
    first = None
    parts: list[str] = []
    final: dict = {}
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
    ns = 1e9
    return {
        "load_s": round((final.get("load_duration") or 0) / ns, 2),
        "prompt_tokens_evaluated": final.get("prompt_eval_count"),
        "prompt_eval_s": round((final.get("prompt_eval_duration") or 0) / ns, 2),
        "first_token_s": round(first - started, 2) if first else None,
        "completion_tokens": final.get("eval_count"),
        "gen_s": round((final.get("eval_duration") or 0) / ns, 2),
        "tokens_per_s": (round(final["eval_count"] / (final["eval_duration"] / ns), 1)
                         if final.get("eval_count") and final.get("eval_duration") else None),
        "wall_s": round(time.monotonic() - started, 2),
        "text": "".join(parts),
    }


def _payload_for(payloads: list[dict], kind: str) -> dict | None:
    for row in payloads:
        if row.get("kind") == kind and (row.get("payload") or {}).get("prompt"):
            return row["payload"]
    return None


def run(models: list[str], contexts: list[int], out_path: str | None,
        payloads: list[dict] | None, kind: str, allow_unload: bool) -> None:
    out = open(out_path, "a", encoding="utf-8") if out_path else None

    def emit(row: dict) -> None:
        print(json.dumps(row), flush=True)
        if out:
            out.write(json.dumps(row) + "\n")
            out.flush()

    try:
        with bm.Guard() as guard:
            for model in models:
                for ctx in contexts:
                    guard.check()
                    before = {r["name"]: r for r in _resident()}.get(model)
                    if before and not allow_unload:
                        # Never unload a model another client may own. Ollama
                        # may keep the old window; the reading below says so.
                        emit({"section": "residency", "model": model, "context": ctx,
                              "reused_resident": True, "resident": before})
                        continue
                    if before and allow_unload:
                        bm.unload(model)
                    seconds = bm.load_only(model, ctx)
                    emit({"section": "residency", "model": model, "context": ctx,
                          "load_s": seconds, "resident": _resident()})
            if payloads:
                payload = _payload_for(payloads, kind)
                if not payload:
                    emit({"section": "task", "error": f"no stored payload of kind {kind}"})
                    return
                for model in models:
                    for ctx in contexts:
                        guard.check()
                        res = _chat(model, payload.get("system") or "",
                                    payload.get("prompt") or "", num_ctx=ctx,
                                    num_predict=1200)
                        emit({"section": "task", "model": model, "context": ctx,
                              "kind": kind,
                              **{k: v for k, v in res.items() if k != "text"}})
    finally:
        if out:
            out.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect", help="read-only residency and oversized-window report")
    run_p = sub.add_parser("run", help="measure residency and one real job per window")
    run_p.add_argument("--models", default="")
    run_p.add_argument("--contexts", default="4096,8192,16384")
    run_p.add_argument("--payloads", help="JSON from scripts/bench_models.py dump")
    run_p.add_argument("--kind", default="ideate",
                       help="payload kind to replay (ideate | script | ...)")
    run_p.add_argument("--out")
    run_p.add_argument("--allow-unload", action="store_true",
                       help="unload a resident model between windows (opt-in; never "
                            "unloads a model another client may own)")
    args = parser.parse_args()

    if args.cmd == "detect":
        detect()
        return

    models = ([m.strip() for m in args.models.split(",") if m.strip()]
              or _installed()[:2])
    contexts = [int(c) for c in args.contexts.split(",") if c.strip()]
    payloads = None
    if args.payloads:
        payloads = json.loads(pathlib.Path(args.payloads).read_text())
    run(models, contexts, args.out, payloads, args.kind, args.allow_unload)


if __name__ == "__main__":
    main()
