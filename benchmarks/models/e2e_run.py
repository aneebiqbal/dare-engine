"""Round 4 / agent G: one real end-to-end research run on an ISOLATED stack.

Signs in a dev creator on the isolated API, creates a channel with one
interest, pairs a REAL device (``local/worker_client.py``, the model on this
Mac) through the self-service connect code, starts one research run and
samples until it ends:

* milestones from the run's own counters: first evidence, first qualified
  idea, first complete script; ideas, scripts and failures;
* every model call the run made (``jobs`` in the isolated database): kind,
  model actually used, wall time, tokens per second, route;
* provider consumption (``counters.requests_by_provider``);
* concurrent load on the shared Mac every 5 s: ``ollama ps``, GPU
  utilisation (ioreg), memory pressure, other worker processes.

Reads only the isolated database (``clipdesk_iso_<name>`` in
clipdesk-test-db-1). The device token goes to a 0600 scratch file and is never
printed.

    python benchmarks/models/e2e_run.py --api http://127.0.0.1:18077 --db clipdesk_iso_r4g \
        --client local/worker_client.py --label after --out benchmarks/models/results/e2e-after.json
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks" / "models"))
sys.path.insert(0, str(ROOT / "scripts"))

import bench  # noqa: E402  (probes: gpu_util, memory, ps)


def psql(db: str, sql: str) -> str:
    return subprocess.run(
        ["docker", "exec", "clipdesk-test-db-1", "psql", "-U", "clipdesk", "-d", db,
         "-Atc", sql], capture_output=True, text=True, timeout=30).stdout.strip()


def load_sample() -> dict:
    procs = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    workers = [line.split("--api", 1)[-1].split()[0] for line in procs.splitlines()
               if "worker_client.py" in line and " run" in line or
               ("worker_client.py" in line and "connect" in line and "--no-run" not in line)]
    try:
        loaded = bench.ps()
    except Exception:  # noqa: BLE001
        loaded = None
    return {"t": time.time(), "gpu_pct": bench.gpu_util(), "ollama_ps": loaded,
            "mem": bench.memory(), "worker_processes": len(workers)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--client", default=str(ROOT / "local" / "worker_client.py"))
    ap.add_argument("--model", default="qwen2.5-coder:14b")
    ap.add_argument("--interest", default="Video editing")
    ap.add_argument("--mode", default="daily")
    ap.add_argument("--label", required=True)
    ap.add_argument("--timeout", type=float, default=1500)
    ap.add_argument("--scratch", default=os.environ.get("TMPDIR", "/tmp"))
    ap.add_argument("--out", type=pathlib.Path, required=True)
    a = ap.parse_args()

    from qa_journeys import Client  # dev sign-in client (cookie + CSRF)

    c = Client(f"G e2e {a.label} {uuid.uuid4().hex[:6]}", base=a.api)
    st, ch = c.call("POST", "/me/channels", {
        "display_name": "Breakthrough Pulse (test)", "allow_draft": True,
        "category": "Technology", "niches": ["video editing", "creative tools"],
        "persona": {"niche": "Making technology unexpectedly entertaining",
                    "audience": "curious people who edit videos and like tech experiments",
                    "content_pillars": ["Video editing", "AI", "Creative tools"]}})
    assert st == 200, (st, ch)
    cid = ch["id"]
    c.call("POST", f"/me/channels/{cid}/interests", {"label": a.interest, "source": "user"})
    _st, its = c.call("GET", f"/me/channels/{cid}/interests")
    interest_id = [i["id"] for i in (its or {}).get("items", [])][0]

    # A real device: self-service connect code -> worker_client connect.
    st, dev = c.call("POST", "/me/worker-devices", {"name": f"g-e2e-{a.label}"})
    assert st == 200, (st, dev)
    token_file = pathlib.Path(a.scratch) / f"g-e2e-{a.label}.token"
    log = open(pathlib.Path(a.scratch) / f"g-e2e-{a.label}-worker.log", "w")
    worker = subprocess.Popen(
        [sys.executable, a.client, "connect", "--api", a.api, "--code", dev["pairing_code"],
         "--token-file", str(token_file), "--model", a.model, "--interval", "3"],
        stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT))
    time.sleep(6)

    t0 = time.time()
    st, started = c.call("POST", f"/me/channels/{cid}/research",
                         {"interest_id": interest_id, "mode": a.mode})
    assert st == 200, (st, started)
    run_id = (started.get("runs") or [started])[0].get("run_id") or started.get("run_id")
    samples, timeline = [], []
    status = ""
    try:
        while time.time() - t0 < a.timeout:
            row = psql(a.db, "SELECT status || '|' || coalesce(stage,'') || '|' || "
                             "coalesce(counters::text,'{}') FROM research_runs "
                             f"WHERE id = '{run_id}'")
            status, stage, counters = (row.split("|", 2) + ["", "", "{}"])[:3]
            timeline.append({"t": round(time.time() - t0, 1), "status": status, "stage": stage})
            if len(timeline) % 3 == 1:
                samples.append(load_sample())
            if status in ("done", "partially_completed", "failed", "interrupted",
                          "cancelled", "budget_exhausted"):
                break
            time.sleep(2)
        # Scripts may continue as an explicit background continuation: wait for
        # them (bounded) so the first-script time is the real one.
        wall_run = round(time.time() - t0, 1)
        deadline = time.time() + 420
        while time.time() < deadline:
            pending = psql(a.db, "SELECT count(*) FROM video_ideas WHERE run_id = "
                                 f"'{run_id}' AND script_state = 'generating'")
            if pending in ("0", ""):
                break
            samples.append(load_sample())
            time.sleep(5)
    finally:
        worker.terminate()
        log.close()
    counters = json.loads(psql(a.db, f"SELECT counters::text FROM research_runs "
                                     f"WHERE id = '{run_id}'") or "{}")
    jobs_raw = psql(a.db, "SELECT coalesce(json_agg(x ORDER BY x.created), '[]') FROM ("
                          "SELECT payload->>'kind' kind, state, error, "
                          "result->>'model' model, payload->'route' route, "
                          "result->'usage' usage, extract(epoch from created_at) created, "
                          "extract(epoch from updated_at) updated FROM jobs "
                          "WHERE capability IN ('TEXT_INFERENCE','CREATIVE_INFERENCE') "
                          f"AND payload->>'run_id' = '{run_id}') x")
    jobs = json.loads(jobs_raw or "[]")
    ideas = psql(a.db, "SELECT coalesce(json_agg(json_build_object('title', title, "
                       "'script_state', script_state, 'created', "
                       "extract(epoch from created_at))), '[]') FROM video_ideas "
                       f"WHERE run_id = '{run_id}'")
    out = {
        "label": a.label, "run_id": run_id, "status": status, "mode": a.mode,
        "interest": a.interest, "client": a.client, "model": a.model,
        "run_wall_s": wall_run, "started_at": t0,
        "milestones": {k: counters.get(k) for k in (
            "first_evidence_seconds", "first_idea_seconds", "first_script_seconds",
            "active_seconds", "queued_seconds", "wall_seconds", "admission_seconds",
            "parks", "park_reason")},
        "counts": {k: counters.get(k) for k in (
            "evidence", "candidates", "qualified", "ideas", "scripts", "scripts_failed",
            "requests", "successful_requests", "requests_by_provider")},
        "stage_seconds": counters.get("stage_seconds"),
        "stage_budget": counters.get("stage_budget"),
        "model_calls": [{**j, "created": round(j["created"] - t0, 1),
                         "updated": round(j["updated"] - t0, 1)} for j in jobs],
        "ideas": json.loads(ideas or "[]"),
        "load_samples": samples, "timeline": timeline[-5:],
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: out[k] for k in ("label", "status", "run_wall_s", "milestones",
                                          "counts")}, indent=1, default=str))


if __name__ == "__main__":
    main()
