#!/usr/bin/env python3
"""Measure where ideation time actually goes, against the real local model.

Three probes, each printed with prompt tokens, completion tokens, total latency
and tokens/second:

1. a raw fixed-size prompt with a short answer (isolates prompt evaluation);
2. the real premise-tournament call on a stored topic's evidence;
3. the real candidate call on the same evidence.

    DEV_DB=clipdesk_discover DEV_LLM=ollama .venv/bin/python scripts/bench_ideation.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, os.environ.get("DEV_DIR", str(ROOT / ".dev-clipdesk_discover")) + "/shim")

from app import db, intelligence  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm import get_llm  # noqa: E402


def _usage(label: str, started: float, usage: dict) -> None:
    secs = time.monotonic() - started
    ct = int(usage.get("completion_tokens") or 0)
    pt = int(usage.get("prompt_tokens") or 0)
    rate = (ct / secs) if secs > 0 else 0
    print(f"{label:<28} {secs:7.1f}s  prompt {pt:>6}  completion {ct:>6}  "
          f"{rate:6.1f} tok/s  model={usage.get('model')}")


def main() -> int:
    llm = get_llm()
    print(f"model={settings.llm_model} provider={settings.llm_provider} "
          f"execution={getattr(settings, 'execution_mode', '')}")

    # 1. Raw prompt evaluation. The FIRST call pays the model load; the next two
    # are the warm rate that a run actually experiences.
    filler = ("video editing is the process of arranging footage, cutting on "
              "action and pacing a sequence for a viewer. ") * 60
    for i in range(1, 4):
        started = time.monotonic()
        llm.complete_json(
            "You answer with one word.",
            filler + "\n\nReply with the single word: ok",
            model=settings.creative_model or settings.llm_model)
        _usage(f"raw short answer #{i}", started, llm.last_usage)
    started = time.monotonic()
    llm.complete_json(
        "You answer with a JSON object.",
        filler + "\n\nReturn {\"items\": [1,2,3,4,5,6,7,8,9,10]} only.",
        schema={"type": "object", "properties": {"items": {"type": "array"}}},
        model=settings.creative_model or settings.llm_model)
    _usage("raw json short", started, llm.last_usage)

    # 2/3. The real stages, on the newest topic that has evidence.
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT t.id, t.name, t.keywords, t.channel_id FROM topics t "
                "WHERE EXISTS (SELECT 1 FROM evidence_items e WHERE e.topic_id = t.id) "
                "ORDER BY t.created_at DESC LIMIT 1")
            row = cur.fetchone()
    if not row:
        raise SystemExit("no topic with evidence in this database")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users ORDER BY created_at LIMIT 1")
            uid = str(cur.fetchone()[0])
    user = {"id": uid}
    topic = {"id": str(row[0]), "name": row[1], "keywords": row[2] or [],
             "channel_id": str(row[3])}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT provider, method, source_url, external_id, title, summary, "
                "published_at, fingerprint, retrieved_at FROM evidence_items "
                "WHERE topic_id = %s ORDER BY retrieved_at DESC LIMIT 40",
                (str(row[0]),))
            records = [{
                "provider": r[0], "method": r[1], "source_url": r[2],
                "external_id": r[3], "title": r[4], "summary": r[5],
                "published_at": r[6], "fingerprint": r[7],
                "retrieved_at": r[8],
            } for r in cur.fetchall()]
    print(f"topic={topic['name']} evidence={len(records)}")

    def stored(kind: str) -> dict:
        rows = db.read(
            "SELECT prompt_tokens, completion_tokens, latency_ms, attempts, "
            "prompt_chars, validation_ms, fallback, error FROM ai_usage "
            "WHERE kind = %s ORDER BY created_at DESC LIMIT 1", (kind,))
        return dict(zip(("prompt_tokens", "completion_tokens", "latency_ms",
                         "attempts", "prompt_chars", "validation_ms",
                         "fallback", "error"), rows[0])) if rows else {}

    for label, fn, kind in (
        ("premise_tournament", intelligence.run_premise_tournament, "premise_tournament"),
        ("topic_candidates", intelligence.generate_with_user, "topic_candidates"),
    ):
        started = time.monotonic()
        out = fn(user, topic, records)
        row = stored(kind)
        print(f"{label:<20} {time.monotonic() - started:7.1f}s  "
              f"prompt {row.get('prompt_tokens', 0):>6}  "
              f"completion {row.get('completion_tokens', 0):>6}  "
              f"attempts {row.get('attempts', 0):>2}  "
              f"chars {row.get('prompt_chars', 0):>6}  "
              f"validate {row.get('validation_ms', 0):>4}ms  "
              f"fallback={row.get('fallback')}")
        if row.get("error"):
            print("   error:", str(row["error"])[:200])
        if kind == "premise_tournament":
            print(f"  premises={out[2]} winners={len(out[0])}")
        else:
            print(f"  candidates={len(out[0])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
