#!/usr/bin/env python3
"""Offline certification of channel research: real sources, real local model.

Runs the research pipeline for one channel interest without a database and
prints what actually happened at every stage: sources selected and queried,
evidence per source, every rejection with its gate, the final ideas with their
script word counts, and the wall time of each stage on this machine.

    .venv/bin/python scripts/certify_research_offline.py
    .venv/bin/python scripts/certify_research_offline.py \
        --interest "Who controls the worldwide money?" --out /tmp/cert.json

What is real: ``channel_research.derive_keywords`` / ``derive_categories`` (the
pure half of ``ensure_topic``), ``intelligence.source_plan``,
``collect_evidence`` against the live internet, demand extraction, clustering,
gap follow-ups, evidence ranking, ``intelligence.ideate`` (generation, quality
filter, de-duplication, scoring, hard gates, creative critic),
``generate_angles``, ``write_script`` (evidence plan, script outline, narration
in parts, production package) and deterministic claim validation — the same prompts,
schemas and validators the product runs.

What is substituted, and only this:

* transport   ``run_ai`` is replaced by a call to the local Ollama
              OpenAI-compatible endpoint that mirrors ``local/worker_client.py``
              (schema appended to the prompt, temperature 0, reply capped at
              the worker's 8000 characters) and ``remote_inference`` (JSON
              extraction, then ``jsonschema`` validation). One request at a
              time. Never the ``:cloud`` alias.
* database    nothing is read or written. ``keys._row`` returns no stored key
              (the YouTube key comes from the environment, by reference),
              ``gaps._record_gap`` is a no-op, and platform-rule evaluation
              rows are not recorded. Lifecycle history and stored demand
              signals do not exist offline; demand signals are extracted from
              this run's own records.

Nothing is seeded, recorded or padded. Fewer than three ideas is a result, and
the script says why. Exit code 0 when at least three ideas carry a complete
script, 1 otherwise.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import pathlib
import sys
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
os.chdir(ROOT)  # settings read .env by reference; no value is ever printed

import jsonschema  # noqa: E402

from app import (channel_research, claims, connectors, creative, demand,  # noqa: E402
                 gaps, intelligence, keys, remote_inference, scripts)

# Native Ollama chat, mirroring the measured defaults in
# local/worker_client.py: thinking OFF and the schema as a structured
# ``format``. Measured on this owner's machine: thinking on = 296 s / 7,287
# tokens (about 16,000 characters of hidden reasoning); thinking off + schema
# = 83 s / 1,308 tokens, valid JSON. The OpenAI-compatible route reports no
# eval_count or prompt/eval durations, so it cannot measure time to first token.
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
THINK = os.environ.get("CLIPDESK_OLLAMA_THINK", "false").strip().lower()
NUM_CTX = int(os.environ.get("CLIPDESK_OLLAMA_NUM_CTX", "0") or 0)
KEEP_ALIVE = os.environ.get("CLIPDESK_OLLAMA_KEEP_ALIVE", "").strip()
WORKER_OUTPUT_CAP = 8000   # local/worker_client.py sends output[:8000]
CALLS: list[dict] = []
MODEL = "qwen2.5-coder:14b"


def _durations(data: dict) -> dict:
    """Real token counts and stage timings from a native /api/chat reply."""
    eval_ns = int(data.get("eval_duration") or 0)
    completion = int(data.get("eval_count") or 0)
    load_ns = int(data.get("load_duration") or 0)
    prompt_ns = int(data.get("prompt_eval_duration") or 0)
    return {
        "prompt_tokens": int(data.get("prompt_eval_count") or 0),
        "completion_tokens": completion,
        "prompt_eval_ms": int(prompt_ns / 1_000_000),
        "eval_ms": int(eval_ns / 1_000_000),
        "load_ms": int(load_ns / 1_000_000),
        # A first token waits for the model to load and the prompt to be read.
        "ttft_ms": int((load_ns + prompt_ns) / 1_000_000),
        "tokens_per_second": (round(completion / (eval_ns / 1e9), 1)
                              if completion and eval_ns else None),
    }


def ollama_run_ai(user, page, kind, system, prompt, schema=None, model=None,
                  durable=False, max_tokens=None, think=False, **kwargs):
    """Transport only: what the paired worker does, then what the API does.

    Uses native ``/api/chat`` with ``think=false`` and the schema as a
    structured ``format``, exactly as ``local/worker_client.py`` ships them.
    ``max_tokens``/``think`` from the pipeline are honoured; unknown keyword
    arguments are ignored so a new pipeline option cannot break the harness.
    """
    if schema:
        prompt = f"{prompt}\n\nReturn JSON only. Schema: {json.dumps(schema)}"
    options = {"temperature": 0}
    if NUM_CTX > 0:
        options["num_ctx"] = NUM_CTX
    if max_tokens:
        options["num_predict"] = int(max_tokens)
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system or "You are a helpful assistant."},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": options,
    }
    if THINK in ("true", "false"):
        body["think"] = THINK == "true"
    if KEEP_ALIVE:
        body["keep_alive"] = KEEP_ALIVE
    if schema:
        body["format"] = schema
    started = time.monotonic()
    call = {"kind": kind, "ok": False, "prompt_chars": len(prompt)}
    try:
        req = urllib.request.Request(
            f"{OLLAMA}/api/chat", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=900) as resp:
            data = json.load(resp)
        output = (data.get("message") or {}).get("content") or ""
        call.update(_durations(data))
        call.update(output_chars=len(output),
                    truncated_by_worker_cap=len(output) > WORKER_OUTPUT_CAP,
                    done_reason=data.get("done_reason"))
        parsed = remote_inference._parse_output(output[:WORKER_OUTPUT_CAP])
        if schema is not None:
            jsonschema.validate(parsed, schema)
        call["ok"] = True
        return parsed, False
    except jsonschema.ValidationError as exc:
        call["error"] = f"schema: {exc.message[:200]} at {list(exc.absolute_path)}"
        return None, True
    except Exception as exc:  # noqa: BLE001 - reported, like the product does
        call["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        return None, True
    finally:
        call["seconds"] = round(time.monotonic() - started, 1)
        CALLS.append(call)
        print(f"    [model] {kind}: {call['seconds']}s "
              f"ttft={call.get('ttft_ms')}ms "
              f"prompt_tok={call.get('prompt_tokens')} "
              f"out_tok={call.get('completion_tokens')} "
              f"{call.get('tokens_per_second')} tok/s "
              f"out_chars={call.get('output_chars')} "
              f"done={call.get('done_reason')} "
              + ("ok" if call["ok"] else f"FAILED {call.get('error')}"),
              flush=True)


def install_offline_db() -> None:
    """No database at all: reads answer empty, writes are accepted and dropped.

    Measured 2026-12-05: with the pool unreachable, ``persist_creative``'s
    writes each blocked on a 300-second reconnect attempt, so a certification
    that had already succeeded twice at generation never reached its report.
    Offline mode has no DB by design; stub the three entry points the pipeline
    uses (``session``, ``read``, ``write_one``).
    """
    class _Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, *a, **k):
            return None

        def executemany(self, *a, **k):
            return None

        def fetchone(self):
            return None

        def fetchall(self):
            return []

        def fetchmany(self, *a):
            return []

    class _Conn:
        closed = False

        def cursor(self):
            return _Cursor()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            self.closed = True

    @contextlib.contextmanager
    def session(direct=False):
        yield _Conn()

    from app import db as _db

    _db.session = session
    _db.read = lambda *a, **k: []
    _db.write_one = lambda *a, **k: None


def install_substitutes(use_db_keys: bool) -> None:
    for module in (intelligence, creative, scripts, claims):
        module.run_ai = ollama_run_ai
    install_offline_db()
    if not use_db_keys:
        keys._row = lambda name: None
    gaps._record_gap = lambda *a, **k: None


PERSONA = {
    "niche": "finance and economics explained",
    "category": "Finance",
    "audience": "curious adults who want to understand how money and the "
                "economy really work",
    "audience_level": "beginner",
    "expertise": ["economics", "personal finance"],
    "interests": ["central banking", "monetary policy", "global finance"],
    "point_of_view": "plain-language explanations built on primary sources, "
                     "no conspiracy theories",
    "format": "youtube_long",
    "equipment": "screen recording, charts and a talking head",
    "time_availability": "one long-form video a week",
    "content_pillars": ["how money works", "who decides", "what it means for you"],
    "language": "en",
}


def build_topic(interest: str, brief: dict) -> dict:
    """The topic ``channel_research.ensure_topic`` would store, minus the row."""
    return {
        "id": None, "slug": None, "name": interest,
        "keywords": channel_research.derive_keywords(interest),
        "categories": channel_research.derive_categories(interest, None, brief),
        "region": None, "language": brief["persona"].get("language"),
    }


def stage(name: str, timings: dict):
    class _Timer:
        def __enter__(self_inner):
            self_inner.started = time.monotonic()
            print(f"\n== {name} ==", flush=True)
            return self_inner

        def __exit__(self_inner, *exc):
            timings[name] = round(time.monotonic() - self_inner.started, 1)
            print(f"   ({timings[name]}s)", flush=True)
            return False
    return _Timer()


REQUIRED_FIELDS = (
    "title", "audience", "audience_problem", "why_worth_making", "evidence_refs",
    "original_angle", "differentiation", "hook", "script", "narrative_structure",
    "visual_instructions", "viewer_payoff", "recording_prep", "shot_list",
    "b_roll", "thumbnail_direction", "alternative_titles", "derived_shorts",
    "claims_with_sources", "production_difficulty", "next_action",
)


def idea_view(candidate: dict, written: dict) -> dict:
    """The idea as the product would store it, flattened for inspection."""
    script = written.get("script") or {}
    concept = candidate.get("concept") or {}
    return {
        "title": candidate.get("title"),
        "audience": candidate.get("audience"),
        "audience_problem": concept.get("audience_problem"),
        "why_worth_making": candidate.get("promise"),
        "why_now": script.get("why_now") or candidate.get("why_now"),
        "evidence_refs": candidate.get("evidence_refs") or [],
        "original_angle": candidate.get("angle"),
        "alternative_angles": candidate.get("angles") or [],
        "existing_coverage": concept.get("existing_coverage") or [],
        "differentiation": concept.get("unique_contribution"),
        "hook": script.get("hook") or candidate.get("hook"),
        "script": script.get("narrative") or [],
        "narrative_structure": [b.get("beat") for b in script.get("narrative") or []],
        "visual_instructions": [b.get("visual") for b in script.get("narrative") or []],
        "viewer_payoff": script.get("payoff"),
        "recording_prep": script.get("recording_prep") or [],
        "shot_list": script.get("shot_list") or [],
        "b_roll": script.get("broll_requirements") or [],
        "thumbnail_direction": script.get("thumbnail_concept"),
        "alternative_titles": script.get("alternative_titles") or [],
        "derived_shorts": script.get("shorts") or [],
        "claims_with_sources": written.get("claims") or [],
        "production_difficulty": script.get("production_effort"),
        "next_action": script.get("next_action")
        or intelligence.next_action(None, [], written.get("error")),
        "script_state": "ready" if script else "failed",
        "script_error": written.get("error"),
        "script_words": written.get("words", 0),
        "package_source": script.get("package_source"),
        "classification": (candidate.get("qualification") or {}).get("classification"),
        "editorial_score": (candidate.get("editorial") or {}).get("score"),
    }


def main() -> int:
    global MODEL
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--interest", default="Who controls the worldwide money?")
    parser.add_argument("--channel", default="Money Explained")
    parser.add_argument("--mode", default="daily", choices=intelligence.RESEARCH_MODES)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--evidence-cache", default=None,
                        help="reuse (or write) the retrieved evidence as JSON so "
                             "model stages can be re-run without new API quota")
    parser.add_argument("--db-keys", action="store_true",
                        help="read the stored YouTube key (read-only SELECT)")
    parser.add_argument("--out", default=None, help="write the full result as JSON")
    args = parser.parse_args()
    if ":cloud" in args.model or "cloud" in args.model.split(":")[-1]:
        print("refusing a cloud model alias: local inference only")
        return 2
    MODEL = args.model
    install_substitutes(args.db_keys)
    timings: dict[str, float] = {}
    run_started = time.monotonic()
    user = {"id": "offline-certification"}
    brief = {"category": PERSONA["category"], "niches": ["economics"],
             "persona": PERSONA, "strategy": {}}
    topic = build_topic(args.interest, brief)
    print(f"Channel: {args.channel}  |  interest: {args.interest}")
    print(f"mode={args.mode}  model={MODEL}  queries={intelligence._queries(topic)}")
    print(f"categories={topic['categories']}")

    cache_path = pathlib.Path(args.evidence_cache) if args.evidence_cache else None
    if cache_path and cache_path.exists():
        cached = json.loads(cache_path.read_text())
        records, counters, signals = cached["records"], cached["counters"], cached["signals"]
        gap_trace = cached.get("gap_trace") or []
        print(f"\n== evidence (from cache {cache_path}) ==")
    else:
        with stage("plan + retrieve", timings):
            plan = intelligence.source_plan(topic, PERSONA, [])
            records, counters = intelligence.collect_evidence(topic, plan)
        with stage("demand", timings):
            signals = intelligence._demand_signals(topic) + [
                s for s in demand.extract(records)
                if s["classification"] != "INSUFFICIENT_EVIDENCE"
            ]
            unique = {}
            for signal in signals:
                unique.setdefault(signal["fingerprint"], signal)
            signals = list(unique.values())
            print(f"   {len(signals)} audience signal(s)")
        with stage("cluster + gap", timings):
            clusters = intelligence.cluster_records(records)
            before = len(records)
            records, gap_trace = gaps.run_rounds(topic, records, clusters, "offline", user)
            records = intelligence.rank_evidence(topic, records)
            counters["gap_added"] = len(records) - before
            counters["coverage"] = connectors.coverage(records)
            counters.update(intelligence._counts(records))
            print(f"   {len(clusters)} cluster(s); follow-ups added "
                  f"{counters['gap_added']} record(s)")
        if cache_path:
            cache_path.write_text(json.dumps({
                "records": records, "counters": counters, "signals": signals,
                "gap_trace": gap_trace}, ensure_ascii=False))

    print("\n-- sources selected --")
    for entry in counters.get("source_plan") or []:
        print(f"   {entry['source']}: {entry['reason']}")
    print("-- sources queried --")
    for entry in counters.get("sources_queried") or []:
        print(f"   {entry['source']}: {entry['requests']} request(s), "
              f"{entry['successful']} successful, {entry['failed']} failed, "
              f"{entry['evidence']} record(s) kept")
    print("-- evidence per source --")
    for key, count in sorted((counters.get("evidence_by_source") or {}).items()):
        print(f"   {count:3d}  {key}")
    print("-- failures --")
    for key, info in (counters.get("failures") or {}).items():
        print(f"   {key}: {info['reason']} x{info['count']} — {info['detail'][:110]}")
    if not counters.get("failures"):
        print("   none")
    print("-- not used --")
    for entry in counters.get("sources_skipped") or []:
        print(f"   {entry['source']}: {entry['reason']}")
    print(f"-- coverage -- {counters.get('coverage')}")
    limit = min(intelligence._mode_evidence_limit(
        args.mode, intelligence.settings.research_evidence_limit),
        intelligence.CREATIVE_EVIDENCE_LIMIT)
    print(f"-- the {limit} records the model reads --")
    for i, record in enumerate(records[:limit]):
        print(f"   e{i + 1} [{record.get('authority')}] {record['title'][:90]}")
    if not records:
        print("\nNo evidence was retrieved; nothing can be proposed.")
        return 1

    with stage("ideate (generate, filter, dedupe, score, gate)", timings):
        outcome = intelligence.ideate(
            user, topic, records, creator=PERSONA, signals=signals, prior=[],
            steer=intelligence.build_steer([], [], None), preferences={},
            evidence_limit=intelligence._mode_evidence_limit(
                args.mode, intelligence.settings.research_evidence_limit),
            record_rules=False,
        )
        print(f"   stats: {outcome['stats']}  fallback={outcome['fallback']}")
        for row in outcome["rejected"]:
            reasons = (row.get("gates") or []) + (row.get("creative_defects") or [])
            print(f"   REJECTED round {row.get('round')} [{row.get('stage')}] "
                  f"{row.get('title')!r}: {', '.join(reasons)}"
                  + (f" (similar to {row['similar_to']!r})" if row.get("similar_to") else ""))
        for candidate in outcome["candidates"]:
            print(f"   QUALIFIED {candidate.get('title')!r} "
                  f"[{candidate['qualification']['classification']}, "
                  f"score {candidate['editorial'].get('score')}, cites "
                  f"{candidate['qualification'].get('evidence_authority')}]")
    candidates = outcome["candidates"]

    if candidates and args.mode != "quick":
        with stage("angles", timings):
            for candidate in candidates:
                candidate["angles"] = intelligence.generate_angles(
                    user, topic, candidate, records, PERSONA)
                print(f"   {len(candidate['angles'])} angle(s) for "
                      f"{candidate.get('title')!r}")

    budget = min(intelligence.mode_script_limit(
        args.mode, intelligence.settings.script_limit),
        intelligence.MAX_SCRIPTS_PER_RUN)
    ideas_out: list[dict] = []
    for index, candidate in enumerate(candidates):
        if index >= budget:
            ideas_out.append(idea_view(candidate, {"error": "concept only: "
                                                   "this mode writes no script"}))
            continue
        with stage(f"script {index + 1}/{min(len(candidates), budget)}", timings):
            written = intelligence.write_script(user, topic, candidate, records, PERSONA)
            view = idea_view(candidate, written)
            ideas_out.append(view)
            if written["error"]:
                print(f"   FAILED: {written['error']}")
            else:
                statuses: dict[str, int] = {}
                for claim in written["claims"]:
                    statuses[claim["status"]] = statuses.get(claim["status"], 0) + 1
                missing = [f for f in REQUIRED_FIELDS if not view.get(f)]
                print(f"   {written['words']} spoken words, "
                      f"{len(view['script'])} beats, claims {statuses}, "
                      f"package={view['package_source']}")
                print(f"   missing fields: {missing or 'none'}")

    total = round(time.monotonic() - run_started, 1)
    ready = [i for i in ideas_out if i["script_state"] == "ready"]
    print("\n================ SUMMARY ================")
    print(f"evidence: {counters.get('evidence')} record(s); coverage "
          f"{counters.get('coverage')}")
    print(f"candidates generated: {outcome['stats']['generated']} in "
          f"{outcome['stats']['rounds']} round(s); rejected "
          f"{len(outcome['rejected'])}; qualified {len(candidates)}")
    for idea in ideas_out:
        flagged = sum(1 for c in idea["claims_with_sources"]
                      if c.get("status") in ("UNSUPPORTED", "DISPUTED"))
        print(f"  - [{idea['script_state']}] {idea['title']} — "
              f"{idea['script_words']} words, {len(idea['claims_with_sources'])} "
              f"claim(s), {flagged} flagged"
              + (f" — {idea['script_error']}" if idea["script_error"] else ""))
    model_seconds = round(sum(c["seconds"] for c in CALLS), 1)
    print(f"model calls: {len(CALLS)} ({sum(1 for c in CALLS if not c['ok'])} failed), "
          f"{model_seconds}s; largest reply "
          f"{max((c.get('output_chars') or 0) for c in CALLS) if CALLS else 0} chars "
          f"(worker cap {WORKER_OUTPUT_CAP})")
    print("stage seconds:", json.dumps(timings))
    print(f"total wall time: {total}s ({total / 60:.1f} min)")
    print(f"RESULT: {len(ready)} idea(s) with a complete script"
          + ("" if len(ready) >= 3 else " — below the three required"))
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps({
            "interest": args.interest, "channel": args.channel, "mode": args.mode,
            "model": MODEL, "topic": topic, "counters": counters,
            "ideation": {"stats": outcome["stats"], "rejected": outcome["rejected"]},
            "ideas": ideas_out, "model_calls": CALLS, "stage_seconds": timings,
            "total_seconds": total,
        }, indent=1, ensure_ascii=False, default=str))
        print(f"full result: {args.out}")
    return 0 if len(ready) >= 3 else 1


if __name__ == "__main__":
    sys.exit(main())
