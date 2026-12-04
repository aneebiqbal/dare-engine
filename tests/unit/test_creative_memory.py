"""Creative memory retrieve/record contracts (no model, no DB required)."""
from __future__ import annotations

import types

import pytest

from api.app import creative_memory as mem
from api.app import invention


def test_signal_catalog_matches_contract():
    required = {
        "more_like_this", "less_technical", "funnier", "more_surprising",
        "easier_to_record", "too_generic", "too_difficult", "different_direction",
        "not_my_audience", "liked", "rejected", "archived",
    }
    assert required <= mem.SIGNALS


def test_retrieve_empty_without_channel(monkeypatch):
    assert mem.retrieve("", "ideation") == []


def test_retrieve_maps_signals(monkeypatch):
    rows = [
        ("funnier", "more jokes", "idea-1", None),
        ("too_generic", None, "idea-2", None),
        ("funnier", "dup", "idea-3", None),
    ]
    calls = {"n": 0}

    def fake_read(*a, **k):
        calls["n"] += 1
        return rows if calls["n"] == 1 else []

    monkeypatch.setattr(mem.db, "read", fake_read)
    items = mem.retrieve("chan-1", "lab", limit=5)
    assert items
    kinds = {i["kind"] for i in items}
    assert "preference" in kinds
    assert "rejected_pattern" in kinds
    assert all(i["text"] for i in items)


def test_memory_prompt_block(monkeypatch):
    monkeypatch.setattr(
        mem, "retrieve",
        lambda *a, **k: [{"kind": "preference", "text": "Be funnier",
                          "weight": 0.7, "source": "signal:funnier"}],
    )
    block = mem.memory_prompt_block("chan", "ideation")
    assert "Creative memory" in block
    assert "Be funnier" in block


def test_packaging_pack_has_three_directions():
    pack = invention.packaging_pack({
        "title": "The fridge that argues with leftovers",
        "visual_direction": "open fridge door, sticker judge face",
        "twist": "it refuses expired milk",
        "humor_mechanism": "tool that judges you",
        "viewer_payoff": "milk gets a red card",
        "audience_problem": "I never know what is still good",
        "reason_to_watch": "watch a fridge roast groceries",
    })
    assert len(pack) == 3
    for item in pack:
        assert item["title"]
        thumb = item["thumbnail"]
        assert thumb["composition"] and thumb["focal_point"]
        assert len(thumb.get("text") or "") <= 24


def test_enrich_idea_artifact_fields():
    art = invention.enrich_idea_artifact({
        "title": "Watch a toaster invent breakfast",
        "premise": "A toaster invents a breakfast nobody ordered",
        "audience": "busy parents",
        "reason_to_watch": "the toast talks back",
        "audience_problem": "mornings feel the same",
        "originality_note": "appliance with agency",
        "humor_mechanism": "role reversal",
        "twist": "toast refuses jam",
        "visual_direction": "close-up toaster slot",
        "viewer_payoff": "toast ejects a sticky note",
        "effort": "quick",
        "resources": ["phone", "toaster"],
        "source_ids": ["e1"],
        "mechanism": "technology_behaving_unexpectedly",
        "specialist_notes": {},
    })
    assert art["readiness"] == "concept_ready"
    assert art["production_effort"]["level"] == "easy"
    assert len(art["packaging"]) == 3
    assert art["supporting_evidence_ids"] == ["e1"]


def test_stage_tail_reserve_scales():
    from api.app import intelligence as intel

    daily = intel.stage_tail_reserve("ideate", 600)
    deep = intel.stage_tail_reserve("ideate", 1200)
    assert daily == 180
    assert deep == 360


def test_stage_fits_skips_quick_mode(monkeypatch):
    from api.app import intelligence as intel

    monkeypatch.setattr(intel.time, "time", lambda: 1_000.0)
    monkeypatch.setattr(intel, "_effective", lambda d: d)
    assert intel.stage_fits("ideate", 1_010.0, 90) is True
    assert intel.stage_fits("ideate", 1_010.0, 600) is False
    assert intel.stage_fits("ideate", 1_200.0, 600) is True
