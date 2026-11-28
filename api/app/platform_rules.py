"""Versioned platform-rule knowledge system.

Rules are identities; content lives in immutable versions. A published version
is never edited — an edit becomes a new draft, and publishing supersedes the old
one. Evaluations record the exact version applied, so a historical idea remains
reproducible. Mandatory gates (`POLICY_GATE`) cannot be disabled by a preference.
"""
from __future__ import annotations

import datetime

from platform_rules_seed import REVIEW_DUE, RULES, VERIFIED_AT

from . import db

STATUSES = ("draft", "published", "superseded", "review_required", "retired")
ENFORCEMENT = (
    "POLICY_GATE", "EDITORIAL_GUIDELINE", "RANKING_FEATURE", "EXPERIMENTAL_HYPOTHESIS",
)


def _today() -> datetime.date:
    return datetime.date.today()


VERSION_SELECT = (
    "v.id, v.rule_id, r.slug, r.platform, r.format, r.category, v.version, "
    "v.statement, v.evidence_level, v.source_urls, v.verified_at, v.review_due_at, "
    "v.applicability, v.default_weight, v.configurable_weight, v.enforcement_type, "
    "v.limitations, v.status, v.change_note, v.created_at, v.published_at"
)


def _version_row(row) -> dict:
    stored_status = row[17]
    review_required = row[11] is not None and row[11] <= _today()
    status = (
        "review_required" if (stored_status == "published" and review_required)
        else stored_status
    )
    return {
        "id": str(row[0]),
        "rule_id": str(row[1]),
        "slug": row[2],
        "platform": row[3],
        "format": row[4],
        "category": row[5],
        "version": row[6],
        "statement": row[7],
        "evidence_level": row[8],
        "source_urls": row[9] or [],
        "verified_at": row[10].isoformat() if row[10] else None,
        "review_due_at": row[11].isoformat() if row[11] else None,
        "applicability": row[12] or {},
        "default_weight": float(row[13] or 0),
        "configurable_weight": float(row[14] or 0),
        "enforcement_type": row[15],
        "limitations": row[16],
        "status": status,
        "change_note": row[18],
        "created_at": row[19].isoformat() if row[19] else None,
        "published_at": row[20].isoformat() if row[20] else None,
    }


def list_versions(status: str | None = None, platform: str | None = None,
                  format: str | None = None) -> list[dict]:
    conditions: list[str] = []
    params: list = []
    if status:
        conditions.append("v.status = %s")
        params.append(status)
    if platform:
        conditions.append("r.platform IN (%s, 'all')")
        params.append(platform)
    if format:
        conditions.append("r.format IN (%s, 'all')")
        params.append(format)
    query = (
        f"SELECT {VERSION_SELECT} FROM platform_rule_versions v "
        "JOIN platform_rules r ON r.id = v.rule_id "
        + (f"WHERE {' AND '.join(conditions)} " if conditions else "")
        + "ORDER BY r.platform, r.format, r.category, r.slug, v.version"
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    return [_version_row(r) for r in rows]


def get_rule(rule_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT slug, platform, format, category, status, current_version "
                "FROM platform_rules WHERE id = %s",
                (rule_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return {
        "id": rule_id, "slug": row[0], "platform": row[1], "format": row[2],
        "category": row[3], "status": row[4], "current_version": row[5],
    }


def _next_version(cur, rule_id: str) -> int:
    cur.execute(
        "SELECT COALESCE(MAX(version), 0) FROM platform_rule_versions WHERE rule_id = %s",
        (rule_id,),
    )
    return int(cur.fetchone()[0]) + 1


def create_draft(actor_id: str | None, **fields) -> dict:
    slug = fields.get("slug") or ""
    if not slug:
        raise ValueError("slug required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO platform_rules (slug, platform, format, category) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (slug) DO NOTHING",
                (slug, fields.get("platform", "youtube"), fields.get("format", "all"),
                 fields.get("category", "general")),
            )
            cur.execute("SELECT id FROM platform_rules WHERE slug = %s", (slug,))
            rule_id = str(cur.fetchone()[0])
            version = _next_version(cur, rule_id)
            cur.execute(
                "INSERT INTO platform_rule_versions (rule_id, version, statement, "
                "evidence_level, source_urls, verified_at, review_due_at, applicability, "
                "default_weight, configurable_weight, enforcement_type, limitations, "
                "change_note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    rule_id, version, fields.get("statement", ""), fields.get("evidence_level", "E"),
                    list(fields.get("source_urls") or []), fields.get("verified_at") or VERIFIED_AT,
                    fields.get("review_due_at") or REVIEW_DUE,
                    db_json(fields.get("applicability") or {}),
                    fields.get("default_weight", 1.0), fields.get("configurable_weight", 1.0),
                    fields.get("enforcement_type", "EDITORIAL_GUIDELINE"),
                    fields.get("limitations"), fields.get("change_note", "draft created"),
                ),
            )
            cur.execute("UPDATE platform_rules SET status = 'draft', updated_at = now() WHERE id = %s", (rule_id,))
    return {"rule_id": rule_id, "version": version}


def db_json(value) -> str:
    import json

    return json.dumps(value)


def publish(rule_id: str, change_note: str | None = None) -> dict:
    """Publish the highest draft version. Old published versions are superseded."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, version FROM platform_rule_versions "
                "WHERE rule_id = %s AND status = 'draft' ORDER BY version DESC LIMIT 1",
                (rule_id,),
            )
            draft = cur.fetchone()
            if draft is None:
                raise ValueError("no draft version to publish")
            cur.execute(
                "UPDATE platform_rule_versions SET status = 'superseded' "
                "WHERE rule_id = %s AND status = 'published'",
                (rule_id,),
            )
            cur.execute(
                "UPDATE platform_rule_versions SET status = 'published', "
                "published_at = now(), change_note = COALESCE(%s, change_note) "
                "WHERE id = %s",
                (change_note, str(draft[0])),
            )
            cur.execute(
                "UPDATE platform_rules SET status = 'published', "
                "current_version = %s, updated_at = now() WHERE id = %s",
                (draft[1], rule_id),
            )
    return {"rule_id": rule_id, "version": draft[1]}


def applicable_versions(platform: str | None = None, format: str | None = None) -> list[dict]:
    return list_versions(status="published", platform=platform, format=format)


def evaluate(subject_type: str | None, subject_id: str | None, platform: str | None = None,
             format: str | None = None, decision: str = "applied") -> list[dict]:
    """Record which published versions were applied to a subject."""
    versions = applicable_versions(platform=platform, format=format)
    with db.session() as conn:
        with conn.cursor() as cur:
            for version in versions:
                cur.execute(
                    "INSERT INTO platform_rule_evaluations "
                    "(rule_id, rule_version, subject_type, subject_id, decision, detail) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        version["rule_id"], version["version"], subject_type, subject_id,
                        decision,
                        f"{version['slug']} v{version['version']} {version['enforcement_type']}",
                    ),
                )
    return versions


def evaluations_for(subject_type: str | None, subject_id: str | None,
                    limit: int = 50) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT e.rule_id::text, e.rule_version, r.slug, e.decision, e.detail, "
                "e.created_at FROM platform_rule_evaluations e "
                "JOIN platform_rules r ON r.id = e.rule_id "
                "WHERE (%s IS NULL OR e.subject_type = %s) "
                "AND (%s IS NULL OR e.subject_id = %s) "
                "ORDER BY e.created_at DESC LIMIT %s",
                (subject_type, subject_type, subject_id, subject_id, limit),
            )
            rows = cur.fetchall()
    return [
        {
            "rule_id": r[0], "rule_version": r[1], "slug": r[2], "decision": r[3],
            "detail": r[4], "created_at": r[5].isoformat() if r[5] else None,
        }
        for r in rows
    ]


def seed() -> int:
    """Insert the curated rules once. Idempotent."""
    seeded = 0
    with db.session() as conn:
        with conn.cursor() as cur:
            for spec in RULES:
                cur.execute(
                    "INSERT INTO platform_rules (slug, platform, format, category) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT (slug) DO NOTHING",
                    (spec["slug"], spec["platform"], spec["format"], spec["category"]),
                )
                cur.execute("SELECT id, current_version FROM platform_rules WHERE slug = %s",
                            (spec["slug"],))
                rule_id, current = cur.fetchone()
                if current:
                    continue
                cur.execute(
                    "INSERT INTO platform_rule_versions (rule_id, version, statement, "
                    "evidence_level, source_urls, verified_at, review_due_at, "
                    "applicability, default_weight, configurable_weight, "
                    "enforcement_type, limitations, status, change_note, published_at) "
                    "VALUES (%s, 1, %s, %s, %s, %s, %s, '{}', %s, %s, %s, %s, "
                    "'published', 'curated seed', now())",
                    (
                        str(rule_id), spec["statement"], spec["evidence_level"],
                        spec["source_urls"], VERIFIED_AT, REVIEW_DUE,
                        spec["default_weight"], spec["default_weight"],
                        spec["enforcement_type"], spec.get("limitations"),
                    ),
                )
                cur.execute(
                    "UPDATE platform_rules SET status = 'published', current_version = 1 "
                    "WHERE id = %s",
                    (str(rule_id),),
                )
                seeded += 1
    return seeded
