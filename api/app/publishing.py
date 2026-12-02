"""Publishing package for a production opportunity.

This is a preparation surface, not an auto-publisher. It assembles the actual
title, description, thumbnail direction, caption file and platform checklist
from persisted records, and records a real manual publication when the creator
supplies one. Clipdesk never claims a video was published without that record.
"""
from __future__ import annotations

from . import dossier as dossier_store

PLATFORM_REQUIREMENTS = {
    "youtube_long": {
        "aspect": "16:9", "max_seconds": 43200, "captions": "SRT or auto",
        "fields": ["title", "description", "thumbnail", "tags"],
    },
    "youtube_shorts": {
        "aspect": "9:16", "max_seconds": 60, "captions": "burned-in recommended",
        "fields": ["title", "description", "hashtags"],
    },
    "youtube_live": {
        "aspect": "16:9", "max_seconds": 43200, "captions": "auto or CART",
        "fields": ["title", "description", "thumbnail"],
    },
    "tiktok": {
        "aspect": "9:16", "max_seconds": 600, "captions": "burned-in recommended",
        "fields": ["title", "description", "hashtags"],
    },
    "instagram_reels": {
        "aspect": "9:16", "max_seconds": 90, "captions": "burned-in recommended",
        "fields": ["title", "caption", "cover"],
    },
}

DISCLOSURE_CHECKLIST = (
    "Sponsored content or paid placement disclosed",
    "Affiliate links disclosed in the description",
    "Music and assets are licensed or original",
    "No unverified claim presented as fact",
    "Viewer-facing links are safe and intended",
)


def build(idea: dict, *, records: list[dict] | None = None,
          channel: dict | None = None) -> dict:
    """Assemble the publishing package from the current script version."""
    dossier = dossier_store.build(idea, channel=channel, records=records)
    script = idea.get("script") or {}
    packaging = dossier.get("packaging") or {}
    format_key = idea.get("platform") or "youtube_long"
    requirements = PLATFORM_REQUIREMENTS.get(format_key, PLATFORM_REQUIREMENTS["youtube_long"])
    drafts = idea.get("platform_drafts") or {}
    draft = drafts.get(format_key) or {}
    fact = dossier.get("fact_checking") or {}
    return {
        "idea_id": idea.get("id"),
        "script_version": idea.get("current_version"),
        "format": format_key,
        "title": packaging.get("title") or idea.get("title"),
        "alternative_titles": packaging.get("alternative_titles") or [],
        "description": draft.get("description") or packaging.get("description_draft") or "",
        "thumbnail_concept": packaging.get("thumbnail_concept"),
        "captions": {
            "languages": ["en", "ur", "ur-Latn"],
            "note": "Export SRT for each language; keep captions inside the safe margins.",
        },
        "requirements": requirements,
        "disclosure_checklist": list(DISCLOSURE_CHECKLIST),
        "publication_checklist": [
            "Script version approved against stored evidence",
            "Claims resolved or explicitly acknowledged",
            "Experiment outcome recorded if the title asserts one",
            "Captions reviewed",
            "Thumbnail selected",
            "Description and metadata complete",
        ],
        "fact_status": {
            "unresolved_claims": fact.get("unresolved_claims") or [],
            "outcome_pending": bool(fact.get("outcome_pending")),
            "experiment_status": fact.get("experiment_status"),
        },
        "ready": bool(
            (idea.get("status") == "approved")
            and not (fact.get("unresolved_claims") or [])
            and not (fact.get("outcome_pending"))
        ),
        "published": [],
    }


def publications_for(cur, idea_id: str) -> list[dict]:
    cur.execute(
        "SELECT id, platform, url, published_at, version, created_at "
        "FROM publications WHERE idea_id = %s ORDER BY created_at DESC",
        (idea_id,),
    )
    return [
        {
            "id": str(r[0]), "platform": r[1], "url": r[2],
            "published_at": r[3].isoformat() if r[3] else None,
            "version": r[4],
            "created_at": r[5].isoformat() if r[5] else None,
        }
        for r in cur.fetchall()
    ]
