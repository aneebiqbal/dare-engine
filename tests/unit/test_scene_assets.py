"""Scene visual assets: rights are never inferred, and nothing is fabricated."""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import assets  # noqa: E402


def _idea(*beats: str) -> dict:
    """A minimal stored idea whose script has one scene per named beat."""
    return {
        "id": "11111111-1111-1111-1111-111111111111",
        "script": {
            "narrative": [
                {"beat": b, "narration": "line " * 12, "duration_seconds": 20,
                 "show": f"show {b}"}
                for b in beats
            ]
        },
    }


def test_scenes_come_from_the_recording_plan():
    idea = _idea("Hook", "Payoff")
    keys = [s["key"] for s in assets.scenes(idea)]
    assert len(keys) == 2
    assert keys[0] != keys[1]
    assert assets.scenes(idea)[0]["beat"] == "Hook"


def test_a_usable_asset_requires_a_real_source():
    with pytest.raises(Exception) as exc:
        assets._check_payload({"title": "Kernel diagram", "rights_status": "ready_to_use"})
    assert "source_url" in str(exc.value)


def test_an_original_alternative_requires_an_action():
    with pytest.raises(Exception) as exc:
        assets._check_payload({"title": "Record the phone", "rights_status": "creator_must_record"})
    assert "action" in str(exc.value)


def test_the_default_rights_status_is_unknown_never_assumed_free():
    got = assets._check_payload({"title": "A thing"})
    assert got["rights_status"] == "rights_unknown"
    assert got["kind"] == "reference_image"


def test_a_non_http_source_is_refused():
    with pytest.raises(Exception):
        assets._check_payload({"title": "x", "source_url": "not a url"})


def test_suggestions_only_cover_scenes_with_nothing_usable():
    idea = _idea("Hook", "Payoff")
    scenes = assets.scenes(idea)
    usable = {"scene_key": scenes[0]["key"], "rights_status": "ready_to_use"}
    suggestions = assets.suggestions(idea, [usable])
    assert [s["scene_key"] for s in suggestions] == [scenes[1]["key"]]
    assert suggestions[0]["rights_status"] == "creator_must_record"
    assert suggestions[0]["action"]


def _row(asset_id: str, scene_key: str, rights: str, availability: str = "unknown"):
    """One scene_assets row in _COLUMNS order."""
    return (asset_id, "11111111-1111-1111-1111-111111111111", scene_key, "Hook",
            "reference_image", "Kernel diagram", "https://example.com/k.png",
            "Wikimedia Commons", rights, "CC BY-SA 3.0", availability, None,
            "purpose", "action", None, None, None, None)


def test_workspace_groups_by_scene_and_counts_only_real_rows(monkeypatch):
    idea = _idea("Hook", "Payoff")
    scenes = assets.scenes(idea)
    rows = [
        _row("a" * 8, scenes[0]["key"], "ready_to_use", "available"),
        _row("b" * 8, scenes[0]["key"], "attribution_required"),
        _row("c" * 8, scenes[1]["key"], "creator_must_record"),
    ]
    monkeypatch.setattr(assets.db, "read", lambda *a, **k: rows)
    ws = assets.workspace(idea)
    assert [len(s["assets"]) for s in ws["scenes"]] == [2, 1]
    assert ws["counts"]["usable"] == 2
    assert ws["counts"]["attribution"] == 1
    assert ws["counts"]["creator_action"] == 1
    assert ws["counts"]["unknown"] == 0


def test_a_429_is_not_evidence_a_link_is_gone(monkeypatch):
    import urllib.error

    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 429, "slow down", {}, None)

    monkeypatch.setattr(assets.urllib.request, "urlopen", boom)
    availability, note = assets._probe("https://example.com/x")
    assert availability == "unknown"
    assert "429" in note
