"""Wipe all product content; keep users (+ schema/system catalogs).

Uses DELETE (not TRUNCATE CASCADE) so users are never wiped by FK cascades.
Run on the API host with PYTHONPATH set to the app package path.
"""
from __future__ import annotations

from app import db

KEEP = {
    "users",
    "schema_migrations",
    # System catalogs required for boot / billing UI — not user content.
    "plans",
    "platform_rules",
    "platform_rule_versions",
}

# Child tables first. Anything missing is skipped.
DELETE_ORDER = [
    "research_execution_events",
    "jobs",
    "video_idea_versions",
    "video_ideas",
    "idea_seen",
    "evidence_items",
    "demand_signals",
    "channel_interests",
    "research_gaps",
    "research_run_instructions",
    "research_runs",
    "deep_research_runs",
    "topics",
    "topic_suggestions",
    "topic_suggestion_scans",
    "channel_daily_reports",
    "channel_daily_settings",
    "channel_automation",
    "channel_members",
    "channel_memory",
    "channel_onboarding",
    "channel_opportunities",
    "channel_personas",
    "channel_profile_answers",
    "channel_research",
    "channel_strategies",
    "channel_strategy_proposals",
    "creator_channel_versions",
    "creator_channels",
    "creator_profiles",
    "channels",
    "reference_videos",
    "reference_channels",
    "opportunity_slates",
    "pipeline_candidates",
    "pipeline_lane",
    "pipeline_runs",
    "production_activity",
    "production_assignments",
    "production_projects",
    "projects",
    "calendar_entries",
    "long_forms",
    "publications",
    "platform_rule_evaluations",
    "ai_usage",
    "provider_usage",
    "provider_user_usage",
    "user_daily_usage",
    "audit_log",
    "engine_events",
    "error_reports",
    "socialcrawl_requests",
    "socialcrawl_daily",
    "socialcrawl_settings",
    "worker_telemetry",
    "worker_tokens",
    "worker_devices",
    "sessions",
    "login_attempts",
    "password_resets",
    "email_verifications",
    "email_outbox",
    "tour_progress",
    "user_settings",
    "invites",
    "organization_invites",
    "organization_usage",
    "organization_plans",
    "organization_members",
    "organizations",
    "oauth_states",
    "oauth_tokens",
    "integration_keys",
    "global_settings",
    "clips",
    "exports",
    "voice_overs",
    "marks",
    "metrics",
    "posts",
    "streams",
    "stream_segments",
    "studio_candidates",
    "studio_recordings",
    "assignments",
    "attempts",
    "missions",
    "mission_sources",
    "daily_sets",
    "games",
    "templates",
    "billing_events",
    "onboarding_drafts",
    "setup_steps",
]


def main() -> None:
    existing = {
        t
        for (t,) in db.read(
            """
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = %s AND table_type = %s
            """,
            ("public", "BASE TABLE"),
        )
    }
    ordered = [t for t in DELETE_ORDER if t in existing and t not in KEEP]
    leftovers = sorted(existing - KEEP - set(ordered))
    if leftovers:
        print("NOTE: tables not in DELETE_ORDER (will DELETE last):", leftovers)
        ordered.extend(leftovers)

    with db.session() as conn:
        with conn.cursor() as cur:
            before_users = None
            cur.execute("SELECT count(*) FROM users")
            before_users = cur.fetchone()[0]
            for t in ordered:
                cur.execute(f'DELETE FROM "{t}"')
                print(f"deleted {cur.rowcount:>6}  {t}")
            cur.execute("SELECT count(*) FROM users")
            after_users = cur.fetchone()[0]
            if after_users != before_users:
                raise RuntimeError(
                    f"users changed during wipe ({before_users} -> {after_users}); aborting"
                )
    print("WIPED; users preserved:", after_users)
    for r in db.read(
        "SELECT email, display_name, role FROM users ORDER BY email"
    ):
        print(r)


if __name__ == "__main__":
    main()
