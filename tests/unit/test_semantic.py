"""Semantic dedupe/rerank: embeddings when present, deterministic otherwise."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import semantic  # noqa: E402


def test_jaccard_and_cosine():
    assert semantic.jaccard("video editing timeline", "video editing timeline") == 1.0
    assert semantic.jaccard("cat dog", "car bus") == 0.0
    assert semantic.cosine([1, 0], [1, 0]) == 1.0
    assert semantic.cosine([1, 0], [0, 1]) == 0.0


def test_embed_targets_the_ollama_host_not_localhost(monkeypatch):
    # The embedder circuit breaker is process state: an earlier test that
    # failed a probe would make this one return None before any request.
    monkeypatch.setattr(semantic, "_unavailable_until", 0.0)
    import json as _json
    import urllib.request

    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b'{"embeddings": [[1.0, 0.0]]}'

    def fake_urlopen(req, timeout=0):
        seen["url"] = req.full_url
        seen["body"] = _json.loads(req.data)
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    # An earlier test's failed embed starts a five-minute cooldown in this
    # module; without the reset this test depends on suite order.
    monkeypatch.setattr(semantic, "_unavailable_until", 0.0)
    assert semantic.embed(["a"]) == [[1.0, 0.0]]
    assert seen["url"].startswith("http://127.0.0.1:11434/api/embed")
    assert seen["body"]["keep_alive"] == 60


def test_dedupe_uses_embeddings_when_available(monkeypatch):
    vectors = [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]
    monkeypatch.setattr(semantic, "embed", lambda texts, model=None, **kwargs: vectors)
    items = [{"text": "a"}, {"text": "b"}, {"text": "c"}]
    kept, dupes = semantic.dedupe(items, threshold=0.9)
    assert len(kept) == 2 and len(dupes) == 1
    assert dupes[0]["duplicate_of"] == 0


def test_dedupe_falls_back_to_tokens(monkeypatch):
    monkeypatch.setattr(semantic, "embed", lambda texts, model=None, **kwargs: None)
    items = [{"text": "how to edit a video timeline quickly"},
             {"text": "how to edit a video timeline quickly"},
             {"text": "best sourdough starter feeding schedule"}]
    kept, dupes = semantic.dedupe(items, threshold=0.92)
    assert [k["text"] for k in kept] == [items[0]["text"], items[2]["text"]]
    assert len(dupes) == 1


def test_dedupe_keeps_genuinely_different_items(monkeypatch):
    monkeypatch.setattr(semantic, "embed", lambda texts, model=None, **kwargs: None)
    items = [{"text": "video editing timeline"},
             {"text": "sourdough starter feeding"}]
    kept, dupes = semantic.dedupe(items, threshold=0.92)
    assert len(kept) == 2 and not dupes


def test_rerank_orders_by_similarity(monkeypatch):
    # query + three items
    vectors = [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 0.0]]
    monkeypatch.setattr(semantic, "embed", lambda texts, model=None, **kwargs: vectors)
    items = [{"text": "editing"}, {"text": "bread"}, {"text": "timeline"}]
    out = semantic.rerank("editing", items, limit=2)
    assert out[0]["text"] == "editing"
    assert out[0]["semantic_score"] == 1.0
