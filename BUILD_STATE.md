# Build state

Updated 2026-12-05 (context benchmark, Activity model-memory exposure).

## Context windows measured, and the real allocation shown in Activity

The code already bounds every job kind (`shared/llm.py` `CONTEXT_BUDGETS`), but
nothing measured the windows against real work, and Activity showed only a
resident model's name. Both are now closed.

| Change | Evidence |
| --- | --- |
| `scripts/bench_context.py` — `detect` (read-only) and `run` (residency + one real job per window), reusing `bench_models`' heavy lock and abort-on-real-job guard. `run` never unloads a resident model unless `--allow-unload` is passed. | `py_compile` clean; `detect` live |
| Measured residency, `qwen2.5vl:7b`: **1.4 GB @ 4,096 · 1.8 GB @ 8,192 · 2.3 GB @ 16,384** | `/tmp/ctx-bench.jsonl` |
| `detect` found `qwen3:4b` resident at **65,536 tokens / 12.6 GB** — above Clipdesk's largest budget (16,384). It was loaded by another client; Clipdesk reported it and did **not** unload it. | `scripts/bench_context.py detect` |
| `model_router.resident_model_details()` returns `{name, context, size_gb}` per resident model; `golden_time.probe()` exposes it as `model_memory`; the Activity panel shows `name · GB @ context` beside the resident name. | `tests/unit/test_model_router.py`, `tests/unit/test_golden_time.py` |
| Two test fakes updated for the new `kind=` argument on `complete_json` (the context-control change passed `kind="clip_setup"`). | `test_clip_units.py`, `test_content_type.py` |

Gate: `tests/unit/test_clip_units.py test_content_type.py test_model_router.py
test_golden_time.py test_context_budget.py` → **61 passed**. Full `tests/unit`
→ **1,712 passed, 2 skipped, 1 failed**; the one failure
(`test_provider_conformance::test_unreachable_provider_reports_llm_error_not_a_crash`)
passes in isolation and is DB interference from a concurrent `pytest` run against
the same scratch database, not a code defect.

Not done: the 4K/8K/16K table in `CONTEXT_BUDGETS` is still chosen from the
earlier 4B measurement plus these residency numbers, not from a per-kind quality
sweep; `bench_context.py run --payloads …` replays a real stored job when one
exists (the local job table currently has none in the last 3 days).

---

Updated 2026-12-05 (release-based deploys, activity remote, animated auth).

## Idea delivery: stored concepts reach the creator, verified 2026-12-05

Measured on the local stack (`clipdesk_discover`), not assumed:

| Fact | Value |
| --- | --- |
| Research runs, last 24 h | 19 ended, **0 ideas saved** |
| Stored concepts / premises | 37 concepts + 13 premises, every one `unvalidated`, none selected |
| Why they stayed unvalidated | **Nothing ever read `creative_candidates` back.** `persist_creative` writes once; ideas were only saved from the run's in-memory list at its save step. A run that stopped earlier orphaned them. Not the curiosity gate. |
| Why runs stopped | 13 `budget_exhausted` inside the ideate call (budget 90 s on the running API; the call itself averaged **253 s over 29 jobs**); 5 `ai_unavailable`; 5 `no_evidence` |
| Why `no_evidence` | every source failed in the same minute: YouTube rate limited, GDELT TLS timeout, Stack Exchange backoff, Tavily 25 s deadline, Exa daily share used, GitHub no response. SearXNG answered when it was reached. |

Fixed and verified:

| Change | Evidence |
| --- | --- |
| `api/app/candidate_recovery.py`: validates each stored concept on its own (structure, then `creative.defects`) and saves usable ones as ideas with `qualification.state = "exploratory"` and provenance. Never regenerates, never marks qualified, keeps only cited sources. | `tests/unit/test_candidate_recovery.py` (8) |
| Idempotent; at most 6 per topic per pass; the rest are held and a creator can ask for more | copy of the live DB: pass 1 created 8, pass 2 created 0 |
| Recovery applied to the local DB | **8 exploratory ideas** now exist (was 0); 28 concepts held; tables backed up first |
| A run that ends with no idea (normal end or out of budget) now delivers what it stored | hooks in `execute_topic_run`; full suite green |
| Quick budget 240 -> 420 s, and stage reserves now scale with the budget (a 420 s run was asked to reserve 450 s and stopped before retrieval) | `stage_tail_reserve`; `test_quick_run_saves_concepts_and_writes_no_script` |
| Creator dashboard: "Turn them into ideas" | Playwright click: POST 200, 2 ideas created, another creator gets 404, creator on the admin route gets 403 |
| Activity panel hides Now / Working on `/` and `/admin/overview` only | 20 captures clean |

| Gate | Result |
| --- | --- |
| Unit suite | **1695 passed, 2 skipped, 0 failed** (68 s, `clipdesk_unit`) |
| TypeScript | clean |

Not done: no real model run was executed in this pass, so "Quick saves ideas"
is proven by the unit pipeline test, not by a live run. A model reply that
arrives after its run was stopped is still discarded (the job finishes on the
device; its result is not read back). Keyless discovery, the 13-topic batch,
Golden Time auto-recovery and the remaining dense pages are not started.

## Admin and creator dashboards rebuilt, verified 2026-12-05

Two desks from one navigation model (`web/components/chrome/nav-model.ts`).
Creators get twelve rows; platform admins also get a ten-row command center
behind a "My desk / Command" switch. Old admin URLs redirect to their section.

| Gate | Result | Evidence |
| --- | --- | --- |
| TypeScript | **clean** | `cd web && npx tsc --noEmit -p .` exit 0, on the branch and on `main` after the merge |
| Production build | **exit 0** | `next build`; all new routes compiled |
| New backend tests | **8 passed** | `tests/unit/test_admin_command.py` |
| Role isolation | **74 checks, 0 failed** | creator gets 403 on 12 admin API routes and a redirect on 10 admin pages; signed-out gets 401 / `/signin`; one creator cannot read or start research on another's channel |
| Screens | **88 captures OK** | 22 routes x 1440x900 and 390x844 x light and dark: no horizontal overflow, one `h1`, no console errors (`scripts/dashboard_shots.py`) |
| Full unit suite | **not run** | only the new test file was run in this pass |

New, read-only, admin-only: `GET /admin/command` (creators, channels, ideas and
scripts produced, research success rate, median time to first idea, job times,
model throughput, failure causes) and `GET /admin/command/channels` (roster with
versions, readiness and counts; no persona, strategy or script text).

Not built or not confirmed, stated on the pages themselves:

- Admins can start research only on channels they own (`/me/channels/...` is
  owner-scoped). No cross-tenant write route was added.
- Suspend / restore an account: `PATCH /admin/users/{id}` only changes role.
- Editing Brain memory: no endpoint; memory is read-only on `/brain`.
- YouTube performance (views, CTR, retention): not read by the app; shown as Planned.
- MCP integrations, per-tool permissions, editable fallback order: not built.
- `GET /admin/research/health` and `/quota` return 422 (same route-order defect
  as `/searxng`); the Research page reads `/admin/operations` instead.
- On seed rows, deepen / generate script / approve / start production were
  refused by server guards (422 / 409), so only "Not interested" was confirmed
  end to end in a browser. Assistant chat was not seen to answer (no device paired).

## Deployment safety: release directories + exclusive lock, 2026-12-05

The old path rebuilt `web/.next` **in place** while the web process was serving
from it. Several sessions deploy to the same host, and that race took the site
down twice (root 000, connection refused).

`scripts/deploy-release.sh` removes the whole class of failure:

| Property | How |
| --- | --- |
| Exclusive lock | `flock` on `~/apps/dare-engine/deploy.lock`, held for the whole host-side run; a second deploy refuses (`REFUSED: another deploy holds …`) |
| Unique releases | `releases/<utc-ts>-<shortsha>/`; the build happens there, never in the serving directory |
| Build before switch | `npm run build` + static/public copy complete in the staging release first |
| Health before promotion | the new release is started on a staging port (`3211`) and must answer `/signin` before it can go live |
| Atomic switch | the active target is a symlink (`web/.next/standalone`) swapped with `ln -sfn`; the previous release stays intact |
| Automatic rollback | if the live health check fails, the symlink goes back and the previous release is restarted |
| History + identity | `releases/history.tsv` records id, commit and time; every build writes `.release-commit` |
| Retention | the last ten releases are kept; the active one is never deleted |

The first run migrated the pre-existing in-place directory to
`releases/legacy-20261205T150420Z`, so the swap is atomic from then on.

Verified: build green in the staging release, staging health 200, promote, live
health `root 200` / `signin 200`. Recovery used: stop → sync → build → start.

**Known conflict:** another session still deploys in place
(`rm -rf web/.next` + rebuild), which removes the symlink. Until that session
uses this script, releases can be clobbered. The lock only protects deploys that
take it.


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







---

Updated 2026-12-05 (intelligence bottleneck diagnosed and halved, progressive
candidate persistence, deliverable-named research modes, independent job
heartbeats).

## The intelligence bottleneck, measured and repaired

The previous real run spent ~620 s in ideation and saved **zero** ideas. Two
independent causes, both reproduced and fixed:

| Cause | Measurement | Fix |
| --- | --- | --- |
| The generation contract used enums the model does not respect | `schema mismatch: 'MYTH_TESTING' is not one of [...]` discarded a reply with four good concepts; a second call returned five items and `5 is greater than the maximum of 4` discarded it too | enums removed from the generation contract (`playbook.archetype_of` maps an unknown value from the title); `maxItems` allows a little more and the code keeps the ceiling |
| The premise tournament asked for 16 verbose premises | 204.7 s for the call, 8,583 completion tokens | 6–8 premises, length caps on title/premise, a `max_tokens` ceiling |

Measured again on the same evidence and model (`scripts/bench_ideation.py`):

| Stage | Before | After the contract fix | After the size fix |
| --- | --- | --- | --- |
| `premise_tournament` | 204.7 s, 12 premises, 8,583 tok | 177.4 s, 6,707 tok | 223.5 s, 6,137 tok |
| `topic_candidates` | 359.8 s, **0 candidates (fallback)** | 195.2 s, 2 candidates | 249.3 s, 8,417 tok |
| total | **564 s, zero ideas** | 373 s | **473 s** |

The size fix removed the *failure* (zero ideas → real candidates). It did not
make the two calls cheap, because this machine sustains only ~31 tok/s while it
is busy: 14,554 completion tokens ÷ 473 s. The mission's four-minute idea target
is therefore **not met**, and the honest number is that two sequential
production-shaped calls cost ~8 minutes on this hardware. The next lever is
removing a call (one compact generation instead of tournament-then-develop) or
running them concurrently — not raising the budget again.

A brevity instruction and a `max_tokens` ceiling were added after this
measurement; length caps were deliberately kept out of the candidate schema
because a long field must not invalidate a whole reply (a regression test pins
that). The tournament's own length caps were then measured doing exactly that —
a 220-character premise failed a `maxLength` of 200 and the whole tournament
reply was discarded — so they were removed too and brevity is asked for in the
instruction instead. **The rule now pinned by two regression tests: the
generation contract requires structure and vocabulary-free fields, never
length.**

### Verified

| Gate | Result |
| --- | --- |
| Unit + security suite | **1612 passed, 3 skipped, 0 failed** |
| `tsc --noEmit` | clean |
| Candidate persistence | two identical writes leave one row (idempotent upsert); a real run that later exhausted its budget still left **7 premises and 2 concepts** stored and inspectable |
| Job heartbeat | a long job's `heartbeat_at` advances every ~20 s during a model call |

The reported 87.7 tok/s **is** reproducible: warm probes run 95–118 tok/s. The
first call after an idle period pays the model load (64 s for a 1,229-token
prompt). The cost is therefore **output volume × sequential calls**, not
throughput — 6,707–7,372 completion tokens per call at ~40 tok/s when the
machine is otherwise busy.

### Progressive candidate persistence (mandate §2)

New table `creative_candidates` (migration `0100`) plus
`intelligence.persist_creative` / `list_creative`: every premise and concept is
written the moment the model returns it, with its stage, fingerprint, raw
payload and a `validation` field (`unvalidated` / `valid` / `rejected` /
`failed_schema`). `run_premise_tournament` and `generate_with_user` persist
before any ranking, gating or budget check, so a later failure cannot discard
them. `GET /me/channels/{id}/candidates` exposes them and Discover shows them
under "Stored concepts" with the validation state — an unvalidated premise is
labelled as such, never presented as a recommendation.

### Research modes, named for the deliverable (mandate §3)

`quick` (ideas only, 240 s), `standard` (research + qualified concepts, no
script), `complete` (research, concepts, scripts, packages), `deep` (wider,
1500 s), `autonomous` (recurring edition, 600 s). `daily` still resolves to
`standard` so an existing client keeps working. `mode_script_limit` returns 0
for `quick`, `standard` and `autonomous`: script generation is never forced on
a request for ideas.

### Independent job heartbeats (mandate §6)

A job's `heartbeat_at` was stamped once at claim time, so a job spending ten
minutes in a model call looked stale to every peer while it was still working.
`research_worker` now runs a per-job heartbeat thread (20 s, clearly faster
than the stale window) and stops it in a `finally`.

### Keyless video references (mandate §5)

The creator's reference channels already expose a public upload feed
(`youtube.com/feeds/videos.xml?channel_id=…`), read with no key. Those records
were discarded as "not YouTube". `_persist_discovered` now accepts a
`feed.entry` record whose URL is a YouTube watch/shorts link, so a keyless run
produces real video references and therefore a video brief.

## Earlier this session

## Isolated dev lifecycle + keyless + live model, verified 2026-12-05

| Gate | Result | Evidence |
| --- | --- | --- |
| Dev stack lifecycle | **implemented** | `scripts/dev_stack.sh up\|down\|restart\|status\|health\|logs`; per-database runtime dir `.dev-<db>/`; pidfiles; refuses a port it did not start; refuses a non-local `DATABASE_URL` |
| Manual env setup | **removed** | shims, storage, uploads, logs and pidfiles are created in one gitignored dir; `.dev/` and `.dev-*/` are ignored |
| Accidental production DB | **guarded** | `refuse_remote_db()` exits on a non-loopback host and warns when the repo `.env` points elsewhere |
| SearXNG (keyless) | **up + fixed** | `dev_stack.sh searxng up`; `docker-compose.dev.yml` publishes the gateway; fixed the missing `SEARXNG_CONTACT_URL` that stopped the Wikimedia engines registering |
| Keyless engine certification | **37 real evidence records** | `scripts/dev_keyless.py` with `YOUTUBE_API_KEY=""`: planned `gdelt, github_issues, stackexchange, searxng, tavily, exa, firecrawl`; providers `{github_issues:10, searxng:10, exa:9, stackexchange:8}`; YouTube honestly skipped |
| Real local model | **qwen3.6:35b-mlx** | `DEV_LLM=ollama` profile; `ai_usage` records the 35B on `topic_candidates` |
| Discover states | **8 screenshots** | populated (52 cards), reference detail, loading, partial, rate-limited, error, no-channel, and 1920/1280/1024/390 — `benchmarks/screenshots/discover-2026-12-05/` |
| Accessibility | **PASS** | `tests/screenshots/a11y.py` with axe-core: 0 serious/critical on `/discover` at phone/desktop × dark/light |
| Duplicate-key defect | **found + fixed** | a video discovered under two topics rendered twice; the endpoint now picks one topic per `video_id` and the UI dedupes defensively |
| Link-contrast defect | **found + fixed** | `right-rail.tsx` "Device setup" was colour-only; now always underlined (axe `link-in-text-block`) |

### Real-model latency, measured 2026-12-05 (qwen3.6:35b-mlx)

A `daily` run (900 s budget) on the topic "video editing experiments":

| Stage | Measured |
| --- | --- |
| retrieve | **13.8 s** (43 evidence records, 20 video references, 18 channels) |
| demand | 1.2 s |
| ideate (candidates + premise tournament) | **~620 s** |
| outcome | `budget_exhausted` at `qualify` — 267 s left, 270 s reserved |
| model output | `premise_tournament`: 2,063 prompt tokens → **8,583 completion tokens** of real structured premises |

So the model is not the throughput problem (87.7 tok/s measured): **prompt
evaluation plus the number of sequential model stages is**. The mission's
targets — first evidence <60 s, first idea <4 min, first script <7 min — are
**not met** by this local configuration, and the run preserved its partial
results (43 evidence, 20 references, the brief) rather than reporting success.
`quick` mode (90 s) is not viable for a real run at all; `daily` is the honest
mode.

### Findings from the live runs

* The **quick** run budget (90 s) is too tight for a real retrieval: a run with
  33 videos and SearXNG reached `budget_exhausted` at `ideate`. `daily` (900 s)
  is the honest mode for a real certification.
* A keyless job stalled at `retrieve` with a frozen heartbeat and needed a
  restart. The engine path itself is verified directly
  (`scripts/dev_keyless.py`); the job-level stall is recorded as an open defect.
* YouTube answered **HTTP 429** for a stretch; the planner recorded
  `rate_limited: http 429` per query and produced no invented references. It
  recovered later (33 videos on the next run).
* `searxng` needed `SEARXNG_CONTACT_URL`; without it the Wikimedia engines
  refuse to register and every query silently returns nothing.

### Honest remaining blockers

0. **`web/node_modules` is empty in the main tree** (the concurrent session is
   reinstalling), and this worktree's `web/node_modules` is a symlink to it — so
   `next dev` / `next build` cannot run here right now. Every web change in this
   branch was typechecked and built before that happened; the browser pass could
   not be repeated afterwards.
1. **No live worker pair.** The dev stacks run `EXECUTION_MODE=LOCAL_DIRECT`
   with Ollama, which is real inference but not the production remote-worker
   path.
2. **Keyless topics get no video brief.** The brief needs a video-lane attempt;
   with no YouTube key there is none, so the topic shows "No brief yet".
3. **The `clipdesk-ui` restyle is foundation-only.** The token blocks in
   `web/app/globals.css` now carry the mandated porcelain / graphite / lime
   values, `hi`/`hi-ink` are Tailwind colours, Bricolage Grotesque + Instrument
   Serif are loaded in `app/layout.tsx`, and headings use the display face.
   `/discover`, `/`, `/landing`, `/channels`, `/research` and `/lab` were
   re-screenshotted in dark and light with **0 console errors** and `/discover`
   passes axe at four size/theme combinations. The remaining pages on the
   skill's list have not been individually reviewed; `docs/ui/restyle-ledger.md`
   does not exist yet.
4. **Not committed.** Everything is in `/Users/mac/Desktop/products/clipdesk-wt`.

## Discovery v2 + Discover workspace, verified 2026-12-05

## Discovery v2 + Discover workspace, verified 2026-12-05

Continues the YouTube-first correction. The first version searched five query
families with `order=viewCount` inside a 30-day window; a live run returned eight
references and the brief showed whole angles missing.

| Gate | Result | Evidence |
| --- | --- | --- |
| Search strategies | **implemented + tested** | `video_discovery.STRATEGIES`: `evergreen` (viewCount, unbounded), `recent` (date, 21 d), `relevance` (relevance, unbounded). The 30-day window that hid the canon is gone. |
| Adaptive allocation | **implemented + tested** | `allocate()` re-orders the remaining budget toward the strategy that has produced relevant evidence; an empty family no longer consumes its slot. |
| Per-query metrics | **implemented + live** | `counts["per_query"]`: returned / unique / duplicates / relevant / matched_terms / information_gain / units / latency. A live run reported 5 queries, 500 units, 19 unique, 16 relevant. |
| Quota planner | **implemented + tested** | `search_budget()` spends only `10,000 − used − 2,000` reserve; `connectors.youtube_units_today()` reads the ledger; `youtube_search` now ledger its 100 units. An unreadable ledger means no searches. |
| Research brief | **migration 0099 + live** | `research_briefs` per topic: video landscape, channel landscape, formats, repeated premises, underexplored questions, audience problems, opportunities, limitations. Written by a real run (`brief: true`). |
| Reference provenance | migration 0099 | `discovered_videos.strategy` + `matched_terms`. |
| Discover workspace | **built + screenshot-verified** | `web/app/discover`, `web/components/discover.tsx`; nav entry "Discover". Filter/sort/save/compare/add-reference-channel all call real endpoints. |
| Reference detail | **built + screenshot-verified** | `web/app/discover/[videoId]`, `web/components/video-reference.tsx`; metadata, research context, related, and an explicit "what this is not" panel. |
| Live pipeline → references | **19 real videos / 19 channels** | a real `POST /me/channels/{id}/research` run stored 37 evidence records, 19 YouTube references and the brief, then stopped at `ideate` (no paired model). |
| Browser | **0 console errors** | `scripts/shoot_discover.py`: Discover at 1440×900, a reference detail, and the 1920/1280/1024/390 matrix. `benchmarks/screenshots/discover-2026-12-05/`. |
| Unit + security suite | **green** | `pytest tests/unit tests/security` — **1609 passed, 3 skipped, 0 failed** |
| Contract + web types | **regenerated** | `contracts/openapi.yaml` (358 paths) + `web/lib/api-types.ts`; `tsc --noEmit` clean |

### Defects found and fixed this sprint

| Defect | Fix |
| --- | --- |
| A topic with a long keyword list spent the whole 5-query plan on keywords, so the challenge / comparison / question angles never ran | keywords are capped at 2 and interleaved with the angle families (`MAX_KEYWORD_QUERIES`) |
| The YouTube lane was one task per family, so a family that raised never reached the run's status sink or the cross-run circuit | the lane is a single adaptive `discover()` call; failures report through `connectors.note_provider_failure` |
| `youtube_search` never ledger its 100 units, so the quota planner could not see the dominant cost | `record_youtube_units(100)` on a successful `search.list` |
| The pipeline tests stubbed the provider ledger to `None`, which the video lane reads as "no proven capacity" | tests state the day is unspent; the honest production default is unchanged |
| A rate-limited key answers 200 with no items, so a 429 looked exactly like "nothing matched" and the brief said nothing | `discover` reads the connector's own status (only when this call wrote it) and records `rate_limited: http 429` per family and in the brief's limitations |

### Honest remaining blockers

1. **No live end-to-end creative run.** The local run reaches the retrieve
   checkpoint and writes references + brief, then stops at `ideate` because no
   model is paired. Re-pair the Mac worker (Settings → Devices → connect code).
2. **YouTube rate-limited during verification.** After the live run the key
   began answering HTTP 429; the planner correctly reported zero yield rather
   than inventing references. Retry later in the day.
3. **Creator notes on a reference are not stored.** The detail page says so
   plainly instead of pretending.
4. **Not committed.** Work is in the isolated worktree
   `/Users/mac/Desktop/products/clipdesk-wt` so the concurrent session's edits
   in the main tree are untouched.

## YouTube-first discovery v1, verified 2026-12-05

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

## Router correctness + Golden Time, verified 2026-12-05

| Gate | Result | Evidence |
| --- | --- | --- |
| Unit suite | **1690 passed, 3 skipped, 0 failed** (70 s) | `pytest tests/unit tests/security` on `clipdesk_unit` |
| Router kind coverage | **40 kinds mapped**, drift-guarded | `tests/unit/test_model_router.py::test_every_job_kind_in_the_codebase_has_a_capability` AST-scans every `run_ai`/`complete_json` call |
| Residency | a loaded model is reusable past the free-memory check | `for_stage` reads `/api/ps`; `ideate` → 35B at 10 GB free, `suggest` → 4B |
| Golden Time | **live, measured** | `GET /system/golden-time`: 4.5 GB free, 27 GB swap, AC, load 8.45 → balanced reports both blockers |
| Mode control | **round-tripped** | `PUT /system/golden-time {mode: paused}` → read back `paused`, restored to `balanced` |
| TypeScript | my files clean | the only `tsc` errors are the concurrent session's uncommitted `web/components/chrome/activity.tsx` |

### What was actually wrong in the router

1. **The flagship creative calls were routed as generic reasoning.**
   `premise_tournament`, `topic_candidates`, `topic_candidates_legacy`,
   `story_treatment`, `production_package`, `production_package_fill`,
   `lab_invent`, `lab_invent_retry`, `audience_opportunity`, `editorial_review`
   and `research` were missing from `kind_capability`; `cards`, `chat_answer`,
   `channel_context`, `pairwise_rank` too. Unknown kinds fall back to
   `reasoning` and the balanced profile, so the two calls that produce the
   product's ideas were not using the creative capability at all.
2. **A resident model was rejected when free memory dropped below its size.**
   `select` filtered on `size > available_gb` unconditionally. On a machine with
   the 35B loaded and 10 GB free, the router discarded the warm model and fell
   back to the 4B. `for_stage` now reads the real resident set and a resident
   model bypasses the fit check — its weights are already paid for.

### Golden Time (mandate §6/§7)

`api/app/golden_time.py` + `GET`/`PUT /system/golden-time` + the dashboard's
Autonomous card.

- Observes **real** resources: free memory (`vm_stat`), swap in use
  (`vm.swapusage`), load average, power source (`pmset`), human idle time
  (`IOHIDSystem.HIDIdleTime`) and the models Ollama holds (`/api/ps`). A probe
  that cannot be taken is `null` and is shown as `—`, never invented.
- Priority classes P0–P7: a click, interrupted work resuming, an approved idea
  awaiting its script, topic research, scheduled channel research,
  competitor/reference intelligence, persona maintenance, evaluation.
- Modes: `interactive` (only the click), `balanced` (P0–P3), `maximum` (P0–P6),
  `overnight` (all), `paused` (nothing new).
- Heavy **background** work (P2+) is gated on free memory, swap and load with a
  per-mode threshold. P0 and P1 are the user's own work and are not
  resource-gated — that distinction is what keeps four runner tests from
  depending on the host's memory.
- Enforced twice: the scheduler consults admission before each background
  sweep, and a claimed job the machine cannot take is returned to the queue
  unattempted (`defer`), so nothing is lost and nothing retries forever.

### §4 measurement (real, this machine, `qwen3:4b`)

| Call | Latency | Prompt | Completion | Rate | Output |
| --- | --- | --- | --- | --- | --- |
| `premise_tournament` | 304.0 s | 2,152 | 6,447 | 21.2 tok/s | 6 premises, 4 winners |
| `topic_candidates` | 288.7 s | 2,889 | 6,262 | 21.7 tok/s | 2 candidates |

Two findings that change the plan:

- **The 4B is slower here, not faster.** The same two calls cost ~473 s on the
  35B and ~593 s on the 4B, and the 4B returned **2** candidates where the 35B
  returned 2–6. Routing creative work to the smallest model is not a win on
  this hardware under this memory pressure.
- **A trivial answer costs 161–213 completion tokens** (`"ok"` → 171). The
  reasoning models are thinking on every call, and Ollama's OpenAI-compatible
  endpoint does not honour `think: false` for `qwen3:4b` — with `think:false`
  the reasoning is emitted *into* `content` (161 tokens, content = "Hmm, the
  user just asked me…"), with `think:true` it is separated (`thinking` 772
  chars, content "ok"). Neither removes it.

### Follow-up: `think` is not the lever, and the fit check was on weights

Two controlled experiments the same day:

1. **`think` has no measurable effect.** The same tournament schema, same model,
   three calls: `think=false` 72.6 s / 3,606 completion tokens, `think=true`
   64.0 s / 3,606, unset 70.1 s / 3,606. Identical token counts. `think:false`
   was already being sent; it changes nothing, so reasoning is not the cost
   driver — context is.
2. **The router fitted on weights, not on load.** With `qwen3:4b` resident,
   `/api/ps` reported `size_vram` **12.56 GB** against 2.5 GB of weights (Ollama
   allocates the 65,536-token window up front). `model_router.footprint_gb` now
   uses a measured `footprint_gb` when the registry has one and a KV-grossed
   estimate otherwise, and the Models page marks an estimate "est".

Also landed: ideas-only modes (`quick`, `standard`, `autonomous`) no longer run
the premise tournament. It measured 304 s / 6,447 completion tokens and its
winners only steered the develop call that produced the ideas anyway; it is a
before-scripts comparison, so `complete` and `deep` keep it.

**Honest conclusion for §4:** the 4B is *slower* than the 35B on this machine
(593 s vs 473 s for the same two calls) and returned 2 candidates where the 35B
returned 2–6. Routing creative work to the smallest model is not a win here.
The 2,000–3,500-token target is not met by model choice; it needs the evidence
context compacted, and that is a quality-sensitive change that must be measured
before it becomes the default.

## Creative direction: curious videos, reach potential, 2026-12-05

Owner direction, verbatim: *"it could be any idea but we need to make it like a
curious video"* and *"each idea generated on our platform should have potential
to reach million views"*.

| Change | Detail |
| --- | --- |
| Curiosity is now a **gate** | `qualification.CURIOSITY_FLOOR = 2`; a candidate rated under 2/4 is preserved with the `low_curiosity` gate and retry advice, not dropped. It is deliberately *not* in `RESCUE_BLOCKERS`, so a soft-gated concept can still be shown with its reason. |
| Prompt contract | The concept rules and the premise tournament now require *a question whose answer is not obvious, never a subject overview*. |
| Reach potential score | New 0-4 `reach_potential` dimension: broad curiosity, a scale a stranger can feel, an everyday subject, a payoff that travels. Feeds `rank_premises`, so higher-potential ideas lead. |
| Breakthrough Pulse | `creative_requirements` gains `mass_reach_potential`; `certification.measure` gains `reach_potential`. |
| Honesty | A title containing "million views", "viral" or a view count is a `GENERIC_TITLE` defect; the contract says "potential, not a promise: never claim, predict or imply a view count". No predicted number is shown anywhere. |

Compactness: the two owner-directed rules add ~195 characters to the ideation
contract. The soft ceiling in `test_ideation_instructions_are_compact_and_keep_every_rule`
moved once, 5100 → 5400, with the reason written in the test; the new rules are
in its required-token list so they cannot be dropped silently.

**Keyless video blocker fixed.** A reference channel could only be created via
the YouTube Data API, so with no key a deployment could never add the reference
its video lane depends on. A channel id or `youtube.com/channel/UC…` URL now
resolves keylessly; a bare handle still uses the API. Measured keyless run:
29 evidence items, 0 videos — SearXNG's approved engines are API-permitted and
carry no video lane by design, so reference feeds are the keyless video source.

## Creative quality: measured, 2026-12-05

### The tournament, benchmarked against single-pass generation

Same topic, same model, measured on this machine:

| Path | Latency | Completion tokens | Candidates |
| --- | --- | --- | --- |
| premise tournament → develop (old default) | 304.0 s + 288.7 s = **592.7 s** | 6,447 + 6,262 = **12,709** | 2 |
| develop only (new default for ideas-only modes) | **288.7 s** | **6,262** | 2 |

The tournament's six premises only *steer* the develop call, so for
quick/standard/autonomous the second call bought nothing measurable. complete
and deep still run it, because they go on to scripts.

### A live ideation pass after the curiosity gate

`intelligence.ideate` on a stored topic (`standard ideas probe`, 15 evidence
items, `qwen3:4b`), logging every call:

| Round | Kind | Completion tokens | Latency |
| --- | --- | --- | --- |
| 1 | `topic_candidates` | 6,262 | 288.5 s |
| 2 | `topic_candidates` | 7,793 | 429.4 s |
| 3 | `topic_candidates` | 8,846 | 357.7 s |

Three rounds, not one: the gate rejected the opening ideas and the recovery
loop spent two more calls. Completion tokens *grew* each round (6,262 → 7,793 →
8,846) because each retry adds the rejected titles and their reasons to the
prompt. That is the cost of gating, and it is the next thing to fix: a gate that
costs 1,075 extra seconds to recover is not obviously better than the gate it
replaced.

### UI verification (§7 fallback: local Playwright)

`scripts/shoot_autonomous.py` (the in-app browser cannot reach a local dev
stack): signs in through the real API, drives the real dashboard at 1440×900 and
390×844 in both themes via the app's own `?theme=` override, and writes four
screenshots plus a manifest. **Zero console errors.** The captured
`GET /system/golden-time` payload the page rendered:

```json
{"mode": "balanced", "available_gb": 3.9, "swap_used_gb": 29.0, "power": "ac",
 "resident_models": ["qwen3:4b"],
 "blockers": ["Only 3.9 GB of memory is free; balanced mode needs 6.0 GB for a model call.",
              "Swap is 29.0 GB in use (limit 24.0 GB); the machine is already under memory pressure."]}
```

## Single deployment, 2026-12-05

The host now carries **one** deployment: `web/.next/standalone` (in place).
All `releases/*` and `legacy-*` directories were pruned; `releases/` holds only
`history.tsv`.

The site had been showing "Application error: a client-side exception" because
the serving directory had **no `.next/static`** (33 chunks were present in
`web/.next/static` but never copied into `standalone`). Copying them fixed it:

```
cp -R web/.next/static web/.next/standalone/.next/static
cp -R web/public      web/.next/standalone/public
```

Verified in Chromium: `/signin`, `/`, `/landing` render their real content, zero
page errors, zero 4xx; the only console entry is the Cloudflare `beacon.min.js`
CSP refusal (third-party, not app code).

`scripts/deploy-release.sh` remains the safe path (release dir, lock, staging
health, atomic symlink, rollback) but was **not** used for this fix, to keep a
single in-place deployment as asked.

## Curiosity gate calibration, 2026-12-05

The first version of the gate rejected **everything** and cost 2,075 s of
recovery calls. The scorer was the problem, not the model.

| Observation | Detail |
| --- | --- |
| 12 real concepts, original scorer | all **curiosity 0**, reach 0 |
| Root cause | the model puts the question in the **hook** ("Why does your AI probe change when you ask a different question?") and a flat statement in the **premise**. The scorer read only the premise, and a flat-premise penalty of −2 zeroed every remaining signal. |
| Fix | tension and the whether/which/does/if/why/what test read title + hook + premise; the flat-premise penalty is −1 and does not apply when the hook or title asks a real question. |
| The same 12 concepts, after | seven **1**s and five **2**s |
| `CURIOSITY_FLOOR` | **1** — the empirical line between a real question and a subject. Raising it needs human judgements, not intuition. |

A parallel fix: `complete_json` gave each attempt its own full timeout, so a
stalled provider turned one bounded call into two — a run waited **14+ minutes**
on a reply that never came. The retry now spends only what remains of a single
budget (`test_the_retry_shares_one_budget_rather_than_restarts_it`).

## UI: the Autonomous card was on a dead route

`/` renders `CreatorToday`; `dashboard.tsx` is imported nowhere. The card was
therefore invisible to every creator, including a first-run user — the person who
most needs to turn autonomy on. It now renders on the live route, unconditionally
once data is loaded.

A visual review (delegated, text findings only) also caught that the selected mode
pill was a **second lime fill competing with the primary CTA**, against the
design system's one-accent rule. It is now the secondary graphite treatment.

Screenshots: `benchmarks/screenshots/autonomous-2026-12-05/` — dashboard and the
Autonomous card at 1440×900 and 390×844, both themes, manifest with the real
`GET /system/golden-time` payload, **zero console errors**.

The reviewer's low-contrast estimate on the muted labels was checked numerically
and does not hold: `#5c5851` on porcelain is **6.32:1**, on paper 6.72:1, on
surface-2 5.68:1; dark `#a9a49b` on graphite is 7.37:1.

## UI review of the Autonomous card, 2026-12-05

A delegated visual review (text findings only, three shots) found two real
defects, both fixed:

| Defect | Fix |
| --- | --- |
| `ring-danger/20` does not compile for this colour, so it silently fell back to Tailwind's default ring `rgba(59,130,246,.5)` — a **blue border on a coral box** in both themes | box is `bg-surface` + `text-danger` + full-strength `ring-danger`; the ring now resolves to the danger colour |
| `--danger` on `--danger-soft` is **4.17:1**, under the 4.5:1 bar for small text | `bg-surface` gives **5.05:1** light / **6.15:1** dark |

The card also drops its lime `live` dot for the word "live"/"paused" in the
header meta, so lime is not competing with the page's primary CTA.

The review's "refresh button overlaps the queued count" is a capture artifact:
the app's `position: fixed` launcher is painted at its viewport position in a
full-page screenshot. The harness now captures the card in the viewport too.

Also measured: the same `blue ring` bug affects `InlineError` and anywhere else
`*-<color>/<opacity>` is used on a theme colour — worth a repo-wide pass.

## The machine cannot currently serve a model

The re-run ideation pass never got a reply: no `ai_usage` row, Ollama unloading,
**1.27 GB free and 31.5 GB of 32.8 GB swap in use**. The 4B occupies 12.6 GB
resident. This is the same wall as the whole session, and it is why the
13-topic batch, the credential-free run and a fresh creative measurement could
not be completed here.

Golden Time now refuses heavy background work in exactly this state rather than
queueing work the machine cannot carry — which is the intended behaviour, and the
reason the earlier creative measurement is the last one this hardware produced.

## 2026-12-05 later — inference repaired, keyless video solved, batch executed

Full detail and artifacts: `docs/brain-final-optimization-report.md`.

| Item | Measured result |
| --- | --- |
| Inference context | `qwen3:4b` 12.56 GB at a 65,536 window → **5.06 GB at `num_ctx=16384`** |
| Thinking off + schema format | 413.6 s / 10,289 completion tokens → **35–39 s / ~1,100 tokens**, schema valid |
| Certification harness defects | fixed `max_tokens`/`think` TypeError and a 300 s DB-reconnect stall (root cause, offline DB stub) |
| Keyless video | 4 seeded reference channels → **11 real uploads** + brief, strict keyless, no credentials |
| 13-topic batch | **13/13 durable terminal runs** (9 partial, 4 failed); every failure reason recorded |
| Empty ideas | traced to `LLM unreachable: Connection refused` on a single shared Ollama slot, not to gates; re-run deferred |
| Test collection | `pytest.ini` importlib mode fixes 4 same-basename collisions: 1,798+4 errors → **1,852 collected, 0 errors** |

Not done here: weakening any quality gate; unloading unrelated processes;
force-clearing swap; deploying.

## Memory, keyless config and theme tokens, 2026-12-05 (later)

### 1. The model's memory was the context window

| Fact | Before | After |
| --- | --- | --- |
| `qwen3:4b` resident (`/api/ps size_vram`) | **12.56 GB** at context 65,536 | **3.88 GB** at context 8,192 |
| System memory free | 24% | **61–78%** |
| Swap in use | 30.6 GB of 31.7 GB | 22.2 GB of 23.6 GB |

Ollama's OpenAI-compatible endpoint **ignores `num_ctx`** (8192 requested → 65,536
allocated → 12.56 GB). Only the native `/api/chat` honours it. Clipdesk's calls
are 3–12k tokens, so the window is a memory decision, not a capability one.
`OpenAICompatibleLLM` now uses `/api/chat` when the provider is local, with
`OLLAMA_NUM_CTX` (default 16,384), and maps the reply to the OpenAI shape so
parsing and instrumentation are unchanged. The OpenAI-compatible path is
untouched when the provider is not local.

### 2. Credential-free configuration now holds

Pydantic reads `.env` at import, so scrubbing the process environment did
nothing — the "keyless" run still resolved YouTube, Tavily, Exa, Firecrawl,
SocialCrawl and RAWG. Two independent locks, applied before import:

- `CLIPDESK_ENV_FILE` selects the dotenv source; `deploy/keyless/clipdesk.env`
  has no credentials.
- `KEYLESS_MODE=1` makes `keys.resolve`/`resolve_many`/`configured_many` return
  nothing, so nothing inherited or stored can be used either.

`scripts/dev_keyless.py` reports what actually resolves and exits non-zero if
any does. Regression tests prove normal mode still works, that the env file is
controllable, and that strict mode resolves nothing.

### 3. Keyless video-first certification — PASSED

A reference channel added from a bare channel URL (`UC…`) with **no API key**
(`references._resolve` now resolves a channel id or `/channel/UC…` URL
keylessly; only a bare handle needs the API). Running the real pipeline under
strict keyless:

```
strict keyless: True
credentials resolving: none
planned: ['gdelt', 'references', 'github_issues', 'stackexchange', 'searxng']
stored evidence: 10 | brief written: True
video_landscape: {"videos": 19, "channels": 19,
                  "formats": {"long": 4, "shorts": 15}, "limitations": 2}
```

### 4. Theme: colours with an alpha channel rendered nothing

Tailwind **v3.4** cannot apply `/20` to a bare `var(--x)`, and its ring palette
does not inherit the theme names. Measured before:

```
bg-surface-2/60 -> rgba(0, 0, 0, 0)          ring-danger/20 -> rgba(59,130,246,.5)
bg-danger/10    -> rgba(0, 0, 0, 0)          ring-danger     -> no ring
```

Every scrim, tint and soft badge using those classes was invisible, and every
themed ring was blue or absent. The colours that carry an alpha channel are now
`rgb(var(--x-rgb) / <alpha-value>)` (triplet declared for both themes) and
`ringColor` is explicit. `tests/unit/test_theme_tokens.py` scans the components
and fails if a colour is used with an opacity modifier or as a ring without that
backing.

### 5. Golden Time recovery

`golden_time.recover()` runs the lifecycle — observe, diagnose, release what
Clipdesk owns, reassess — and refuses to release while a job is active or when
the mode says stop. `POST /system/golden-time/recover` (admin) triggers it, and
the Autonomous card has a "Recover resources" action plus the last recovery
result.

## The real 13-topic batch, 2026-12-05

18 runs queued on one channel (`quick`), 4 inference slots. Durable outcomes
from `research_runs`:

| Status | Count |
| --- | --- |
| partially_completed | 9 |
| budget_exhausted | 9 |
| failed | 4 |
| still running at report time | 5 |

**13 creative candidates persisted**, and every topic with a finished run stored
evidence (10–15 rows) and a brief.

### The defect the batch exposed

`quick_run_budget_seconds` was **90 s** while the code comment above it said
"90 s was measured to be too tight for even that; 240 s is what the work needs".
Measured `stage_seconds` on the exhausted runs:

| Stage | Seconds |
| --- | --- |
| retrieve | 3.4 – 22.1 |
| **ideate (one model call)** | **134.0 – 172.1** |
| active total | 156 – 176 |

A single develop call costs more than the entire budget, so those topics could
never produce an idea. Fixed to 240 s with a test pinning it to the measured
floor.

### Retrieval quality is the other limit

Across the exhausted runs the providers that answered were `searxng`, `exa` and
`github_issues`; `youtube` was rate-limited (429) on every topic, `tavily`
returned 401, `gdelt` TLS-timed-out, `stackexchange` backed off, and
`firecrawl`/`exa` had used their daily share. `freshness` was
`INSUFFICIENT_EVIDENCE` and `authoritative` was 0 for several topics — the
evidence is thin and mostly secondary, which is exactly what the keyless lane is
for and what the reference feeds now supply.

## Context control, creative convergence, keyless expansion — 2026-12-05 (later)

### Every Clipdesk inference path now bounds its window

The audit found four Clipdesk-owned paths that reached Ollama with no
`num_ctx`, so they allocated the model's full 65,536-token window:

| Path | Fix |
| --- | --- |
| `worker/clip/local_scoring.py` | `num_ctx` from `task_num_ctx("scoring", …)` |
| `local/mlx_bridge.py` `vlm_describe` | `OLLAMA_NUM_CTX` in `options` |
| `local/research_local.py` | native `/api/chat` + `num_ctx` (it used the OpenAI-compatible URL, which ignores the window) |
| `scripts/benchmark_generation.py` | `NUM_CTX` in `options` |

`shared/llm.py` now owns one table, `CONTEXT_BUDGETS`, and `task_num_ctx(kind,
default)`. The client applies it from the `kind` argument every caller already
passes, so a new caller cannot forget it; unknown kinds keep the configured
`ollama_num_ctx`. `tests/unit/test_context_budget.py` scans every `.py` under
`api/ shared/ worker/ local/ scripts/` and fails if a file calls `/api/chat`
without `num_ctx`.

### Measured residency

| Model | 4,096 | 8,192 | 16,384 |
| --- | --- | --- | --- |
| `qwen2.5vl:7b` | 1.4 GB | 1.8 GB | 2.3 GB |
| `qwen3:4b` | — | **3.88 GB** | — |
| `qwen3:4b` at its full window | | | **12.56 GB @ 65,536** |

`scripts/bench_context.py detect` reads `/api/ps` and reports any model held
above Clipdesk's largest budget. On this machine it found `qwen3.6:35b-mlx` at
**23.5 GB / 65,536** and `qwen3:4b` at **12.6 GB / 65,536**, both loaded by
another client. Clipdesk reports them and does not unload them; the Models page
now shows a "Largest context" metric and the Activity probe carries
`model_memory` per model.

A full `bench_context.py run` is blocked by design: the paired device worker
holds the heavy lock (`could not take the heavy lock within 60 s`), and
`Guard` refuses to benchmark underneath real work.

### Creative convergence: the steer that never fired

The measured run (336 s, ten candidates, zero survivors) was ten wordings of
one question. Root cause: `steer_prompt` tested `"near_duplicate"` against the
**advice prose** ("it repeats another concept in the same answer"), which never
contains that string, so the different-question steer was dead. Three changes:

1. the retry payload now carries the raw `codes` and the premise; the steer
   reads the codes and prints the premise, so "do not reword this" is actionable
   at the level of the question;
2. `mechanism` is a real concept field (required, one of the 16 playbook ids)
   and a repeated mechanism inside one reply is rejected, making diversity a
   discrete, checkable axis rather than advisory text;
3. the strong recovery steer also fires when every rejection is a duplicate, not
   only when rescue is empty.

### Keyless video research grows

* `MAX_REFERENCE_FEEDS` 3 → **10**: a channel can hold ten references and only
  three were being read.
* New `channel_expansion` lane: the public upload feeds of channels already in
  `discovered_videos` for the topic, with the channel id stamped on each item so
  the set expands run over run. No key, no scraping; `_LANE_WIDTH`,
  `_SUFFICIENCY_KEEP` and `provider_unavailable` treat it as the separate
  publishers it is.

Suite: **1,758 passed, 3 skipped, 0 failed**; `tsc` clean.

### A stale worktree API was executing this stack's jobs

The first re-run on `:8012` reported `budget_seconds = 90` for `quick` runs even
though `config.py` says 420 and a fresh process computes 420. The cause was not
the code: the API on `:8010` (pid from an earlier session) runs from the old
worktree `/Users/mac/Desktop/products/clipdesk-wt`, whose `config.py` still has
`quick_run_budget_seconds = 90`, and it shares `DATABASE_URL=…/clipdesk_discover`
with `EXECUTION_MODE=LOCAL_DIRECT`. Its in-process scheduler claimed the
`research_topic.v2` jobs that `:8012` enqueued, so the runs were executed by
stale code and measured a budget that no longer exists.

`scripts/dev_stack.sh` has no fencing against a second stack on the same DB.
The honest fix used here is a separate database: `:8013` / `clipdesk_ctx`
executes the same jobs and reports `budget_seconds = 420`. The `:8010` process
was left running — it is not Clipdesk's to kill — and is recorded as a hazard
for anyone measuring on `clipdesk_discover`.

## The 13-topic batch on the bounded stack (`:8013` / `clipdesk_ctx`)

Fresh channel, `quick`, budget **420 s**, 13 topics, six runs per wave. No
`budget_exhausted` — the budget fix holds (the earlier batch exhausted 9 of 13).

| Outcome | Count |
| --- | --- |
| done | 3 |
| partially_completed | 6 |
| failed at `retrieve` | 4 |

| Topic | Status | Evidence | Candidates | Ideas |
| --- | --- | --- | --- | --- |
| AI image upscaling | done | 20 | 8 | 1 |
| DIY desk lighting | done | 9 | 8 | 1 |
| voice clarity experiments | done | 8 | 12 | 1 |
| emulator performance tests | partially | 11 | 7 | 5 |
| esports reaction time | partially | 8 | 7 | 4 |
| open source video editors | partially | 15 | 12 | 6 |
| budget vs professional microphones | partially | 6 | 0 | 0 |
| retro game restoration | partially | 5 | 0 | 0 |
| 3D printed camera rigs | failed | 0 | 0 | 0 |
| forgotten file formats | failed | 0 | 0 | 0 |
| mechanical keyboard sound tests | failed | 0 | 0 | 0 |
| old cameras revisited | failed | 0 | 0 | 0 |

### Mechanism diversity is now a real axis

`mechanism` is stored and deduped, and the batch used **9 distinct mechanisms**
(`unexpected_combination` 21, `everyday_frustration` 20, `myth_testing` 6,
`technology_behaving_unexpectedly` 5, `hidden_discovery` 3, `simple_invention` 2,
`playful_challenge` 1, `funny_misunderstanding` 1,
`before_after_transformation` 1). Per topic: open source video editors 5
distinct, AI image upscaling 4, DIY desk lighting 3.

`voice clarity experiments` is the remaining convergence: 12 candidates, one
mechanism, three wordings each of three questions. The rejected rows were not a
dedupe reference, so every round re-proposed a title the run had already been
shown. Fixed in `93717be` (`dedupe_concepts` now takes the run's rejected rows);
**not yet re-measured**.

### Retrieval is still the ceiling, and the keyless lanes had no seed

Every successful run's evidence came from **`exa`** (a paid provider), plus a
little `github_issues` and one GitHub blog RSS feed. `youtube` was rate-limited
(429) on every topic, `tavily` 401, `gdelt` TLS-timed-out, `stackexchange`
backed off, and `firecrawl`/`exa` exhausted their daily share partway through —
which is exactly when the four `failed` runs happened (`evidence_by_source` is
`{}` for all four).

`reference_channels` is **0** for a freshly attached channel and
`discovered_videos` starts empty, so the keyless `references` and
`channel_expansion` lanes had nothing to read. A new channel with no reference
channels and no stored videos has no keyless video evidence at all; the keyless
path needs a seed (a `UC…` id or a `/channel/UC…` URL, which `_resolve` accepts
without a key).

### Convergence fix, measured

Same topic, same bounded stack, after `93717be` (rejected rows are a dedupe
reference) and `7bf4959` (the steer forbids a spent mechanism):

| Run | Candidates | Distinct mechanisms |
| --- | --- | --- |
| before (`clipdesk_discover`, 90 s budget) | 12 | 1 |
| after rejected-dedupe | 3 | 1 |
| after the mechanism steer | 10 | 3 (`everyday_frustration`, `unexpected_combination`, `role_reversal`) |

The duplicate wordings are gone. Evidence was **2 items** on both post-fix runs
(the paid providers were exhausted by then), so the counts are thin and the
mechanism steer is measured on a starved run — a stronger run with real evidence
should be used before calling it settled.

## Scheduler interference — root cause and fix, 2026-12-06

**Root cause.** The repository `.env` (gitignored, not committed) carries
`DEPLOYMENT_ID=production-6d20f83f`. Every process whose cwd is the repo reads it
through pydantic's dotenv source, so every dev stack shared **one** job
namespace. The claim path filters on `payload->>'deployment_id'`, so a stale
worktree process (`clipdesk-wt`, old code, same repo `.env`) claimed and executed
the jobs another stack enqueued. `resolved_deployment_id` also derives from
`APP_ENV` + database host/name, so two stacks on one database would collide even
without the `.env` line.

**Fix.**

* `scripts/dev_stack.sh` exports an explicit `DEPLOYMENT_ID` per stack
  (`dev-<port>-<db>`). Process environment beats the dotenv source, so stacks
  started through the script are distinct even on one database.
* `api/app/scheduler_lease.py`: one scheduler per deployment. A
  `global_settings` row holds `{identity, expires}`; taking it is
  `SELECT … FOR UPDATE` then upsert, so two processes cannot both win. The
  scheduler loop renews it and skips its tick when another process holds it; a
  dead holder is replaced at expiry. The idempotent sweeper still runs in every
  replica.
* `GET /healthz/runtime` reports pid, build label, source digest, database
  host/name/kind, `deployment_id`, execution mode, scheduler identity, lease
  holder and whether this process holds it.
* `doctor` fails the deployment-id check when a non-production environment
  carries a production-looking explicit id, with the reason.

**Verified.** `:8013` reports `deployment_id: dev-8013-clipdesk_ctx`, holds its
lease, `LOCAL_DIRECT`, and its own source digest. Eight tests cover lease
contention, expiry takeover, per-process identity, a foreign deployment's job not
being owned, a stale contract not being owned, and the doctor guard.

**Not done:** the `.env` line itself was left in place — that file holds the
owner's credentials. Remove `DEPLOYMENT_ID=production-6d20f83f` from `.env` (and
set `EXECUTION_MODE=LOCAL_DIRECT` or a real per-stack id) so a bare `uvicorn`
does not rejoin the production namespace. The `:8010` worktree process was left
running; it is not Clipdesk's to kill.
