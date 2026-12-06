"""With no provider and no device, a run must still deliver a labelled outcome."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


def test_deterministic_context_ideas_need_no_model_or_evidence(monkeypatch):
    stored = []
    monkeypatch.setattr(intelligence, "persist_creative",
                        lambda topic_id, kind, rows, run_id=None: stored.extend(rows) or len(rows))
    topic = {"id": "t1", "name": "Everyday technology myths"}
    creator = {"pillars": ["experiments", "free versus paid software"]}

    made = intelligence.deterministic_context_ideas({"id": "u"}, topic, creator)

    assert made == intelligence.QUICK_CANDIDATES
    assert made >= 3
    assert all(row["sources"] == [] and row["evidence_refs"] == [] for row in stored)
    mechanisms = {row["concept"]["mechanism"] for row in stored}
    assert len(mechanisms) == made                      # distinct creative devices
    assert all(row["concept"]["experiment_status"] == "PROPOSED_EXPERIMENT"
               for row in stored)
    assert all(row["title"] and row["hook"] for row in stored)


def test_the_fallback_never_raises_on_a_broken_topic(monkeypatch):
    monkeypatch.setattr(intelligence, "persist_creative",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down")))
    assert intelligence.deterministic_context_ideas({"id": "u"}, {}, None) == 0
