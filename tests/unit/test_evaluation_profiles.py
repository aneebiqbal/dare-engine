"""Evaluation profiles steer certification; they are not engine defaults."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import evaluation_profiles, playbook  # noqa: E402


def test_breakthrough_pulse_profile_loads():
    profile = evaluation_profiles.load("breakthrough_pulse")
    assert profile["tagline"] == "Technology. Tested Differently."
    assert profile["certification"]["primary"] is True
    pillars = {p["id"] for p in profile["content_pillars"]}
    assert {"ai_experiments", "myth_testing", "free_vs_paid",
            "creative_tech", "internet_curiosities", "ridiculous_builds"} <= pillars
    assert "generic AI news roundups" in profile["avoid"]


def test_overlay_feeds_creative_dna_without_changing_defaults():
    before = playbook.creative_dna(None)
    overlay = evaluation_profiles.breakthrough_pulse_overlay()
    assert overlay["persona"]["evaluation_profile_id"] == "breakthrough_pulse"
    assert "curious" in overlay["creative_dna"]["personality"]
    after = playbook.creative_dna(None)
    assert after == before  # loading a profile must not mutate global defaults
    steered = playbook.creative_dna(overlay)
    assert "Making technology unexpectedly entertaining" in steered["identity"]


def test_list_profiles_includes_breakthrough_pulse():
    assert "breakthrough_pulse" in evaluation_profiles.list_profiles()


def test_certification_creator_for_journey_a_and_j():
    a = evaluation_profiles.certification_creator_for_journey("A")
    assert a and a["persona"]["evaluation_profile_id"] == "breakthrough_pulse"
    assert evaluation_profiles.certification_creator_for_journey("G") is None
    j = evaluation_profiles.certification_creator_for_journey("J")
    assert j and j["persona"]["evaluation_profile_id"] == "breakthrough_pulse"
