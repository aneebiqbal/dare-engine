"""Semantic retrieval and duplicate detection.

Embeddings are used where an embedding model is available and a deterministic
token overlap is used otherwise, so a missing model degrades quality instead of
failing a run. Nothing here calls a chat model: embedding and reranking are
cheap and local.
"""
from __future__ import annotations

import math
import re

_TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> set[str]:
    return set(_TOKEN.findall((text or "").lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def cosine(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def embed(texts: list[str], *, model: str | None = None,
          base_url: str = "http://localhost:11434") -> list[list[float]] | None:
    """Embed with a local Ollama embedding model. None when unavailable."""
    import json
    import urllib.request

    name = model or "qwen3-embedding:4b"
    try:
        req = urllib.request.Request(
            base_url.rstrip("/") + "/api/embed",
            data=json.dumps({"model": name, "input": texts}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.load(resp)
        return body.get("embeddings") or None
    except Exception:  # noqa: BLE001 - a missing embedding model is not fatal
        return None


def dedupe(items: list[dict], *, text_key: str = "text", threshold: float = 0.92,
           model: str | None = None) -> tuple[list[dict], list[dict]]:
    """Split ``items`` into kept and duplicates.

    Uses embeddings when they are available; otherwise token Jaccard with a
    lower threshold (word overlap is a weaker signal). The first item of a
    cluster is kept, later ones are reported as duplicates of its index.
    """
    texts = [str(it.get(text_key) or "") for it in items]
    vectors = embed(texts, model=model) if texts else None
    limit = threshold if vectors is not None else min(0.85, threshold - 0.12)
    kept: list[dict] = []
    duplicates: list[dict] = []
    for i, item in enumerate(items):
        duplicate_of = None
        for j in range(len(kept)):
            if vectors is not None:
                score = cosine(vectors[i], vectors[j])
            else:
                score = jaccard(texts[i], texts[j])
            if score >= limit:
                duplicate_of = j
                break
        if duplicate_of is None:
            item = {**item, "semantic_score": None}
            kept.append(item)
        else:
            duplicates.append({**item, "duplicate_of": duplicate_of,
                               "semantic_score": round(score, 3)})
    return kept, duplicates


def rerank(query: str, items: list[dict], *, text_key: str = "text",
           model: str | None = None, limit: int = 10) -> list[dict]:
    """Order items by similarity to ``query`` (best first)."""
    if not items:
        return []
    vectors = embed([query] + [str(it.get(text_key) or "") for it in items],
                    model=model)
    if vectors is None:
        scored = [(jaccard(query, str(it.get(text_key) or "")), i, it)
                  for i, it in enumerate(items)]
    else:
        scored = [(cosine(vectors[0], vectors[i + 1]), i, it)
                  for i, it in enumerate(items)]
    scored.sort(key=lambda s: (-s[0], s[1]))
    return [{**it, "semantic_score": round(score, 3)}
            for score, _, it in scored[:max(0, int(limit))]]
