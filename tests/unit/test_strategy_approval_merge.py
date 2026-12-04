"""Approving a strategy proposal must not erase what the creator already saved."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import channel_profile as cp  # noqa: E402


def test_unstated_keys_survive_an_approval():
    current = {"cadence": "weekly", "positioning": "Tech made fun",
               "custom_note": "no sponsors", "pillars": ["old"]}
    approved = cp.legacy_strategy({"sections": {
        "content_pillars": {"items": [{"label": "Experiments"}]},
        "niches": {"items": []}}}, 3, "2026-12-05T00:00:00+00:00")
    merged = cp.merge_approved_strategy(current, approved)
    assert merged["cadence"] == "weekly"            # never in the proposal
    assert merged["custom_note"] == "no sponsors"
    assert merged["positioning"] == "Tech made fun"  # proposal had none: not erased
    assert merged["pillars"] == ["Experiments"]      # proposal states it: it wins
    assert merged["intelligence"]["version"] == 3


def test_a_stated_value_replaces_the_old_one():
    merged = cp.merge_approved_strategy({"positioning": "old"}, {"positioning": "new"})
    assert merged == {"positioning": "new"}


def test_no_current_record():
    assert cp.merge_approved_strategy(None, {"pillars": ["a"], "audience": []}) == {
        "pillars": ["a"], "audience": []}
