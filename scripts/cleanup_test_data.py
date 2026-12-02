#!/usr/bin/env python3
"""Remove CONFIRMED test data from the Clipdesk database. Dry run by default.

    # 1. see what WOULD be deleted (read-only transaction, nothing changes)
    .venv/bin/python scripts/cleanup_test_data.py --dry-run [--show-ids] [--list-storage]

    # 1b. the same, plus the product-reset sprint's own journey channel
    #     ("Money Explained (sprint check)"); a separate, explicit scope
    .venv/bin/python scripts/cleanup_test_data.py --dry-run --include-sprint-check

    # 2. take a private backup outside the repo (chmod 600, pg_restore-verified)
    .venv/bin/python scripts/cleanup_test_data.py --backup-only

    # 3. execute (owner approval required; one transaction; verified; all-or-nothing)
    .venv/bin/python scripts/cleanup_test_data.py --execute \
        --confirm-database <direct-db-host> --backup ~/.clipdesk/backups/<file>.dump

Safety model
- Rows are selected ONLY by positive provenance predicates: values that the
  repo's own fixtures create (see SEEDS below, each with its source file).
  Nothing is selected by "looks old" or "not in a keep-list".
- Guards demote a positive match to AMBIGUOUS (kept) when the row owns
  something real: admins, channel/profile owners, device owners and owners of
  non-fixture recordings are never deleted.
- Everything reachable through ON DELETE CASCADE is planned explicitly from
  the live FK catalog, so the dry run shows the true blast radius. A
  NO ACTION/RESTRICT reference from a kept row aborts the plan.
- --execute runs plan + deletes in ONE repeatable-read transaction, then
  requires (a) every table's row-count delta to equal the plan exactly,
  (b) zero orphaned FK references, (c) protected tables and protected rows
  untouched. Any mismatch rolls back.
- Refuses when APP_ENV=production (host env or the api container).
- Storage objects are never touched; --list-storage only prints the keys of
  test media so they can be reviewed. Original recordings are never listed.
- The connection string is used by reference only (environment, or read from
  the running api container). It is never printed; only the host name is.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKUP_DIR = pathlib.Path.home() / ".clipdesk" / "backups"

# --------------------------------------------------------------------------
# Positive provenance. Every value below is created by a fixture in this repo.
# --------------------------------------------------------------------------

# tests/acceptance/* sign_up()/create_user_with_invite()/direct inserts.
FIXTURE_EMAIL_LOCALS = [
    "locked", "creator", "reset", "everywhere", "direct", "tour", "once", "ip-limit", "x",
    "voice", "twice", "sneaky", "s1-parallel", "r4-bob", "r4-alice", "pw", "other", "nobody",
    "m4-relay", "features", "dup", "clip-runner",
    # admin@ / qa-admin@ / wizard-admin@ are fixture admins too, but admins are
    # never auto-deleted (guard below), so they are reported as AMBIGUOUS.
    "admin", "qa-admin", "wizard-admin",
]
FIXTURE_EMAILS = [f"{name}@example.com" for name in FIXTURE_EMAIL_LOCALS]
# f"full-{SUFFIX}@…", f"gamer-{SUFFIX}@…", f"assign-{SUFFIX}@…", f"delete-{ts}@…",
# f"iso-owner-{hex8}@…", f"iso-other-{hex8}@…", test_sprint1 f"{name}-{SUFFIX}@…"
FIXTURE_EMAIL_REGEX = r"^[a-z0-9]+(-[a-z0-9]+)*-([0-9]{9,}|[0-9a-f]{8})@example\.com$"
# helpers.dev_sign_in(...) / signin-<name> buttons used by the suites.
# dev:admin is deliberately absent: it is the shared dev login (AMBIGUOUS).
FIXTURE_DEV_SUBJECTS = ["dev:alice", "dev:bob", "dev:metric", "dev:research-creator", "dev:projects-creator"]
FIXTURE_DEV_REGEX = r"^dev:empty[0-9]{9,}$"  # test_sprint2_interface f"Empty{SUFFIX}"

USER_MATCH = (
    "(lower(u.email) = ANY(%(emails)s) OR lower(u.email) ~ %(email_re)s "
    " OR u.google_subject = ANY(%(devs)s) OR u.google_subject ~ %(dev_re)s)"
)
USER_PARAMS = {
    "emails": FIXTURE_EMAILS, "email_re": FIXTURE_EMAIL_REGEX,
    "devs": FIXTURE_DEV_SUBJECTS, "dev_re": FIXTURE_DEV_REGEX,
}
# tests/acceptance/helpers.py + tests/fixtures: the 45 s stand-in upload.
FIXTURE_RECORDING = "(r.filename IN ('standin.mp4','standin_speech_45s.mp4') AND r.duration_seconds = 45)"
# A user is kept (AMBIGUOUS) if it is an admin or owns anything real.
USER_GUARD = (
    "u.role <> 'admin'"
    " AND NOT EXISTS (SELECT 1 FROM creator_profiles p WHERE p.user_id = u.id)"
    " AND NOT EXISTS (SELECT 1 FROM worker_devices d WHERE d.user_id = u.id)"
    " AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.user_id = u.id)"
    f" AND NOT EXISTS (SELECT 1 FROM studio_recordings r WHERE r.user_id = u.id AND NOT {FIXTURE_RECORDING})"
)

# (table, label, provenance, SQL returning ids). Later seeds may use %(t_<table>)s
# id arrays of earlier ones.
SEEDS: list[tuple[str, str, str, str]] = [
    ("users", "fixture creators (email / dev subject), owning nothing real",
     "tests/acceptance/helpers.py, test_r4_community.py, test_sprint2_interface.py, test_web_pages.py, test_redesign.py",
     f"SELECT u.id::text FROM users u WHERE {USER_MATCH} AND {USER_GUARD}"),
    ("invites", "invites issued to fixture addresses",
     "helpers.make_invite()",
     "SELECT u.id::text FROM invites u WHERE lower(u.email) = ANY(%(emails)s) OR lower(u.email) ~ %(email_re)s"),
    ("games", "fixture games by generated slug + fixed name",
     "tests/acceptance/test_games_research.py, tests/screenshots/flow.py",
     "SELECT id::text FROM games WHERE (slug ~ '^research-test-[0-9]{9,}$' AND name = 'Research Test Game')"
     " OR (slug ~ '^research-filter-[0-9]{9,}$' AND name = 'Filter Test Game')"
     " OR (slug ~ '^flow-[0-9]{9,}$' AND name = 'Flow Game')"),
    ("missions", "missions generated for fixture games",
     "child of fixture games (FK is SET NULL, so selected explicitly)",
     "SELECT id::text FROM missions WHERE game_id::text = ANY(%(t_games)s)"),
    ("topics", "synthetic probe topic",
     "docs/m2-status-report.md (zero-evidence probe), owner-confirmed synthetic",
     "SELECT id::text FROM topics WHERE slug = 'qzx-wyvern-ledger-2026' AND name = 'QZX wyvern ledger 2026'"),
    ("research_runs", "runs of the synthetic topic",
     "child of synthetic topic (FK is SET NULL, so selected explicitly)",
     "SELECT id::text FROM research_runs WHERE topic_id::text = ANY(%(t_topics)s)"),
    ("worker_devices", "pairing/isolation fixture devices that never ran a job",
     "sprint-04 live fencing verification, owner-confirmed; guard: zero jobs",
     "SELECT d.id::text FROM worker_devices d WHERE d.name IN ('isolation-test','revoke-test')"
     " AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.worker_device_id = d.id)"),
    ("studio_recordings", "45 s stand-in uploads",
     "tests/fixtures/standin*.mp4 via tests/acceptance/helpers.py",
     f"SELECT r.id::text FROM studio_recordings r WHERE {FIXTURE_RECORDING}"),
    ("projects", "projects of stand-in recordings + fixed-name fixture projects",
     "tests/acceptance/test_projects.py",
     "SELECT p.id::text FROM projects p WHERE p.recording_id::text = ANY(%(t_studio_recordings)s)"
     " OR (p.name IN ('Friday stream','Attach me','First','Second') AND p.recording_id IS NULL"
     "     AND p.stream_id IS NULL AND p.game_id IS NULL)"),
    ("clips", "clips cut from stand-in recordings or submitted by fixture users",
     "child of fixture recordings / fixture users' assignments",
     "SELECT c.id::text FROM clips c WHERE c.recording_key IN "
     "   (SELECT storage_key FROM studio_recordings WHERE id::text = ANY(%(t_studio_recordings)s))"
     " OR c.assignment_id IN (SELECT id FROM assignments WHERE user_id::text = ANY(%(t_users)s))"),
    ("long_forms", "flow-screenshot long-form",
     "tests/screenshots/flow.py ('Flow session')",
     "SELECT id::text FROM long_forms WHERE title = 'Flow session' AND intro = 'Flow' AND outro = 'Clipdesk'"),
    ("ai_usage", "AI usage rows of fixture users",
     "child of fixture users (FK is SET NULL, so selected explicitly)",
     "SELECT id::text FROM ai_usage WHERE user_id::text = ANY(%(t_users)s)"),
    ("jobs", "queue rows whose payload points at rows deleted above",
     "no FK on jobs; matched by payload id",
     "SELECT id::text FROM jobs WHERE payload->>'project_id' = ANY(%(t_projects)s)"
     " OR payload->>'recording_id' = ANY(%(t_studio_recordings)s)"
     " OR payload->>'clip_id' = ANY(%(t_clips)s)"
     " OR payload->>'topic_id' = ANY(%(t_topics)s)"
     " OR payload->>'run_id' = ANY(%(t_research_runs)s)"
     " OR user_id::text = ANY(%(t_users)s)"),
]

# --------------------------------------------------------------------------
# Optional scope: --include-sprint-check
# --------------------------------------------------------------------------
# The channel scripts/journey_product_reset.py created on the shared dev admin
# during the product-reset sprint (docs/screens/product-reset/after/
# journey-report.json records this exact id). It is matched by id AND name AND
# owner together, and only while nothing real hangs off it: one idea, one
# production project, an OAuth state or verified ownership demotes it to kept.
SPRINT_CHECK = {
    "sc_id": "71cd5fb5-f5b1-49e6-9453-e50a03aebeeb",
    "sc_name": "Money Explained (sprint check)",
    "sc_owner": "dev:admin",
    # Channel-created topics carry the channel's id prefix in their slug.
    "sc_slug": "%-ch71cd5fb5",
}
_SC_PROVENANCE = "scripts/journey_product_reset.py; journey-report.json channel_id"
_SC_TOPICS = (
    "SELECT t.id FROM topics t WHERE t.enabled = false AND t.slug LIKE %(sc_slug)s"
    " AND t.id IN (SELECT i.topic_id FROM channel_interests i WHERE i.channel_id::text = ANY(%(t_creator_channels)s))"
    # created by this channel, per the audit trail
    " AND EXISTS (SELECT 1 FROM audit_log a WHERE a.action = 'topic.create' AND a.target_id = t.id::text"
    "             AND a.meta->>'source' = 'channel_interest' AND a.meta->>'channel_id' = %(sc_id)s)"
    # and used by nothing else
    " AND NOT EXISTS (SELECT 1 FROM video_ideas v WHERE v.topic_id = t.id)"
    " AND NOT EXISTS (SELECT 1 FROM research_runs r WHERE r.topic_id = t.id"
    "                 AND r.channel_id::text IS DISTINCT FROM %(sc_id)s)"
    " AND NOT EXISTS (SELECT 1 FROM channel_interests i2 WHERE i2.topic_id = t.id"
    "                 AND i2.channel_id::text <> %(sc_id)s)"
)
SPRINT_CHECK_SEEDS: list[tuple[str, str, str, str]] = [
    ("creator_channels", "sprint-check journey channel (id + name + dev-admin owner), owning nothing real",
     _SC_PROVENANCE,
     "SELECT c.id::text FROM creator_channels c JOIN creator_profiles p ON p.id = c.profile_id"
     " JOIN users u ON u.id = p.user_id"
     " WHERE c.id::text = %(sc_id)s AND c.display_name = %(sc_name)s AND u.google_subject = %(sc_owner)s"
     " AND c.verified_ownership = false AND c.connection_method = 'manual'"
     " AND NOT EXISTS (SELECT 1 FROM video_ideas v WHERE v.channel_id = c.id)"
     " AND NOT EXISTS (SELECT 1 FROM production_projects pp WHERE pp.channel_id = c.id)"
     " AND NOT EXISTS (SELECT 1 FROM oauth_states o WHERE o.channel_id = c.id)"),
    ("channel_interests", "interests of the sprint-check channel",
     "child of the sprint-check channel",
     "SELECT id::text FROM channel_interests WHERE channel_id::text = ANY(%(t_creator_channels)s)"),
    ("topics", "topics the sprint-check channel created (disabled, slug suffix, audit-attributed, unused elsewhere)",
     "audit_log topic.create meta.source=channel_interest for this channel",
     _SC_TOPICS.replace("SELECT t.id FROM", "SELECT t.id::text FROM", 1)),
    ("research_runs", "runs started for the sprint-check channel",
     "research_runs.channel_id (FK-less column, so selected explicitly)",
     "SELECT id::text FROM research_runs WHERE channel_id::text = ANY(%(t_creator_channels)s)"),
    ("demand_signals", "demand signals recorded for the sprint-check channel",
     "demand_signals.channel_id (no FK, so selected explicitly)",
     "SELECT id::text FROM demand_signals WHERE channel_id::text = ANY(%(t_creator_channels)s)"),
    ("jobs", "queue rows of the sprint-check channel's runs",
     "research_runs.job_id of the runs above",
     "SELECT j.id::text FROM jobs j WHERE j.id IN (SELECT r.job_id FROM research_runs r"
     " WHERE r.channel_id::text = ANY(%(t_creator_channels)s) AND r.job_id IS NOT NULL)"),
]
# Normally protected tables this scope is allowed to touch. They stay guarded by
# the scoped row checks below: every row outside the scope must survive.
SPRINT_CHECK_TABLES = {
    "creator_channels", "creator_channel_versions", "channel_members",
    "evidence_items", "demand_signals",
}
SPRINT_CHECK_ROW_CHECKS = [
    ("channels other than the sprint-check channel",
     "SELECT count(*) FROM creator_channels WHERE id::text <> %(sc_id)s"),
    ("channel versions of other channels",
     "SELECT count(*) FROM creator_channel_versions WHERE channel_id::text <> %(sc_id)s"),
    ("channel members of other channels",
     "SELECT count(*) FROM channel_members WHERE channel_id::text <> %(sc_id)s"),
    ("evidence outside the sprint-check topics",
     "SELECT count(*) FROM evidence_items e WHERE NOT EXISTS"
     " (SELECT 1 FROM topics t WHERE t.id = e.topic_id AND t.slug LIKE %(sc_slug)s)"),
    ("demand signals outside the sprint-check channel",
     "SELECT count(*) FROM demand_signals WHERE channel_id::text IS DISTINCT FROM %(sc_id)s"),
    ("topics other than the probe and the sprint-check topics",
     "SELECT count(*) FROM topics WHERE slug <> 'qzx-wyvern-ledger-2026' AND slug NOT LIKE %(sc_slug)s"),
    ("research runs of other channels",
     "SELECT count(*) FROM research_runs r WHERE r.channel_id::text IS DISTINCT FROM %(sc_id)s"
     " AND NOT EXISTS (SELECT 1 FROM topics t WHERE t.id = r.topic_id AND t.slug = 'qzx-wyvern-ledger-2026')"
     " AND NOT EXISTS (SELECT 1 FROM games g WHERE g.id = r.game_id AND (g.slug ~ '^research-test-[0-9]{9,}$'"
     "   OR g.slug ~ '^research-filter-[0-9]{9,}$' OR g.slug ~ '^flow-[0-9]{9,}$'))"),
    ("video ideas (all)", "SELECT count(*) FROM video_ideas"),
    ("creator profiles (all)", "SELECT count(*) FROM creator_profiles"),
]


def scope(include_sprint_check: bool):
    """(seeds, params, protected tables, protected row checks) for this run."""
    if not include_sprint_check:
        return list(SEEDS), dict(USER_PARAMS), list(PROTECTED_TABLES), list(PROTECTED_ROW_CHECKS)
    # The generic jobs seed stays last so it also sees the sprint-check runs.
    seeds = SEEDS[:-1] + SPRINT_CHECK_SEEDS + SEEDS[-1:]
    protected = [t for t in PROTECTED_TABLES if t not in SPRINT_CHECK_TABLES]
    checks = [c for c in PROTECTED_ROW_CHECKS if not c[0].startswith("topics other than")]
    return seeds, {**USER_PARAMS, **SPRINT_CHECK}, protected, checks + SPRINT_CHECK_ROW_CHECKS


# Never deleted, whatever the plan says. Counts must be unchanged after execute.
PROTECTED_TABLES = [
    "schema_migrations", "integration_keys", "global_settings", "platform_rules",
    "platform_rule_versions", "platform_rule_evaluations", "creator_channels", "creator_profiles",
    "creator_channel_versions", "channel_members", "video_ideas", "video_idea_versions",
    "evidence_items", "demand_signals", "audit_log", "login_attempts", "provider_usage",
    "oauth_tokens", "engine_events",
]
# Rows that must still exist after execute (original footage, real device).
PROTECTED_ROW_CHECKS = [
    ("original recordings (non-fixture)", f"SELECT count(*) FROM studio_recordings r WHERE NOT {FIXTURE_RECORDING}"),
    ("admin accounts", "SELECT count(*) FROM users WHERE role = 'admin'"),
    ("accounts outside the fixture predicates", f"SELECT count(*) FROM users u WHERE ({USER_MATCH}) IS NOT TRUE"),
    ("devices other than the two fixtures", "SELECT count(*) FROM worker_devices WHERE name NOT IN ('isolation-test','revoke-test')"),
    ("topics other than the synthetic probe", "SELECT count(*) FROM topics WHERE slug <> 'qzx-wyvern-ledger-2026'"),
]


# --------------------------------------------------------------------------
# Connection, by reference only
# --------------------------------------------------------------------------

def _from_container(var: str) -> str:
    try:
        out = subprocess.run(
            ["docker", "compose", "exec", "-T", "api", "printenv", var],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
    except Exception:
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def _from_env_file(var: str) -> str:
    """Read one value from the repository `.env` with python-dotenv.

    The file is parsed, never shell-sourced: a value containing `&`, `?` or
    spaces is valid there and breaks `. ./.env`. The value is returned to the
    caller only; it is never printed.
    """
    path = os.environ.get("CLIPDESK_ENV_FILE") or os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return ""
    try:
        from dotenv import dotenv_values
    except ImportError:
        return ""
    return (dotenv_values(path).get(var) or "").strip()


def database_url() -> str:
    """Process environment, then the repository `.env`, then the api container.

    The container comes last on purpose: the running stack may be pointed at a
    different database (certification uses a local one) than the developer
    `.env`, and this tool must target the database the `.env` names.
    """
    for source in (os.environ.get, _from_env_file, _from_container):
        url = source("DATABASE_URL_DIRECT") or source("DATABASE_URL")
        if url:
            return url
    sys.exit("No DATABASE_URL_DIRECT in the environment, the .env file or the api container.")


def refuse_production() -> None:
    envs = {os.environ.get("APP_ENV", ""), _from_env_file("APP_ENV"),
            _from_container("APP_ENV")}
    if any(e.strip().lower() in ("production", "prod") for e in envs):
        sys.exit("REFUSED: APP_ENV=production. This tool never runs against production.")


def pg_env(url: str) -> dict:
    """libpq environment so the credential never appears in argv or output."""
    parts = urllib.parse.urlparse(url)
    query = dict(urllib.parse.parse_qsl(parts.query))
    env = dict(os.environ)
    env.update({
        "PGHOST": parts.hostname or "", "PGPORT": str(parts.port or 5432),
        "PGUSER": urllib.parse.unquote(parts.username or ""),
        "PGPASSWORD": urllib.parse.unquote(parts.password or ""),
        "PGDATABASE": parts.path.lstrip("/"),
    })
    if "sslmode" in query:
        env["PGSSLMODE"] = query["sslmode"]
    elif (parts.hostname or "") not in ("localhost", "127.0.0.1"):
        env["PGSSLMODE"] = "require"
    if "channel_binding" in query:
        env["PGCHANNELBINDING"] = query["channel_binding"]
    return env


# --------------------------------------------------------------------------
# Backup
# --------------------------------------------------------------------------

def verify_backup(path: pathlib.Path, max_age_hours: float | None = None) -> dict:
    if not path.is_file():
        sys.exit(f"REFUSED: backup file not found: {path}")
    info = path.stat()
    if info.st_size < 1024:
        sys.exit(f"REFUSED: backup {path} is empty or truncated ({info.st_size} bytes)")
    if stat.S_IMODE(info.st_mode) & 0o077:
        sys.exit(f"REFUSED: backup {path} is readable by others; chmod 600 it first")
    try:
        path.resolve().relative_to(ROOT)
        sys.exit(f"REFUSED: backup {path} is inside the repository; keep dumps outside it")
    except ValueError:
        pass
    if not shutil.which("pg_restore"):
        sys.exit("REFUSED: pg_restore not found; cannot verify the backup")
    listing = subprocess.run(["pg_restore", "--list", str(path)], capture_output=True, text=True)
    if listing.returncode != 0:
        sys.exit(f"REFUSED: pg_restore --list failed on {path}; not a valid custom-format dump")
    lines = [ln for ln in listing.stdout.splitlines() if ln and not ln.startswith(";")]
    data = [ln for ln in lines if " TABLE DATA " in ln]
    if not any(" TABLE DATA public users " in ln for ln in data):
        sys.exit("REFUSED: backup has no data for public.users; wrong or schema-only dump")
    age_h = (dt.datetime.now().timestamp() - info.st_mtime) / 3600
    if max_age_hours is not None and age_h > max_age_hours:
        sys.exit(f"REFUSED: backup is {age_h:.1f} h old (limit {max_age_hours} h); take a fresh one")
    return {"path": str(path), "bytes": info.st_size, "toc_entries": len(lines),
            "table_data_entries": len(data), "age_hours": round(age_h, 2)}


def backup(url: str) -> pathlib.Path:
    if not shutil.which("pg_dump"):
        sys.exit("pg_dump not found on PATH")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(BACKUP_DIR, 0o700)
    host = urllib.parse.urlparse(url).hostname or "db"
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = BACKUP_DIR / f"clipdesk-{host.split('.')[0]}-{stamp}.dump"
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    run = subprocess.run(
        ["pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(out)],
        env=pg_env(url), capture_output=True, text=True,
    )
    if run.returncode != 0:
        out.unlink(missing_ok=True)
        # stderr can echo connection details; print only the first line, host-free.
        first = (run.stderr.strip().splitlines() or ["unknown error"])[0]
        sys.exit("pg_dump failed: " + first.split(" connection to server")[0][:160])
    os.chmod(out, 0o600)
    info = verify_backup(out)
    print(f"backup written: {info['path']}")
    print(f"  size {info['bytes']} bytes, mode 600, pg_restore --list: "
          f"{info['toc_entries']} TOC entries, {info['table_data_entries']} TABLE DATA entries")
    return out


# --------------------------------------------------------------------------
# Plan
# --------------------------------------------------------------------------

def fk_catalog(cur) -> list[tuple[str, str, str, str, str]]:
    cur.execute(
        """SELECT c.conrelid::regclass::text, a.attname, c.confrelid::regclass::text, af.attname, c.confdeltype
           FROM pg_constraint c
           JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
           JOIN pg_attribute af ON af.attrelid = c.confrelid AND af.attnum = c.confkey[1]
           WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace
           ORDER BY 3, 1, 2"""
    )
    return [tuple(r) for r in cur.fetchall()]


def table_counts(cur) -> dict[str, int]:
    cur.execute("SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1")
    counts = {}
    for (name,) in cur.fetchall():
        cur.execute(f'SELECT count(*) FROM "{name}"')
        counts[name] = cur.fetchone()[0]
    return counts


def has_id(cur, table: str) -> bool:
    cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
                "AND table_name=%s AND column_name='id'", (table,))
    return cur.fetchone() is not None


def build_plan(cur, seeds=None, seed_params=None):
    """Returns (plan, seeds_report, nulled, blockers).

    plan: table -> set of row keys ('id' values, or ctid text for tables
    without an id column; valid because everything runs in one snapshot).
    """
    seeds = SEEDS if seeds is None else seeds
    plan: dict[str, set[str]] = {}
    seeds_report = []
    params = dict(USER_PARAMS if seed_params is None else seed_params)
    for table, label, provenance, sql in seeds:
        for known in [s[0] for s in seeds]:
            params.setdefault(f"t_{known}", [])
        cur.execute(sql, params)
        ids = {r[0] for r in cur.fetchall()}
        plan.setdefault(table, set()).update(ids)
        params[f"t_{table}"] = sorted(plan[table])
        seeds_report.append((table, label, provenance, len(ids)))

    fks = fk_catalog(cur)
    id_tables = {t: has_id(cur, t) for t in {f[0] for f in fks} | {f[2] for f in fks} | set(plan)}
    cascaded: dict[str, int] = {}
    changed = True
    while changed:  # transitive ON DELETE CASCADE closure
        changed = False
        for child, col, parent, pcol, action in fks:
            if action != "c" or not plan.get(parent) or not id_tables.get(parent) or pcol != "id":
                continue
            key = "id::text" if id_tables.get(child) else "ctid::text"
            cur.execute(f'SELECT {key} FROM "{child}" WHERE "{col}"::text = ANY(%s)', (sorted(plan[parent]),))
            found = {r[0] for r in cur.fetchall()}
            new = found - plan.get(child, set())
            if new:
                plan.setdefault(child, set()).update(new)
                cascaded[child] = cascaded.get(child, 0) + len(new)
                changed = True

    nulled, blockers = [], []
    for child, col, parent, pcol, action in fks:
        if action == "c" or not plan.get(parent) or pcol != "id":
            continue
        key = "id::text" if id_tables.get(child) else "ctid::text"
        cur.execute(f'SELECT {key} FROM "{child}" WHERE "{col}"::text = ANY(%s)', (sorted(plan[parent]),))
        surviving = {r[0] for r in cur.fetchall()} - plan.get(child, set())
        if not surviving:
            continue
        if action == "n":
            nulled.append((child, col, parent, len(surviving)))
        else:  # NO ACTION / RESTRICT from a row we keep: the plan is unsafe
            blockers.append((child, col, parent, len(surviving)))
    return plan, seeds_report, cascaded, nulled, blockers, fks, id_tables


def deletion_order(plan, fks) -> list[str]:
    """Children before parents (Kahn over the FK graph restricted to the plan)."""
    tables = [t for t in plan if plan[t]]
    deps = {t: set() for t in tables}  # t must be deleted AFTER deps[t] (its children)
    for child, _col, parent, _pcol, _action in fks:
        if child in deps and parent in deps and child != parent:
            deps[parent].add(child)
    order, ready = [], sorted(t for t in tables if not deps[t])
    while ready:
        t = ready.pop(0)
        order.append(t)
        for other in sorted(deps):
            if t in deps[other]:
                deps[other].discard(t)
                if not deps[other] and other not in order and other not in ready:
                    ready.append(other)
    leftover = [t for t in tables if t not in order]
    if leftover:
        sys.exit(f"FK cycle among planned tables, refusing: {leftover}")
    return order


def classify_users(cur) -> dict[str, int]:
    cur.execute(f"SELECT count(*) FROM users u WHERE {USER_MATCH} AND {USER_GUARD}", USER_PARAMS)
    test = cur.fetchone()[0]
    cur.execute(f"SELECT count(*) FROM users u WHERE ({USER_MATCH} OR u.google_subject LIKE 'dev:%%') "
                f"AND NOT ({USER_MATCH} AND {USER_GUARD})", USER_PARAMS)
    ambiguous = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM users")
    total = cur.fetchone()[0]
    return {"total": total, "confirmed_test": test, "ambiguous": ambiguous, "protected": total - test - ambiguous}


def storage_keys(cur, plan) -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []
    if plan.get("studio_recordings"):
        cur.execute("SELECT storage_key FROM studio_recordings WHERE id::text = ANY(%s) AND storage_key IS NOT NULL",
                    (sorted(plan["studio_recordings"]),))
        keys += [("recording (stand-in fixture)", r[0]) for r in cur.fetchall()]
    if plan.get("clips"):
        cur.execute("SELECT file_key FROM clips WHERE id::text = ANY(%s) AND file_key IS NOT NULL",
                    (sorted(plan["clips"]),))
        keys += [("clip render", r[0]) for r in cur.fetchall()]
    if plan.get("long_forms"):
        cur.execute("SELECT file_key FROM long_forms WHERE id::text = ANY(%s) AND file_key IS NOT NULL",
                    (sorted(plan["long_forms"]),))
        keys += [("long-form render", r[0]) for r in cur.fetchall()]
    if plan.get("streams"):
        cur.execute("SELECT storage_prefix FROM streams WHERE id::text = ANY(%s) AND storage_prefix IS NOT NULL",
                    (sorted(plan["streams"]),))
        keys += [("stream prefix (fixture user)", r[0]) for r in cur.fetchall()]
    return keys


def print_plan(cur, plan, seeds_report, cascaded, nulled, blockers, order, counts, show_ids: bool) -> None:
    print("\nSeed predicates (positive provenance only)")
    for table, label, provenance, n in seeds_report:
        print(f"  {table:<20} {n:>4}  {label}  [{provenance}]")
    print("\nWOULD DELETE, in FK-safe order (children first)")
    print(f"  {'table':<24}{'total':>7}{'delete':>8}{'keep':>7}  how")
    seeded = {s[0] for s in seeds_report}
    for table in order:
        n = len(plan[table])
        how = "seed" if table in seeded and table not in cascaded else (
            "seed + cascade" if table in seeded else "ON DELETE CASCADE child")
        print(f"  {table:<24}{counts.get(table, 0):>7}{n:>8}{counts.get(table, 0) - n:>7}  {how}")
    print(f"  {'TOTAL ROWS':<24}{'':>7}{sum(len(v) for v in plan.values()):>8}")
    if nulled:
        print("\nReferences from KEPT rows that the database will SET NULL")
        for child, col, parent, n in nulled:
            print(f"  {child}.{col} -> {parent}: {n} row(s)")
    if blockers:
        print("\nBLOCKERS: kept rows hold NO ACTION references to planned rows")
        for child, col, parent, n in blockers:
            print(f"  {child}.{col} -> {parent}: {n} row(s)")
    users = classify_users(cur)
    print(f"\nusers: total {users['total']}, confirmed test {users['confirmed_test']}, "
          f"ambiguous {users['ambiguous']}, protected {users['protected']}")
    if show_ids:
        print("\nPlanned ids (first 8 chars; no names or addresses)")
        for table in order:
            ids = sorted(i[:8] if "(" not in i else "ctid" for i in plan[table])
            print(f"  {table}: {' '.join(ids[:40])}{' …' if len(ids) > 40 else ''}")


def orphan_count(cur, fks) -> int:
    total = 0
    for child, col, parent, pcol, _action in fks:
        cur.execute(f'SELECT count(*) FROM "{child}" c WHERE c."{col}" IS NOT NULL '
                    f'AND NOT EXISTS (SELECT 1 FROM "{parent}" p WHERE p."{pcol}" = c."{col}")')
        n = cur.fetchone()[0]
        if n:
            print(f"  ORPHANS {child}.{col} -> {parent}.{pcol}: {n}")
        total += n
    return total


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="default: report only, read-only transaction")
    mode.add_argument("--execute", action="store_true", help="delete (needs --confirm-database and --backup)")
    mode.add_argument("--backup-only", action="store_true", help=f"write a verified dump to {BACKUP_DIR} and exit")
    ap.add_argument("--confirm-database", metavar="HOST", help="must equal the actual database host")
    ap.add_argument("--backup", metavar="PATH", help="existing verified pg_dump custom-format backup")
    ap.add_argument("--max-backup-age-hours", type=float, default=24.0)
    ap.add_argument("--show-ids", action="store_true", help="print the planned row ids (8-char prefixes)")
    ap.add_argument("--list-storage", action="store_true", help="list test media object keys (never deleted here)")
    ap.add_argument("--include-sprint-check", action="store_true",
                    help="also plan the product-reset journey channel "
                         f"{SPRINT_CHECK['sc_name']!r} ({SPRINT_CHECK['sc_id'][:8]}…, owner {SPRINT_CHECK['sc_owner']}) "
                         "with its interests, channel-created topics, runs, jobs, evidence, gaps and demand signals")
    args = ap.parse_args()

    refuse_production()
    url = database_url()
    host = urllib.parse.urlparse(url).hostname or ""
    print(f"database host: {host}")

    if args.backup_only:
        backup(url)
        return 0

    if args.execute:
        if not args.confirm_database or args.confirm_database.strip() != host:
            sys.exit("REFUSED: --confirm-database must equal the database host printed above.")
        if not args.backup:
            sys.exit("REFUSED: --execute needs --backup <path> of a verified backup (run --backup-only).")
        info = verify_backup(pathlib.Path(args.backup).expanduser(), args.max_backup_age_hours)
        print(f"backup verified: {info['path']} ({info['bytes']} bytes, "
              f"{info['table_data_entries']} TABLE DATA entries, {info['age_hours']} h old)")

    import psycopg

    with psycopg.connect(url, autocommit=False) as conn:
        cur = conn.cursor()
        if args.execute:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        else:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        seeds, seed_params, protected_tables, row_checks = scope(args.include_sprint_check)
        if args.include_sprint_check:
            print(f"scope: default + sprint-check channel {SPRINT_CHECK['sc_id'][:8]}… "
                  f"{SPRINT_CHECK['sc_name']!r} (owner {SPRINT_CHECK['sc_owner']})")
        else:
            print("scope: default (fixture data only)")
        before = table_counts(cur)
        plan, seeds_report, cascaded, nulled, blockers, fks, id_tables = build_plan(cur, seeds, seed_params)
        order = deletion_order(plan, fks)
        mode_name = "EXECUTE" if args.execute else "DRY RUN (nothing is changed)"
        print(f"mode: {mode_name}")
        print_plan(cur, plan, seeds_report, cascaded, nulled, blockers, order, before, args.show_ids)

        for table in protected_tables:
            if plan.get(table):
                conn.rollback()
                sys.exit(f"REFUSED: plan touches protected table {table} ({len(plan[table])} rows).")
        if args.include_sprint_check and not plan.get("creator_channels"):
            print("\nNOTE: the sprint-check channel did not match (already gone, renamed, re-owned, "
                  "or it now owns an idea/project); nothing extra is planned.")
        protected_rows = {}
        for label, sql in row_checks:
            cur.execute(sql, seed_params)
            protected_rows[label] = cur.fetchone()[0]
        if args.include_sprint_check:
            print("\nRows outside the scope that must be unchanged after execute")
            for label, n in protected_rows.items():
                print(f"  {n:>6}  {label}")

        if args.list_storage:
            print("\nTest media object keys (listed only; originals are never included)")
            for kind, key in storage_keys(cur, plan):
                print(f"  {kind}: {key}")

        if not args.execute:
            conn.rollback()
            print("\nDry run complete. No rows were changed.")
            return 1 if blockers else 0

        if blockers:
            conn.rollback()
            sys.exit("REFUSED: blockers present; nothing deleted.")

        deleted = {}
        for table in order:
            ids = sorted(plan[table])
            key = "id::text" if id_tables.get(table, has_id(cur, table)) else "ctid::text"
            cur.execute(f'DELETE FROM "{table}" WHERE {key} = ANY(%s)', (ids,))
            deleted[table] = cur.rowcount

        problems = []
        after = table_counts(cur)
        for table, n_before in before.items():
            expected = len(plan.get(table, ()))
            if n_before - after[table] != expected:
                problems.append(f"{table}: expected -{expected}, got -{n_before - after[table]}")
        for table in protected_tables:
            if before.get(table) != after.get(table):
                problems.append(f"protected table {table} changed")
        for label, sql in row_checks:
            cur.execute(sql, seed_params)
            if cur.fetchone()[0] != protected_rows[label]:
                problems.append(f"protected rows changed: {label}")
        if orphan_count(cur, fks):
            problems.append("orphaned foreign-key references found")
        if problems:
            conn.rollback()
            print("\nROLLED BACK. Nothing was deleted:")
            for p in problems:
                print(f"  - {p}")
            return 2
        conn.commit()
        print("\nCOMMITTED. Deleted rows:")
        for table in order:
            print(f"  {table:<24}{deleted[table]:>6}")
        print("FK integrity: 0 orphaned references. Protected tables and rows unchanged.")
        print("Storage objects were not touched; review them with --dry-run --list-storage on the backup data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
