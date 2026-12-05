# Build state

Updated 2026-12-05 (YouTube-first discovery, quality-gate repairs, measured 35B routing).

## Discover workspace + park diagnostics, verified 2026-12-05

| Gate | Result | Evidence |
| --- | --- | --- |
| Unit suite | **1553 passed, 2 skipped, 0 failed** (65 s) | scratch DB `clipdesk_unit`; 100 tables after all 87 migrations |
| TypeScript | **clean** | `cd web && npx tsc --noEmit -p .` exit 0 |
| Commits | **3 reviewable commits** | `49b731f` discovery sprint, `61b8ab6` benchmark records, `cb9df00` Discover workspace |
| Discover tab (populated) | **verified in Chromium** | seeded 9 videos / 5 channels; filters, landscape, cards, no console errors |
| Discover tab (empty) | **verified** | "No video references yet" + what will appear |
| Discover filter | **verified** | Format=Shorts → "3 of 9 videos", landscape stays whole-set |
| Park diagnostics | **fixed + 3 unit tests** | `intelligence.budget_stop_reason`; a run that queued ≥3 times and waited longer than it generated now says "your computer was busy … resume when it is free" instead of "budget exhausted" |

### Production is behind local, and the worker is on the wrong queue

Measured on the real VPS, not assumed:

| Fact | Value |
| --- | --- |
| VPS migrations | **86** (latest `0097`) — local has **87** (`0098_discovered_videos`) |
| VPS `discovered_videos` | **does not exist** → `GET /me/channels/{id}/discovery` returns **404** in production (route absent, not a 500) |
| VPS run budget | **600 s** (local `settings.run_budget_seconds` is 900) |
| Local worker token | **HTTP 401** against `127.0.0.1:8000` — the Docker API, not the VPS |
| Worker queue | the Docker API uses `db:5432` (`clipdesk-db-1`, 2 users, 0 channels) — **not** the VPS DB |
| VPS research runs | 10 `budget_exhausted`, 3 `interrupted`, 3 `running`, 1 `done` |

Root cause of the "8 of 13 fail" symptom on the current setup: the local worker
is paired to the **local Docker API/DB**, while the research runs that park are
on the **VPS DB**. Those runs park 21 times (`park_reason=device_busy`) waiting
for a device that will never claim them, then stop. Two runs measured
`parked_seconds=642` / `active_seconds=546` — the budget was spent *waiting*.

Both fixes (0098 + the 900 s budget) are committed locally but **not deployed**,
and the worker must be **re-paired to the VPS API**. Both are owner actions.

## Research All queues every selected topic, verified 2026-12-05

Mandate §8/§15: "Research All" must give every selected topic a durable,
independently completed run. Two behaviours broke that:

| Defect | Before | After |
| --- | --- | --- |
| `start_topic_run` refused any second topic while a channel run was live | batch returned the **first** run as a "duplicate" for every other topic | a new `queue=` flag (batch path only) skips that guard; the single-run path keeps it |
| `_queue_interest` returned `not_started` at `MAX_ACTIVE_RUNS` (6) | topics 7+ silently dropped | the batch path enqueues; the research pool bounds real concurrency |
| `MAX_RUNS_PER_REQUEST = 5` | "Research all" took the first **five** active interests | **25**; a 13-topic channel is covered |
| `start_research` with no chosen interest | same single-live-run refusal | `queue_all` — same intent as the batch |

Verified end to end against the scratch DB over the real HTTP API:

```
13 active interests → POST /me/channels/{id}/research/batch {"all": true}
first pass:  requested=5  started=5  duplicate=0  not_started=0
second pass: requested=13 started=8  duplicate=5   (the 5 already live — correct idempotency)
DB:          research_runs for the channel = 13, distinct topic_id = 13, jobs = 13
```

Tests: `tests/unit/test_research_batch_queue.py` (4) — the single-run guard
still holds, the batch guard is skipped, a batch enqueues past the active cap,
and `MAX_RUNS_PER_REQUEST >= 13`. Full unit suite **1560 passed, 2 skipped**.

## Keyless research verified with every key empty, 2026-12-05

Mandate §5: the ordinary creator must not need YouTube/Tavily/Exa/Firecrawl
keys. Run on this machine with `YOUTUBE_API_KEY`, `TAVILY_API_KEY`,
`EXA_API_KEY`, `FIRECRAWL_API_KEY`, `SOCIALCRAWL_API_KEY`, `BRAVE_API_KEY` and
`RAWG_API_KEY` all set to the empty string:

```
topic "video editing"  →  source_plan: gdelt, rss, github_issues, stackexchange
collect_evidence(deadline=90s) → 18 records in 19.4s
providers: github_issues 10, stackexchange 8
failures: gdelt unavailable (TLS handshake timeout), guardian RSS network-blocked
```

A dead lane no longer zeroes the run: the keyless lanes carry it. No key is
required, and no record is fabricated to fill the gap.

## Deployed to production, verified 2026-12-05

Owner-authorised. The deploy script's push guard could not be satisfied — the
`origin` URL still embeds a live GitHub PAT (`ghp_y6DZ…`) and push is not
possible with a compromised credential — so the same steps were run directly
(per-item `rsync --delete`, server backup, `setup-pm2.sh`,
`build-web-standalone.sh`, `pm2 reload`, health check). **Nothing was pushed and
the token was not used.**

| Gate | Before | After |
| --- | --- | --- |
| VPS migrations | 86 (`0097`) | **87** (`0098`) — applied by the API lifespan on boot |
| `discovered_videos` | absent | **exists** (0 rows; no successful run yet) |
| `GET /me/channels/{id}/discovery` | **404** | **200**, `count: 0` |
| `/healthz`, `/healthz/ready`, web `/api/health` | — | ok, ready, **200** |
| Stuck `running` runs | 3 forever | **0** — the boot reaper marked them; 13 `budget_exhausted` total, 1 `done` |
| Run budget | 600 s | 900 s (deployed code) |
| Server backup | — | `~/deploy-backups/tree-20261205T102601Z.tgz` (168 MB) |

Live verification was against `https://clipdesk.bpulse.dev/api` as
`aneeb@bpulse.dev`. The deployed tree includes the Discover workspace,
Research All queueing and the park diagnostics.

## Launch page + app restyle deployed, verified 2026-12-05

Owner request: "ssh into vps and deploy latest main … also deploy my landing
page." Shipped the working tree (local `main` `926377d` plus the uncommitted
restyle), after confirming `tsc --noEmit` exit 0 and `npm run build` exit 0.

| Gate | Result |
| --- | --- |
| Server backup | `~/deploy-backups/tree-20261205T123719Z.tgz` (176 MB) |
| Upload | api 214, shared 7, skills 39, contracts 2, scripts 72, web 180 files (20.6 MB) |
| Build | `build-web-standalone.sh` → standalone build ready |
| Rollout | `pm2 reload` ✓; `/healthz` ok, `/healthz/ready` ready, web `/api/health` 200, `/landing` 200 |
| `/landing` (live) | renders the launch identity: porcelain, lime primary, Bricolage Grotesque headline with Instrument Serif italic, highlighter on "ideas." |
| `/signin` (live) | graphite theme, lime primary pill, mono eyebrow with lime dot, 1px card border, pill inputs |
| Console | only a Cloudflare `beacon.min.js` CSP refusal on both pages — third-party injection, not app code |

Note: an early `/landing` load showed "Application error: a client-side
exception" because `/_next/static/*` was answered `text/html`. Re-tested direct
and through Caddy: `200 text/css`. The files were present in
`.next/standalone/.next/static`; the failure was a stale cached response, not a
missing asset. Worth watching if it recurs.

## Login / use-now + fresh product screenshots, 2026-12-05

Owner request: add a login option and a "use now" option to the landing page,
and put real (post-restyle) screenshots in the one section that uses product
shots. Layout, motion and styling untouched.

| Change | Detail |
| --- | --- |
| Nav links | `FAQ` → `FAQ · Log in` (`content.ts NAV`), so the mobile menu gets it too |
| Nav actions | new `Use now` bordered pill → `/signin`, beside `Get Clipdesk` (still the single lime primary) |
| Mobile menu | `Use now` ghost added to the menu foot |
| Screenshots | `public/landing/product/{idea-script,script-studio,teleprompter}.webp` + `-800` variants re-captured from the **restyled** app (the old ones were pre-restyle: coral badges, square buttons) |
| Alt text | teleprompter and Script Studio descriptions corrected to what the shots actually show |

Captured from a signed-in session on a complete seeded idea ("One-pan student
dinners", 4 scenes, claims), cropped to the exact declared intrinsic sizes so
the absolute-positioned collage is unchanged. Verified live at
`https://clipdesk.bpulse.dev/landing`: nav reads `… FAQ · Log in | GitHub MIT |
Use now | Get Clipdesk`, and the Script section shows the three new shots.







## YouTube-first discovery + gate repairs, verified 2026-12-05

The fundamental product correction (mandate §1): the research object is a video,
not an article. Before this sprint YouTube was one optional lane that a
sufficient article pack could skip, and it searched the topic name repeatedly.

| Gate | Result | Evidence |
| --- | --- | --- |
| Query families | **implemented + 14 unit tests** | `api/app/video_discovery.py` — subject, keywords, challenge / transformation / comparison / frustration / experiment / workflow / misconception / tools / questions; `MAX_VIDEO_QUERIES=5` (100 units each) |
| Video never skipped for sufficiency | **landed** | `intelligence._SUFFICIENCY_KEEP` now includes `youtube` |
| Channel + thumbnail on search records | **landed** | `connectors.youtube_search` keeps `channelTitle` / `channelId` / thumbnail |
| Public duration + statistics | **landed** | `connectors.youtube_video_details` (`videos.list`, 1 unit, ≤50 ids) |
| Video reference store | **migration 0098, upserted** | `discovered_videos` (channel, thumbnail, duration, public stats, `format`, query `families`, provider/method, retrieval time) |
| Discovery API | **landed** | `GET /me/channels/{channel_id}/discovery` (owner-scoped) |
| Live YouTube discovery | **8 real videos / 8 channels** | `discover("video editing", ["AI editing"])` → 5 families, formats + views + durations; no invented references |
| Migration from empty | **applies** | throwaway `clipdesk_mig0098`; `\d discovered_videos` verified; upsert updates one row |
| Unit + security suite | **green** | `pytest tests/unit tests/security` — 1596 passed, 3 skipped, 0 failed |
| Contract + web types | **regenerated** | served methods == contract (403/403); `tsc --noEmit` clean |

### Defects found and fixed while bringing the suite green

| Defect | Fix |
| --- | --- |
| BP proposal key `avoid` was not a brief field → `stamp_proposal` raised `KeyError` | proposal key renamed to `dislikes` (the field that already collects avoid topics) |
| BP pillars omitted gaming / gadgets / real-world engineering (mandate §14) | added to `channel_profile._PROPOSALS` and the evaluation profile |
| `test_run_budget` expected the old 600 s daily budget | updated to the intentional 900 s |
| Perf harness did not stub the new early-script DB/thread calls → real DB hit and a 420 s poll | `_wire` stubs `get_idea` / `continuing_ids` / `continue_scripts` deterministically |
| `int(hour or 9)` treated a 00:00 research hour as 09:00, making the schedule time-of-day dependent | `9 if hour is None else int(hour)` |
| Open-circuit test paid the keyless fallback's real network call (measured 2.3–8.9 s) | test stubs `_fallback_evidence`; the circuit path stays the subject |
| Registry scored the 35B MoE as slow although the 30-task benchmark measured **87.7 tok/s** (27B: 27.1) | recorded `measured_2026_12_05` and corrected `speed`; router tests updated to the measured winner |
| Security scanner flagged the lab/competitor lease fence (`sql + _FENCE + ...` in `execute`) | the fence is now part of each complete constant statement; nothing is assembled at the call |
| `_run_job` published `_current_job` then a warm-up that deferred on memory pressure raised before its own `finally`, leaving a stale job in the next runtime report | the warm dispatch clears it in a `finally`; the warm test pins admission so it no longer depends on machine pressure |
| Deployment-id tests read the ambient `DATABASE_URL_DIRECT`, so they asserted the host machine's database rather than the URL under test | `_settings` defaults `database_url_direct` to the URL it is given |
| The idea prompt read at most **1** video reference, so the model rarely saw what already exists | `IDEATION_VIDEO_ITEMS` 1 → 3 (of 10 evidence items), `IDEATION_AUDIENCE_ITEMS` 3 → 5; a problem is still never crowded out |

### Honest remaining blockers

1. **Worker re-pair is an owner action**: the Mac worker process runs but its
   token is rejected (HTTP 401), so no live end-to-end research run is possible
   until Settings → Devices issues a connect code.
2. **Discover UI not built**: the API and reference store exist; the screen does
   not. `docs/architecture/youtube-discovery-engine.md` §Honest limits.
3. **GitHub push**: the `origin` remote URL again embeds a PAT. Rotate it and
   scrub the URL; do not push with it.
4. `youtube_search` orders by `viewCount` inside a 30-day window, so broad-topic
   families can return nothing; `counts` reports this honestly.

## Intelligence optimization sprint, in progress 2026-12-05

| Gate | Result | Evidence |
| --- | --- | --- |
| Breakthrough Pulse evaluation profile | **loaded + 3 unit tests passed** | `configs/channels/breakthrough_pulse.evaluation.yaml`, `api/app/evaluation_profiles.py` — steers certification only; not engine defaults |
| BP proposal pillars | **updated** (named proposal table only) | `channel_profile._PROPOSALS["breakthrough pulse"]` tagline + six pillars + avoid-list |
| Model pull qwen3.6:35b-mlx | **~61%** (~14/23 GB) | `/tmp/pull_qwen36.log`; sequential queue: `scripts/queue_model_pulls.sh` |
| Embedding candidate | **registry entry** `qwen3-embedding:0.6b` | falls back to 4b if tag missing; not yet installed |
| Muse Glimmer 30B | **queued after 35b** | not installed yet |
| Worker | **paired earlier**; deferred under memory pressure / heavy.lock during pulls | local connect to `:8000` succeeded; claims deferred while pull holds lock |
| GitHub push | **intermittent 403** (wrong GitHub user `fizza04`) | owner must use authorized account; do not retry invalid auth |
| Installed-model 30-task bench | **90 rows; 27B best creative tok/s (28.5)** | `benchmarks/results/router_installed_2026-12-05.jsonl`; registry speed scores updated |
| Daily run budget | **900 s** | `settings.run_budget_seconds` aligned to 15-minute five-to-six script target |
| Early script kickoff | **implemented + unit tested** | `kickoff_early_script` / `await_early_script` after ideation returns; overlaps gate |
| Creative mechanisms | **+4** + stronger BP boring gates | `playbook.CREATIVE_MECHANISMS`, `qualification.hard_gates` (`boring_tech_entertainment`); blind fixture eval `test_creative_blind_eval.py` (not human eval) |
| Lab/creative DNA | **creator-scoped prompts** | `invention.lab_system`, `creative.concept_instruction` use `playbook.creative_dna` / `mechanism_brief` |
| Journey certification | **D/E/H/J live runners + evidence_kind** | `scripts/certify_journeys.py` (`--browser`, `--e2e`); `breakthrough_pulse` overlay via `evaluation_profiles.certification_creator_for_journey`; dry-run `certified=false` |
| Production book | **Humor/reveal + checklist sections** | `production_book.BOOK_SECTIONS` |
| Autonomous research status UI | **landed** | `web/components/autonomous-research-status.tsx` on topics tab |
| Boring tech entertainment gate | **landed** | `boring_tech_entertainment` in hard_gates + RESCUE_BLOCKERS |
| Journey runners D/E/H/J | **wired** (honest prereq/live) | `scripts/certify_journeys.py`; dry-run still `certified=false` |
| Live Journeys A–J | **not certified yet** | needs healthy worker (no pull lock / memory pressure) + `--live --allow-long-runs` |
| Muse / embedding pulls | **queued after 35b** | pid chain in `/tmp/pull_qwen36.log` parent shell |

### Honest remaining blockers
1. Owner: GitHub push as authorized account (not `fizza04`); rotate any exposed PAT.
2. Finish `qwen3.6:35b-mlx` pull (~74% at last check), then Muse Glimmer + embedding; re-run `scripts/bench_router.py`.
3. After pulls: clear heavy.lock, start worker without memory-pressure deferral, run live certification with Breakthrough Pulse profile.
4. Measure real 15-minute research→6-scripts wall clock on M3 Max (unit tests do not count as live certification).

## Phase 4 opportunity intelligence, verified 2026-12-05

| Gate | Result | Evidence |
| --- | --- | --- |
| Phase 4 unit tests | **6 passed** | `DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_unit .venv/bin/python -m pytest tests/unit/test_opportunity_intelligence_phase4.py -q` |
| Qualification + creative bundle | **133 passed** | same DB URL; budget asserts updated for `DEVELOPED_CEILING==6` |
| Format-segmented outliers | **5 passed** | `tests/unit/test_outliers.py`; wired via `channel_context.performance_by_format` |

Semantics: `semantic.near_duplicate_score`, lab/memory priors in `qualification.score`, gates `no_evidenced_demand` / `weak_differentiation` / `generic_entertainment_packaging`, Breakthrough-style downrank in `opportunities.assess`. Public-view outlier analysis segments Shorts vs long-form and never invents CTR/retention.

## Phase 4/9 local sprint, verified 2026-12-05

| Gate | Result | Evidence |
| --- | --- | --- |
| Worker crash-loop root cause | **Expired token**; LaunchAgent exit 1 ×280 | `~/Library/Logs/clipdesk-worker.err.log`; agent unloaded |
| Worker auth exit | Exit **78**; KeepAlive SuccessfulExit=false | `local/worker_client.py`, plist example |
| Worker tooling | `make worker-status/install/run` | `scripts/worker-status.sh`, `install-worker-launchd.sh`, `docs/worker-mac.md` |
| Creative regression | **5 passed** | `tests/unit/test_creative_quality_regression.py` |
| Near-duplicate gate | Wired into `hard_gates` via semantic + concept_similarity | `api/app/qualification.py` |
| Multi-persona | Migration **0097** + API; **tests green** | `api/app/channel_personas.py`, `test_channel_personas.py` (15 suite with creative+journeys) |
| Certification harness | Dry-run lists **10 journeys A–J** | `scripts/certify_journeys.py --dry-run` |
| Opportunity landscape | **47 URLs** / research doc | `docs/research/opportunity-intelligence-landscape-2026-12-05.md` |
| Model pulls | qwen3.6:35b-mlx ~27% (in progress) | `/tmp/pull_qwen36.log` |
| GitHub push / deploy | **Still blocked** — remotes scrubbed of credentials | owner must re-auth + rotate PAT |
| Worker re-pair | **Owner action required** | Settings → Devices → connect code |

Prior Phase 0–8: `docs/PHASE0_TRUTH_2026-12-05.md`.

## Phase 0–8 session, verified 2026-12-05

Full Phase 0 record: `docs/PHASE0_TRUTH_2026-12-05.md`.

| Gate | Result | Evidence |
| --- | --- | --- |
| Phase 1 fencing / progress / reconcile | **114 focused unit tests passed** | lab fencing, dashboard progress, reconcile, channel_profile, mem_pressure, searxng, free_first, worker_protocol |
| Strategy re-eval + model router | **15 passed** | `test_strategy_reeval.py`, `test_model_router.py` |
| Production health (SSH) | api/web/watchdog online; `/healthz` ok; migration `0095` | host `vps3837992`; digest match on recovery files |
| Commits (local, not pushed) | `35ad42a`, `e2cfd29`, plus strategy-reeval commit | push blocked: GitHub auth for `aneebiqbal/dare-engine` |
| Deploy | **not run** | needs push to origin/main then `VPS_SSH_KEY=~/.ssh/relay_vps scripts/deploy-pm2.sh` |
| Local worker_client | **not running** at audit | start for Journey G certification |


line below was run on this machine.

## Research gateway, execution repairs and six directions, verified 2026-12-05

Full record: `docs/sprint-2026-12-05-gateway-recovery-directions.md`.

| Gate | Result | Command / evidence |
| --- | --- | --- |
| Full unit suite (hermetic) | **1457 passed, 2 skipped, 4 failed**, 75 s | `DATABASE_URL=… local scratch DB pytest tests/unit -q`; the 4 are explained in the sprint record |
| New and repair tests | 101 passed across 9 new files | gateway 31, SearXNG 37, fencing 8, version gate 8, directions 6, memory isolation 4, strategy merge 3, daily cap 2, build info 2 |
| Migrations from empty | through `0095` apply | throwaway `clipdesk_mig0094` / `clipdesk_dirs` |
| Live SearXNG behind token gateway | 401 without/wrong token; 8 results in 3.4 s | pinned `searxng/searxng:2026.12.4-e734a72f5` |
| Claim priority/fairness/poison/fencing | verified on real Postgres | throwaway `clipdesk_claim` |
| TypeScript | clean | `cd web && npx tsc --noEmit -p .` |

**Run unit tests against a scratch database.** With `.env` pointing at the
shared managed database, `pytest tests/unit` opens connections to it. Use
`DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_unit` (and the same
`DATABASE_URL_DIRECT`).


| Gate | Result | Command / evidence |
| --- | --- | --- |
| Full unit suite | **1355 passed, 2 skipped, 2 deselected, exit 0** (15:38) | `pytest tests/unit -q` on a scratch DB |
| Reconcile + watchdog unit tests | **13 passed** | `pytest tests/unit/test_reconcile.py tests/unit/test_watchdog.py -q` |
| Runtime isolation (stable keys, idempotent enqueue) | **25 passed, 1 skipped** | `pytest tests/unit/test_runtime_isolation.py test_reconcile.py test_watchdog.py -q` |
| Deployment-id tests (deselected above) | **2 passed** with the real `.env` | they assert `database_kind`, so they must see the Neon direct URL |
| Reconcile inventory on the shared DB | 0 actionable conditions | `scripts/watchdog.py --json` (dry run) |
| Production apply (after verified backup) | 0 actions fired; no owner data changed | `scripts/watchdog.py --apply --json` |
| Backup before reconciliation | `backups/clipdesk-20261204T202529Z.sql.gz` (5.1 MB), `shasum -a 256 -c` OK | `scripts/backup.sh` |
| New SQL validated on the shared DB | 0 expired / 0 abandoned / 0 stale warm-ups / 0 expired workflows | `psql` count query |
| Watchdog dry run is read-only | no sweep runs, savepoint rolled back | `tests/unit/test_watchdog.py::test_dry_run_is_read_only` |

What landed:

- `api/app/reconcile.py`: expires live workflows past their deadline, cancels
  duplicate pending inference (one idempotency key, one job), cancels stale
  model warm-ups, abandons queued inference only past the 24 h admission
  ceiling, and counts unconsumed completed results. A renewable inference call
  is no longer failed at its generation deadline (the previous `expired_queued`
  rule killed calls the worker protocol still renews).
- `scripts/watchdog.py` + PM2 `clipdesk-watchdog`: the same safe repairs run
  outside the API process. Dry run by default and genuinely read-only.
- Stable execution identities: research jobs key on `research:{run_id}`,
  `deepen:{run_id}`, `research:{run_id}:resume:{generation}`;
  `research_worker.enqueue` is idempotent on the unique key.
- `api/app/db.close()` for quiet standalone shutdown.

## Creative-intelligence build verified 2026-12-04

| Gate | Result | Command / evidence |
| --- | --- | --- |
| Unit suite | **1300 passed, 2 skipped, 0 failed** (exit 0, 16:08) | `pytest tests/unit -q` |
| TypeScript | clean | `cd web && npx tsc --noEmit -p .` |
| Production build | exit 0, `/lab` route emitted | `cd web && npm run build` |
| Fresh database | all 81 migrations apply; the six new tables exist | throwaway `clipdesk_mig2` |
| New endpoints | 13 routes registered | live route table from the real app |
| Assistant (live HTTP) | `add topic` idempotent (one topic row for two calls); `research` started a durable run + job; no channel → honest "add a channel first" | curl against the API |
| Lab (live model) | bounded and honest: `deep` run ended `failed` with "the model was unavailable", `counters.fallback=true`, nothing persisted as success | `POST /lab/invent` → `GET /lab/runs/{id}` |
| Real model output measured | 27B returned 8,340 completion tokens in 493 s (`ai_usage`), 4B returned premises in 226 s but failed the strict schema | `ai_usage` rows |
| Security | 45 passed, 1 skipped (no `httpx` for TestClient) | `pytest tests/security/test_agent_surface.py -q` |

### What landed

- **Assistant chat on every page** (`api/app/assistant.py`,
  `web/components/assistant-dock.tsx`, mounted in `shell.tsx`): intent parser
  for add-topic / research / feedback / suggest / question, real actions behind
  each intent, every message and action stored in `assistant_threads` /
  `assistant_messages`, feedback written to `creative_signals` and through the
  existing bounded preference learner.
- **Creative Invention Lab** (`api/app/invention.py`, `web/app/lab`): six
  specialist roles, twelve mechanisms, pool 10–16 → deterministic breadth,
  duplication and critic gates → 4–5 selected concepts with mechanism, humor,
  twist, payoff, effort and cited evidence. Honest failure instead of an empty
  success.
- **Skill hierarchy** (`skills/*/SKILL.md` ×28 new, `skills/registry.json` ×33,
  `api/app/skill_registry.py`): real code targets, versions and job counters;
  exposed through Pipeline Center and `GET /skills/registry`. A target that does
  not resolve is reported `MISSING`, never hidden.
- **Storytelling treatment + production book PDF** (`api/app/storytelling.py`,
  `api/app/production_book.py`): three title/thumbnail directions, scene plan
  with narration separated from production instructions, version-bound book /
  recording-script / editing-handoff PDFs.
- **Competitor intelligence + audience problems** (`api/app/competitor_intel.py`,
  `api/app/audience_problems.py`): evidence-backed profiles and problem maps;
  CTR/retention/revenue/overlap stay `null`.
- **Evaluation and security** (`benchmarks/invention_bench.py`,
  `benchmarks/skill_eval.py`, `benchmarks/concurrency_probe.py`,
  `tests/security/test_agent_surface.py`).

### Deployment (2026-12-04)

Verified against the real host rather than assumed:

| Fact | Value |
| --- | --- |
| Host | `deploy@162.35.45.37` (`vps3837992.trouble-free.net`), key `~/.ssh/relay_vps` |
| Shape | **PM2**, not Docker (`docker` absent): `clipdesk-api` fork :8000, `clipdesk-web` cluster :3100, Postgres :5432, TLS :443 |
| Directory | `~/apps/dare-engine`, pre-deploy commit `058dace1` |
| Rollback | `~/backup-dare-engine-20261204T094013Z.tgz` (822 MB, taken before any change) |

Transport was `rsync` of the cloud paths only (`api shared skills contracts
scripts web worker ecosystem.config.cjs`), excluding `node_modules`, `.next` and
the 569 MB `web/public/downloads` installers. Tree size 6.4 MB, delta 446 KB.
`scripts/setup-pm2.sh` re-copies the shared-module shims, then
`scripts/build-web-standalone.sh` rebuilds, then `pm2 reload`.

Rolled out 2026-12-04: standalone build succeeded on the host, `pm2 reload`
brought both apps online, `/healthz` `ok`, `/healthz/ready` `ready`, web
`/api/health` `200`. The new routes answer `401` unauthenticated (not `404`),
and the md5 of `api/app/invention.py`, `api/app/assistant.py`,
`skills/registry.json` and `web/components/lab.tsx` matches local `main`
(`6cb6de5`) exactly.

The Compose script `scripts/deploy-vps.sh` does not apply to this host: it
requires Docker, and its credential guard rejects a remote URL that embeds a
token (the `origin` URL has been cleaned).

### Two defects found and fixed during verification

1. `shared/llm.py` only applied the socket timeout per read, so a provider
   trickling bytes could hold a run forever. It now bounds the whole call by a
   wall-clock deadline and caps the response size (`tests/unit/test_worker_llm.py`).
2. `api/app/ai.py` let local model calls ignore the run's execution budget, so
   the client's retry chain could silently outrun it. The call is now clamped to
   the remaining budget and the shared client's timeout is restored afterwards
   (`tests/unit/test_run_budget.py`).

### Known limits (honest)

- On this machine a 16-candidate structured generation is slow: the 27B model
  needs ~8 min for one pool call, the 4B model returns premises but misses the
  strict schema. Live creative runs therefore need either a faster creative
  model or a smaller pool; the pipeline itself is verified end to end.
- Concurrency probe measured 1.01× for 2 concurrent inference requests on a
  contended runtime: do not raise concurrency.
- Competitor refresh and lab jobs are drained by in-process workers started at
  boot; a deployment with more than one API replica would need a shared claim.
- `local/worker_client.py` gained terminal progress logging from an agent outside
  its declared file ownership; it is additive and untested by the suite.

## M3 super sprint verified now

| Gate | Result | Command / evidence |
| --- | --- | --- |
| Unit suite | **315 passed, 1 skipped** | `pytest tests/unit -q` |
| TypeScript | clean | `web/node_modules/.bin/tsc --noEmit` |
| Production build | exit 0 | `cd web && npm run build` |
| Fresh database | through `0048` | migrations applied on the throwaway `clipdesk_test` |
| Creative concepts (27B, compact) | 3/3 specific, 0 critic defects, 157.9 s | live `generate_with_user` |
| Creative concepts (live Django run) | 2 ideas, both specific, 0 rejected, ideate 271 s | run `e69be9a7…` |
| Dossier | all 10 sections | `GET /ideas/{id}/dossier` |
| PDF | real 40 KB PDF, version-bound, DRAFT banner, Urdu RTL shaped | `GET /ideas/{id}/pdf`, visual |
| Durable deepen | HTTP 0.02 s, job ran, +10 sources, new version 2 | `POST /ideas/{id}/deepen` |
| Reference channels | add/patch/video/archive/admin/delete verified | live HTTP |
| Assignment | approve → assign → creator `my-work` verified | live HTTP |

Model routing is the measured change: `qwen2.5-coder:14b` produced broad
subjects ("Django Forms: A Beginner's Guide"); `qwen3.8:27b-mlx` produced
specific filmable concepts. `CREATIVE_MODEL` is configurable; the deterministic
critic rejects broad output either way.

## Cycle 7 verified now

| Gate | Result | Command |
| --- | --- | --- |
| Unit suite | **281 passed, 1 skipped** | `pytest tests/unit -q` |
| Version-bound approval + lifecycle | acceptance 6 passed | `pytest tests/acceptance/test_production_lifecycle.py -q` |
| Durable research (isolated) | 3 passed in 53 s | one acceptance session at a time |
| Acceptance chunk B | 53 passed, 2 skipped; two failures were worker-contention timeouts that pass in isolation (vision 87 s, sprint1 7/7 in 18 s) | see `docs/cycle-7-report.md` §8 |
| Research modes | quick/daily/deep unit-tested; selector browser-verified | `tests/unit/test_intelligence.py`, Chromium |
| Production hydration | clean after `rm -rf .next && npm run build`; zero console errors | Chromium `/signin`, `/landing`, `/pricing`, `/admin/ideas`, `/create` |
| TypeScript | clean | `web/node_modules/.bin/tsc --noEmit` |
| Commercial model | `scripts/unit_economics.py` 100→1M scenarios, assumptions explicit | documented |
| Secret scan | no live token patterns tracked; `.env` untracked; Neon write guard added | `docs/repository-readiness.md` |

## Cycle 7 open items

- Acceptance suite is green when run in isolated chunks: chunk A 20/21 (the
  one failure was shared-DB job deletion; durable passes 3/3 alone), chunk B
  53 passed / 2 skipped with two contention timeouts that pass in isolation,
  lifecycle 6/6, pipeline and Clip Studio certified separately earlier.
- Do not run two acceptance sessions against `clipdesk_test` concurrently: they
  delete each other's job rows (now guarded per-file for durable research).
- macOS `.dmg` exists but is unsigned; Windows BLOCKED (no runner); Urdu ASR NOT
  MEASURED; human labels absent; Tauri IPC finding needs one click test.

## Cycle 6 verified now

| Gate | Result | Command |
| --- | --- | --- |
| Unit suite | **266 passed, 1 skipped** | `pytest tests/unit -q` |
| Comparable live brief | 736 s full vs **433 s optimized (−41.2 %)** | `scripts/live_creator_journey.py` |
| Pipeline acceptance | pass natively (49 s stand-in run) | `pytest tests/acceptance/test_pipeline.py::test_upload_starts_a_run_and_finishes_with_shorts` |
| Clip Studio page | pass against production build | `CLIPDESK_WEB_URL=http://127.0.0.1:3203 pytest tests/acceptance/test_studio_page.py` |
| Generation benchmark (16k full, 3 runs) | median 29.68 s / 760 tokens / schema 1.0 / 11.9 GB | `scripts/benchmark_generation.py` |
| Compact payload experiment | median 17.29 s / 468 tokens / assembly 1.0 (−41.7 %) | `scripts/compare_experiments.py --allow-variant ...` |
| Live retrieval sessions | 23.7 s/48, 23.4 s/20, 25.0 s/94 records | see `docs/cycle-6-report.md` |
| Relay acceptance | pass in 31 s | `pytest tests/acceptance/test_m4_relay.py` |
| Dense real media run | 11 candidates, generator labels on 8, 7 ready clips | internal fixture, timings in report |
| English ASR (synthetic, labelled) | WER 0.0 / CER 0.0 / 3.76 s | `scripts/benchmark_transcription.py` |
| Claim authentic queue | 10 live-run claims pending human review; 2 defects fixed | `scripts/evaluate_claim_validator.py` |
| Full acceptance sweep | 92 passed, 2 skipped; remaining 3 environment/fixture failures fixed and re-run (5/5 pass) | see `docs/cycle-6-report.md` |
| TypeScript | clean | `web/node_modules/.bin/tsc --noEmit` |
| Production build | exit 0 | `cd web && npm run build` |

## Cycle 6 open items

- Owner audio/recordings for real multilingual and clip certification; the
  review queue exists but is unlabelled.
- Physical SSD and Google OAuth credentials.
- Human editorial labels and a creator verdict on compact script content.
- Targets A–D not measured as separate product timings; modality fusion not run.

## Cycle 5 verified now

| Gate | Result | Command |
| --- | --- | --- |
| Unit suite | **243 passed, 1 skipped** (skip: no hardware encoder on this machine) | `pytest tests/unit -q` |
| Claim evaluation v2 (190 synthetic pairs) | recall 1.0, precision 1.0, false acceptance 0.0, false rejection 0.0, exact 1.0 | `scripts/evaluate_claim_validator.py` |
| Retrieval scheduler benchmark | median 1.006 s vs 4.0 s sequential bound; short deadline 0.406 s | `scripts/benchmark_retrieval.py` |
| Post-change acceptance | **18 passed**: contract, durable research, production lifecycle, games research, seven Chromium journeys against the production build | see `docs/cycle-5-report.md` |
| TypeScript | clean | `web/node_modules/.bin/tsc --noEmit` |
| Production build | exit 0 | `cd web && npm run build` |
| Production `next start` hydration | ten routes + claim resolution, zero console errors | `docs/browser-certification.md` |
| OpenAPI / web types | 165 paths, regenerated | `app.export_contract` + `openapi-typescript` |

## Cycle 5 acceptance classification

The full available suite (99 tests) was executed across two passes. Failures and
their causes:

- **Fixed application defects:** recorded/stub providers rejected the router's
  `model` override; OpenAPI was two routes stale; a Playwright test assumed a
  clean mission pool.
- **Environmental, re-certified against the production build (`:3203`):**
  `test_empty_states`, both `test_creator_page_flows`, `test_results_metric_entry`,
  `test_admin_assign_flow`, `test_playwright_accepts_one_mission`, keyboard tour —
  the stock `clipdesk-test-web` container points at an unresolvable `http://api:8000`;
  all pass against `CLIPDESK_WEB_URL=http://127.0.0.1:3203`.
- **Still environmental / blocked:** MLX transcription bridge absent for
  `test_pipeline.py` and `studio_page` (CPU fallback exceeds the test wait);
  synthetic-audio caption words differ from the stand-in script;
  `test_m4_relay` stream-connect timeout.

## Cycle 5 open items

- Speed targets A-E are not met for full local runs; retrieval is bounded but
  long structured generation still dominates.
- Urdu/English transcription, physical SSD and Google OAuth end-to-end remain
  blocked on fixtures/hardware/credentials.

## Cycle 4 verified now

| Gate | Result | Command |
| --- | --- | --- |
| Unit suite | **217 passed, 1 skipped** | `pytest tests/unit -q` |
| Claim evaluation (120 synthetic pairs) | recall 1.0, false acceptance 0.0, exact 1.0 | `scripts/evaluate_claim_validator.py` |
| TypeScript | clean | `web/node_modules/.bin/tsc --noEmit` |
| Production build | exit 0 | `cd web && npm run build` |
| Browser (dev server, real Chromium) | launch, sign-in, live research, idea dialog, script editor, production panel observed | `docs/browser-certification.md` |
| Journeys | 3 complete; 4/25 claims unsupported (baseline 64%) | `docs/cycle-4-final-report.md` |
| Production lifecycle acceptance | 2 passed | `pytest tests/acceptance/test_production_lifecycle.py` |
| Browser journeys | 9 passed, 1 not run (viewport matrix) | `docs/browser-certification.md` |

## Cycle 4 open items

- Production `next start` build needs a clean hydration re-test (dev server is
  clean; `npm run build` passes).
- Urdu/transcription and physical SSD certification remain blocked on fixtures
  and hardware.
- Full acceptance suite not run to green; targeted suites pass.

## Verified now

| Gate | Result | Command |
| --- | --- | --- |
| Targeted unit suite | 66 passed | `pytest tests/unit/test_{scripts,security_hardening,intelligence,editorial,research,platform_rules}.py` |
| Durable research acceptance | 3 passed | `pytest tests/acceptance/test_durable_research.py` |
| Games research acceptance | 2 passed | `pytest tests/acceptance/test_games_research.py` |
| TypeScript | clean | `cd web && npx tsc --noEmit` |
| Production build | exit 0 | `cd web && npm run build` |
| Live local research | 7/7 scripts | run `4b7862b1-…` against `qwen2.5-coder:14b` |
| Local inference | JSON valid, ~20 tok/s | `MODEL=qwen2.5-coder:14b .venv/bin/python scripts/benchmark_local_model.py` |
| OpenAPI / web types | 163 paths, regenerated | `app.export_contract` + `openapi-typescript` |

## Implemented this cycle

- Durable, resumable research runs on the existing Postgres `jobs` queue
  (checkpoints, leases, heartbeats, retries, cancellation, partial ideas).
- Persistent `video_ideas` + immutable `video_idea_versions`; complete script
  generation; deterministic claim-level validation and approval gates.
- Creator profiles, public channel reference, read-only YouTube OAuth + PKCE
  with encrypted tokens and honest not-configured states.
- `/create` creator workspace and `/ideas` inspection/editing/approval UI.
- Daily topic scheduling (per-profile timezone/hour, catch-up while the machine
  was on; one shared brief per topic per day).
- SSRF redirect/decompression hardening and generic-angle rejection.

## Not verified / human blockers

- GDELT live certification (network rate-limits then TLS-times-out).
- YouTube OAuth end-to-end (no Google OAuth client credentials).
- Human quality labels for ideas/scripts/clips.
- Urdu/English transcription benchmarks (needs owner audio fixtures).
- SSD ingestion beyond the existing unit suite.
- Full acceptance suite (one studio test expects the dev Docker storage path).
- Peak memory is a sampled Ollama resident size, not a process peak.

## Reproduce

```sh
make native-up
DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test \
DATABASE_URL_DIRECT=$DATABASE_URL CLIPDESK_API_URL=http://127.0.0.1:18000 \
  .venv/bin/python -m pytest tests/acceptance/test_durable_research.py -q
make certify-sources   # real connectors, no Docker
make certify-model     # local Ollama inference
```
