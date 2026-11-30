"""Reproducible retrieval-scheduler benchmark (synthetic feeds, real code).

Measures ``intelligence.collect_evidence`` against deterministic fake providers:
four queries, four deliberately slow GDELT-style calls and healthy peers. The
workload is synthetic by design — it measures the concurrency and deadline
implementation, not the public internet.

    .venv/bin/python scripts/benchmark_retrieval.py

Self-check: the bounded sweep must be materially faster than the same calls run
one after another, and a short deadline must shed the slow calls instead of
blocking on them.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import statistics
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

from app import connectors, intelligence  # noqa: E402

TOPIC = {
    "name": "Artificial intelligence",
    "keywords": ["LLM", "agents", "evaluation"],
    "categories": [],
    "region": None,
    "language": None,
}
SLOW_SECONDS = 1.0
SLOW_CALLS = 4


def _install_fakes(monkeypatch_state):
    def record(query):
        url = f"https://fast.test/{query}"
        return {
            "provider": "hackernews", "method": "bench",
            "source_url": url, "external_id": query,
            "title": f"Healthy source {query}", "summary": None,
            "published_at": "2026-11-21T00:00:00+00:00",
            "fingerprint": connectors.hashlib.sha256(url.encode()).hexdigest(),
        }

    def youtube(query, published_after=None, timeout=None):
        return []

    def hackernews(query, since_days=None, timeout=None):
        return [record(query)]

    def gdelt(query, timeout=None):
        monkeypatch_state["gdelt"] += 1
        if monkeypatch_state["gdelt"] <= SLOW_CALLS:
            time.sleep(SLOW_SECONDS)
        return []

    connectors.youtube_search = youtube
    connectors.hackernews_search = hackernews
    connectors.gdelt_articles = gdelt
    connectors.curated_for = lambda cats: []


def _run_once(state, deadline):
    old = intelligence.settings.retrieval_deadline
    intelligence.settings.retrieval_deadline = deadline
    try:
        started = time.monotonic()
        records, counters = intelligence.collect_evidence(TOPIC)
        return time.monotonic() - started, records, counters
    finally:
        intelligence.settings.retrieval_deadline = old


def main() -> int:
    state = {"gdelt": 0}
    _install_fakes(state)
    timings = []
    records, counters = [], {}
    for _ in range(5):
        state["gdelt"] = 0
        elapsed, records, counters = _run_once(state, 25.0)
        timings.append(elapsed)
    sequential_lower_bound = SLOW_CALLS * SLOW_SECONDS
    median = statistics.median(timings)

    state["gdelt"] = 0
    bounded_elapsed, bounded_records, bounded = _run_once(state, 0.4)
    ok = (
        median < sequential_lower_bound / 2
        and bounded_elapsed < 1.2
        and bounded["failures"]["gdelt"]["reason"] == "deadline_exceeded"
        and bool(bounded_records)
    )
    print(json.dumps({
        "workload": {
            "queries": len(intelligence._queries(TOPIC)),
            "slow_calls": SLOW_CALLS,
            "slow_seconds_each": SLOW_SECONDS,
            "sequential_lower_bound_seconds": sequential_lower_bound,
        },
        "bounded_parallel": {
            "runs": len(timings),
            "median_seconds": round(median, 3),
            "min_seconds": round(min(timings), 3),
            "max_seconds": round(max(timings), 3),
            "records_kept": len(records),
            "failures": counters.get("failures") or {},
        },
        "short_deadline": {
            "seconds": round(bounded_elapsed, 3),
            "records_kept": len(bounded_records),
            "failures": bounded.get("failures") or {},
        },
        "self_check_passed": ok,
    }, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
