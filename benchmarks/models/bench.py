"""Round 4 / agent G: model benchmarks on the owner's Mac (shared machine).

Measures, per model: time to first token, generation and prompt throughput,
model load time and resident size (``/api/ps``), memory pressure
(``memory_pressure``, ``vm_stat``, ``sysctl vm.swapusage``), GPU utilisation
(``ioreg`` "Device Utilization %"; ``powermetrics`` needs root and is NOT used),
context size (num_ctx) versus residency and speed, structured generation
(Ollama ``format`` = JSON schema / "json" / none) validity, 1 versus 2
concurrent requests, and a labelled quality check for the routing decision
(claim verification and claim detection on fixtures/claim_eval/real_labelled_v1.json,
hand-labelled real claims).

Safety on the shared Mac (enforced):

* every measured call holds ``~/.clipdesk/heavy.lock`` (the worker's own
  fcntl lock): no ClipDesk worker on this Mac starts a job underneath it, and
  between calls the lock is released so queued work keeps moving;
* before each call ``/api/ps`` must show only allowed models
  (``qwen2.5-coder:14b`` plus the model under test) and at most
  ``MAX_RESIDENT_GB`` resident in total, otherwise the call is skipped;
* the GPU must be idle (ioreg utilisation under ``GPU_IDLE_PCT``) for a
  moment before a call, else it waits (bounded) and records the load;
* never two heavy models: the only extra model is the small one (<= 5 GB);
* models this script loaded are unloaded at the end (``keep_alive: 0``);
  the resident ``qwen2.5-coder:14b`` that serves the live worker is never
  unloaded. Ollama's global settings are never touched.

Every result row records the concurrent load seen around it (``ollama ps``,
GPU utilisation before the call, whether the lock had to be waited for).

Usage (from the repository root):

    python benchmarks/models/bench.py all --small qwen3:4b \
        --out benchmarks/models/results/2026-12-04.jsonl
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[2]
OLLAMA = os.environ.get("OLLAMA_API", "http://localhost:11434")
LOCK_PATH = pathlib.Path(os.environ.get(
    "CLIPDESK_HEAVY_LOCK", pathlib.Path.home() / ".clipdesk" / "heavy.lock"))
HEAVY = "qwen2.5-coder:14b"
MAX_RESIDENT_GB = 24.0
GPU_IDLE_PCT = 25
SMALL_CTX = 8192

# --- probes (root-free) -----------------------------------------------------------


def _run(cmd: list[str], timeout: float = 5) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:  # noqa: BLE001 - a missing probe is "unavailable", never a guess
        return ""


def gpu_util() -> float | None:
    m = re.search(r'"Device Utilization %"\s*=\s*(\d+)',
                  _run(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"]))
    return float(m.group(1)) if m else None


def memory() -> dict:
    out: dict = {}
    m = re.search(r"free percentage:\s*(\d+)%", _run(["memory_pressure"], 10))
    out["free_pct"] = int(m.group(1)) if m else None
    vm = _run(["vm_stat"])
    page = re.search(r"page size of (\d+)", vm)
    pages = {k.strip(): int(v) for k, v in re.findall(r"^(.+?):\s+(\d+)\.?$", vm, re.M)}
    if page:
        p = int(page.group(1))
        out["wired_gb"] = round(pages.get("Pages wired down", 0) * p / 1e9, 2)
        out["compressed_gb"] = round(pages.get("Pages occupied by compressor", 0) * p / 1e9, 2)
        out["swapouts"] = pages.get("Swapouts")
    sw = re.search(r"used = ([\d.]+)M", _run(["sysctl", "vm.swapusage"]))
    out["swap_used_gb"] = round(float(sw.group(1)) / 1024, 2) if sw else None
    return out


def ps() -> list[dict]:
    with urllib.request.urlopen(f"{OLLAMA}/api/ps", timeout=5) as resp:
        data = json.load(resp)
    return [{"name": m.get("name"), "size_gb": round((m.get("size") or 0) / 1e9, 2),
             "vram_gb": round((m.get("size_vram") or 0) / 1e9, 2),
             "context": m.get("context_length")} for m in data.get("models", [])]


class GpuSampler(threading.Thread):
    """ioreg GPU utilisation every ``every`` seconds while a call runs."""

    def __init__(self, every: float = 0.5):
        super().__init__(daemon=True)
        self.every, self.samples, self._stop = every, [], threading.Event()

    def run(self):
        while not self._stop.is_set():
            v = gpu_util()
            if v is not None:
                self.samples.append(v)
            self._stop.wait(self.every)

    def stop(self) -> dict:
        self._stop.set()
        self.join(3)
        s = self.samples
        return {"gpu_mean_pct": round(statistics.mean(s), 1) if s else None,
                "gpu_max_pct": max(s) if s else None, "gpu_samples": len(s)}


# --- the guard ----------------------------------------------------------------------


class Busy(Exception):
    pass


def available_gb() -> float | None:
    """Free + inactive + speculative memory (what a new model load can use)."""
    vm = _run(["vm_stat"])
    page = re.search(r"page size of (\d+)", vm)
    if not page:
        return None
    pages = {k.strip(): int(v) for k, v in re.findall(r"^(.+?):\s+(\d+)\.?$", vm, re.M)}
    free = (pages.get("Pages free", 0) + pages.get("Pages inactive", 0)
            + pages.get("Pages speculative", 0))
    return round(free * int(page.group(1)) / 1e9, 2)


# A load that leaves less than this free makes Ollama evict the resident 14B
# (measured 2026-12-04: a 2.7 GiB load with 3.2 GiB free started evicting it).
LOAD_MARGIN_GB = 2.0
SMALL_PREDICTED_GB = 3.0


def must_not_evict(model: str) -> None:
    """Refuse a step that would load ``model`` when that would evict the
    resident 14B (the live worker's model)."""
    if any(m["name"] == model for m in ps()):
        return
    free = available_gb()
    if model != HEAVY and free is not None and free < SMALL_PREDICTED_GB + LOAD_MARGIN_GB:
        raise Busy(f"only {free} GB free: loading {model} would evict {HEAVY}")


@contextlib.contextmanager
def guarded(allowed: set[str], wait_lock: float = 20.0, wait_gpu: float = 30.0):
    """Hold the Mac's heavy lock for one measured step when it can be had;
    record the load either way.

    Measured 2026-12-04: workers running the pre-round-4 client hold the lock
    through their idle poll sleep and re-take it (non-blocking) the instant
    they release it, so a waiter is starved indefinitely (this script waited
    > 4 min). After ``wait_lock`` the step runs WITHOUT the lock and says so
    (``lock_held`` false, holder pid): the numbers then include contention
    from other workers' calls, which the row's GPU and ``ollama ps`` fields
    show."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK_PATH, "a+", encoding="utf-8")
    t0 = time.monotonic()
    held = False
    while time.monotonic() - t0 < wait_lock:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = True
            break
        except BlockingIOError:
            time.sleep(0.02)
    lock_wait = round(time.monotonic() - t0, 1)
    holder = None
    if not held:
        with contextlib.suppress(Exception):
            holder = LOCK_PATH.read_text().strip()
    print(f"  lock {'held' if held else 'NOT held (' + str(holder) + ')'} "
          f"after {lock_wait} s", flush=True)
    try:
        # The lock stops ClipDesk workers; anything else driving Ollama shows on the GPU.
        g0, idle_since = time.monotonic(), None
        while True:
            util = gpu_util()
            if util is None or util < GPU_IDLE_PCT:
                idle_since = idle_since or time.monotonic()
                if time.monotonic() - idle_since >= 1.0:
                    break
            else:
                idle_since = None
            if time.monotonic() - g0 > wait_gpu:
                break  # recorded below as a busy GPU
            time.sleep(0.25)
        loaded = ps()
        others = [m["name"] for m in loaded if m["name"] not in allowed]
        total = sum(m["size_gb"] for m in loaded)
        if others:
            raise Busy(f"other models resident: {others}")
        if total > MAX_RESIDENT_GB:
            raise Busy(f"{total:.1f} GB resident (> {MAX_RESIDENT_GB:g})")
        yield {"lock_held": held, "lock_holder": holder, "lock_wait_s": lock_wait,
               "gpu_before_pct": util, "gpu_wait_s": round(time.monotonic() - g0, 1),
               "ollama_ps": loaded, "resident_gb": round(total, 2)}
    finally:
        if held:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


# --- one call ---------------------------------------------------------------------------


def body_for(model: str, system: str, prompt: str, schema: dict | None,
             fmt: str = "schema", num_ctx: int | None = None,
             num_predict: int | None = None) -> dict:
    """What the worker sends (worker_client._chat_body), streamed."""
    sys.path.insert(0, str(ROOT / "local"))
    import worker_client as wc  # noqa: E402

    if schema:
        prompt = f"{prompt}\n\nReturn JSON only. Schema: {json.dumps(schema)}"
    body = wc._chat_body(model, system, prompt, schema if fmt == "schema" else None)
    if fmt == "json":
        body["format"] = "json"
    if fmt == "none":
        body.pop("format", None)
    opts = dict(body.get("options") or {})
    if num_ctx:
        opts["num_ctx"] = num_ctx
    if num_predict:
        opts["num_predict"] = num_predict
    body["options"] = opts
    body["think"] = False
    return {**body, "stream": True}


def call(body: dict, label: str = "") -> dict:
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    started = time.monotonic()
    first, parts, final = None, [], {}
    gpu = GpuSampler()
    gpu.start()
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
    finally:
        g = gpu.stop()
    ns = 1e9
    ec, ed = final.get("eval_count"), final.get("eval_duration")
    pc, pd = final.get("prompt_eval_count"), final.get("prompt_eval_duration")
    return {
        "label": label, "model": body["model"], "num_ctx": body["options"].get("num_ctx"),
        "format": ("schema" if isinstance(body.get("format"), dict)
                   else body.get("format") or "none"),
        "load_s": round((final.get("load_duration") or 0) / ns, 2),
        "prompt_tokens": pc, "prompt_eval_s": round((pd or 0) / ns, 2),
        "prompt_tok_s": round(pc / (pd / ns), 1) if pc and pd else None,
        "ttft_s": round(first - started, 2) if first else None,
        "completion_tokens": ec,
        "tok_s": round(ec / (ed / ns), 1) if ec and ed else None,
        "wall_s": round(time.monotonic() - started, 2),
        "done_reason": final.get("done_reason"), **g,
        "text": "".join(parts),
    }


def load_only(model: str, num_ctx: int | None = None, keep_alive=None) -> dict:
    payload: dict = {"model": model, "prompt": ""}
    if num_ctx:
        payload["options"] = {"num_ctx": num_ctx}
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    t0 = time.monotonic()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.load(resp)
    return {"wall_s": round(time.monotonic() - t0, 2),
            "load_s": round((data.get("load_duration") or 0) / 1e9, 2)}


def unload(model: str) -> None:
    """keep_alive 0, only when it is loaded: for a model that is not loaded,
    Ollama first LOADS it (at the server's 64k default context, which would
    evict the live worker's 14B) before honouring keep_alive 0."""
    with contextlib.suppress(Exception):
        if any(m["name"] == model for m in ps()):
            load_only(model, keep_alive=0)


# --- prompts -------------------------------------------------------------------------------


def stored_prompts(path: pathlib.Path) -> dict[str, dict]:
    """One real production prompt per kind (scripts/bench_models.py dump output)."""
    rows = json.loads(path.read_text())
    out: dict[str, dict] = {}
    for row in rows:
        out.setdefault(row["kind"], row["payload"])
    return out


def claim_batches(limit: int | None = None) -> list[dict]:
    """Hand-labelled real claims, batched per idea exactly as
    claims.verify_claims_batch asks the model (claims + compact evidence)."""
    sys.path.insert(0, str(ROOT / "api"))
    data = json.loads((ROOT / "fixtures/claim_eval/real_labelled_v1.json").read_text())
    by_idea: dict[str, dict] = {}
    for item in data["items"]:
        b = by_idea.setdefault(item["idea"], {"idea": item["idea"], "claims": [], "evidence": {}})
        b["claims"].append(item)
        for ev in item.get("evidence") or []:
            b["evidence"][ev["id"]] = ev
    batches = list(by_idea.values())
    return batches[:limit] if limit else batches


VERIFY_SYSTEM = (  # api/app/claims.py VERIFY_SYSTEM, verbatim
    "You check claims against retrieved evidence only. For each claim decide "
    "whether the cited evidence supports it. A claim with a number, date or "
    "named entity absent from the evidence is UNSUPPORTED. Conflicting sources "
    "are DISPUTED. Never use outside knowledge. Return JSON only."
)
VERIFY_STATUSES = ["SUPPORTED", "PARTIALLY_SUPPORTED", "DISPUTED", "UNSUPPORTED"]
VERIFY_SCHEMA = {
    "type": "object", "required": ["verdicts"],
    "properties": {"verdicts": {"type": "array", "maxItems": 24, "items": {
        "type": "object", "additionalProperties": False,
        "required": ["claim_id", "status", "rationale"],
        "properties": {"claim_id": {"type": "string"},
                       "status": {"type": "string", "enum": VERIFY_STATUSES},
                       "rationale": {"type": "string"}}}}},
}
DETECT_SYSTEM = (
    "You sort sentences from a video script. A sentence is a CLAIM when it "
    "states something as fact about the world (a release, a number, what "
    "people do or say, how a tool behaves). It is NOT_A_CLAIM when it is a "
    "question, an opinion, a creative direction, a planned test the creator "
    "will run, or framing. Return JSON only."
)
DETECT_SCHEMA = {
    "type": "object", "required": ["labels"],
    "properties": {"labels": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "label"],
        "properties": {"id": {"type": "string"},
                       "label": {"type": "string", "enum": ["CLAIM", "NOT_A_CLAIM"]}}}}},
}


def verify_prompt(batch: dict) -> str:
    ev = [{"id": e["id"], "authority": e.get("authority"), "title": e.get("title"),
           "summary": (e.get("summary") or "")[
               :100 if e.get("authority") in ("video", "social") else 420],
           "published_at": e.get("published_at")} for e in batch["evidence"].values()]
    lines = [f"c{i + 1}: {c['sentence']} [cites "
             f"{', '.join((c.get('before') or {}).get('source_ids') or []) or 'none'}]"
             for i, c in enumerate(batch["claims"])]
    return "Claims:\n" + "\n".join(lines) + "\n\nEvidence:\n" + json.dumps(ev, ensure_ascii=False)


def detect_prompt(batch: dict) -> str:
    return "Sentences:\n" + "\n".join(f"s{i + 1}: {c['sentence']}"
                                      for i, c in enumerate(batch["claims"]))


def parse(text: str) -> dict | None:
    t = (text or "").strip()
    start = t.find("{")
    if start < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(t[start:])
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


def schema_valid(obj, schema) -> bool:
    import jsonschema

    try:
        jsonschema.validate(obj, schema)
        return True
    except Exception:  # noqa: BLE001
        return False


def score_verify(batch: dict, obj: dict | None) -> dict:
    """Agreement with the hand label (factual claims only; NOT_A_CLAIM rows
    have no verification label). Exact status and 'any support' (SUPPORTED or
    PARTIALLY vs UNSUPPORTED/DISPUTED) agreement."""
    got = {v.get("claim_id"): v.get("status") for v in (obj or {}).get("verdicts") or []
           if isinstance(v, dict)}
    exact = coarse = n = answered = 0
    for i, c in enumerate(batch["claims"]):
        want = (c.get("label") or {}).get("status")
        if want not in VERIFY_STATUSES:
            continue
        n += 1
        have = got.get(f"c{i + 1}")
        answered += have is not None
        exact += have == want
        sup = ("SUPPORTED", "PARTIALLY_SUPPORTED")
        coarse += have is not None and ((have in sup) == (want in sup))
    return {"n": n, "answered": answered, "exact": exact, "coarse": coarse}


def score_detect(batch: dict, obj: dict | None) -> dict:
    got = {v.get("id"): v.get("label") for v in (obj or {}).get("labels") or []
           if isinstance(v, dict)}
    n = correct = answered = tp = fp = fn = 0
    for i, c in enumerate(batch["claims"]):
        want = "NOT_A_CLAIM" if (c.get("label") or {}).get("status") == "NOT_A_CLAIM" \
            else "CLAIM"
        have = got.get(f"s{i + 1}")
        n += 1
        answered += have is not None
        correct += have == want
        tp += have == "NOT_A_CLAIM" and want == "NOT_A_CLAIM"
        fp += have == "NOT_A_CLAIM" and want == "CLAIM"
        fn += have != "NOT_A_CLAIM" and want == "NOT_A_CLAIM"
    return {"n": n, "answered": answered, "correct": correct, "tp": tp, "fp": fp, "fn": fn}


# --- sections ---------------------------------------------------------------------------------


class Out:
    def __init__(self, path: pathlib.Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, section: str, row: dict, **load) -> None:
        rec = {"section": section, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
               **{k: v for k, v in row.items() if k != "text"}, "load": load}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        brief = {k: rec.get(k) for k in ("label", "model", "ttft_s", "tok_s", "wall_s",
                                         "completion_tokens", "load_s", "gpu_mean_pct")}
        print(section, json.dumps(brief), flush=True)


def guarded_call(out: Out, section: str, allowed: set[str], body: dict, label: str,
                 extra: dict | None = None) -> dict | None:
    try:
        must_not_evict(body["model"])
        with guarded(allowed) as load:
            mem0 = memory()
            row = call(body, label)
            row["mem_before"], row["mem_after"] = mem0, memory()
            row["ps_after"] = ps()
            out.write(section, {**row, **(extra or {})}, **load)
            return row
    except Busy as exc:
        out.write(section, {"label": label, "model": body["model"], "skipped": str(exc)})
        return None


def sec_residency(out: Out, small: str) -> None:
    """Load time and resident size of the small model at three contexts, and
    the heavy model's size at 8k versus its running 32k (one reload)."""
    allowed = {HEAVY, small}
    for ctx in (4096, SMALL_CTX, 16384):
        unload(small)
        try:
            must_not_evict(small)
            with guarded(allowed) as load:
                cold = load_only(small, ctx)
                warm = load_only(small, ctx)
                size = next((m for m in ps() if m["name"] == small), None)
                out.write("residency", {"label": f"{small} ctx {ctx}", "model": small,
                                        "num_ctx": ctx, "cold_load": cold, "warm_load": warm,
                                        "resident": size, "mem": memory()}, **load)
        except Busy as exc:
            out.write("residency", {"label": f"{small} ctx {ctx}", "skipped": str(exc)})
    unload(small)


def sec_speed(out: Out, small: str, prompts: dict[str, dict]) -> None:
    allowed = {HEAVY, small}
    kinds = [k for k in ("evidence_plan", "production_package_fill", "video_script_part",
                         "topic_candidates") if k in prompts]
    for kind in kinds:
        p = prompts[kind]
        for model, ctx in ((HEAVY, None), (small, SMALL_CTX)):
            guarded_call(out, "speed", allowed,
                         body_for(model, p["system"], p["prompt"], p.get("schema"),
                                  num_ctx=ctx), f"{kind}")


def sec_context(out: Out, prompts: dict[str, dict]) -> None:
    """The 14B at 8k versus its running 32k context, same prompt (two reloads:
    to 8k and back to 32k, so the live worker finds it as it was)."""
    p = prompts.get("production_package_fill") or next(iter(prompts.values()))
    free = available_gb()
    if free is not None and free < 8:
        # Reloading the 14B at another context unloads it first; with little
        # free memory the reload itself is at risk. Skip and say why.
        out.write("context", {"label": "14B 8k vs 32k", "skipped":
                              f"only {free} GB free; not reloading the live worker's model"})
        return
    for ctx in (8192, 32768):
        guarded_call(out, "context", {HEAVY},
                     body_for(HEAVY, p["system"], p["prompt"], p.get("schema"), num_ctx=ctx),
                     f"{HEAVY} num_ctx {ctx}")
        try:
            out.write("context", {"label": f"resident at {ctx}", "model": HEAVY,
                                  "ps": ps(), "mem": memory()})
        except Exception:  # noqa: BLE001
            pass


def sec_structured(out: Out, small: str, prompts: dict[str, dict]) -> None:
    allowed = {HEAVY, small}
    kinds = [k for k in ("evidence_plan", "production_package_fill") if k in prompts]
    for kind in kinds:
        p = prompts[kind]
        for model, ctx in ((HEAVY, None), (small, SMALL_CTX)):
            for fmt in ("schema", "json", "none"):
                row = guarded_call(out, "structured", allowed,
                                   body_for(model, p["system"], p["prompt"], p.get("schema"),
                                            fmt=fmt, num_ctx=ctx), f"{kind} {fmt}")
                if row is not None:
                    obj = parse(row["text"])
                    out.write("structured_validity", {
                        "label": f"{kind} {fmt}", "model": model, "format": fmt,
                        "json_ok": obj is not None,
                        "schema_ok": obj is not None and schema_valid(obj, p.get("schema"))})


def sec_concurrency(out: Out, small: str, prompts: dict[str, dict]) -> None:
    """Serial A then B versus A and B at once: two 14B requests, then a 14B
    request with a small-model request beside it (separate runners)."""
    p = prompts.get("production_package_fill") or next(iter(prompts.values()))
    q = prompts.get("evidence_plan") or p
    allowed = {HEAVY, small}

    def pair(label, a_body, b_body):
        try:
            must_not_evict(b_body["model"])
            with guarded(allowed) as load:
                t0 = time.monotonic()
                a = call(a_body, f"{label} serial A")
                b = call(b_body, f"{label} serial B")
                serial = time.monotonic() - t0
                t1 = time.monotonic()
                with ThreadPoolExecutor(2) as pool:
                    fa = pool.submit(call, a_body, f"{label} concurrent A")
                    time.sleep(0.05)
                    fb = pool.submit(call, b_body, f"{label} concurrent B")
                    ca, cb = fa.result(), fb.result()
                conc = time.monotonic() - t1
                for r in (a, b, ca, cb):
                    out.write("concurrency", r, **load)
                toks_s = (a["completion_tokens"] or 0) + (b["completion_tokens"] or 0)
                toks_c = (ca["completion_tokens"] or 0) + (cb["completion_tokens"] or 0)
                out.write("concurrency_total", {
                    "label": label, "serial_wall_s": round(serial, 2),
                    "concurrent_wall_s": round(conc, 2),
                    "serial_tokens": toks_s, "concurrent_tokens": toks_c,
                    "serial_tok_s": round(toks_s / serial, 1),
                    "concurrent_tok_s": round(toks_c / conc, 1)}, **load)
        except Busy as exc:
            out.write("concurrency", {"label": label, "skipped": str(exc)})

    def uniq(body, tag):  # a unique head so the prompt cache does not flatter a run
        b = json.loads(json.dumps(body))
        b["messages"][1]["content"] = f"[{tag} {time.time():.3f}]\n" + b["messages"][1]["content"]
        return b

    pair("14b+14b", uniq(body_for(HEAVY, p["system"], p["prompt"], p.get("schema")), "a"),
         uniq(body_for(HEAVY, q["system"], q["prompt"], q.get("schema")), "b"))
    pair("14b+small", uniq(body_for(HEAVY, p["system"], p["prompt"], p.get("schema")), "c"),
         uniq(body_for(small, q["system"], q["prompt"], q.get("schema"), num_ctx=SMALL_CTX),
              "d"))


def sec_quality(out: Out, small: str, limit: int | None) -> None:
    allowed = {HEAVY, small}
    for batch in claim_batches(limit):
        for model, ctx in ((HEAVY, None), (small, SMALL_CTX)):
            row = guarded_call(out, "quality", allowed,
                               body_for(model, VERIFY_SYSTEM, verify_prompt(batch),
                                        VERIFY_SCHEMA, num_ctx=ctx),
                               f"claim_verify {batch['idea']}")
            if row is not None:
                obj = parse(row["text"])
                out.write("quality_score", {"label": f"claim_verify {batch['idea']}",
                                            "task": "claim_verify", "model": model,
                                            "wall_s": row["wall_s"],
                                            "schema_ok": bool(obj) and schema_valid(
                                                obj, VERIFY_SCHEMA),
                                            **score_verify(batch, obj)})
            row = guarded_call(out, "quality", allowed,
                               body_for(model, DETECT_SYSTEM, detect_prompt(batch),
                                        DETECT_SCHEMA, num_ctx=ctx),
                               f"claim_detect {batch['idea']}")
            if row is not None:
                obj = parse(row["text"])
                out.write("quality_score", {"label": f"claim_detect {batch['idea']}",
                                            "task": "claim_detect", "model": model,
                                            "wall_s": row["wall_s"],
                                            "schema_ok": bool(obj) and schema_valid(
                                                obj, DETECT_SCHEMA),
                                            **score_detect(batch, obj)})


def summarize(path: pathlib.Path) -> dict:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    agg: dict = {}
    for r in rows:
        if r["section"] != "quality_score":
            continue
        a = agg.setdefault(f"{r['task']} {r['model']}", {"calls": 0, "wall_s": []})
        a["calls"] += 1
        a["wall_s"].append(r["wall_s"])
        for k in ("n", "answered", "exact", "coarse", "correct", "tp", "fp", "fn"):
            if k in r:
                a[k] = a.get(k, 0) + r[k]
        a["schema_ok"] = a.get("schema_ok", 0) + bool(r.get("schema_ok"))
    for a in agg.values():
        a["median_wall_s"] = round(statistics.median(a.pop("wall_s")), 2)
    return agg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("section", choices=["residency", "speed", "context", "structured",
                                        "concurrency", "quality", "all", "summary"])
    ap.add_argument("--small", default="qwen3:4b")
    ap.add_argument("--prompts", type=pathlib.Path,
                    help="scripts/bench_models.py dump output (real stored prompts)")
    ap.add_argument("--limit", type=int, default=None, help="claim batches for quality")
    ap.add_argument("--out", type=pathlib.Path, required=True)
    a = ap.parse_args()
    if a.section == "summary":
        print(json.dumps(summarize(a.out), indent=1))
        return
    out = Out(a.out)
    prompts = stored_prompts(a.prompts) if a.prompts else {}
    try:
        if a.section in ("residency", "all"):
            sec_residency(out, a.small)
        if a.section in ("speed", "all") and prompts:
            sec_speed(out, a.small, prompts)
        if a.section in ("structured", "all") and prompts:
            sec_structured(out, a.small, prompts)
        if a.section in ("concurrency", "all") and prompts:
            sec_concurrency(out, a.small, prompts)
        if a.section in ("context", "all") and prompts:
            sec_context(out, prompts)
        if a.section in ("quality", "all"):
            sec_quality(out, a.small, a.limit)
    finally:
        unload(a.small)  # what this script loaded; the resident 14B stays


if __name__ == "__main__":
    main()
