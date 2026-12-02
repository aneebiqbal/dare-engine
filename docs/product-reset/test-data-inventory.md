# Product reset — test-data inventory (read-only)

> Revalidated in Phase 2 on 2026-12-02: see **section 8** for the current
> numbers, provenance verdicts and the recommended scope. Sections 1–3 are the
> Phase 1 snapshot.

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

## 8. Phase 2 revalidation (2026-12-02 09:30–10:00 UTC, read-only)

Same database (`ep-lingering-union-bejkdv8o.c-9.us-east-2.aws.neon.tech`,
PostgreSQL 16.16, `APP_ENV=development`, migrations through `0057`, 72 tables,
90 foreign keys). **Nothing was deleted or updated; `--execute` was not run.**
Sections 1–3 above are the Phase 1 snapshot and are kept for comparison.

### 8.1 Default scope: 197 → 199 rows, still 24 tables

| Table | Phase 1 delete | Now delete | Total now | Why it moved |
|---|---:|---:|---:|---|
| research_runs | 10 | 11 | 103 | the scheduler re-ran the synthetic `qzx-wyvern-ledger-2026` topic on 12-02 09:02 |
| jobs | 14 | 15 | 121 | the queue row of that run |
| every other planned table | unchanged | unchanged | — | users 16, invites 4, games 3, missions 6, mission_sources 10, studio_recordings 10, studio_candidates 2, projects 14, pipeline_runs 3, pipeline_candidates 9, clips 6, long_forms 1, streams 2, marks 2, assignments 8, attempts 1, worker_devices 2, worker_tokens 2, sessions 42, tour_progress 10, ai_usage 19, topics 1 |

Kept-row totals grew meanwhile (scheduler + the Phase 1 journey): research_runs
89 → 103, jobs 102 → 121, topics 8 → 10, evidence_items 572 → 648,
demand_signals 134 → 176, research_gaps 481 → 581, creator_channels 5 → 6,
creator_profiles 3 → 4, ai_usage 214 → 226, sessions 227 → 232. Users are
unchanged: 26 total, 16 confirmed test, 5 ambiguous, 5 protected. No blockers and
no SET NULL side effects on kept rows.

### 8.2 New explicit scope: `--include-sprint-check` (+89 rows, 288 rows in 30 tables)

Positively matches the channel `scripts/journey_product_reset.py` created
(`docs/screens/product-reset/after/journey-report.json` records the id): id
`71cd5fb5-f5b1-49e6-9453-e50a03aebeeb` **and** name `Money Explained (sprint check)`
**and** owner `dev:admin`, manual, unverified, with no idea, production project or
OAuth state. Its topics must be disabled, carry the `-ch71cd5fb5` slug suffix, be
linked from its interests, be attributed to it by `audit_log topic.create`
(`meta.source = channel_interest`, `meta.channel_id` = this id) and be used by no
other channel, run or idea.

| Table | Delete | Keep | How |
|---|---:|---:|---|
| creator_channels | 1 | 5 | seed (id + name + owner) |
| channel_interests | 2 | 0 | seed / cascade |
| creator_channel_versions | 2 | 8 | cascade |
| topics | 2 (+1 QZX) | 7 | seed (`personal-budgeting-ch71cd5fb5`, `who-controls-the-worldwide-money-ch71cd5fb5`) |
| research_runs | 4 (+11) | 88 | seed by `channel_id` |
| jobs | 4 (+15) | 102 | `research_runs.job_id` |
| research_gaps | 22 | 559 | cascade from runs |
| evidence_items | 21 | 627 | cascade from topics |
| demand_signals | 31 | 145 | seed by `channel_id` |

With this flag the five tables it needs (`creator_channels`,
`creator_channel_versions`, `channel_members`, `evidence_items`,
`demand_signals`) leave the hard-protected list and are guarded by scoped row
checks instead: the 5 other channels, their 8 versions, 627 other evidence rows,
145 other demand signals, 7 other topics, 88 other runs, all 17 ideas and all 4
creator profiles must be unchanged after execute or the transaction rolls back.
Not removed: the (now empty) creator profile `1d77c247` of the dev admin and the
audit-log rows that mention the channel (the audit log is never edited).

FK order with the new tables (computed from the live catalog): `… channel_interests
→ creator_channel_versions → demand_signals → evidence_items → … research_gaps →
… research_runs → … topics → … creator_channels → games → users`.
`channel_interests.topic_id` and `topics.channel_id` are SET NULL;
`idea_seen.idea_id` is CASCADE (no idea is planned, so it is untouched);
`onboarding_drafts` does not exist in this database (migration `0061` is not
applied here).

A null-unsafe protected-row check was also fixed: "accounts outside the fixture
predicates" used `NOT (…)`, which is NULL for accounts without an email and
therefore counted 0; it now uses `IS NOT TRUE` and counts 9.

### 8.3 Provenance of the channels and the 17 ideas

Account ownership was not used as evidence either way. Timestamps are UTC.

| Item | Verdict | Evidence |
|---|---|---|
| `Pindi Coding Club` `3a8cfd3c` (7 ideas, 10 runs) | **CONFIRMED_TEST** | `docs/m1-status-report.md` §5 "Real channel creation evidence" lists this exact id as created "via API (backend check)". `channel.attach` 11-30 20:52:30, 26 min after its account was created (20:26:27) and 23 s after that session opened; a research run was recorded 16 s later (20:52:46). |
| `Retro Arcade Gaming` `ccba4260` (8 ideas, 3 runs) | **CONFIRMED_TEST** | Same report, same table: this exact id, created "via browser `/channels/new`" as the sprint's Channel B. `channel.attach` 11-30 20:54:51, 2 min 21 s after the first, in the same session. |
| `Pindi Kitchen (Urdu/English)` `c7fa3a5b` (2 ideas, 1 run) | **CONFIRMED_TEST** | `docs/m2-status-report.md` §4 and §11: "Dataset edition `acb6a2e5…` — Pindi Kitchen (planned, Urdu/English, no OAuth, no subscribers)". `channel.attach` 11-30 23:23:53; the same actor created the synthetic `QZX wyvern ledger 2026` probe topic 3 min 35 s later (23:27:28). The name is the placeholder example in `web/components/channels.tsx`. |
| `AI Tools Daily` `9b13ded8` (0 ideas, 1 run) | **CONFIRMED_TEST** | Owner is a dev-auth-only identity (`dev:recon-admin`, no password, no email) with exactly one session ever. Its first write (`topic.create`) is 7 s after the account was created (11-30 19:16:22 → 19:16:29), the channel followed at 19:36:43, and the account never signed in again. The name appears in no script, test or fixture, so this rests on the dev-auth path and the timing, not on a named fixture. |
| `breakthroughPulse` `9d926e14` (0 ideas, 1 run) | **REAL** (keep) | No test provenance found: the name is nowhere in the repo; the owner is a password account on a real, non-fixture domain created 12-01 15:08 that saved and tested integration keys (19:25), attached the channel by hand (20:33), saved its profile (21:41) and turned on daily research. |
| `Money Explained (sprint check)` `71cd5fb5` | **CONFIRMED_TEST** | §8.2. |
| Ideas `d172311b`, `a3345128` (run `fa14aa1f`) | **CONFIRMED_TEST** | Listed by id in `docs/m1-status-report.md` §6 "Channel A"; `d172311b` is the one approved there ("approved (v1, claim acknowledged)", `idea.update` 11-30 21:34:00). |
| Ideas `aa569088`, `b17d1845`, `dc471a17` (run `5c5cc85e`) | **CONFIRMED_TEST** | Listed by id in the same report, §6 "Channel B". |
| Ideas `3b7ade52`, `3876bfc6` (run `719f7f67`) | **CONFIRMED_TEST** | "Journey A" in `docs/m2-status-report.md` §11 and `docs/super-sprint-03-report.md`; `3876bfc6` is the "Journey E" deepen target (v2, `research.deepen` 12-01 00:24:03). |
| Ideas `de75e87e`, `0da39eac`, `d15925e7`, `5e34cf91`, `5b290800` (run `e19867ea`) | **CONFIRMED_TEST** | "Journey B — Retro: 5 ideas" in the same reports and `benchmarks/opportunity_eval/journey_b.json`. |
| Ideas `a305438b`, `13624fe1` (run `acb6a2e5`) | **CONFIRMED_TEST** | "Dataset edition `acb6a2e5…` — Pindi Kitchen … 2 VIABLE Pakistani-cooking ideas". |
| Ideas `9c9eddf3`, `ac209084`, `35467923` (run `b3369d62`, 11-30 22:40) | **AMBIGUOUS**, leaning test | The run is not named in any report. It sits on `Pindi Coding Club`, on the same topic, between the documented cancel checks (22:11) and Journey A (22:57), and two of its three titles are regenerated verbatim by Journey A. They cannot outlive their channel in any useful way. |

All 17 ideas came from six runs on 11-30/12-01; five of the six are named as
sprint verification or certification runs in the status reports. None was
created after 12-01 00:39, none has a production record, recording or
publication, and only two have any audit entry (the approval and the deepen that
the reports describe). Sessions store no user agent, so that signal is not
available.

Caveat for the owner: "confirmed test" here means *created by sprint
verification journeys, with ids written into the sprint reports*. The reports
call the same rows "real" in the sense of "not mocked". If any of the three
`Pindi…`/`Retro…` channels is a channel you intend to run, keep it; the tool
cannot know intent.

### 8.4 Recommended deletion scope and what remains

1. **Recommended now (implemented):** default scope + `--include-sprint-check` —
   288 rows in 30 tables.
2. **Recommended next, on the owner's word (not implemented, deliberately):** the
   four CONFIRMED_TEST journey channels (`Pindi Coding Club`, `Retro Arcade
   Gaming`, `Pindi Kitchen (Urdu/English)`, `AI Tools Daily`) with their 17 ideas
   (18 versions, 1 deepen run), runs, demand signals, and the six topics created
   for them (`python-programming-for-beginners`, `retro-arcade-and-classic-games`,
   `pakistani-home-cooking`, `artificial-intelligence`, `ai-coding-tools`,
   `channel-9b13ded8`) with their evidence. This removes every idea the product
   currently shows and three channels from the owner's working account, so it
   needs an explicit yes and its own flagged scope with the same id + name +
   owner matching; it is not folded into the existing flags.
3. **Keep:** `breakthroughPulse` and its account; topic `divinci-resolve`; the
   owner account `aad5b1e5`, its device `Mac Studio (local)` and `remote-test`;
   all admins; the two `last gta stream` originals and their 55 clips; games
   `gta-6` / `grand-theft-auto-iv` and the mission pool (Studio still needs a
   mission); the five ambiguous accounts of section 1.

After step 1 the database still holds 10 users, 5 channels, 17 ideas, 7 topics,
88 research runs, 627 evidence rows, 145 demand signals and 102 jobs. After
step 2 it would hold 1 channel, 0 ideas and 1 topic.

### 8.5 The old deployment that still writes to this database

An unidentified older deployment is attached to this database (jobs were claimed
by worker id `research-0`, which exists only in old commits). What that means for
deleting rows now:

- **The delete itself is safe, the result is not durable.** Execute is one
  repeatable-read transaction that re-plans inside the transaction and rolls
  back on any mismatch, so a concurrent write causes a rollback or a clean
  commit, never a half-delete. But the old deployment can put rows back
  afterwards.
- **What it can recreate:** scheduler runs for every topic that is still enabled
  (so delete the QZX topic rather than only its runs — once the topic row is
  gone neither scheduler can re-run it; until then it gains one run a day, which
  is why the plan grew from 10 to 11 runs); `research_runs`/`jobs`/evidence for
  any kept topic; fixture accounts if anyone runs a dev sign-in or a test suite
  against it. It cannot recreate the sprint-check channel or its topics (those
  topics are disabled and nothing schedules them).
- **In-flight hazard:** a run of the old worker that is mid-flight on a topic
  being deleted will fail its next insert on the foreign key (harmless, but it
  leaves a failed run), or, if it commits first, makes the tool's row-delta
  check fail and roll back. Avoid 09:00–09:20 UTC (the daily window).
- **Recommendation:** do not execute until the old deployment is identified and
  stopped, or cut off by rotating the database credential. If the cleanup must
  happen before that, first apply the two data changes in 8.6, run a fresh
  `--dry-run`, execute in a quiet window, and expect to dry-run again the next
  day to see what came back.

### 8.6 Recurring scheduler runs: exact cause

`intelligence.daily_topic_research()` starts one run per enabled topic for every
profile with `daily_research_enabled = true`, once the profile's local hour has
passed. Rows responsible:

- **One profile:** `a3ae1de1-4dbb-4d81-ba74-28dae799e3a9` (user `60eae842`, hour 9,
  UTC), switched on by `profile.save` on 12-01 21:41:23. The other three
  profiles have it off.
- **Eight enabled topics:** `channel-9b13ded8`, `ai-coding-tools`,
  `artificial-intelligence`, `pakistani-home-cooking`,
  `python-programming-for-beginners`, `qzx-wyvern-ledger-2026`,
  `retro-arcade-and-classic-games`, `divinci-resolve`.

Result: a first batch at 21:42–21:56 on 12-01 (right after it was enabled) and 9
runs over all 8 topics at 09:01–09:17 on 12-02, then every day, all channel-less. One enabled game
(`grand-theft-auto-iv`) adds one game run a day through `research.daily_research()`.

One-line stop (data, reversible; needs the owner's approval because it changes a
real user's setting):

```sql
UPDATE creator_profiles SET daily_research_enabled = false
 WHERE id = 'a3ae1de1-4dbb-4d81-ba74-28dae799e3a9';
```

`RESEARCH_ENABLED=false` is not equivalent: it also stops the job runner and the
reaper in this stack, and it does nothing about the old deployment's own
scheduler. Only the data change stops both.

### 8.7 Backups

- Phase 1 backup still present: `~/.clipdesk/backups/clipdesk-ep-lingering-union-bejkdv8o-20261201T223718Z.dump`
  (895,544 bytes, mode 600). It was 11 h old at revalidation — inside the 24 h
  limit until 12-02 22:37 UTC, but it predates the sprint-check channel
  (created 22:52) and everything written since, so do not use it.
- **New backup** (`--backup-only`, 12-02 09:34:54 UTC, pg_dump 17.9, custom
  format): `~/.clipdesk/backups/clipdesk-ep-lingering-union-bejkdv8o-20261202T093454Z.dump`
  — 978,299 bytes, mode 600, outside the repo; `pg_restore --list` exit 0, 393
  TOC entries, 72 `TABLE DATA` entries including `users`, `creator_channels`,
  `video_ideas`, `channel_interests` and `idea_seen`; sha256 prefix
  `86b942590a50fe70`. Valid for `--execute` until 12-03 09:34 UTC.

## 9. Command to execute (owner approval required)

The running stack has since been pointed at the local `db` service, so the tool
would read that URL from the api container. Export the Neon direct URL by
reference first (never paste it); `--confirm-database` then refuses any other
host.

```
set -a; . ./.env; set +a      # must provide DATABASE_URL_DIRECT for the Neon host

# always: look again immediately before
.venv/bin/python scripts/cleanup_test_data.py --dry-run --include-sprint-check

# recommended scope (default + sprint check): 288 rows in 30 tables at revalidation
.venv/bin/python scripts/cleanup_test_data.py --execute --include-sprint-check \
  --confirm-database ep-lingering-union-bejkdv8o.c-9.us-east-2.aws.neon.tech \
  --backup ~/.clipdesk/backups/clipdesk-ep-lingering-union-bejkdv8o-20261202T093454Z.dump

# fixture data only (199 rows in 24 tables): the same command without --include-sprint-check
```

If the backup is more than 24 h old by then, run `--backup-only` first and pass
the new path. Row counts will differ from the tables above whenever the
scheduler or the old deployment has written in between; the dry run is the
source of truth.
