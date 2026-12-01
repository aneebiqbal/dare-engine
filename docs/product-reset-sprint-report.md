# Product reset sprint — report

Date: 2026-12-02 · Branch `main` · Start HEAD `9a8c3d7` · Final HEAD: the commit
that adds this file (see `git log`). **Nothing pushed, nothing deployed, no
database rows deleted.**

Status words: VERIFIED · IMPLEMENTED_NOT_VERIFIED · PARTIALLY_COMPLETED · BLOCKED · NOT_STARTED.

## 1. Verdict

The owner can now open Clipdesk and see, on one page, channels, what is
running, which local models exist, the newest ideas, recent work and blockers,
and can create a channel through a selectable wizard and start research in one
click. That part is VERIFIED in a real browser.

It is **not** yet a finished loop. Two things stopped a research run from
producing new ideas inside the timebox:

1. **A second, older API process is attached to the same Neon database and
   claims research jobs.** Jobs were alternately claimed by this build
   (`api-research-0`) and by a worker identity (`research-0`) that no longer
   exists in this source tree. The old process still queries Hacker News. Until
   the owner stops or upgrades that deployment, "Hacker News disabled" is true
   for this build and **not reliably true for the database**. BLOCKED on owner.
2. **The signed-in dev admin has no paired device**, and devices are per user,
   so its inference jobs sat at "waiting for your computer". The online device
   belongs to the owner's own account. Pairing a device for the dev account was
   refused by the permission system and was not worked around.

## 2. Parallel execution

Eight agents ran concurrently in one working tree with explicit file ownership
and a shared API contract, plus one browser-certification agent afterwards. No
worktrees were used (merge cost was judged higher than ownership discipline).

| Agent | Delivered | State |
| --- | --- | --- |
| 1 Principal | contract, router wiring, integration, rebuilds, session-lookup fix, legacy game scheduler retired, this report | VERIFIED |
| 2 Dashboard UI | `web/components/dashboard*.tsx`, `web/lib/dashboard-api.ts` | VERIFIED (browser) |
| 2b Navigation | five-item shell, `/research`, `/research/ideas/[id]`, `/production`, `/settings` hub, 17 redirects | VERIFIED (browser) |
| 3 Channels UI | wizard (`channel-wizard.tsx`), channel detail, interests, feed filters | VERIFIED (browser) |
| 4 Research | HN removal, source routing, `channel_research.py`, interests, Research more | PARTIALLY_COMPLETED (see §1.1, §7) |
| 5 Onboarding + verification | `onboarding.py`, channel resolve/refresh/freshness, migration 0055 | VERIFIED for resolve, categories, niches, questions, scenarios, persona; AI upgrade job and refresh IMPLEMENTED_NOT_VERIFIED |
| 6 Dashboard API | `dashboard.py` (`/dashboard`, `/dashboard/activity`, `/ideas/feed`, seen state), migration 0054 | VERIFIED |
| 7 Local runtime | heartbeat runtime report, `/dashboard/runtime`, connect steps, wake-on-reconnect, migration 0057 | VERIFIED for runtime report; resume nudge and `/fail` IMPLEMENTED_NOT_VERIFIED |
| 8 QA / data | before screenshots, inventory, dry-run tool, verified backup, seeding and gaming audits | VERIFIED (no deletion run) |

## 3. Screenshots

- Before: `docs/screens/product-reset/before/` (dashboard, create, admin, channels, games, topics).
- Journey: `docs/screens/product-reset/after/` (`01`–`07`, wizard steps `02a`–`02f`, live execution `03`, channel detail `04`, handle resolution `05a/05b`).
- Final build: `docs/screens/product-reset/after-final/`.

## 4. Navigation

Now exactly: Dashboard · Channels · Research · Production · Settings, for every role.

Removed from navigation (pages and backend kept): Today, Go Live, Remote, Clips,
History, Results, Overview, Research Lab, Opportunities, AI Advisor, Games, Pool,
Ideas, Studio, Projects, Calendar, Long-form, Models, Setup wizard, Setup status,
Users, Invites, Local workers. Advanced pages are reachable from Settings.

Redirects: `/create`, `/admin`, `/today`, `/admin/games`, `/admin/games/:id`,
`/missions/:id`, `/leaderboard` → `/`; `/director`, `/admin/pool`, `/live`,
`/remote`, `/history`, `/results` → `/production`; `/admin/topics`,
`/admin/ideas` → `/research`; `/create?idea=X` → `/research/ideas/X`.
Four were checked in the browser.

Gaming: user-facing "Gamer" renamed to "Creator"; Gaming remains a category
with ten niches; the game-based daily research trigger is now opt-in
(`LEGACY_GAME_RESEARCH=true`). No tables dropped: `studio.py` and `clips.py`
still depend on missions/assignments.

## 5. Channel creation, persona, strategy

VERIFIED in the browser (channel `71cd5fb5…`, "Money Explained (sprint check)",
dev admin account):

- Planned vs existing choice; Finance → 9 niches labelled "Curated starting
  points — not research"; 5 contextual chip questions incl. "Not sure";
  4 scenarios; persona review with "You selected / You wrote" tags; saved.
- Existing channel: `@YouTube` resolved to real metadata (canonical id, 46.8M
  subscribers, 1,748 videos) and was not attached; a nonexistent handle returned
  `not_found` and nothing was created.

Honest limits: niches and scenarios shown were the curated set. Personalised AI
versions are queued as local-worker jobs and never arrived (§1.2).
`CURRENT_OBSERVED_OPPORTUNITY` is never emitted because no evidence lookup backs
it. Interest suggestions are derived from the channel's own selections, not AI.

## 6. Research sources

| Source | State |
| --- | --- |
| YouTube Data API | available, used (10 records on one run) |
| GDELT news | available, **rate limited on every run this session** |
| Curated RSS by category (14 feeds added: finance, economics, science, health, business, education) | available; several missed the 25 s deadline |
| Creator reference channels | available |
| Hacker News | disabled in this build (see §1.1) |
| Reddit | unavailable — no working credentials |
| X, Instagram, TikTok, Google Trends | unavailable — not integrated |

## 7. Research runs and ideas

Real runs started from the UI and API on the sprint-check channel:

| Run | Interest | Outcome at close |
| --- | --- | --- |
| `193333c6` | Personal budgeting | partially_completed, 0 ideas; claimed by the old process, 4 Hacker News requests |
| `f16cc5d7` | Who controls the worldwide money? | running/parked at ideate, 10 YouTube records, waiting for a worker |
| `c6d25803` | Personal budgeting (Research more, feedback `too_generic`) | running at close |
| `fb951b23` | Who controls… (Research more) | running at close; claimed by the old process |

**No new idea or script was produced this sprint.** The 17 ideas on the
dashboard predate it. Research more creating a new run with stored feedback is
VERIFIED; duplicate suppression and `no_new_opportunities` are
IMPLEMENTED_NOT_VERIFIED. Known limits found: `quick` mode writes no scripts so
saves no ideas; the model sees only 6 evidence items.

## 8. Local worker and models

VERIFIED from the live `/dashboard/runtime`: device online, memory 26.5 of
38.7 GB, Ollama and FFmpeg found, MLX bridge not running; `qwen2.5-coder:14b`
and `qwen2.5vl:7b` AVAILABLE, three more INSTALLED, none loaded. Heartbeat is
20 s; offline after 75 s. No model execution was observed this sprint.

The online worker runs under the device named `remote-test`; "Mac Studio
(local)" has been offline since yesterday and needs re-pairing to return under
that name. `/admin/local-workers` is admin-only and lists only the signed-in
user's devices, which contradicts the dashboard panel for admins.

## 9. Performance (HTTP, localhost → API → Neon, one round trip ≈ 310 ms)

| Endpoint | Before | After |
| --- | --- | --- |
| Old `/creator/overview` cold | 6,784 ms | — |
| Old `/admin/overview` cold | 7,042 ms | — |
| `/dashboard` uncached p50 | 941 ms (first integration) | 653 ms |
| `/dashboard` within 3 s cache p50 | 921 ms | 315 ms |
| `/dashboard/activity` p50 | 1,254 ms | 635 ms |
| `/ideas/feed` p50 | 1,240 ms | 634 ms |

Samples of 8–12. The dashboard statement itself executes in about 3 ms; latency
is network round trips. The session lookup was three round trips on every
request and is now one, which helps every page. Cached dashboard meets the
300–500 ms target; uncached is about 650 ms. The idea detail page still takes
about 6 s (old endpoint, not optimised). Payload: 14.7 KB dashboard, 3.7 KB
activity poll, no script bodies.

## 10. Test data

Nothing was deleted. The target is the managed Neon database and deletion is
irreversible, so it needs the owner's explicit approval.

- Backup: `~/.clipdesk/backups/clipdesk-ep-lingering-union-bejkdv8o-20261201T223718Z.dump`, mode 600, 372 TOC entries. VERIFIED by `pg_restore --list`.
- Dry run: 197 rows in 24 tables (16 fixture users, 14 projects, 10 recordings, 10 runs, 14 jobs, 6 clips, 3 games, 2 devices, the `QZX` topic, 4 invites, 42 sessions…). Full table, predicates and FK order: `docs/product-reset/test-data-inventory.md`.
- Preserved or ambiguous: all 5 original channels and all 17 ideas (owned by the real owner account), the two long stream originals and their 55 clips, the `remote-test` device (it is the one actually online).
- Added by this sprint and safe to remove: channel `71cd5fb5…` with 2 interests and 4 runs on the dev admin account.
- No demo content is seeded at boot. Two boot behaviours to know: `retention.sweep()` deletes `recordings/…` objects older than 7 days, and the scheduler starts daily research for every enabled topic.

Command, after approval: `.venv/bin/python scripts/cleanup_test_data.py --execute --confirm-database <host> --backup <path>` (refuses on production, wrong host or stale backup). Execute path is IMPLEMENTED_NOT_VERIFIED.

## 11. Quality

- Unit tests: 420 passed, 1 skipped.
- TypeScript: `tsc --noEmit` clean. Production web build: compiled in the Docker image.
- Browser journey: 7 of 7 steps passed, 0 console errors, 0 non-2xx API responses (`scripts/journey_product_reset.py`).
- Acceptance suite: NOT_STARTED (it writes to the database).
- Security: worker routes still bearer-authenticated with fencing (32 worker/runtime unit tests); runtime reports are sanitised server-side; a public URL never sets ownership. The OAuth callback now verifies the authorised account owns the channel — IMPLEMENTED_NOT_VERIFIED, test before relying on it. The exposed GitHub token still needs owner revocation; it was not read or printed.

## 12. Remaining defects and unfinished work

1. Second API process on the same database (§1.1). Owner action.
2. No research run completed with ideas; progressive idea arrival, NEW badge clearing, approval → dossier → Recent work were not exercised end to end.
3. The running stack was started with `EXECUTION_MODE=REMOTE_WORKER` and `LLM_MODEL=qwen2.5-coder:14b` passed on the command line; a plain `make up` falls back to `UNAVAILABLE` and a non-local model name. These belong in `.env`.
4. Live execution lists inference jobs hours old with no Cancel and no channel.
5. Idea detail takes about 6 s to load.
6. Channel detail says "Researched just now" while the run is still running.
7. Device pairing and the devices page are admin-only; creators cannot connect their own computer.
8. Recent work is dominated by scheduler runs and its first row overflows.
9. Multi-select onboarding questions advance with no busy state.
10. Not done: quota-exhausted and model-unavailable blockers, dossier rows in Recent work, cache invalidation hooks from channel and research writes (3 s TTL only).
