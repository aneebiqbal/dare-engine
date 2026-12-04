"""Channel evaluation profiles for certification — never general engine defaults.

Profiles under ``configs/channels/*.evaluation.yaml`` describe owner-approved
evaluation inputs (personality, pillars, avoid-lists, production constraints).
They steer certification and optional channel proposals; they do not replace
``playbook`` or ``qualification`` for arbitrary channels.
"""
from __future__ import annotations

import pathlib
from functools import lru_cache

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROFILES_DIR = ROOT / "configs" / "channels"


def profile_path(profile_id: str) -> pathlib.Path:
    key = "".join(ch if ch.isalnum() or ch in "-_" else "_"
                  for ch in str(profile_id or "").strip().casefold())
    return PROFILES_DIR / f"{key}.evaluation.yaml"


@lru_cache(maxsize=16)
def load(profile_id: str) -> dict:
    """Load one evaluation profile. Raises FileNotFoundError when missing."""
    path = profile_path(profile_id)
    if not path.is_file():
        raise FileNotFoundError(f"evaluation profile not found: {profile_id}")
    data = yaml.safe_load(path.read_text()) or {}
    if not isinstance(data, dict):
        raise ValueError(f"evaluation profile must be a mapping: {profile_id}")
    data = dict(data)
    data.setdefault("id", profile_id)
    return data


def list_profiles() -> list[str]:
    if not PROFILES_DIR.is_dir():
        return []
    return sorted(
        p.name.removesuffix(".evaluation.yaml")
        for p in PROFILES_DIR.glob("*.evaluation.yaml")
    )


def as_creator_overlay(profile: dict) -> dict:
    """Map a profile into creator-context fields used by existing DNA paths.

    Returns a partial creator dict. Callers merge it into channel context for
    certification runs; production channels still require creator approval.
    """
    personality = profile.get("personality") or []
    if isinstance(personality, str):
        personality = [p.strip() for p in personality.split(",") if p.strip()]
    pillars = profile.get("content_pillars") or []
    interests = []
    for item in pillars:
        if isinstance(item, dict):
            label = item.get("label") or item.get("id")
        else:
            label = item
        if label:
            interests.append(str(label)[:80])
    positioning = profile.get("positioning") or {}
    identity = positioning.get("identity") or profile.get("tagline") or ""
    avoid = profile.get("avoid") or []
    preferred = profile.get("preferred_mechanisms") or []
    dna = {
        "identity": str(identity)[:180],
        "personality": list(personality)[:12],
        "subject": str(positioning.get("subject") or "technology")[:80],
        "why_watch": ["entertainment", "discovery", "useful transformation"],
        "accessibility": (
            "A non-expert can understand the sentence and still learn something real"
        ),
    }
    return {
        "display_name": profile.get("display_name"),
        "creative_dna": dna,
        "persona": {
            "creative_dna": dna,
            "tagline": profile.get("tagline"),
            "interests": interests,
            "preferred_mechanisms": list(preferred)[:12],
            "avoid": list(avoid)[:16],
            "evaluation_profile_id": profile.get("id"),
        },
        "strategy": {
            "positioning": positioning.get("framing"),
            "content_pillars": interests,
            "production_constraints": profile.get("production_constraints") or {},
        },
        "production_resources": (
            (profile.get("production_constraints") or {}).get("hardware") or []
        ),
    }


def breakthrough_pulse_overlay() -> dict:
    """Convenience loader for the primary creative-quality certification channel."""
    return as_creator_overlay(load("breakthrough_pulse"))


def certification_creator_for_journey(journey_id: str) -> dict | None:
    """Creator overlay when ``breakthrough_pulse.evaluation.yaml`` lists this journey.

    Journey J (full creative OS gate) uses the profile whenever the file exists.
    Returns None when the profile is missing or the journey is out of scope.
    """
    path = profile_path("breakthrough_pulse")
    if not path.is_file():
        return None
    profile = load("breakthrough_pulse")
    cert = profile.get("certification") or {}
    listed = {str(j).upper() for j in (cert.get("journeys") or [])}
    letter = str(journey_id or "").strip().upper()
    if letter not in listed and letter != "J":
        return None
    return as_creator_overlay(profile)
