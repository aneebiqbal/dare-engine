"""Run the research brain against a local Ollama model. No cloud, no key.

This is the local-engine proof for the M3 Max: the same prompt, schema and
citation filter as `api/app/research.py`, but the one AI client points at
Ollama's OpenAI-compatible endpoint instead of a hosted provider. Chinese
open-weight models (Qwen / Kimi / DeepSeek) run here on Metal.

Run with the project venv (it has jsonschema + fastapi):

    .venv/bin/python local/research_local.py
    LOCAL_MODEL=qwen2.5:7b .venv/bin/python local/research_local.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

# Reuse the caller's `llm_shared` when there is one. Loading a second copy of
# shared/llm.py creates a second `LLMError` class, and an exception raised by
# one copy is not an instance of the other — provider tests then failed only
# when this module happened to be imported first (intermittent 2026-12-05/06).
_shared = sys.modules.get("llm_shared")
if _shared is not None and hasattr(_shared, "OpenAICompatibleLLM"):
    llm_shared = _shared
else:
    _spec = importlib.util.spec_from_file_location("llm_shared", ROOT / "shared" / "llm.py")
    llm_shared = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(llm_shared)
    sys.modules["llm_shared"] = llm_shared

from app import research  # noqa: E402
from app.ai import _schema  # noqa: E402

MODEL = os.environ.get("LOCAL_MODEL", "qwen3.8:27b-mlx")
BASE_URL = os.environ.get("LOCAL_BASE_URL", "http://localhost:11434/v1")
NUM_CTX = int(os.environ.get("OLLAMA_NUM_CTX", "16384"))


LAST: dict = {}


def local_ai(user, page, kind, system, prompt, schema=None):
    # The native endpoint is the only one that honours `num_ctx`; the
    # OpenAI-compatible path would allocate the model's full 65,536-token
    # window (measured 12.56 GB for qwen3:4b against 3.88 GB at 8,192).
    from urllib.parse import urlparse

    local = (urlparse(BASE_URL).hostname or "").lower() in (
        "localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama")
    llm = llm_shared.OpenAICompatibleLLM(
        BASE_URL, "ollama", MODEL, timeout=600,
        num_ctx=NUM_CTX, native_ollama=local,
    )
    try:
        result = llm.complete_json(system, prompt, schema or _schema(kind),
                                   kind=kind, think=False)
    except llm_shared.LLMError as exc:
        LAST["error"] = str(exc)
        return None, True
    LAST["raw"] = result
    return result, False


def main() -> int:
    research.run_ai = local_ai  # point the real pipeline at Ollama
    game = {"name": "Grand Theft Auto V", "slug": "grand-theft-auto-v"}
    sources, fallback = research.gather_sources(game)
    print(f"sources: {len(sources)} (fallback feed={fallback})")
    ideas, ai_fallback = research.generate_ideas(game, sources)
    print(f"model: {MODEL}  ideas: {len(ideas)}  fallback: {ai_fallback}")
    if not ideas:
        print("RAW RESULT:", json.dumps(LAST.get("raw"), indent=2)[:2000])
    for idea in ideas:
        card = idea["card"]
        print(f"- {card['hook_text']} | {card['question']}")
        for url in idea["source_urls"]:
            print(f"    {url}")
    return 0 if ideas else 1


if __name__ == "__main__":
    raise SystemExit(main())
