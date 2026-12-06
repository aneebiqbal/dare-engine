"""Semantic retrieval and duplicate detection.

Embeddings are used where an embedding model is available and a deterministic
token overlap is used otherwise, so a missing model degrades quality instead of
failing a run. Nothing here calls a chat model: embedding and reranking are
cheap and local.
"""
from __future__ import annotations

import math
import os
import re

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset({
    "a", "an", "the", "and", "or", "but", "for", "to", "of", "in", "on", "at", "is",
    "are", "was", "were", "be", "been", "being", "it", "its", "this", "that", "with",
    "from", "as", "by", "you", "your", "we", "our", "they", "their", "what", "when",
    "how", "why", "real", "one", "two", "three", "video", "short", "form",
})

# Paraphrase-level overlap on a full concept blob (title + premise + demo).
# Embeddings use a higher bar; token overlap is weaker so the threshold sits lower.
SEMANTIC_NEAR_THRESHOLD = 0.72
SEMANTIC_NEAR_EMBED_THRESHOLD = 0.88


def tokens(text: str) -> set[str]:
    return set(_TOKEN.findall((text or "").lower()))


def content_tokens(text: str) -> set[str]:
    return {t for t in tokens(text) if t not in _STOP and len(t) > 2}


def content_jaccard(a: str, b: str) -> float:
    ta, tb = content_tokens(a), content_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def concept_blob(item) -> str:
    """Comparable text for one candidate or prior idea (dict or bare string)."""
    if isinstance(item, str):
        return " ".join(item.split())
    if not isinstance(item, dict):
        return ""
    concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}
    parts: list[str] = []
    for key in ("title", "hook", "angle", "promise"):
        value = item.get(key)
        if value:
            parts.append(str(value))
    for key in ("premise", "demonstration", "visible_result", "audience_problem",
                "unique_contribution"):
        value = concept.get(key) or item.get(key)
        if value:
            parts.append(str(value))
    return " ".join(parts)


def shared_source_overlap(a, b) -> bool:
    """True when both sides cite the same evidence URLs or fingerprints."""
    def urls(side) -> set[str]:
        if isinstance(side, str):
            return set()
        if not isinstance(side, dict):
            return set()
        out = {str(u).strip() for u in (side.get("sources") or []) if str(u).strip()}
        for ref in side.get("evidence_refs") or []:
            if not isinstance(ref, dict):
                continue
            if ref.get("url"):
                out.add(str(ref["url"]).strip())
            if ref.get("fingerprint"):
                out.add(str(ref["fingerprint"]).strip())
        return out

    sa, sb = urls(a), urls(b)
    if not sa or not sb:
        return False
    overlap = sa & sb
    return len(overlap) >= min(2, min(len(sa), len(sb)))


def near_duplicate_score(a, b, *, model: str | None = None) -> tuple[float, str]:
    """Similarity in [0, 1] and whether it came from embedding or token overlap."""
    blob_a, blob_b = concept_blob(a), concept_blob(b)
    if not blob_a.strip() or not blob_b.strip():
        return 0.0, "empty"
    vectors = embed([blob_a, blob_b], model=model)
    if vectors is not None:
        return round(cosine(vectors[0], vectors[1]), 3), "embedding"
    return round(content_jaccard(blob_a, blob_b), 3), "tokens"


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


# A missing or slow embedder must not tax every caller: after a failure the
# model is treated as absent for this long, so retrieval stays instant on a
# host that has no Ollama at all.
_unavailable_until = 0.0


def embed(texts: list[str], *, model: str | None = None,
          base_url: str | None = None,
          timeout: float = 60.0) -> list[list[float]] | None:
    """Embed with a local Ollama embedding model. None when unavailable."""
    global _unavailable_until
    import json
    import time
    import urllib.request

    if time.monotonic() < _unavailable_until:
        return None

    # 0.6B is the smallest tag that still beats token overlap on this task;
    # the 4B tag is the fallback when it is absent.
    name = model or "qwen3-embedding:0.6b"
    # `localhost` resolves to ::1 on this Mac and Ollama listens on 127.0.0.1,
    # so the default host silently made every embedding fall back to tokens.
    base = (base_url or os.environ.get("OLLAMA_URL")
            or "http://127.0.0.1:11434").rstrip("/")
    try:
        req = urllib.request.Request(
            base + "/api/embed",
            data=json.dumps({"model": name, "input": texts,
                             # A 0.6B embedder still holds ~4.8 GB while resident;
                             # keep it warm for a burst of dedupe calls, then free it.
                             "keep_alive": 60}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=max(1.0, float(timeout))) as resp:
            body = json.load(resp)
        return body.get("embeddings") or None
    except Exception:  # noqa: BLE001 - a missing embedding model is not fatal
        # Five minutes: long enough that an absent embedder costs one bounded
        # probe per process lifetime in practice, short enough that starting
        # Ollama later is picked up without a restart.
        _unavailable_until = time.monotonic() + 300.0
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
           model: str | None = None, limit: int = 10,
           timeout: float = 60.0) -> list[dict]:
    """Order items by similarity to ``query`` (best first)."""
    if not items:
        return []
    vectors = embed([query] + [str(it.get(text_key) or "") for it in items],
                    model=model, timeout=timeout)
    if vectors is None:
        scored = [(jaccard(query, str(it.get(text_key) or "")), i, it)
                  for i, it in enumerate(items)]
    else:
        scored = [(cosine(vectors[0], vectors[i + 1]), i, it)
                  for i, it in enumerate(items)]
    scored.sort(key=lambda s: (-s[0], s[1]))
    return [{**it, "semantic_score": round(score, 3)}
            for score, _, it in scored[:max(0, int(limit))]]
