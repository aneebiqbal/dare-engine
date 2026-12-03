"""Benchmark local model routing on IDENTICAL stored research prompts.

Every prompt comes from a real, finished inference job in the ``jobs`` table
(read-only), so both models answer exactly what production asked: the same
system prompt, user prompt and device schema, sent with the same Ollama body
the worker builds (``local/worker_client._chat_body`` + the schema suffix
``local_inference`` appends). Nothing is synthesised.

Safety rules for the owner's Mac (enforced, not advisory):

* it refuses to start while any TEXT_INFERENCE / CREATIVE_INFERENCE job is
  queued or running (checked inside ``clipdesk-api-1``, read-only);
* it holds ``~/.clipdesk/heavy.lock`` (the worker's own fcntl lock) for the
  whole run, so the paired worker cannot start a job underneath it;
* a watcher re-checks the queue every few seconds and, the moment a real job
  appears, closes the stream (Ollama stops generating) and exits;
* every section is bounded to at most three prompts per model.

Usage (run from a directory WITHOUT a .env, e.g. a scratch folder):

    python scripts/bench_models.py dump  > payloads.json      # read-only SQL
    python scripts/bench_models.py run --payloads payloads.json \
        --sections residency,ideation,script,cache,concurrency --out results.jsonl

Numbers are reported raw in docs/model-benchmark-2026-12-03.md.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "local"))
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
# The image copies these shared helpers under other names (see tests/unit/conftest.py).
import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

OLLAMA =os.environ.get("OLLAMA_API", "http://localhost:11434")
CONTAINER = os.environ.get("CLIPDESK_API_CONTAINER", "clipdesk-api-1")
LOCK_PATH = pathlib.Path(os.environ.get(
    "CLIPDESK_HEAVY_LOCK", pathlib.Path.home() / ".clipdesk" / "heavy.lock"))
MAX_PROMPTS_PER_MODEL = 3

ACTIVE_SQL = (
    "SELECT count(*) FROM jobs WHERE state IN ('queued','running') "
    "AND capability IN ('TEXT_INFERENCE','CREATIVE_INFERENCE')"
)

DUMP_CODE = r"""
import json
from app import db
rows = db.read('''SELECT payload->>'run_id', payload->>'kind', payload, result->'usage',
  result->>'output', created_at FROM jobs WHERE state='done'
  AND capability IN ('TEXT_INFERENCE','CREATIVE_INFERENCE')
  AND payload->>'kind' IN ('topic_candidates','evidence_plan','video_script',
                           'video_script_part','production_package_fill')
  AND created_at > now() - interval '3 days' ORDER BY created_at DESC LIMIT 80''')
out = []
for run_id, kind, payload, usage, output, created in rows:
    out.append({"run_id": run_id, "kind": kind,
                "payload": {k: payload.get(k) for k in ("system", "prompt", "schema", "model")},
                "usage": usage, "output": output, "created_at": created.isoformat()})
print(json.dumps(out))
"""


# --- the device guard -----------------------------------------------------------

def _in_api(code: str, timeout: int = 30) -> str:
    return subprocess.run(
        ["docker", "exec", "-w", "/app", "-e", "PYTHONPATH=/app", CONTAINER,
         "python", "-c", code],
        check=True, capture_output=True, text=True, timeout=timeout,
    ).stdout


def active_jobs() -> int:
    out = _in_api(f"from app import db; print(db.read({ACTIVE_SQL!r})[0][0])")
    return int(out.strip().splitlines()[-1])


class Guard:
    """Holds the heavy lock and stops everything when a real job appears."""

    def __init__(self, every: float = 4.0):
        self.every = every
        self.tripped = threading.Event()
        self.reason = ""
        self._handle = None
        self._stop = threading.Event()
        self._responses: list = []

    def __enter__(self):
        if active_jobs():
            raise SystemExit("a real inference job is queued or running; not benchmarking")
        LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        handle = open(LOCK_PATH, "a+", encoding="utf-8")
        # The idle worker holds the lock through its poll sleep and releases it
        # for an instant between iterations; a blocking waiter takes it then.
        got = threading.Event()

        def take():
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            got.set()

        threading.Thread(target=take, daemon=True).start()
        if not got.wait(60):
            raise SystemExit("could not take the heavy lock within 60 s; not benchmarking")
        if active_jobs():  # the worker may have claimed one just before we got it
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()
            raise SystemExit("a real inference job appeared; not benchmarking")
        self._handle = handle
        threading.Thread(target=self._watch, daemon=True).start()
        return self

    def _watch(self) -> None:
        failures = 0
        while not self._stop.wait(self.every):
            try:
                count = active_jobs()
                failures = 0
            except Exception as exc:  # noqa: BLE001 - blind twice in a row: stop
                failures += 1
                count = 0
                if failures >= 2:
                    count, self.reason = 1, f"queue check failed twice: {exc}"
            if count:
                self.reason = self.reason or f"{count} real job(s) appeared"
                self.tripped.set()
                for resp in list(self._responses):
                    with contextlib.suppress(Exception):
                        resp.close()
                return

    def check(self) -> None:
        if self.tripped.is_set():
            raise SystemExit(f"stopped: {self.reason}")

    def track(self, resp) -> None:
        self._responses.append(resp)

    def __exit__(self, *exc):
        self._stop.set()
        if self._handle is not None:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
            self._handle.close()
        return False


# --- one measured call ------------------------------------------------------------

def _body(model: str, system: str, prompt: str, schema: dict | None,
          num_predict: int | None = None) -> dict:
    """Exactly what the worker sends (worker_client.local_inference)."""
    import worker_client as wc

    if schema:
        prompt = f"{prompt}\n\nReturn JSON only. Schema: {json.dumps(schema)}"
    body = wc._chat_body(model, system, prompt, schema)
    if num_predict is not None:
        body["options"] = {**body["options"], "num_predict": num_predict}
    return {**body, "stream": True}


def call(guard: Guard, model: str, system: str, prompt: str, schema: dict | None,
         num_predict: int | None = None, label: str = "") -> dict:
    guard.check()
    body = _body(model, system, prompt, schema, num_predict)
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    started = time.monotonic()
    first = None
    parts: list[str] = []
    final: dict = {}
    with urllib.request.urlopen(req, timeout=900) as resp:
        guard.track(resp)
        try:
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
        except (ValueError, OSError):
            guard.check()
            raise
    guard.check()
    wall = time.monotonic() - started
    ns = 1e9
    out = {
        "label": label, "model": model,
        "load_s": round((final.get("load_duration") or 0) / ns, 2),
        "prompt_tokens_evaluated": final.get("prompt_eval_count"),
        "prompt_eval_s": round((final.get("prompt_eval_duration") or 0) / ns, 2),
        "first_token_s": round(first - started, 2) if first else None,
        "completion_tokens": final.get("eval_count"),
        "gen_s": round((final.get("eval_duration") or 0) / ns, 2),
        "tokens_per_s": (round(final["eval_count"] / (final["eval_duration"] / ns), 1)
                         if final.get("eval_count") and final.get("eval_duration") else None),
        "wall_s": round(wall, 2),
        "done_reason": final.get("done_reason"),
        "text": "".join(parts),
    }
    if out["prompt_tokens_evaluated"] and final.get("prompt_eval_duration"):
        out["prompt_tok_per_s"] = round(
            out["prompt_tokens_evaluated"] / (final["prompt_eval_duration"] / ns), 1)
    return out


def ps() -> list[dict]:
    with urllib.request.urlopen(f"{OLLAMA}/api/ps", timeout=5) as resp:
        data = json.load(resp)
    return [{"name": m.get("name"), "size_gb": round((m.get("size") or 0) / 1e9, 1),
             "vram_gb": round((m.get("size_vram") or 0) / 1e9, 1),
             "context": m.get("context_length")}
            for m in data.get("models", [])]


def unload(model: str) -> None:
    body = json.dumps({"model": model, "keep_alive": 0}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        resp.read()


def load_only(model: str, num_ctx: int | None = None) -> float:
    """An empty prompt loads a model without generating (Ollama API)."""
    started = time.monotonic()
    payload: dict = {"model": model, "prompt": ""}
    if num_ctx:
        payload["options"] = {"num_ctx": num_ctx}
    body = json.dumps(payload).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        resp.read()
    return round(time.monotonic() - started, 2)


# --- scoring with the production gates ---------------------------------------------

def _shown_evidence(prompt: str) -> list[dict]:
    marker = "Evidence (cite ids exactly; do not copy these titles):\n"
    if marker not in prompt:
        return []
    rest = prompt.split(marker, 1)[1]
    try:
        items, _ = json.JSONDecoder().raw_decode(rest)
    except ValueError:
        return []
    return [{"id": i.get("id"), "authority": i.get("authority"), "title": i.get("title"),
             "summary": i.get("summary"), "published_at": i.get("date"),
             "provider": None, "source_url": None, "url": None} for i in items]


def score_ideation(text: str, prompt: str, schema: dict) -> dict:
    """Validity plus the deterministic creative gates the run applies."""
    import jsonschema

    from app import creative, intelligence
    from app.remote_inference import _parse_output

    result = {"valid_json": False, "schema_valid": False, "candidates": 0,
              "cited": 0, "quality_pass": 0, "creative_pass": 0, "qualified": 0,
              "defects": [], "quality_rejections": []}
    try:
        parsed = _parse_output(text)
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)[:200]
        return result
    result["valid_json"] = True
    try:
        jsonschema.validate(parsed, schema)
        result["schema_valid"] = True
    except jsonschema.ValidationError as exc:
        result["schema_error"] = exc.message[:200]
    records = _shown_evidence(prompt)
    known = {r["id"]: r for r in records}
    shaped = []
    for raw in parsed.get("candidates") or []:
        raw = dict(raw)
        result["candidates"] += 1
        cited = [i for i in raw.pop("source_ids", []) or [] if i in known]
        if not cited:
            continue
        result["cited"] += 1
        concept = {k: raw.pop(k, None) for k in creative.CONCEPT_FIELDS}
        shaped.append({**raw, "concept": concept,
                       "evidence_refs": [dict(known[i]) for i in cited]})
    kept, rejected = intelligence.explain_quality(shaped)
    result["quality_pass"] = len(kept)
    result["quality_rejections"] = [r["gates"][0] for r in rejected]
    for cand in shaped:
        found = creative.merge_defects(cand, [], records)
        result["defects"].append(found)
        if not found:
            result["creative_pass"] += 1
            if cand in kept:
                result["qualified"] += 1
    result["titles"] = [c.get("title") for c in shaped]
    return result


def score_json(text: str, schema: dict | None) -> dict:
    import jsonschema

    from app.remote_inference import _parse_output

    try:
        parsed = _parse_output(text)
    except Exception as exc:  # noqa: BLE001
        return {"valid_json": False, "error": str(exc)[:200]}
    out = {"valid_json": True}
    if schema:
        try:
            jsonschema.validate(parsed, schema)
            out["schema_valid"] = True
        except jsonschema.ValidationError as exc:
            out["schema_valid"] = False
            out["schema_error"] = exc.message[:200]
    beats = parsed.get("beats") or []
    if beats and isinstance(beats[0], dict) and "sentences" in beats[0]:
        out["spoken_words"] = sum(len(" ".join(b.get("sentences") or []).split())
                                  for b in beats)
    elif beats:
        out["beats"] = len(beats)
        out["has_hook"] = bool((parsed.get("hook") or "").strip())
    if "facts" in parsed:
        out["facts"] = len(parsed.get("facts") or [])
    return out


# --- sections -----------------------------------------------------------------------

def _pick(payloads: list[dict], kind: str, run: str | None = None, n: int = 1) -> list[dict]:
    rows = [p for p in payloads if p["kind"] == kind
            and (run is None or (p.get("run_id") or "").startswith(run))]
    return rows[:n]


def _emit(out, row: dict) -> None:
    """Print the measurements; the results file also keeps the model's text so
    the gates can be re-run on it later with one version of the gate code."""
    print(json.dumps({k: v for k, v in row.items() if k != "text"}), flush=True)
    if out:
        out.write(json.dumps(row) + "\n")
        out.flush()


def section_residency(guard, models, out, num_ctx: int | None = None) -> None:
    """Load each model in turn and record what Ollama keeps resident."""
    for model in models:
        guard.check()
        _emit(out, {"section": "residency", "action": f"load {model}", "num_ctx": num_ctx,
                    "seconds": load_only(model, num_ctx), "loaded": ps()})
    # back to the first: is it still resident (fast) or reloaded (seconds)?
    guard.check()
    _emit(out, {"section": "residency", "action": f"reload {models[0]}", "num_ctx": num_ctx,
                "seconds": load_only(models[0], num_ctx), "loaded": ps()})


def section_ideation(guard, payloads, models, out, runs) -> None:
    chosen = []
    for run in runs:
        chosen += _pick(payloads, "topic_candidates", run)
    chosen = chosen[:MAX_PROMPTS_PER_MODEL]
    for model in models:
        for p in chosen:
            pl = p["payload"]
            res = call(guard, model, pl["system"], pl["prompt"], pl["schema"],
                       label=f"ideation run {p['run_id'][:8]}")
            res.update(section="ideation", run=p["run_id"][:8],
                       production_usage=p.get("usage"),
                       **score_ideation(res["text"], pl["prompt"], pl["schema"]))
            _emit(out, res)


def section_script(guard, payloads, models, out, run) -> None:
    calls = (_pick(payloads, "video_script", run)
             + list(reversed(_pick(payloads, "video_script_part", run, 2))))
    calls = calls[:MAX_PROMPTS_PER_MODEL]
    for model in models:
        for p in calls:
            pl = p["payload"]
            res = call(guard, model, pl["system"], pl["prompt"], pl["schema"],
                       label=f"{p['kind']} run {p['run_id'][:8]}")
            res.update(section="script", kind=p["kind"], run=p["run_id"][:8],
                       production_usage=p.get("usage"),
                       **score_json(res["text"], pl["schema"]))
            _emit(out, res)


def section_cache(guard, payloads, model, out, run) -> None:
    """Does Ollama reuse the KV cache of an identical prefix? Prompt eval only
    (num_predict=1), so each probe costs seconds, not a generation."""
    parts = list(reversed(_pick(payloads, "video_script_part", run, 2)))
    outline = _pick(payloads, "video_script", run)
    if not parts or not outline:
        return
    first, second = parts[0]["payload"], parts[-1]["payload"]
    o = outline[0]["payload"]
    probes = [
        ("outline prompt (cold prefix)", o),
        ("narration part 1 after outline (different system prompt)", first),
        ("narration part 2 after part 1 (shared prefix up to 'previous beat')", second),
    ]
    for label, pl in probes[:MAX_PROMPTS_PER_MODEL]:
        res = call(guard, model, pl["system"], pl["prompt"], pl["schema"],
                   num_predict=1, label=label)
        res.update(section="cache", total_prompt_chars=len(pl["system"]) + len(pl["prompt"]))
        _emit(out, res)


def section_shared_prefix(guard, payloads, model, out, run) -> None:
    """The restructured script prompts: the narration call opens with the
    outline call's system prompt and leading context block (scripts.
    narration_request with ``context``), so the device re-evaluates only the
    narration's own tail. The outline prompt is sent first with num_predict=1
    (prompt evaluation only, to fill the cache as the real outline would),
    then narration part 1 is generated in full and scored like production."""
    from app import scripts
    from app.remote_inference import _parse_output

    outline_rows = _pick(payloads, "video_script", run)
    part_rows = list(reversed(_pick(payloads, "video_script_part", run, 2)))
    if not outline_rows or not part_rows:
        return
    row = outline_rows[0]
    context = row["payload"]["prompt"].split("\n\nPLAN THE SCRIPT FIRST.")[0]
    outline = _parse_output(row["output"])
    beats = [dict(b) for b in (outline.get("beats") or [])[:scripts.OUTLINE_BEATS]]
    per_beat = max(8, -(-scripts.TARGET_SENTENCES // len(beats)))
    chunk = list(range(0, min(scripts.BEATS_PER_CALL, len(beats))))
    system, prompt = scripts.narration_request(
        {"name": ""}, {}, outline, beats, chunk, per_beat, [], None, context)
    probes = [
        ("shared-prefix outline (prompt only)", scripts.SYSTEM,
         context + scripts.OUTLINE_INSTRUCTION, row["payload"]["schema"], 1),
        ("shared-prefix narration part 1 (full)", system, prompt,
         part_rows[0]["payload"]["schema"], None),
    ]
    for label, sys_prompt, user_prompt, schema, num_predict in probes:
        res = call(guard, model, sys_prompt, user_prompt, schema,
                   num_predict=num_predict, label=label)
        res.update(section="shared_prefix", prompt_chars=len(sys_prompt) + len(user_prompt))
        if num_predict is None:
            res.update(score_json(res["text"], schema))
        _emit(out, res)


def _focused_plan_prompt(prompt: str) -> str | None:
    """The stored evidence-plan prompt with only the items a fact may come from
    (scripts.fact_sources: not video/social, with text), renumbered e1..en the
    way claims.plan_evidence numbers the focused records it is given."""
    from app import scripts

    head, rest = prompt.split("Evidence (cite ids exactly):\n", 1)
    items = json.loads(rest)
    records = [{"title": i["title"], "summary": i["summary"], "authority": i["authority"],
                "published_at": i.get("published_at"), "provider": None,
                "source_url": None} for i in items]
    _labelled, usable = scripts.fact_sources({}, records)
    if not usable:
        return None
    keep = [dict(items[int(u["id"][1:]) - 1], id=f"e{k + 1}") for k, u in enumerate(usable)]
    return head + "Evidence (cite ids exactly):\n" + json.dumps(keep, ensure_ascii=False)


def section_plan(guard, payloads, model, out, runs) -> None:
    """The evidence plan as production sent it vs the focused prompt."""
    full = _pick(payloads, "evidence_plan", runs[0])
    if not full:
        return
    probes = [("plan, full pack (production)", full[0], full[0]["payload"]["prompt"])]
    for run in runs[:2]:
        rows = _pick(payloads, "evidence_plan", run)
        focused = _focused_plan_prompt(rows[0]["payload"]["prompt"]) if rows else None
        if focused:
            probes.append((f"plan, usable sources only, run {run}", rows[0], focused))
    for label, row, prompt in probes[:MAX_PROMPTS_PER_MODEL]:
        pl = row["payload"]
        res = call(guard, model, pl["system"], prompt, pl["schema"], label=label)
        res.update(section="plan", run=row["run_id"][:8], prompt_chars=len(prompt),
                   production_usage=row.get("usage"), **score_json(res["text"], pl["schema"]))
        _emit(out, res)


def section_cache_creative(guard, payloads, model, out, run) -> None:
    """Does the creative model reuse a warmed prompt head? (1) the system
    prompt + creator lines alone, as the run's warm-up sends them; (2) the full
    ideation prompt right after. Prompt evaluation only (num_predict=1)."""
    rows = _pick(payloads, "topic_candidates", run)
    if not rows:
        return
    pl = rows[0]["payload"]
    head = pl["prompt"].split("Topic: ", 1)[0]
    probes = [("ideation prompt, cold", pl["prompt"]),
              ("warm-up head only (system + creator lines)", head),
              ("ideation prompt after the warm-up head", pl["prompt"])]
    # A fresh first line makes the "cold" probe cold even if an earlier
    # section left this prompt in the cache; all three probes share it.
    system = f"Session {time.time():.0f}. " + pl["system"]
    for label, prompt in probes:
        schema = pl["schema"] if prompt is pl["prompt"] else None
        res = call(guard, model, system, prompt, schema, num_predict=1, label=label)
        res.update(section="cache_creative", prompt_chars=len(prompt))
        _emit(out, res)


def section_concurrency(guard, payloads, model, out) -> None:
    """Two lightweight 14B requests: one after the other vs side by side."""
    fills = _pick(payloads, "production_package_fill", None, 2)
    if len(fills) < 2:
        return
    a, b = fills[0]["payload"], fills[1]["payload"]
    started = time.monotonic()
    serial = [call(guard, model, a["system"], a["prompt"], a["schema"], label="serial A"),
              call(guard, model, b["system"], b["prompt"], b["schema"], label="serial B")]
    serial_wall = round(time.monotonic() - started, 2)
    results: dict = {}

    def run(key, pl):
        results[key] = call(guard, model, pl["system"], pl["prompt"], pl["schema"],
                            label=f"concurrent {key}")

    threads = [threading.Thread(target=run, args=("A", a)),
               threading.Thread(target=run, args=("B", b))]
    started = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    concurrent_wall = round(time.monotonic() - started, 2)
    for row in serial + [results.get("A") or {}, results.get("B") or {}]:
        row = dict(row)
        row.update(section="concurrency", **score_json(row.get("text", ""), a["schema"]))
        _emit(out, row)
    _emit(out, {"section": "concurrency", "serial_wall_s": serial_wall,
                "concurrent_wall_s": concurrent_wall,
                "serial_tokens": sum((r.get("completion_tokens") or 0) for r in serial),
                "concurrent_tokens": sum((r.get("completion_tokens") or 0)
                                         for r in results.values())})


def _rescore(payloads_path: str, results_path: str) -> None:
    """Gate production's own outputs and every stored benchmark output with
    the gate code as it is now, so a comparison never mixes gate versions."""
    payloads = json.loads(pathlib.Path(payloads_path).read_text())
    prompts = {p["run_id"][:8]: p for p in payloads if p["kind"] == "topic_candidates"}
    for line in pathlib.Path(results_path).read_text().splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("section") != "ideation" or "text" not in row:
            continue
        pl = prompts[row["run"]]["payload"]
        score = score_ideation(row["text"], pl["prompt"], pl["schema"])
        print(json.dumps({"source": "benchmark", "model": row["model"], "run": row["run"],
                          "completion_tokens": row["completion_tokens"],
                          **{k: score[k] for k in ("candidates", "qualified", "defects",
                                                   "quality_rejections")}}))
    for run, p in prompts.items():
        if not p.get("output"):
            continue
        score = score_ideation(p["output"], p["payload"]["prompt"], p["payload"]["schema"])
        print(json.dumps({"source": "production", "model": p["payload"].get("model"),
                          "run": run,
                          "completion_tokens": (p.get("usage") or {}).get("completion_tokens"),
                          **{k: score[k] for k in ("candidates", "qualified", "defects",
                                                   "quality_rejections")}}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dump", help="print recent real job payloads (read-only)")
    rescore = sub.add_parser("rescore", help="re-run the gates on stored ideation outputs")
    rescore.add_argument("--payloads", required=True)
    rescore.add_argument("--results", required=True)
    run = sub.add_parser("run")
    run.add_argument("--payloads", required=True)
    run.add_argument("--sections", default="residency,ideation,script,cache,concurrency")
    run.add_argument("--models", default="qwen3.8:27b-mlx,qwen2.5-coder:14b")
    run.add_argument("--fast-model", default="qwen2.5-coder:14b")
    run.add_argument("--ideation-runs", default="e8fe7bf2,c18113f0,8b87acfd")
    run.add_argument("--script-run", default="e8fe7bf2")
    run.add_argument("--num-ctx", type=int, default=None,
                     help="residency: load with this context window")
    run.add_argument("--out")
    args = parser.parse_args()
    if args.cmd == "dump":
        print(_in_api(DUMP_CODE, timeout=120))
        return
    if args.cmd == "rescore":
        _rescore(args.payloads, args.results)
        return
    payloads = json.loads(pathlib.Path(args.payloads).read_text())
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    sections = [s.strip() for s in args.sections.split(",") if s.strip()]
    out = open(args.out, "a", encoding="utf-8") if args.out else None
    try:
        with Guard() as guard:
            for name in sections:
                guard.check()
                if name == "residency":
                    section_residency(guard, models, out, args.num_ctx)
                elif name == "ideation":
                    section_ideation(guard, payloads, models, out,
                                     args.ideation_runs.split(","))
                elif name == "script":
                    section_script(guard, payloads, models, out, args.script_run)
                elif name == "plan":
                    section_plan(guard, payloads, args.fast_model, out,
                                 [args.script_run, "8e19f022"])
                elif name == "cache":
                    section_cache(guard, payloads, args.fast_model, out, args.script_run)
                elif name == "shared_prefix":
                    section_shared_prefix(guard, payloads, args.fast_model, out,
                                          args.script_run)
                elif name == "cache_creative":
                    section_cache_creative(guard, payloads, models[0], out, args.script_run)
                elif name == "concurrency":
                    section_concurrency(guard, payloads, args.fast_model, out)
                _emit(out, {"section": name, "done": True, "loaded": ps()})
    finally:
        if out:
            out.close()


if __name__ == "__main__":
    main()
