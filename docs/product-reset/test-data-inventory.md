# Product reset — test-data inventory (read-only)

Captured 2026-12-01 22:25–22:50 UTC against the dev stack (`APP_ENV=development`,
managed Neon database, host `ep-lingering-union-bejkdv8o.c-9.us-east-2.aws.neon.tech`,
PostgreSQL 16.16). **Nothing was deleted or updated.** Every query ran in a
read-only transaction. Accounts are referred to by id prefix only.

Classes: **CONFIRMED_TEST** = positive provenance (a value a fixture in this repo
creates) and owns nothing real. **AMBIGUOUS** = kept, needs an owner decision.
**PROTECTED** = never deleted.

## 1. Dry-run table

`.venv/bin/python scripts/cleanup_test_data.py --dry-run` — 197 rows in 24 tables.

| Entity | Total | Confirmed test | Ambiguous | Protected | Predicate for CONFIRMED_TEST (source) |
|---|---:|---:|---:|---:|---|
| users | 26 | 16 | 5 | 5 | email in the fixture list `@example.com`, or `<name>-<ts/hex8>@example.com`, or `google_subject` in `dev:alice/bob/metric/research-creator/projects-creator` or `^dev:empty\d{9,}$` (tests/acceptance helpers, r4, sprint2, web_pages, redesign) **and** not admin, no profile/channel, no device, no job, no non-fixture recording |
| invites | 4 | 4 | 0 | 0 | issued to a fixture address (`helpers.make_invite`) |
| creator_profiles | 3 | 0 | 1 | 2 | none; never selected |
| creator_channels | 5 | 0 | 5 | 0 | none; all five are `manual`, unverified, never auto-deleted |
| topics | 8 | 1 | 7 | 0 | `slug='qzx-wyvern-ledger-2026'` (zero-evidence probe, docs/m2-status-report.md) |
| video_ideas (+18 versions) | 17 | 0 | 17 | 0 | none; all belong to the three owner channels |
| research_runs | 89 | 10 | 79 | 0 | runs of the 3 fixture games (8) + runs of the synthetic topic (2) |
| research_gaps / evidence_items / demand_signals | 481 / 572 / 134 | 0 | all | 0 | none (the synthetic topic has zero of each) |
| games | 5 | 3 | 2 | 0 | `research-test-<ts>`/`Research Test Game`, `research-filter-<ts>`/`Filter Test Game`, `flow-<ts>`/`Flow Game` (test_games_research.py, screenshots/flow.py) |
| missions (+10 mission_sources) | 32 | 6 | 26 | 0 | `game_id` in the fixture games |
| studio_recordings (+2 studio_candidates) | 15 | 10 | 3 | 2 | `filename in (standin.mp4, standin_speech_45s.mp4) and duration = 45` (tests/fixtures via helpers) |
| projects (+3 pipeline_runs, 9 pipeline_candidates) | 19 | 14 | 3 | 2 | project of a stand-in recording, or name in `Friday stream/Attach me/First/Second` with no recording (test_projects.py) |
| clips | 76 | 6 | 15 | 55 | cut from a stand-in recording (5) or submitted on a fixture user's assignment (1) |
| long_forms | 2 | 1 | 1 | 0 | `title='Flow session', intro='Flow', outro='Clipdesk'` (screenshots/flow.py) |
| streams (+2 marks) | 23 | 2 | 21 | 0 | owned by a confirmed test user (cascade) |
| assignments (+1 attempt) | 26 | 8 | 18 | 0 | owned by a confirmed test user (cascade) |
| jobs | 102 | 14 | 88 | 0 | payload `project_id/recording_id/clip_id/topic_id/run_id` points at a row above |
| worker_devices (+2 worker_tokens) | 4 | 2 | 1 | 1 | `name in (isolation-test, revoke-test)` and zero jobs |
| sessions | 227 | 42 | 115 | 70 | owned by a confirmed test user (cascade) |
| tour_progress | 13 | 10 | 3 | 0 | owned by a confirmed test user (cascade) |
| ai_usage | 214 | 19 | 195 | 0 | `user_id` is a confirmed test user |
| integration_keys, global_settings, platform_rules (+versions, evaluations), schema_migrations, audit_log, login_attempts, provider_usage, engine_events | 5 / 3 / 10 / 54 / 763 / 84 / 8 / 904 | 0 | 0 | all | hard-protected in the tool; a plan that touches them is refused |

### Accounts (ids only)

- **PROTECTED (5)** — `aad5b1e5` is the working owner/admin by provenance: owns the
  real paired device `Mac Studio (local)`, three of the five channels, all 17 ideas,
  61 successful password logins, last login today. Its address is on `example.com`
  but is **not** one any fixture creates, so the domain alone must never be used as
  a test predicate. `216fb03a`, `60eae842`, `0cfa4dcf` (admins) and `88dc972a`
  (creator) are password accounts on a non-fixture domain; `60eae842` owns the
  `breakthroughPulse` channel.
- **AMBIGUOUS (5)** — `2f8c715f`: earliest account, admin, address equals the
  `make_admin()` fixture default, but it owns both 2 h 21 min `last gta stream`
  originals and 55 clips cut from them. `f8497ad5`: `dev:admin`, the shared dev
  sign-in used by every capture script (20 streams, 17 assignments; recreated on
  the next dev sign-in). `3d616481`, `6ab37ff4` (dev-auth admins; `6ab37ff4` owns
  the `AI Tools Daily` channel) and `149629ed` (dev-auth creator with one queued
  job): dev-auth accounts whose names no fixture creates.
- **CONFIRMED_TEST (16)** — `fc899abb 35591c14 d6c48fdb f198375e 29cbc73e 4ec25ba4
  17661cf5 4567ef20 6de370c7 68765164 08fddbb3 d41f4c33 ec090a42 1e17db1c b530099e
  e57ac051`. None has an audit-log entry, a channel, a device or a job.

### Other ambiguous items for the owner

- Channels: `Pindi Coding Club`, `Retro Arcade Gaming`, `Pindi Kitchen (Urdu/English)`
  (owner account), `breakthroughPulse` (second-domain admin), `AI Tools Daily`
  (dev-auth admin; 0 ideas, 1 run). All `manual`, none verified.
- Device `remote-test` (`0ed71d98`): named like a fixture but it is the device
  doing the work — heartbeat at 22:31 UTC today and 11 completed inference jobs.
  Deleting it would stop remote inference. `Mac Studio (local)` last seen 19:20.
- Games `gta-6` (disabled, 6 runs) and `grand-theft-auto-iv` (**enabled**, 15 runs,
  16 missions) plus the ten `m_1001…m_1010` pool missions: legacy gaming content.
- Three `gameplay_4min.mp4` recordings: repo fixture media, but two were ingested
  from drive `TestSSD` by the owner account as sprint-04 live evidence and have a
  rendered clip and an attempt.
- One queued `TEXT_INFERENCE` job with the nil user id; long-form `hi`.

## 2. FK map and deletion order

86 foreign keys read from `pg_constraint`. `users` is the root: 17 cascades, 15
SET NULL, 2 NO ACTION. Notable non-cascading edges: `clips.assignment_id`, `projects.game_id/
recording_id/stream_id`, `missions.game_id`, `research_runs.topic_id`,
`video_ideas.topic_id/run_id`, `topics.channel_id`, `ai_usage.user_id` are SET NULL
(so those children are selected explicitly, not left orphaned);
`assignments.mission_id`, `daily_sets.daily_mission_id`,
`video_ideas.assignee_id/assigned_by` are NO ACTION (a reference from a kept row
aborts the plan). `jobs` has no FKs; it is matched by payload ids.

Order used (children first, computed from the live catalog):
`ai_usage → attempts → invites → jobs → long_forms → marks → mission_sources →
pipeline_candidates → research_runs → sessions → studio_candidates → tour_progress
→ worker_tokens → clips → pipeline_runs → topics → worker_devices → assignments →
projects → missions → streams → studio_recordings → games → users`.

The dry run found no SET NULL side effects on kept rows and no blockers.

## 3. Tool and backup

`scripts/cleanup_test_data.py`: `--dry-run` (default, read-only transaction),
`--backup-only`, `--execute --confirm-database <host> --backup <path>`. Execute
runs plan and deletes in one repeatable-read transaction and commits only if every
table's row delta equals the plan, there are zero orphaned FK references, and the
protected tables/rows are unchanged; otherwise it rolls back. It refuses on
`APP_ENV=production`, a wrong host, or a backup that is missing, group/world
readable, inside the repo, older than 24 h, or fails `pg_restore --list`. The
connection string is taken from the environment or the api container by reference;
only the host is printed. Refusal paths were exercised; **execute was not run.**

Backup taken with `--backup-only` (pg_dump 17 client, custom format):

- `~/.clipdesk/backups/clipdesk-ep-lingering-union-bejkdv8o-20261201T223718Z.dump`
- 895,544 bytes, mode `600`, directory mode `700`, outside the repo
- `pg_restore --list`: 372 TOC entries, 70 `TABLE DATA` entries; sha256 prefix `f915886d5eb8e567`

`make backup` (scripts/backup.sh) also works but writes a plain gzip SQL file into
`backups/` inside the repo with default permissions, and passes the URL on the
pg_dump command line; the tool's mode is the safer one for this purpose.

Storage: the tool never deletes objects. `--dry-run --list-storage` lists 18 test
keys (10 stand-in recordings, 5 clip renders, 1 long-form, 2 stream prefixes). The
current `storage-data` volume holds only 6 files (67 MB), so most of those keys no
longer exist. Originals are never listed.

## 4. Auto-seeding audit (what runs at API boot)

`api/app/main.py` lifespan, in order:

1. `db.migrate()` — schema only. The only data a migration inserts is the
   `pipeline_lane` singleton row.
2. `research.recover_interrupted()` and `intelligence.recover_interrupted()` —
   re-mark interrupted runs; no new rows.
3. `platform_rules.seed()` — 10 curated rules, idempotent (reference config).
4. `storage.ensure_bucket()`.
5. `retention.sweep()` — **deletes storage objects** under `recordings/…` once all
   their clips are `ready` and older than `recording_retention_days` (default 7),
   plus old voice-over previews and their rows. It runs on every boot. `projects/…`
   keys (where the `last gta stream` originals live) are not matched.
6. When `RESEARCH_ENABLED` (default true): `research.start_scheduler()` — a thread
   that every 5 minutes calls `daily_research()` (one run per **enabled game** per
   day, creating missions) and `intelligence.daily_topic_research()` (one run per
   **enabled topic** per day for every profile with `daily_research_enabled`); and
   `research_worker.start()` (job runner + reaper).

No demo users, channels, topics, games, ideas or clips are seeded at boot, by a
migration, by the worker, by the Makefile or by docker-compose. `create_admin` is
interactive only (`make create-admin`). Content does regenerate by itself, though:
the scheduler is why all 8 topics (including the synthetic one) got a channel-less
`daily` run on 12-01 and why `grand-theft-auto-iv` keeps producing missions. After
a cleanup, leftover enabled games/topics will keep generating rows.

Other paths that create test-looking data, none automatic: `POST /auth/dev/sign-in`
(any display name becomes an account while `DEV_AUTH_ENABLED=true`; `web/Dockerfile`
defaults `NEXT_PUBLIC_DEV_AUTH=1`), `POST /admin/questions` fallback (`m_10xx`
missions), `games.SAMPLE_GAMES` and `research_sample.json` (used only when no source
key is configured), `NEXT_PUBLIC_API_MOCK=1` (`make screens`), the acceptance suite
(isolated test database by default; helpers refuse writes to Neon), and
`scripts/run_owner_video.py`, `run_pipeline_demo.py`, `tests/screenshots/flow.py`.

## 5. Legacy gaming audit

| Surface | Retire from navigation? | Still depended on |
|---|---|---|
| Web `/today`, `/missions/[id]`, `/m/[slug]`, `/leaderboard`, `/live`, `/remote`, `/results`, `/history`, `/creators/[id]` | Yes | Only by the gamer flow itself |
| Web `/admin/games`, `/admin/games/[id]`, `/admin/pool`, `/admin/ideas` (game ideas) | Yes | Nothing in the channel flow |
| Web `/admin/studio`, `/admin/projects`, `/clips`, `/clips/[id]`, `/export/[id]`, `/admin/long-form`, `/admin/calendar` | No — this is the reusable media pipeline (Production) | — |
| API `games.py` (`/games`, `/admin/games*`), `missions.py` (`/today`, `/assignments*`, `/admin/pool*`, `/admin/questions`, `/missions/*`), `community.py` (`/m/{slug}`, leaderboard, `/creators/{id}`), `research.py` game research | Hide the UI; **keep the routers** | See below |
| Tables `games`, `daily_sets`, `attempts`, `mission_sources`, `templates`, `channels` (legacy, 0 rows) | Safe to stop surfacing | `projects.game_id` and `missions.game_id` are nullable SET NULL; `research_runs.game_id` is CASCADE |
| Tables `missions`, `assignments`, `marks`, `streams` | **Not safe to remove** | Media pipeline |

Hard couplings found in code:

- `api/app/studio.py:321` — creating clips from a Studio recording picks the oldest
  `unverified` mission when none is given and returns 422 `no mission available`
  if there is none. Studio clips are stored as mission assignments.
- `api/app/clips.py` — every upload creates `assignments` + `marks` + `clips`
  (line 221 on); creators see clips only through `JOIN assignments`; titles and
  export text join `missions`.
- `api/app/dashboard.py:587,650` — the new dashboard joins `assignments` for
  recording/clip activity.
- `projects` carries `game_id` but nothing requires it (all 19 rows are NULL).
- `daily_research()` iterates enabled games on every scheduler tick.

So games can leave navigation today; missions/assignments must stay as plumbing
until Studio and clips no longer require a mission. Emptying the mission pool of
`unverified` rows would break Studio clip creation.

## 6. Regression baseline

`.venv/bin/python -m pytest tests/unit -q`, 2026-12-01 22:29:36–22:30:20 UTC, while
other agents were editing: **343 passed, 1 failed, 1 skipped** (42.9 s).

Failure: `tests/unit/test_no_mock.py::test_mock_is_not_imported_by_pages` —
`web/lib/channel-api.ts` imports the mock outside the sanctioned gate (a file being
written by another agent in this sprint). Acceptance tests were not run.

## 7. Screenshots

`scripts/capture_product_reset.py --out <dir> [--before] [routes…]` signs in with
the existing dev sign-in button and writes `<route>.png` + `manifest.json`.
BEFORE set (old build, 1440 px, sidebar visible) is in
`docs/screens/product-reset/before/`: `dashboard`, `create`, `admin`, `channels`,
`channels-new`, `admin-games`, `admin-topics`. The dev admin has no channels, so
`/channels` shows the empty state; the five channels belong to other accounts.

AFTER: `.venv/bin/python scripts/capture_product_reset.py --out docs/screens/product-reset/after`
(defaults to `/ /channels /channels/new /research /production /settings /create
/admin /admin/games /admin/topics`; add `--settle-ms 25000` for `/admin`).

## 8. Command to execute (owner approval required)

```
.venv/bin/python scripts/cleanup_test_data.py --execute \
  --confirm-database ep-lingering-union-bejkdv8o.c-9.us-east-2.aws.neon.tech \
  --backup ~/.clipdesk/backups/clipdesk-ep-lingering-union-bejkdv8o-20261201T223718Z.dump
```

The backup must be under 24 h old at that point; otherwise run `--backup-only`
first and pass the new path. Re-run `--dry-run` immediately before, because the
scheduler and other agents keep adding rows.
