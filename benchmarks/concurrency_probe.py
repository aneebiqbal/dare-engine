#!/usr/bin/env python3
"""Measure physical inference concurrency: 1 vs 2 concurrent requests.

If a local runtime (Ollama) is reachable, the probe drives it for real and
samples the runtime's reported resident size while it works. If not, it runs
against a timing-only stub and says so. The recommendation is made FROM these
numbers; it never assumes that more concurrency helps.

Usage:
    .venv/bin/python benchmarks/concurrency_probe.py
    .venv/bin/python benchmarks/concurrency_probe.py --stub
    .venv/bin/python benchmarks/concurrency_probe.py --live --repeats 3
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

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

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
PROMPT = "Reply with exactly one short sentence about video editing."
NUM_PREDICT = 24


def _get(path: str, timeout: float = 3.0):
    with urllib.request.urlopen(OLLAMA + path, timeout=timeout) as resp:
        return json.load(resp)


def runtime_present() -> bool:
    try:
        _get("/api/ps", timeout=2.0)
        return True
    except Exception:  # noqa: BLE001 - absence is a normal branch
        return False


def _loaded_model() -> str:
    try:
        data = _get("/api/ps")
    except Exception:  # noqa: BLE001
        return ""
    models = data.get("models") or []
    return models[0]["name"] if models else ""


def _generate(model: str, timeout: float = 300.0) -> dict:
    body = json.dumps({
        "model": model, "prompt": PROMPT, "stream": False,
        "options": {"num_predict": NUM_PREDICT},
    }).encode()
    req = urllib.request.Request(
        OLLAMA + "/api/generate", data=body,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


class MemorySampler:
    """Sample Ollama's reported resident size; a snapshot series, not a guess."""

    def __init__(self, model: str, interval: float = 0.2):
        self.model = model
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.peak = 0
        self.samples = 0

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                data = _get("/api/ps", timeout=2.0)
                for item in data.get("models", []):
                    if self.model and item.get("name") != self.model:
                        continue
                    self.peak = max(self.peak, int(item.get("size") or 0))
                    self.samples += 1
            except Exception:  # noqa: BLE001 - a missed sample is not fatal
                pass
            time.sleep(self.interval)

    def __enter__(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)


def _run_batch(fn, concurrency: int, repeats: int) -> dict:
    """`repeats` rounds of `concurrency` simultaneous calls."""
    started = time.monotonic()
    errors = 0
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for _ in range(repeats):
            futures = [pool.submit(fn) for _ in range(concurrency)]
            for fut in futures:
                try:
                    fut.result()
                except Exception:  # noqa: BLE001 - counted, not hidden
                    errors += 1
    wall = time.monotonic() - started
    calls = concurrency * repeats
    return {"concurrency": concurrency, "calls": calls, "errors": errors,
            "wall_s": round(wall, 3),
            "throughput_rps": round((calls - errors) / wall, 3) if wall else 0.0}


def _measure(fn, concurrency: int, repeats: int) -> dict:
    """Median of `repeats` independent single-round batches.

    One contaminated batch (another process loading the runtime, a model
    eviction) must not decide the recommendation, so the median is reported
    alongside every batch.
    """
    runs = [_run_batch(fn, concurrency, 1) for _ in range(repeats)]
    throughputs = sorted(r["throughput_rps"] for r in runs)
    walls = sorted(r["wall_s"] for r in runs)
    errors = sum(r["errors"] for r in runs)
    calls = concurrency * repeats
    mid = len(throughputs) // 2
    median_t = throughputs[mid]
    median_w = walls[mid]
    return {"concurrency": concurrency, "calls": calls, "errors": errors,
            "throughput_rps": median_t, "wall_s": median_w,
            "throughput_runs": throughputs, "wall_runs": walls,
            "contended": max(throughputs) / min(throughputs) > 2.0
            if min(throughputs) > 0 else False}


def _recommend(ratio: float, peak_bytes: int, current: int,
               contended: bool = False) -> str:
    noise = (" The per-batch throughput varied more than 2x, so the runtime "
             "was contended during the probe; treat this as an upper bound."
             if contended else "")
    caveat = ("Note DEVICE_HEAVY_LIMIT=1 still caps one model call per device, so "
              "raising RESEARCH_CONCURRENCY alone will not raise physical "
              "concurrency unless that cap changes too.")
    if ratio >= 1.2:
        target = min(current + 1, 8)
        return (f"the runtime scaled {ratio:.2f}x from 1 to 2 concurrent requests; "
                f"RESEARCH_CONCURRENCY could rise from {current} to {target}. "
                + caveat + noise)
    if ratio <= 1.05:
        return (f"no throughput gain from a second concurrent request "
                f"({ratio:.2f}x); do not raise concurrency. " + caveat + noise)
    return (f"marginal gain ({ratio:.2f}x); keep RESEARCH_CONCURRENCY at {current}. "
            + caveat + noise)


def _app_concurrency() -> int:
    """The app's research pool size, without importing the db-touching scheduler.

    Same rule as ``scheduler._bounded``: RESEARCH_CONCURRENCY overrides the
    configured value, bounded 1..8.
    """
    try:
        from app.config import settings

        raw = os.environ.get("RESEARCH_CONCURRENCY")
        value = int(raw) if raw not in (None, "") else int(
            getattr(settings, "research_concurrency", 4))
        return max(1, min(8, value))
    except Exception:  # noqa: BLE001 - the probe still runs without the app
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true",
                    help="require a reachable local runtime; exit non-zero without one")
    ap.add_argument("--stub", action="store_true",
                    help="force the timing-only stub (no runtime needed)")
    ap.add_argument("--repeats", type=int, default=2,
                    help="rounds per concurrency level (default 2)")
    ap.add_argument("--stub-latency", type=float, default=0.5,
                    help="seconds the stub sleeps per request")
    ap.add_argument("--json", type=pathlib.Path, default=None)
    args = ap.parse_args(argv)

    if args.live and not runtime_present():
        print("concurrency_probe: --live requested but no local runtime answered "
              f"at {OLLAMA}", file=sys.stderr)
        return 2

    current = _app_concurrency()
    report = {"ollama": OLLAMA, "app_research_concurrency": current or None}

    if args.stub or (not args.live and not runtime_present()):
        if not args.stub:
            print(f"concurrency_probe: no runtime at {OLLAMA}; running the "
                  "timing-only stub (not model throughput).", file=sys.stderr)

        def stub_call():
            time.sleep(args.stub_latency)

        one = _measure(stub_call, 1, args.repeats)
        two = _measure(stub_call, 2, args.repeats)
        report.update({"mode": "stub", "stub_latency_s": args.stub_latency,
                       "serial": one, "concurrent2": two,
                       "memory": {"sampled": False,
                                  "note": "no runtime; host memory pressure not measured"},
                       "recommendation": "STUB: timing only. Run against a real "
                                         "runtime before changing concurrency."})
    else:
        model = os.environ.get("OLLAMA_MODEL") or _loaded_model()
        if not model:
            print("concurrency_probe: runtime answered but no model is loaded.",
                  file=sys.stderr)
            return 2

        def call():
            return _generate(model)

        # Warm the runtime first: the first call pays model load, and a cold
        # serial batch against a warm concurrent batch would flatter concurrency.
        try:
            call()
        except Exception as exc:  # noqa: BLE001
            print(f"concurrency_probe: warmup call failed: {type(exc).__name__}: {exc}",
                  file=sys.stderr)
            return 2

        with MemorySampler(model) as sampler:
            one = _measure(call, 1, args.repeats)
            two = _measure(call, 2, args.repeats)
        ratio = (two["throughput_rps"] / one["throughput_rps"]
                 if one["throughput_rps"] else 0.0)
        report.update({
            "mode": "live", "model": model, "prompt": PROMPT,
            "num_predict": NUM_PREDICT,
            "serial": one, "concurrent2": two,
            "speedup": round(ratio, 3),
            "memory": {"sampled": True, "samples": sampler.samples,
                       "peak_resident_bytes": sampler.peak,
                       "note": "Ollama-reported model size; host RAM headroom is "
                               "not measurable without psutil"},
            "recommendation": _recommend(ratio, sampler.peak, current or 1,
                                         one["contended"] or two["contended"]),
        })

    print(json.dumps(report, indent=2))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["serial"]["errors"] == 0 and report["concurrent2"]["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
