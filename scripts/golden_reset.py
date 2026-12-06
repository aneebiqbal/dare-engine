"""Archive one creator workspace's accumulated work and leave it clean.

DRY RUN by default: prints every row it would archive, detach or pause, and
changes nothing. Applying needs all three of:

    --apply
    --confirm RESET-<first 8 chars of the channel id>
    --backup <path to a scripts/backup.sh dump whose .sha256 matches>

Run it wherever the API's database is reachable (inside the API container it
uses the same DATABASE_URL_DIRECT / DATABASE_URL as the app):

    docker cp scripts/golden_reset.py clipdesk-api-1:/tmp/golden_reset.py
    docker exec -w /app clipdesk-api-1 python /tmp/golden_reset.py --channel-id <uuid>

What "archive" means here. Nothing is destroyed. In ONE transaction:

1. ``archive_<stamp>`` is created and every in-scope row is copied into a
   table of the same name there, byte for byte.
2. The copied rows are deleted from the live tables, children first, and the
   delete count must equal the copy count for every table or the whole
   transaction rolls back.
3. The channel's topics are disabled and detached (``channel_id = NULL``), not
   deleted, because deleting a topic cascades into evidence_items,
   discovered_videos and research_briefs: reusable research evidence is kept.
4. The channel's own schedulers (channel_automation, channel_daily_settings)
   are switched off, and with --pause-autonomy the deployment-wide Golden Time
   mode is set to ``paused`` (the previous value is printed and archived), so
   no scheduled work can recreate the backlog before the channel is set up.

Restore: ``INSERT INTO public.<t> SELECT * FROM archive_<stamp>.<t>`` parents
first (research_runs, video_ideas, then their children), or the full dump.

Kept, never touched: the users, sessions, organisations and permissions; the
creator_channels row itself (its id, connections, OAuth tokens and device
links stay valid); worker_devices; reference_channels; channel_profile_answers;
evidence and every topic's evidence rows; global settings other than the one
mode key; migrations; audit_log; engine_events (system-wide, not scoped).

Scope is the one channel id given. Rows are selected by explicit keys (the
channel id, its research run ids and its idea ids), never by name. Jobs and
ai_usage rows that only carry the owner's user id are included only when the
owner has no other channel; otherwise they are listed and left alone.
Ideas with a publication (a real posted video) are kept active and listed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys

import psycopg

TERMINAL_JOB_STATES = ("done", "failed", "cancelled", "dead")


def connect() -> psycopg.Connection:
    url = os.environ.get("DATABASE_URL_DIRECT") or os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL_DIRECT or DATABASE_URL must be set")
    return psycopg.connect(url)


def columns(cur, table: str) -> set[str]:
    cur.execute("SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = %s", (table,))
    return {r[0] for r in cur.fetchall()}


def ids(cur, sql: str, params) -> list[str]:
    cur.execute(sql, params)
    return [str(r[0]) for r in cur.fetchall() if r[0] is not None]


def scope(cur, channel_id: str) -> dict:
    """Every key the reset touches, computed once and printed before any write."""
    cur.execute(
        "SELECT c.id::text, c.display_name, c.profile_id::text, p.user_id::text "
        "FROM creator_channels c LEFT JOIN creator_profiles p ON p.id = c.profile_id "
        "WHERE c.id = %s", (channel_id,))
    row = cur.fetchone()
    if not row:
        sys.exit(f"no creator_channels row with id {channel_id}")
    _, name, profile_id, owner = row
    other_channels = []
    if profile_id:
        cur.execute("SELECT id::text, display_name FROM creator_channels "
                    "WHERE profile_id = %s AND id <> %s ORDER BY created_at",
                    (profile_id, channel_id))
        other_channels = cur.fetchall()

    runs = ids(cur, "SELECT id FROM research_runs WHERE channel_id = %s", (channel_id,))
    ideas = ids(cur, "SELECT id FROM video_ideas WHERE channel_id = %s "
                     "OR run_id = ANY(%s::uuid[])", (channel_id, runs))
    published = ids(cur, "SELECT DISTINCT idea_id FROM publications "
                         "WHERE idea_id = ANY(%s::uuid[])", (ideas,)) \
        if columns(cur, "publications") else []
    ideas = [i for i in ideas if i not in set(published)]

    # Jobs: linked by payload key or by a parent row's job pointer.
    job_sql = ["payload->>'run_id' = ANY(%(runs)s)",
               "payload->>'idea_id' = ANY(%(ideas)s)",
               "payload->>'channel_id' = %(channel)s"]
    for table, col, key in (("research_runs", "job_id", "id = ANY(%(runs)s::uuid[])"),
                            ("deep_research_runs", "job_id", "idea_id = ANY(%(ideas)s::uuid[])"),
                            ("channel_daily_reports", "job_id", "channel_id = %(channel)s::uuid"),
                            ("channel_strategy_proposals", "job_id", "channel_id = %(channel)s::uuid"),
                            ("opportunity_slates", "inference_job_id", "channel_id = %(channel)s::uuid"),
                            ("ai_response_recovery", "job_id", "channel_id = %(channel)s::uuid")):
        if col in columns(cur, table):
            job_sql.append(f"id IN (SELECT {col} FROM {table} WHERE {key})")
    owner_only = bool(owner) and not other_channels
    if owner_only:
        job_sql.append("user_id = %(owner)s::uuid")
    params = {"runs": runs, "ideas": ideas, "channel": channel_id, "owner": owner}
    jobs = ids(cur, "SELECT id FROM jobs WHERE " + " OR ".join(job_sql), params)
    unscoped_owner_jobs = [] if owner_only or not owner else ids(
        cur, "SELECT id FROM jobs WHERE user_id = %s AND NOT (id = ANY(%s::uuid[]))",
        (owner, jobs))
    topics = ids(cur, "SELECT id FROM topics WHERE channel_id = %s", (channel_id,)) \
        if "channel_id" in columns(cur, "topics") else []
    return {"channel_id": channel_id, "name": name, "owner": owner,
            "other_channels": other_channels, "owner_only": owner_only,
            "runs": runs, "ideas": ideas, "published_ideas_kept": published,
            "jobs": jobs, "unscoped_owner_jobs": len(unscoped_owner_jobs),
            "topics": topics}


def plan(s: dict) -> list[tuple[str, str, dict]]:
    """(table, WHERE clause, params) in delete order: children before parents."""
    by_idea = {"ideas": s["ideas"]}
    by_run = {"runs": s["runs"]}
    by_chan = {"channel": s["channel_id"]}
    by_job = {"jobs": s["jobs"]}
    steps = [
        # idea children
        ("video_idea_versions", "idea_id = ANY(%(ideas)s::uuid[])", by_idea),
        ("story_treatments", "idea_id = ANY(%(ideas)s::uuid[])", by_idea),
        ("deep_research_runs", "idea_id = ANY(%(ideas)s::uuid[])", by_idea),
        ("idea_seen", "idea_id = ANY(%(ideas)s::uuid[])", by_idea),
        # run children
        ("research_execution_events", "run_id = ANY(%(runs)s::uuid[])", by_run),
        ("research_gaps", "run_id = ANY(%(runs)s::uuid[])", by_run),
        ("research_run_instructions", "run_id = ANY(%(runs)s::uuid[])", by_run),
        # channel-scoped generated state (the creator's own answers and
        # references are not in this list: they are kept)
        ("ai_response_recovery", "channel_id = %(channel)s::uuid", by_chan),
        ("creative_signals", "channel_id = %(channel)s::uuid", by_chan),
        ("channel_opportunities", "channel_id = %(channel)s::uuid", by_chan),
        ("opportunity_slates", "channel_id = %(channel)s::uuid", by_chan),
        ("channel_daily_reports", "channel_id = %(channel)s::uuid", by_chan),
        ("topic_suggestions", "channel_id = %(channel)s::uuid", by_chan),
        ("topic_suggestion_scans", "channel_id = %(channel)s::uuid", by_chan),
        ("demand_signals", "channel_id = %(channel)s::uuid", by_chan),
        ("channel_memory", "channel_id = %(channel)s::uuid", by_chan),
        ("channel_strategy_proposals", "channel_id = %(channel)s::uuid", by_chan),
        ("creator_channel_versions", "channel_id = %(channel)s::uuid", by_chan),
        ("channel_interests", "channel_id = %(channel)s::uuid", by_chan),
        ("channel_personas", "channel_id = %(channel)s::uuid", by_chan),
        # parents
        ("video_ideas", "id = ANY(%(ideas)s::uuid[])", by_idea),
        ("research_runs", "id = ANY(%(runs)s::uuid[])", by_run),
        ("jobs", "id = ANY(%(jobs)s::uuid[])", by_job),
    ]
    if s["owner_only"]:
        steps.append(("ai_usage", "user_id = %(owner)s::uuid", {"owner": s["owner"]}))
    return steps


def existing(cur, steps):
    out = []
    for table, where, params in steps:
        cur.execute("SELECT to_regclass(%s)", (f"public.{table}",))
        if cur.fetchone()[0] is None:
            continue
        needed = {w.split()[0] for w in where.split(" OR ")}
        if not needed <= columns(cur, table):
            continue
        out.append((table, where, params))
    return out


def count(cur, table, where, params) -> int:
    cur.execute(f"SELECT count(*) FROM public.{table} WHERE {where}", params)
    return cur.fetchone()[0]


def verify_backup(path: str) -> str:
    """The dump must exist, be non-empty and match its recorded SHA-256."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        sys.exit(f"backup {path} is missing or empty; run scripts/backup.sh first")
    sums = path + ".sha256"
    if not os.path.isfile(sums):
        sys.exit(f"no checksum file {sums}; scripts/backup.sh writes one next to the dump")
    expected = open(sums).read().split()[0]
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        sys.exit(f"backup checksum mismatch for {path}; refusing")
    return expected


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--channel-id", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm", default="")
    ap.add_argument("--backup", default="")
    ap.add_argument("--pause-autonomy", action="store_true",
                    help="also set the deployment-wide Golden Time mode to paused")
    ap.add_argument("--stamp", default=dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ"))
    args = ap.parse_args()

    with connect() as conn, conn.cursor() as cur:
        s = scope(cur, args.channel_id)
        steps = existing(cur, plan(s))
        counts = {t: count(cur, t, w, p) for t, w, p in steps}
        cur.execute("SELECT state, count(*) FROM jobs WHERE id = ANY(%s::uuid[]) "
                    "GROUP BY 1 ORDER BY 2 DESC", (s["jobs"],))
        job_states = dict(cur.fetchall())
        report = {
            "channel": {"id": s["channel_id"], "name": s["name"]},
            "owner_has_other_channels": [n for _, n in s["other_channels"]],
            "user_level_rows_included": s["owner_only"],
            "unscoped_owner_jobs_left_alone": s["unscoped_owner_jobs"],
            "published_ideas_kept_active": s["published_ideas_kept"],
            "topics_to_disable_and_detach": len(s["topics"]),
            "jobs_by_state": job_states,
            "rows_to_archive": counts,
        }
        print(json.dumps(report, indent=2, default=str))

        if not args.apply:
            print("\nDRY RUN: nothing changed. See the module docstring to apply.")
            return
        if args.confirm != f"RESET-{args.channel_id[:8]}":
            sys.exit(f"--confirm must be RESET-{args.channel_id[:8]}")
        if not args.backup:
            sys.exit("--backup is required: a scripts/backup.sh dump of this database")
        digest = verify_backup(args.backup)
        print(f"backup verified: {args.backup} sha256={digest[:16]}…")

        schema = f"archive_{args.stamp.lower()}"
        cur.execute(f'CREATE SCHEMA "{schema}"')
        cur.execute(f'CREATE TABLE "{schema}".reset_manifest (key text PRIMARY KEY, value jsonb)')
        archived = {}
        # Copy everything first (while every parent still exists), then delete.
        for table, where, params in steps:
            cur.execute(f'CREATE TABLE "{schema}"."{table}" (LIKE public."{table}")')
            cur.execute(f'INSERT INTO "{schema}"."{table}" '
                        f'SELECT * FROM public."{table}" WHERE {where}', params)
            archived[table] = cur.rowcount
        cur.execute(f'CREATE TABLE "{schema}".creator_channels AS '
                    "SELECT * FROM public.creator_channels WHERE id = %s", (s["channel_id"],))
        cur.execute(f'CREATE TABLE "{schema}".topics AS '
                    "SELECT * FROM public.topics WHERE id = ANY(%s::uuid[])", (s["topics"],))
        for table, where, params in steps:
            cur.execute(f'DELETE FROM public."{table}" WHERE {where}', params)
            if cur.rowcount != archived[table]:
                raise RuntimeError(f"{table}: archived {archived[table]} rows but "
                                   f"deleted {cur.rowcount}; rolling back")
        cur.execute("UPDATE topics SET enabled = false, channel_id = NULL "
                    "WHERE id = ANY(%s::uuid[])", (s["topics"],))
        for table in ("channel_automation", "channel_daily_settings"):
            if "enabled" in columns(cur, table):
                cur.execute(f"UPDATE {table} SET enabled = false, updated_at = now() "
                            "WHERE channel_id = %s", (s["channel_id"],))
        previous_mode = None
        if args.pause_autonomy:
            cur.execute("SELECT value FROM global_settings WHERE key = 'golden_time:mode'")
            row = cur.fetchone()
            previous_mode = row[0] if row else None
            cur.execute("INSERT INTO global_settings (key, value) VALUES ('golden_time:mode', 'paused') "
                        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")
        manifest = {"report": report, "archived": archived, "backup": args.backup,
                    "backup_sha256": digest, "previous_golden_time_mode": previous_mode,
                    "applied_at": dt.datetime.now(dt.UTC).isoformat()}
        for key, value in manifest.items():
            cur.execute(f'INSERT INTO "{schema}".reset_manifest VALUES (%s, %s)',
                        (key, json.dumps(value, default=str)))

        # Post-conditions, still inside the transaction.
        for table, where, params in steps:
            if count(cur, table, where, params):
                raise RuntimeError(f"{table} still has in-scope rows; rolling back")
        cur.execute("SELECT count(*) FROM jobs WHERE id = ANY(%s::uuid[])", (s["jobs"],))
        assert cur.fetchone()[0] == 0
        conn.commit()
        print(json.dumps({"applied": True, "archive_schema": schema,
                          "archived": archived,
                          "previous_golden_time_mode": previous_mode}, indent=2))


if __name__ == "__main__":
    main()
