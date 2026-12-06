"""Old vs new ideation on a fixed dataset, with the real local model.

    .venv/bin/python scripts/creative_lab_eval.py \
        --dataset benchmarks/creative_calibration/round4-dataset.json \
        --out benchmarks/creative_calibration/round4-results.json \
        [--topics "Video editing,AI"] [--arms old,new] [--model qwen2.5-coder:14b]

Both arms get the identical evidence, persona/creator context, empty channel
history and the same wall-clock budget, and call the same local model through
Ollama's native chat API exactly as the worker does (temperature 0, the JSON
schema as ``format``, streamed so the early-first reader can surface the first
qualified concept). No database is touched: rule evaluations are not recorded.

Recorded per topic and arm: every model call (kind, seconds, tokens), the
premise-duplicate rate (pairs judged "same direction" by
``creative.concept_similarity`` over the delivered concepts and over the whole
generated pool), gate pass rates, time to the first qualified concept and to
4 concepts, and the concepts themselves for human review. Nothing here is a
creativity score: the side-by-side concepts in docs/creative-eval-round4.md
are what a human judges.
"""
from __future__ import annotations

import argparse
import importlib.util as ilu
import itertools
import json
import os
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / "api"))
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    _spec = ilu.spec_from_file_location(_name, _src)
    _mod = ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    sys.modules[_name] = _mod
os.environ["MLX_WHISPER_URL"] = ""
# No database: a pool that cannot resolve fails fast and is never used.
os.environ.setdefault("DATABASE_URL", "postgresql://none@127.0.0.1:1/none")
for _key in ("YOUTUBE_API_KEY", "TAVILY_API_KEY", "EXA_API_KEY", "FIRECRAWL_API_KEY",
             "SOCIALCRAWL_API_KEY", "BRAVE_API_KEY"):
    os.environ[_key] = ""

from app import ai, creative, creative_lab, intelligence  # noqa: E402

OLLAMA = os.environ.get("OLLAMA_API", "http://127.0.0.1:11434")
PARTIAL_EVERY = 1.5


class Clock:
    def __init__(self):
        self.t0 = time.monotonic()
        self.first_qualified = None
        self.calls: list[dict] = []
        self.raw: list[dict] = []

    def now(self) -> float:
        return round(time.monotonic() - self.t0, 1)


def make_call(model: str, clock: Clock):
    """A ``run_ai``-compatible call to local Ollama, streamed."""

    def call(user, page, kind, system, prompt, schema=None, model_override=None,
             durable=False, model_=None, **_kw):
        body = {"model": model, "stream": True, "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        if schema:
            body["format"] = schema
        started = time.monotonic()
        req = urllib.request.Request(f"{OLLAMA}/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        parts: list[str] = []
        last = 0.0
        usage = {}
        partial = ai._on_partial.get()
        try:
            with urllib.request.urlopen(req, timeout=900) as resp:
                for line in resp:
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    parts.append(chunk.get("message", {}).get("content", ""))
                    if chunk.get("done"):
                        usage = chunk
                    if partial and time.monotonic() - last >= PARTIAL_EVERY:
                        last = time.monotonic()
                        partial(kind, "".join(parts))
        except Exception as exc:  # noqa: BLE001 - recorded as a fallback
            clock.calls.append({"kind": kind, "seconds": round(time.monotonic() - started, 1),
                                "error": str(exc)[:200], "fallback": True})
            return None, True
        text = "".join(parts)
        if partial:
            partial(kind, text)
        clock.calls.append({
            "kind": kind, "seconds": round(time.monotonic() - started, 1),
            "at": clock.now(), "prompt_tokens": usage.get("prompt_eval_count"),
            "completion_tokens": usage.get("eval_count"), "fallback": False})
        clock.raw.append({"kind": kind, "output": text})
        try:
            return json.loads(text), False
        except ValueError:
            return None, True

    def run_ai_like(user, page, kind, system, prompt, schema=None, model=None, durable=False):
        return call(user, page, kind, system, prompt, schema)

    return run_ai_like


def labelled_records(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        r = dict(r)
        r.setdefault("method", "fixture")
        r.setdefault("fingerprint", r.get("source_url"))
        out.append(r)
    return out


def dup_rate(items: list[dict], topic: str) -> dict:
    pairs = list(itertools.combinations(range(len(items)), 2))
    dups = []
    for i, j in pairs:
        sim = creative.concept_similarity(items[i], items[j], topic=topic)
        if sim["same_direction"]:
            dups.append([i, j, sim["similarity"]])
    return {"pairs": len(pairs), "duplicate_pairs": len(dups),
            "rate": round(len(dups) / len(pairs), 3) if pairs else 0.0, "which": dups}


def readable(c: dict) -> dict:
    concept = c.get("concept") or {}
    premise = concept.get("premise_sentence") or concept.get("premise") or c.get("angle") or ""
    return {"title_words": creative_lab._words(c.get("title")),
            "premise_words": creative_lab._words(premise),
            "jargon": creative_lab.jargon_terms(f"{c.get('title')} {premise}")}


def summary(c: dict) -> dict:
    concept = c.get("concept") or {}
    return {
        "title": c.get("title"), "hook": c.get("hook"),
        "premise": concept.get("premise_sentence") or concept.get("premise"),
        "mechanism": concept.get("mechanism"), "archetype": concept.get("archetype"),
        "humor": concept.get("humor_mechanism"), "twist": concept.get("twist"),
        "payoff": concept.get("viewer_payoff") or concept.get("visible_result"),
        "story_or_demo": concept.get("story") or concept.get("demonstration"),
        "effort": concept.get("production_effort") or concept.get("effort"),
        "packaging": concept.get("packaging"),
        "quality_checks": {k: v.get("ok") for k, v in (concept.get("quality_checks") or {}).items()},
        "critic_notes": concept.get("critic_notes"),
        "exploratory": bool(c.get("exploratory") or concept.get("exploratory")),
        "rescued": bool(c.get("rescued")),
        "readability": readable(c),
    }


def run_old(topic: dict, records: list[dict], creator: dict, model: str) -> dict:
    clock = Clock()
    call = make_call(model, clock)
    intelligence.run_ai = call  # generate_with_user / premise tournament
    steer = intelligence.build_steer([], [], None, topic_name=topic["name"])

    def reader(kind, text):
        if clock.first_qualified is not None or kind != "topic_candidates":
            return
        objs = intelligence.partial_candidates(text)
        if not objs:
            return
        labelled = intelligence.ideation_evidence(records)
        shaped = intelligence.shape_candidates(objs, labelled)
        chosen = intelligence.early_qualified(shaped, records, [], creator, [], {}, topic)
        if chosen is not None:
            clock.first_qualified = clock.now()

    token = ai.set_partial_callback(reader)
    try:
        out = intelligence.ideate({"id": "eval"}, topic, records, creator=creator,
                                  signals=[], prior=[], steer=steer, preferences={},
                                  record_rules=False, tournament=True)
    finally:
        ai.reset_partial_callback(token)
    cands, sensational = intelligence.curiosity_gate(out["candidates"])
    done = clock.now()
    qualified = [c for c in cands if not c.get("rescued")]
    generated = out["stats"].get("generated", 0)
    pool = []
    for raw in clock.raw:
        if raw["kind"].startswith("topic_candidates"):
            try:
                pool += intelligence.shape_candidates(
                    json.loads(raw["output"]).get("candidates") or [],
                    intelligence.ideation_evidence(records))
            except ValueError:
                pass
    return {
        "arm": "old", "seconds": done, "calls": clock.calls,
        "first_qualified_seconds": clock.first_qualified or (done if qualified else None),
        "four_concepts_seconds": done if len(cands) >= 4 else None,
        "delivered": len(cands), "qualified": len(qualified),
        "rescued": len([c for c in cands if c.get("rescued")]),
        "gate_pass_rate": round(len(qualified) / generated, 3) if generated else 0.0,
        "generated_concepts": generated,
        "delivered_duplicates": dup_rate(cands, topic["name"]),
        "pool_duplicates": dup_rate(pool, topic["name"]),
        "rejected": [{"title": r.get("title"), "gates": r.get("gates"),
                      "defects": r.get("creative_defects")} for r in out["rejected"]][:30],
        "concepts": [summary(c) for c in cands],
        "raw": clock.raw,
    }


def run_new(topic: dict, records: list[dict], creator: dict, model: str,
            lab_seconds: float) -> dict:
    clock = Clock()
    call = make_call(model, clock)
    ctx: dict = {}
    counts = {"qualified_at": []}

    def ready(session):
        ctx["session"] = session
        ctx["gate"] = intelligence.lab_gate(records, [], creator, [], {}, False, topic)

    def reader(kind, text):
        if clock.first_qualified is not None or kind != "creative_lab_develop":
            return
        objs = intelligence.partial_candidates(text)
        if not objs or "session" not in ctx:
            return
        passed, _rows, _soft = ctx["gate"](ctx["session"].shape(objs))
        if passed:
            clock.first_qualified = clock.now()

    token = ai.set_partial_callback(reader)
    try:
        out = intelligence.ideate_lab(
            {"id": "eval"}, topic, records, creator=creator, signals=[], prior=[],
            steer=intelligence.build_steer([], [], None, topic_name=topic["name"]),
            preferences={}, record_rules=False, deadline_epoch=time.time() + lab_seconds,
            session_ready=ready, call=call)
    finally:
        ai.reset_partial_callback(token)
    cands, sensational = intelligence.curiosity_gate(out["candidates"])
    done = clock.now()
    lab = out["lab"]
    qualified = [c for c in cands if not c.get("exploratory")]
    session = ctx.get("session")
    pool = [creative_lab._premise_as_candidate(p) for p in (session.pool if session else [])]
    raw_pool = lab.get("pool", 0)
    # When did the 4th concept qualify: the end of the develop call that made it.
    develop_ends = [c["at"] for c in clock.calls if c["kind"] == "creative_lab_develop"]
    return {
        "arm": "new", "seconds": done, "calls": clock.calls,
        "first_qualified_seconds": clock.first_qualified or (
            develop_ends[0] if qualified and develop_ends else None),
        "four_concepts_seconds": (develop_ends[-1] if len(qualified) >= 4 and develop_ends
                                  else None),
        "delivered": len(cands), "qualified": len(qualified),
        "exploratory": len([c for c in cands if c.get("exploratory")]),
        "premises_pitched": raw_pool, "premises_kept_after_screen": lab.get("pool_kept"),
        "critic_rejected": lab.get("critic_rejected"), "developed": lab.get("developed"),
        "premise_screen_pass_rate": round((lab.get("pool_kept") or 0) / raw_pool, 3)
        if raw_pool else 0.0,
        "gate_pass_rate": round(len(qualified) / lab["developed"], 3)
        if lab.get("developed") else 0.0,
        "mechanisms_delivered": [((c.get("concept") or {}).get("mechanism")) for c in cands],
        "recovery": lab.get("recovery"),
        "delivered_duplicates": dup_rate(cands, topic["name"]),
        "pool_duplicates": dup_rate(pool, topic["name"]),
        "rejected": [{"title": r.get("title"), "gates": r.get("gates"),
                      "reasons": r.get("reasons"), "defects": r.get("creative_defects"),
                      "stage": r.get("stage")} for r in out["rejected"]][:40],
        "concepts": [summary(c) for c in cands],
        "raw": clock.raw,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--topics", default="")
    ap.add_argument("--arms", default="old,new")
    ap.add_argument("--model", default="qwen2.5-coder:14b")
    ap.add_argument("--lab-seconds", type=float, default=360.0,
                    help="ideation budget (a 600 s run: lab ends <= 420 s in, "
                         "~60 s of retrieval before it)")
    args = ap.parse_args()
    data = json.loads(pathlib.Path(args.dataset).read_text())
    wanted = {t.strip() for t in args.topics.split(",") if t.strip()}
    out_path = pathlib.Path(args.out)
    results = json.loads(out_path.read_text()) if out_path.exists() else {"runs": []}
    creator = data.get("creator") or {}
    for entry in data["topics"]:
        if wanted and entry["name"] not in wanted:
            continue
        topic = {"id": "eval", "name": entry["name"], "keywords": entry.get("keywords") or [],
                 "region": None, "language": "en"}
        records = labelled_records(entry["records"])
        for arm in [a.strip() for a in args.arms.split(",") if a.strip()]:
            print(f"[{time.strftime('%H:%M:%S')}] {entry['name']} / {arm}", flush=True)
            if arm == "old":
                res = run_old(topic, records, creator, args.model)
            else:
                res = run_new(topic, records, creator, args.model, args.lab_seconds)
            res.update({"topic": entry["name"], "model": args.model,
                        "evidence_items": len(records),
                        "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            results["runs"] = [r for r in results["runs"]
                               if not (r["topic"] == entry["name"] and r["arm"] == arm)]
            results["runs"].append(res)
            out_path.write_text(json.dumps(results, indent=1, ensure_ascii=False))
            print(f"   delivered {res['delivered']} qualified {res['qualified']} "
                  f"in {res['seconds']} s; first qualified {res['first_qualified_seconds']}",
                  flush=True)


if __name__ == "__main__":
    main()
