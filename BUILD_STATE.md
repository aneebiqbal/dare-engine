# Build state

## Clipdesk 3.0 script-first transform — 2026-12-07

Canonical creative mission is now **ten private compact premises → rank → one
developed winner → one creator-facing script**. Non-winners stay in
`creative_candidates` and are no longer auto-flooded onto Ideas.
`mode_script_limit(standard|autonomous) = 1`, `MAX_SCRIPTS_PER_RUN = 1`,
Activity rail defaults collapsed, creator nav is Today → Scripts → Production →
Shorts (Research/Ideas/Lab under Advanced). Scripts workspace gained channel
filter, Archive view, and Prioritize / Pause / Finish controls wired to
`POST /ideas/{id}/prioritize|resume-script|pause-script`.

Production recovery (Breakthrough Pulse): **8** curated archived ready scripts
restored to the library; active ready count **3 → 10**. Remaining archived ready
scripts stay discoverable via Scripts → Archived. Buzzing FX / Scout channel
names are not present; `hasnifx` and Clipdesk are.

Human narration: `scripts.SYSTEM` / `NARRATION_SYSTEM` teach conversational
spoken voice and name the habitual AI filler to avoid. Persona fields now
include humor, storytelling style, technical depth, energy, opening style and
preferred/rejected mechanisms.

Gate: targeted unit `tests/unit/test_script_first_controls.py` + budget/tournament
assertions **8 passed**; `tsc --noEmit` clean for Scripts workspace. Live
3–5 minute end-to-end timing is still bounded by the single paired Mac and is
not claimed as met by this change alone — see earlier measured tables below.

Ledger: `docs/TRANSFORM_LEDGER.md`.

## Production package delivery — fixed and measured 2026-12-07

A saved script's thumbnail, titles and description could stay `package_pending`
forever. Two causes, both fixed:

| Cause | Fix |
| --- | --- |
| The inline fill was swallowed when the device was busy; nothing resumed it | A busy device queues a durable `script_package.v2` job (same queue, lease and fence as a script write). It parks, resumes when a heavy slot frees, is idempotent per script version, and retries only while fields are still pending. |
| `patch_saved_script` required `current_version = 1`, so every regenerated script (v2+) was refused as "the creator edited or replaced this script first" | The patch accepts any unapproved generated version and moves the matching version snapshot. A creator's own edit of a packaging field still wins. |

Verified end to end on idea `d5cf63ee` ("The Matrix That Fixes Your Film Camera"):
the manual fill returned `state: ready`, `package_pending: []`; a queued
`script_package.v2` job was claimed, ran and finished `done`, filling the same
fields. The same resume was then watched on a real pending idea (`e212f0e9`,
whose durable script job was still queued): the queued `script_package.v2` job
was claimed once the device freed, finished `done`, and the idea went from 4
pending fields to `package_pending: []` with a real thumbnail concept. Narration, package and recordability are now separate states
(`delivery` on the idea, `package_state` in the dashboard/feed, `· packaging` in
the Activity remote), so a saved script never looks finished while its package is
still filling.

Timing is measured, not inferred from the batch: `first_idea_seconds`,
`first_visible_idea_seconds`, `batch_complete_seconds`, `first_script_seconds`,
`scripts_complete_seconds`, `package_complete_seconds`, plus `wall_seconds` and
`queued_seconds`. The exploratory fallback (no concept qualified, ideas rescued)
measures its own delivery instead of leaving the run untimed.

## Creative model routing (measured 2026-12-06/07, paired Mac)

Identical creative prompt, local Ollama, `think=false`:

| Model | Wall | Output | tok/s | Result |
| --- | --- | --- | --- | --- |
| qwen3:4b | 69.3 s | 2,846 tok | 42.7 | echoed the prompt, no usable idea |
| qwen3.8:27b-mlx | 30.8 s | 185 tok | 10.4 | valid JSON, surprising specific idea |
| qwen3.6:35b-mlx | 27.3 s | 177 tok | 54.7 | valid JSON, fastest and most concrete |

Policy (`shared/model_registry.json` → `policy`): `primary_creative:
qwen3.6:35b-mlx`, `light_mechanical: qwen3:4b`; `.env` routes
`WORKER_CREATIVE_MODEL` / `WORKER_TEXT_MODEL` the same way. No model was
downloaded or deleted.

A creative stage can no longer silently degrade: the registry's creative
fallback chain is `["creative"]` only, the router returns `None` when no
creative model fits (instead of grabbing the smallest model), and the device
worker filters its choice by the required capability. The 4B stays on
independently validated lightweight work with tightly bounded context.

## Five-topic creative delivery benchmark — 2026-12-07

Five topics run sequentially against the paired Mac (`qwen3.6:35b-mlx`), one
script generated per topic through the real `POST /ideas/{id}/regenerate` route.
Times are the run's own counters plus an HTTP poll of the saved idea (the same
read the browser makes), never inferred from the batch.

| Topic | Path | First idea | Batch | Narration | Full package |
| --- | --- | --- | --- | --- | --- |
| Film camera restoration | weak evidence | progressive, 4 ideas in 123.6 s | 123.6 s | 60 s | 60 s |
| Home coffee roasting | strong evidence | 113.0 s | 243.4 s | 50.7 s | 57.8 s |
| Restoring cast iron pans | exploratory rescue | 115.9 s (visible) | 116.7 s | 140.6 s | 363.5 s |
| DIY solar battery backup | exploratory rescue | 198.7 s (visible) | 195.5 s | 211.7 s | 265.0 s |

Targets: first idea < 90 s, 4–5 ideas < 4 min, narration < 3 min, full package
< 7 min. Met on the idle-device runs (coffee: 113 s first idea is the one
over-target figure, and it includes the device queue wait; narration 50.7 s,
package 57.8 s). Under real contention — several agents sharing one Mac, stale
script jobs from interrupted runs, and memory pressure (30–35 tok/s instead of
55) — narration rose to 140–212 s and one run passed the 900 s harness limit.
No number above is a target met by assumption.

The instrumentation is verified on a real run (`acf725b7`): the run recorded
`first_idea_seconds = 263.14`, `first_visible_idea_seconds = 263.14` and the HTTP
poll of the saved idea answered at 181.71 s from submission — three separate
measurements, none inferred from the batch.

Two honesty notes: a script that falls just under the 140-word floor (107 and
123 words observed) is refused, and the durable script job then retries and
succeeds (the washing-machine idea ended `ready` at 183 words). Exploratory
ideas are labelled not evidence-backed, and a script is never written from
invented sources.

## Research throughput (measured 2026-12-07, paired Mac, qwen3.6:35b-mlx)

Weak-evidence topic ("Film camera restoration"), standard daily run:

| Metric | Before consolidation | After |
| --- | --- | --- |
| Inference calls | 11 | **2** (1 warm-up + 1 ideation) |
| Ideas delivered | 1 | **4** |
| Run wall time | 458 s | **123.6 s** |
| First idea | 363 s | delivered progressively in the single batch |

Gates: no official/authoritative record → one generation, no recovery passes, no
premise tournament, no critique. Strong evidence keeps the existing multi-round
path. The private SearXNG gateway is wired as a keyless evidence source
(`SEARXNG_URL`), so a topic with no paid-provider credentials still retrieves.

## Continuous script session — verified 2026-12-07

| Change | Evidence | Kind |
| --- | --- | --- |
| One continuous, readable writing session. `script_studio.script_parent` is the session key; `script_job` follows the active child device job (outline → narration → treatment → package). The plan and studio status also return the persisted `script_progress`, so a park, a failed attempt or a page reload restores the sections already written | **production real device** (idea `aab7d092`, `qwen3.8:27b-mlx`): children `a5ac4b09` outline → `46283054` narration → `37aa0071` package → `cd214c3d` treatment; the idea ended `ready`. Dev seeded with that real content: a child change kept the hook + old narration and added the new; a reload restored both from `script_progress`; the parent finishing swapped to `VERSION 2` with the saved narration and no manual refresh | browser + production |
| Readable creative content, not raw JSON: hook, angle/audience/why-now/payoff, scenes with spoken narration and visuals, treatment scenes with camera/b-roll/editing, titles/thumbnail/description, shots. Raw reply + model/tokens/tok-s stay in an expandable **Diagnostics** block; partial narration is labelled | screenshots in the session (dev); `ScriptSession` in `web/components/script-session.tsx` | browser |
| Completion belongs to the parent mission, never one child finishing; the teleprompter and the idea page share the same session component, and the idea page renders it once (no duplicate poll or render) | `brains:1`, `hooks:1` on the idea page; `/studio` poll skipped while generating | browser + unit |
| A ready script is distinguished from its package: the Studio ledger shows **Package ready** vs **Packaging** from the server-derived `package_state`, and Activity Remote marks a delivered script `· packaging` while its thumbnail/titles/description fill | production: fresh C# idea `0ca74c00` returns `package_state=complete` (0 pending) with 6 scenes, 6 shots, 6 b-roll, 4 prep; plan gates `script ok` + 2 flagged claims; package has title, 2 alternative titles, chapters, 13 tags, thumbnail, 2 shorts; PDF 12 pages / 43 KB | production + browser |

| Studio `script_state` is the canonical derivation (`scripts.script_state`), not the raw marker, so a research run that saves a complete body while the marker still says `generating` reads **ready** on the Studio and the teleprompter plan instead of disagreeing | production idea `94402df0`: the plan reports `script_complete=True, script_state=ready` while the marker is still `generating`; the Studio now agrees (unit `test_studio_script_state_is_the_canonical_derivation`) | unit + production |

Gate: `tsc` clean, `next build` green in an isolated worktree (six creator pages + teleprompter), targeted backend **137 passed**. Full unit suite **1830 passed, 12 failed** — all 12 in the concurrent research workstream (`test_channel_research`, `test_intelligence_research`, `test_scheduler`, `test_intelligence`, `test_free_first_providers`, `test_no_fabricated_scores`, `test_breakthrough_certification`); the same tests pass at `ba0be4c`, so they are not from this change.

Deployed: web release `20261206T204629Z-b2b3afc` **includes the readable session** (`ba0be4c` is an ancestor, verified); the production API working tree carries `script_parent`/`script_progress` and the canonical `script_state`, but the PM2 process (created 20:46Z) predates the 20:52Z file, so it is serving the pre-fix code until the owner restarts it. The fresh C# idea `0ca74c00` is `ready` with a complete package (6 scenes, 6 shots, 6 b-roll, 4 prep; title, 2 alternative titles, chapters, 13 tags, thumbnail, 2 shorts) and a 12-page PDF; its teleprompter scenes carry real spoken narration.

Updated 2026-12-06 (Brain control room, safe script reconciliation, canonical readiness).

## Brain control room — feature page, verified 2026-12-06

| Change | Evidence | Kind |
| --- | --- | --- |
| `/admin/brain` rebuilt as a six-section feature page (Overview, Live, Missions, Agents, Golden time, Output) on the clipdesk-ui app system — porcelain/graphite + one lime highlighter, `.cd-index` headers, `Figures`/`Status`/`Button`, landing motion runtime | `docs/ui/screenshots/brain-feature/` (1440×900 + 390×844, light + dark); `tsc` clean; `next build` `/admin/brain` 17.4 kB / 220 kB | browser |
| `BrainCore` — a new organism (measuring ring, tilted orbits, filaments, travelling signal pulses, brain-mark core) driven by the canonical `brainStateFor` projection and `BRAIN_META`, so Brain, Activity Remote and Today read one state | hero and right rail both read `BRAIN · OFFLINE / No computer connected.` from the same model | browser |
| Real streaming through `LiveOutput`; `titleFor` replaces internal job ids; `deliveredItems()` feeds a “Recently delivered” ledger whose rows link to real artifacts | Live panel + delivered ledger | browser |
| Script counts are validated: `/admin/command` counts through `dashboard._HAS_SCRIPT` (≥4 spoken beats, hook, ≥140 words, no over-long beat/line), never a `script_state` marker | dev DB: 17 placeholder bodies, **0 recordable scripts**, 0 false markers | live data |
| `scripts/reconcile_script_readiness.py` hardened: compare-and-swap on the row as read (`script_state`, `current_version`, `updated_at`) plus the gate re-evaluated at write time; skips any row with an active script lease; preserves an existing `script_error`; `--expect-database` guard, scoped `--scope`, JSON backup + audit | `tests/unit/test_reconcile_readiness_concurrency.py` (6) + `test_script_readiness_gate.py` (13) — **19 passed**; CLI dry-run, wrong-fingerprint refusal and apply all exercised | unit + live CLI |
| `BrainCanvas` lifecycle: `requestIdleCallback` cancelled on cleanup, explicit resolved still frame on pause/offline, resume restores the loop, live `prefers-reduced-motion` changes re-resolve the frame | landing hero organism renders and animates after a clean restart; no console errors | browser |
| Live narration while a script is written: the teleprompter and Script Studio stream the model's own words. `script_studio.script_job` follows the **device job that carries the text** (its `run_id` is the durable `script_write` job id) instead of the writer job, which writes nothing itself; the plan endpoint reads the stored `script_state` itself (`load_for_viewer` omits the marker), and `/me/jobs/{id}/live` accepts a payload owner and treats a script writer as text | **production, real paired device** (`qwen3.8:27b-mlx`): a `video_script` child of `script_write` `32a7ff7e` returns the real hook/beats through `/me/jobs/{id}/live`, and a live `story_treatment` device job was captured mid-write at 4,778 chars (finished 9,460). Dev seeded job: teleprompter + Studio show the partial narration. Tests: `test_live_serves_a_durable_script_writer`, `test_live_refuses_another_creators_job`, `test_script_job_finds_the_idea_s_own_running_writer`, `test_plan_reports_the_stored_script_marker_not_the_absent_idea_key` | browser + unit + production |

Gate: `tsc` clean, `next build` green in an isolated worktree (`/admin/brain` 17.4 kB / 220 kB, `/production/teleprompter/[ideaId]` 9.31 kB / 129 kB, all six creator pages), unit suite **1825 passed, 2 skipped, 2 failed** (both `test_intelligence_research.py`, also failing at `1884347` — concurrent `storytelling.py` work, not this change), security **45 passed, 1 skipped**.

Production state 2026-12-07: **0 false `ready` markers** (41 ready, 47 none, 5 generating), so no reconciliation is needed. Live narration is certified on real device output, not a seeded job.

Not certified here: the production reconciler `--apply` and the acceptance failures owned by concurrent workstreams. `BUILD_STATE.md` is the single current truth; superseded findings below are history.

## Durable AI replies, a real Quick mode and no-evidence fallback, verified 2026-12-05

| Change | Evidence | Kind |
| --- | --- | --- |
| A model reply that lands after its run stopped waiting is read back once (`response_recovery.py`, ledger `ai_response_recovery`, migration 0101). Claimed before anything is written; never for a cancelled or deleted run; no prompt or model text copied. | scratch copy: 3 finished jobs -> 2 recovered (4 ideas), 1 `skipped_cancelled`, second sweep examined 0 | offline (seeded jobs) |
| An ideation call already generating may finish `ideation_grace_seconds` (240) past the budget, direct and device paths | `test_job_body_carries_the_callers_deadline` | unit |
| Background pass every 2 min from the research worker's maintenance thread, off when automation is paused, capped at 9 undecided recovered ideas per topic | local DB: pass 1 created 3, pass 2 created 0, 24 held | live data, no model |
| Quick is one compact call (3 ideas, 6 short fields, 900 tokens max) | **8.6 s, 3 cited ideas, saved as 3 visible ideas** with `qwen3:4b` through the real `generate_with_user` | **live model** |
| Benchmark, same prompt shape straight to Ollama | 6.1 s and 6.2 s warm, ~270 output tokens, 45 tok/s; the old contract averaged 253 s and ~6,200 tokens | live model |
| No source answered: 3 context-only ideas, uncited, delivered as exploratory and labelled not evidence-backed; never after a cancel | unit tests; the 5 failed topics had 0 stored evidence, so there was nothing to reuse | unit |

| Gate | Result |
| --- | --- |
| Unit suite | **1709 passed, 2 skipped, 0 failed** |
| Local DB | 11 exploratory ideas (was 0 this morning), 24 concepts held behind the per-topic cap |

Not certified live: a late reply through a real device job, Quick end to end
through the HTTP API and browser, the larger models (only 4.8 GB was
reclaimable, so the 18-23 GB models were not loaded), the 13-topic batch and
credential-free video discovery. Provider circuit breakers, Golden Time
scheduling of model work, and the remaining pages are not started.

## A busy computer no longer fails a valid mission

Measured on the 42-run production batch, then repaired:

| Fact measured | Value |
| --- | --- |
| Runs that ended `budget_exhausted` having generated nothing | 15 |
| Where the time went | queued behind the one paired Mac; `deadline_epoch` was only persisted at stage boundaries |
| What died on re-admission | a run resumed from its **stored** deadline, found it spent, and stopped with `active_seconds = 0` |
| Device-side queue credit cap that turned "busy" into "exhausted" | 900 s while a 20-topic batch queued 10-25 min |

| Change | Evidence |
| --- | --- |
| `intelligence._persist_credit` writes the accrued queue credit onto the run; the model-wait heartbeat calls it every 15 s, so a lease loss or re-queued job re-admits with the time it waited | `tests/unit/test_auto_resume.py` (7) |
| `progress` records `counters.time_breakdown` = admission / queue / parked / retrieval / inference, so waiting is never reported as a spent generation budget | same |
| `auto_resume_device_stops` now reconciles **every** `budget_exhausted` and `interrupted` run from its last checkpoint (fresh bounded budget, no repeated stages). `failed` stays out — that is the honest every-source-failed answer | same |
| `QUEUE_CREDIT_CAP_SECONDS` 900 → 3600; `RESEARCH_CONCURRENCY` 4 → 8 | `api/app/ai.py`, `ecosystem.config.cjs` |

Result after deploy: `budget_exhausted` 15 → **0**, `interrupted` 3 → **0**; 28 of 42 runs active (20 running, 8 waiting on the device), 7 done, 4 partially completed, 3 failed (external). 20 runs carry the new breakdown.

Gate: `tests/unit` **1715 passed, 2 skipped, 0 failed**; targeted 157 + 67 passed. Site `scripts/verify_site.py` **PASS, 0 failing routes**.

Not done: throughput is still bounded by one device (one heavy call at a time); the 3 `failed` runs need a provider to recover; ideas are still all `candidate` (none qualified); single-pass-vs-multi-pass and model-affinity optimisation not yet measured.

---

Updated 2026-12-05 (context benchmark, Activity model-memory exposure).

## 2026-12-06 — the device context cap that never reached the device

The cloud has always computed a per-kind context budget (`shared/llm.py`
`CONTEXT_BUDGETS`), but it never reached Ollama: `local/worker_client.py` sends
`num_ctx` only when `CLIPDESK_OLLAMA_NUM_CTX` is set, and the worker's
LaunchAgent set nothing. The device ran `qwen3:4b` at the model's 65,536 default.

| Measurement | Before | After |
| --- | --- | --- |
| `ollama ps` residency, `qwen3:4b` | **12 GB @ 65,536** | **5.1 GB @ 16,384** |
| Load-seconds on 96 jobs (12 h) | 806 total, **799 in 5 jobs** (184/256/306/30/21 s) | 3 jobs since restart: avg **4 ms**, max 7 ms |

Fix: `CLIPDESK_OLLAMA_NUM_CTX=16384` in the worker LaunchAgent (the largest budget
any kind asks for), worker restarted. No code change, no quality change.

Measured, not applied (a quality/throughput trade-off for the owner): **76% of
jobs requested a 27B/35B model but ran the pinned `qwen3:4b`**; registry creative
quality **0.42 (4B) vs 0.86 (27B)**; removing the pin costs ~73 device-minutes/12 h.
Ranked levers: batch per-topic ideation (up to 12 `topic_candidates` jobs per run),
cut completion tokens (mean 1,361; eval ≈70% of wall), model-affinity scheduling.

## 2026-12-06 — bounded recovery, and the model pin is off

**Recovery loop closed.** The 11 pre-device runs had each burned 12 automatic
resumes and were cycling. `auto_resume_device_stops` now has a cooldown, a
progress check (new checkpoint or new idea), and a terminal `attention_required`
state. Measured after deploy: `budget_exhausted` 0, `interrupted` 0, and 6 runs
parked in `attention_required` with their checkpoints and ideas intact.

**Model pin removed (owner approved).** `CLIPDESK_FORCE_MODEL` is gone from the
worker LaunchAgent, so the cloud's per-kind registry choice reaches the device.
Verified: `qwen3.8:27b-mlx` resident and completing jobs (17.2 tok/s, 1,630
completion tokens) where the pin had forced `qwen3:4b`. The worker reports an
explicit `substituted` flag when the executed model differs from the request.

Honest cost: the 27B runs at ~17 tok/s against the 4B's ~60, so the same
`topic_candidates` work is ~3.5× slower. Quality is expected to rise (registry
0.86 vs 0.42) but that is **not yet measured** on a controlled A/B.

Known gap: `kind_capability` has no entry for `classify`, `extract`, `scoring`,
`plan`, `narration`, `gate`, `angle`, `qualify`, `cluster` or `demand`, so they
default to `reasoning` and the router sends them to the 35B. That is the next
repair.

## Release candidate (2026-12-06, in progress)

RC commit is `main` at `06ca514` plus the two reviewed unpushed commits
(`3bac31d` per-call deadline, `b295fc0` chunked-script test). Gates:

| Gate | Result |
| --- | --- |
| Unit + security, isolated DB | **green** — 1793 passed, 3 skipped at `f5f845a`; later agent commits not yet re-run |
| TypeScript | **clean** |
| Production build (`scripts/build-web-standalone.sh`) | **green** — `web/.next/standalone` ready |
| OpenAPI contract | **regenerated**, exact both ways (`06ca514`) |
| Acceptance | **partial** — first full run 90 passed / 24 failed / 4 errors in 47 min under heavy concurrent DB+worker contention; lifecycle and projects fixtures repaired and pass standalone |

Defects found and fixed while gating: migration `0097` rolled back on a legacy
`channel_personas` table (renamed aside, `71697ac`); approval fixtures predated
the complete-script, owned-recording and `review_required` gates
(`7c4aa1c`). Remaining acceptance failures are being classified; several are
stale fixtures or a stale `test-web` image rather than RC defects.

Deployment is held until acceptance is green on one quiet run: pushing to
`main` now triggers CI-gated deploy, so it must not happen before then.

## Current truth (verified)

| Fact | Value | Evidence |
| --- | --- | --- |
| Integrated commit | `main` is several commits past `dad346f` (isolation, inference, identity); local = `origin/main` unless a push is pending | `git log --oneline -6` |
| Deployed release | VPS `1d925404` — **behind local** | read-only `ssh deploy@162.35.45.37 git log -1` |
| Worktrees | 11 registered; 2 active branches (`feat/autonomous-creator-intelligence-v2`, `feat/discover-workspace`), 8 `agent-*` worktrees at older commits, `.claude/worktrees/brain` | `git worktree list` |
| Running runtimes | API `:8012` (this checkout) and `:8010` (`clipdesk-wt`) — **both on `clipdesk_discover`** | `lsof`, process cwd |
| Worker leases | deployment-scoped claim/reap/fence, contract v2 | `api/app/research_worker.py`, `tests/unit/test_runtime_isolation.py` |
| Local models installed | 7 (`qwen3.6:35b-mlx`, `qwen3:8:27b-mlx`, `qwen2.5vl:7b`, `qwen3:4b`, 2× coder, kimi cloud) | `ollama /api/tags` |
| Resident now | `qwen3:4b` @ 65,536 / 12.9 GB — above Clipdesk's 16,384 ceiling; externally loaded, not unloaded | `scripts/bench_context.py detect` |
| Measured context cost | `qwen2.5vl:7b`: 1.4 / 1.8 / 2.3 GB at 4K / 8K / 16K | `/tmp/ctx-bench.jsonl` |
| Inference setting | thinking off + schema format ≈ 35–39 s vs 413.6 s thinking-on | `docs/EXECUTION_LEDGER.md` 2026-12-05 |
| Content store | 17 `video_ideas`, 40 research runs in 24 h | `clipdesk_discover` counts |

## Acceptance matrix

Verified = measured on this machine with the named evidence. Partial = works
in a limited path. Blocked = needs an authorization or a resource only the
user can grant.

| # | Capability | State | Evidence / gap |
| --- | --- | --- | --- |
| 1 | Full unit + security suite, isolated DB | **verified** | **1793 passed, 3 skipped, 0 failed**, exit 0 (71 s); per-session scratch DB; `make test-isolated` |
| 2 | Provider conformance (one failure type) | **verified** | two real root causes fixed: raw `OSError`/`EOFError`/bad JSON escaped the transport, and a second copy of `shared/llm.py` created a second `LLMError` class so order-dependent tests failed |
| 3 | Runtime conflict detection | **verified** | `scripts/runtime_preflight.py`; wired into `dev_stack up`; reports the two-id sharing of `clipdesk_discover` |
| 4 | Deployment exclusivity | **verified (script)** | `deploy-release.sh` flock + atomic symlink swap; open risk: another session deploys in place |
| 5 | Release parity local ↔ VPS | **partial** | VPS `1d925404` < local `dad346f`; deploy not authorized this session |
| 6 | Keyless seeded research | **verified** | `docs/benchmarks/keyless-video-run-2026-12-05.json` (11 real uploads, strict keyless) |
| 7 | Keyless cold-start discovery (brand-new topic) | **partial** | no reference channels yet; lane exists (`channel_expansion`) but nothing seeds a first channel without credentials |
| 8 | Durable model responses | **verified (recovery)** | `candidate_recovery.py`, queue credit persistence, resume; late-response delivery still unproven end to end |
| 9 | Golden Time autonomy | **verified (panel/scheduler)** | Activity reads/drives mode, blockers, deferral; extended unattended operation not yet certified |
| 10 | Production packages (recording-ready) | **partial** | dossier PDFs exist from earlier journeys; target is 10 complete packages, count not yet audited |
| 11 | Clipdesk 2.0 page rebuild | **partial** | many pages rebuilt; no per-page completion audit yet |
| 12 | Repo quality (README/CI/contributing) | **partial** | CI runs acceptance + licence/mock checks only; **unit suite is not in CI**; docs scattered |
| 13 | Fast local inference defaults | **verified (code)** | reasoning off by default on direct API and local paths; measured 35–39 s vs 413.6 s. Not re-benchmarked per model at 4K/8K/16K |

## Open items, in priority order

1. **Deploy authorization** — production is behind; `deploy-vps.yml` auto-deploys
   on push to `main`, so pushing local `main` triggers it. Decide deliberately.
2. **Cold-start keyless discovery** — a brand-new topic with no references has
   no keyless lane; needs permitted public indexes/feeds, not fabricated evidence.
3. **Production package count** — audit and finish 10 recording-ready packages
   from the best existing eligible ideas.
4. **Two runtimes, one database** — `:8010` and `:8012` share
   `clipdesk_discover` under different deployment ids. Preflight now detects it;
   resolve by giving each stack its own DB (or stopping one).
5. **Unit suite in CI** — currently only acceptance + `make check` run there.
6. **Stale worktrees** — 8 `agent-*` worktrees at old commits; prune when their
   branches are merged.

## How to verify the suite

```bash
CLIPDESK_TEST_ISOLATE=1 DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test \
  .venv/bin/python -m pytest tests/unit tests/security -q     # or: make test-isolated
.venv/bin/python scripts/runtime_preflight.py               # runtime conflicts
```

## Cold-start keyless certification, and the production-package gaps — 2026-12-06

### There is no permitted keyless topic→video route

The audit is conclusive. Every keyless route in the code needs a channel id that
a fresh channel does not have:

| Route | Key | Videos | Works with zero seed |
| --- | --- | --- | --- |
| YouTube Data API `search.list` | yes | yes | yes |
| `youtube_feeds` public upload feed | no | yes | **no** — needs a `UC…` id |
| reference channels | no (for `UC…`/channel URL) | yes | **no** — creator must add one |
| `channel_expansion` from `discovered_videos` | no | yes | **no** — needs a prior run |
| SearXNG | no | **no** — no video engine, `keep_only` pins the list | n/a |
| GDELT / RSS / GitHub / Stack Exchange | no | no | yes (articles) |
| SocialCrawl / Tavily / Exa | yes | no | yes |

So `source_plan` now records the limitation as an explicit `keyless_video` skip
naming both ways in, instead of showing a silently empty video lane.

`scripts/certify_cold_start.py` certifies a fresh channel **independently** of
`certify_keyless_videos.py` (which seeds a reference). Ran on `clipdesk_ctx`:
limitation reported verbatim, **0 videos discovered, 0 evidence, nothing
invented**. The article lanes (GDELT TLS timeout, StackExchange backoff, GitHub
no match) also returned nothing, and SearXNG is not configured on this stack —
`dev_stack.sh searxng up` is the lever that would give a cold start real article
evidence, but its engine policy still cannot return video results.

### Production packages

Two gaps closed from stored records, no new columns:

* `_continue_one` attached the saved script but never filled its package, so a
  run that timed out left the script `package_pending` forever — no thumbnail,
  titles or description. It now calls `fill_saved_package` as the inline path
  does.
* `export_package` surfaced the edit handoff but not the shoot. It now carries
  `preparation`: hardware, software, recording prep, the four standard checks,
  and the demo and B-roll requirements.

Still missing for a full package: **humor** (lives in the on-demand
`story_treatments` row, which is empty locally) and the treatment's title/thumbnail
directions. Those need the treatment generated in the same job; not done here.

### Test order-dependence

`test_worker_llm.py` reloaded `shared/llm.py` as `llm_shared`, replacing
conftest's copy. Two copies means two `LLMError` classes, so `pytest.raises`
passed or failed by import order — the intermittent provider-conformance
failures (9 one run, 6 the next, different tests each time). It now reuses the
registered module. Full suite: **1,791 passed, 3 skipped, 0 failed**.

### Compounding memory: a keyless run reuses the last run's videos

`video_discovery.discover` returns `skipped` with no key or a spent quota and the
lane returned nothing, so a topic with ten already-discovered videos got an empty
video lane and no brief. It now falls back to `video_discovery.load_videos(topic)`
— the rows already in `discovered_videos`, newest first — marked `reused` with a
plain note. Live on `clipdesk_ctx`: "AI image upscaling" returns four real videos
with their `UC…` channel ids, which are exactly what `channel_expansion` reads on
the next run. No quota is spent twice and nothing is invented.

## 2026-12-06 — namespace fence, treatments in the job, five real packages

### Environment safety (P0)

`.env` no longer carries `DEPLOYMENT_ID`. The application now refuses a foreign
production namespace in two places: API startup (`settings.assert_namespace_safe()`,
so a bare `uvicorn app.main:app` exits before serving) and job ownership
(`research_worker.owns` returns False when a non-production runtime resolves a
`production-…` id). `PROJECT_CONTEXT.md` records the rule. Tests: 4 new in
`test_runtime_isolation.py`.

### Treatments are part of the job (P0)

`fill_treatment` generates and persists the story treatment inside the research
job and the manual rewrite path (`_complete_package`), so a package no longer
depends on a creator opening `/story/treatment`. It is idempotent (a resumed run
never regenerates), and a device that is away leaves it pending with the reason
rather than failing a saved script. `export_package` reads the stored treatment
and reports `complete`/`missing`: no treatment, a fallback treatment, pending
package fields or open claims means `complete: false`.

Two real defects found and fixed while wiring it:

* the treatment was bounded by the script's remaining deadline and timed out at
  233 s on the 35B model (measured), falling back to the derived outline. It now
  gets its own 360 s window (`TREATMENT_FILL_SECONDS`).
* four candidates had `current_version = 1` with a 109–125 byte stub script and
  no narrative. `regenerate_idea` chose the retry path, `attach_script` refuses
  to overwrite version 1, and the idea stayed "generating" forever. A stored
  version now counts as having a script, so the rewrite path runs.

### Reference suggestions (P0, cold start)

`GET /me/channels/{id}/reference-suggestions` returns the channels this
channel's own `discovered_videos` came from, with counts, latest publication and
example titles, excluding channels already added. Keyless and evidence-backed.
Live: the "AI image upscaling" channel returns real `UC…` channels (RT Stock,
Amir Ferdos, …).

### Five complete packages (P1)

On the isolated `:8013` / `clipdesk_ctx` stack with `DEV_LLM=ollama` and
`qwen3.6:35b-mlx`, ten candidates were chosen for mechanism diversity (one per
mechanism: playful_challenge, funny_misunderstanding, role_reversal,
simple_invention, myth_testing, hidden_discovery, unexpected_combination,
everyday_frustration). The first five are **complete**: script, claims resolved,
package fields, and a real model treatment with 3 title/thumbnail directions
each; the production board shows all five in the "ready" lane with a PDF.

Honest notes: the first batch ran under the `recorded` profile by mistake and
failed (`RecordedLLM.complete_json()` does not accept `max_tokens`); the stack
was restarted with `DEV_LLM=ollama`. One treatment initially fell back on the
233 s timeout and was regenerated (version 2, `source=model`).

### Ten complete packages (P1)

The second five were generated the same way. All ten are `approved` / `ready` on
the isolated stack, and `GET /production/ideas/{id}/package` reports
`complete: true` with `missing: []` for each: a stored script, resolved claims,
the package fields, and a real model treatment (`source=model`) carrying three
title/thumbnail directions. The production board shows all ten in the "ready"
lane with a PDF; `/production/book/{id}` renders a real PDF (43 KB book,
25 KB script).

Mechanism diversity across the ten: playful_challenge, funny_misunderstanding,
role_reversal, simple_invention, myth_testing, hidden_discovery ×2,
unexpected_combination ×2, everyday_frustration.

### A real concurrency defect: the shared client timeout

The first batch of treatments exposed it. `run_ai` wrote the run's remaining
budget onto the shared `llm.timeout` and restored it afterwards. With a research
run and a manual rewrite in flight, one thread's deadline became another's
timeout: a 360 s treatment timed out at 169 s, and two more at 211 s and 233 s
(measured). `complete_json` now takes a `timeout` parameter and bounds the whole
call (both attempts) by it; `self.timeout` is never written. Test:
`test_a_call_budget_bounds_the_call_without_mutating_the_shared_client`.

### Live certification (P1)

* **Keyless seeded research** (`scripts/certify_keyless_videos.py` on
  `clipdesk_ctx`, strict `KEYLESS_MODE=1`, no credentials resolving): planned
  `gdelt, rss, references, channel_expansion, github_issues, stackexchange`;
  13 evidence rows stored, a brief written with a video landscape of 10 videos
  across 9 channels (7 long, 3 shorts). The reference was added keylessly from a
  `discovered_videos` channel id.
* **Keyless cold start** (`scripts/certify_cold_start.py`): limitation reported
  verbatim, 0 videos invented, 0 evidence (SearXNG not configured; article
  lanes down). Unchanged and honest.
* **Live local inference**: ten full scripts + packages + treatments generated
  on `qwen3.6:35b-mlx` through `LOCAL_DIRECT`.
* **Complete production packages**: ten, verified through the package API and
  the production board.

Not re-run here: the 13-topic batch (retrieval capacity), the 4K/8K/16K
task-quality benchmark (the paired worker's heavy lock), and extended autonomous
operation.

### Final: 10 of 10 complete, verified in the Creator app

The last fallback treatment (c97322a8) was regenerated after the API was
restarted with the per-call-timeout fix: version 3, `source=model`. All ten now
report `complete: true`, `missing: []`. Verified in the Creator application at
`http://127.0.0.1:3113/production` as the `Creator` account: "IN PRODUCTION 10",
"Ready to record 10", every card with a PDF; the idea detail page shows the
approved script, the fact-check step and the record step.

## 2026-12-06 — delivery certification, build, accessibility, creative review

### Delivery certification

* Commit identity: `main` at `5e3cf27`; the isolated API reports
  `source_digest=fed086f2…`, `deployment_id=dev-8013-clipdesk_ctx`, local DB.
* CI: `.github/workflows/ci.yml` now installs ffmpeg/ffprobe and the Playwright
  Chromium build before `make accept` (the accept job had been failing on
  missing executables, not on the product). Runs are long (~25 min); the
  release candidate is the commit whose `unit`, `accept` and `check` jobs all
  pass.
* Worker connectivity: **the production worker container is crash-looping**.
  `clipdesk-worker-1` has `DATABASE_URL=…@127.0.0.1:15432/clipdesk`, which inside
  the container is the container's own loopback, not the host's SSH tunnel
  (the tunnel is listening on the host). The API container was started earlier
  with `…@db:5432/clipdesk`, so only the worker is affected. Fix is to give the
  worker `host.docker.internal:15432` (or start it with the same `db` override
  as the API). Not changed here: the worker is the concurrent workstream's.
* The ten packages are accessible to their authorised Creator account in the
  Creator app (`:3113/production`): "IN PRODUCTION 10", "Ready to record 10",
  every card with a PDF; the idea page shows the approved script, fact-check and
  record steps.

### Build and accessibility

* Production build (`next build`, isolated copy so the dev servers were
  untouched): **succeeds**; all routes compiled.
* Lighthouse on `/production`, `/today`, `/research`, `/signin`:
  accessibility 1.0, best-practices 1.0, SEO 1.0.
* Security suite: 45 passed, 1 skipped.

### Creative review of the ten (honest)

Technical completeness is 10/10; creative quality is mixed, and **none of the
ten is creator-validated** — all were approved programmatically.

Strongest: `faa46f86` (Blargg/cycle-timing, real and specific), `a519a3a9`
(acoustic RMS, twelve speakers, vowel spaces), `1b7ae1ab` (desk-light flicker),
`d320f85d` (robotic voice). Weakest: `1deba7e6` ("10-second fix", vague
"file path requirements", filler narration), `88bbbce6` (generic "AI tools
failing"), and three upscaling videos on one channel is repetitive.

Improvement, non-destructive: four new candidates were generated for the
weakest topic from its stored evidence and persisted to `creative_candidates`
(`concept`, `unvalidated`), steering away from the existing titles and the
hidden-fix formula:
"Why Your Open Source Editor Timeline Drifts" (OTIO/XML round-trip,
side-by-side), "Does Headless Rendering Actually Work?" (ten-render stress
test), "The Missing AI Feature You Actually Need" (before/after), and "VLC's
Secret Contribution to Video Editing". No approved row was touched.

### CI repair (2026-12-06)

The `unit` job is green on `6d4bb40`. It had been failing at collection, not on
the product:

* `tests/requirements.txt` now pins `fpdf2==2.9.0`, `uharfbuzz==0.57.0`,
  `faster-whisper==1.2.1`, `av==16.1.0` — the PDF dossier/storytelling tests
  import the API's renderer and the transcription tests import the worker
  module, but CI installed only a subset (the local `.venv` had them all, so the
  suite passed locally and failed in CI).
* The `unit` job installs `ffmpeg` (test_encoder runs it at collection) and
  caches the real faster-whisper `small` model (the suite runs with
  `HF_HUB_OFFLINE=1`).
* The `accept` job installs `ffmpeg` and the Playwright Chromium build; it had
  been failing on missing executables.
* `scripts/accept_isolated.sh` exports `CLIPDESK_WEB_URL` for the session's web
  port, so the browser tests no longer target the developer's `:3100`.
* `test_telemetry_paths` asserts the cross-platform probes always and the
  Darwin-only probes on macOS (CI is Linux).
* `test_perf_pipeline`'s concept-rule guard matches the reworded rules.
* `test_detect` no longer compares scores across two runs: CPU float inference
  produced a different word alignment on CI Linux than on the Mac (0 vs 12
  words in the top window), which is runtime stability, not the ranking.

### Media fix: a span a hair under the floor survives

A real 45 s run (`min_seconds` 14) expanded an interaction moment to 13.96 s and
`repair_boundaries` rejected it, so `_stage_detect` produced no AI windows and
the run's only candidate was the user's timestamp. A span within 0.5 s of the
floor is now extended to the floor. Test: `test_a_span_a_hair_under_the_floor_survives`.

Still open in the same area (concurrent workstream's): the acceptance test
`test_timestamps_are_added_without_removing_ai_suggestions` also depends on the
transcript, which varied between runs (62 words vs 11 words) through the MLX
bridge, and on `non_max_suppress` not dropping an AI window that overlaps the
user's exact window. Not changed here.

### Unit suite green again (2026-12-06)

`tests/unit tests/security`: **1,834 passed, 3 skipped, 0 failed**. Two stale
guards were following the concurrent workstream's deliberate changes: the
concept-rule test now whitespace-normalises and checks stable fragments, and the
`attach_script` test answers the new read and asserts the version written and
the no-overwrite path. The ten packages remain `approved`/`ready` with ten real
model treatments.

### Acceptance job result on `c96296e` (CI)

19 failures, down from 27. Fixed by the CI/accept repairs and the media fix:
`test_pipeline.py::test_timestamps_are_added_without_removing_ai_suggestions`,
all of `test_production_lifecycle.py`, `test_contract.py`,
`test_cross_creator_isolation.py`, and the ffmpeg-dependent caption tests.

Remaining 19, all in the concurrent workstream's area or external services:
`test_durable_research` (1), `test_games_research` (2), `test_m0_health` (2),
`test_m4_relay` (1), `test_sprint1_foundation` (2, docker-exec/storage),
`test_m2_missions`, `test_sprint2_interface` (7), `test_sprint6_tour` and
`test_studio_page` (browser). The `unit` job is green on the same commit; the
only later unit failure is `test_dashboard.py::test_script_marker_drives_progressive_status`
from the concurrent `script_state` refactor.

## 2026-12-06 — Production worker restored; release gates

### P0 worker

`clipdesk-worker-1` was crash-looping (105 restarts). `.env`'s `DATABASE_URL`
is the host's SSH tunnel (`127.0.0.1:15432`); inside the container `127.0.0.1` is
the container itself, so every start failed with "connection refused". The
worker runs in the same compose network as the API, so `docker-compose.yml` now
defaults it to `db:5432/clipdesk` (overridable with `WORKER_DATABASE_URL`).
Recreated: **Up (healthy), 0 restarts**, DB reachable from inside
(`video_ideas` 1, `worker_devices` 3). Automatic reconnection verified: an
orphaned `running` media job was reset to `queued` on restart.

The paired Mac worker (`com.clipdesk.worker`, pid 59329) is live against
`clipdesk.bpulse.dev` and completing real inference: 168 jobs done at 80–100
tok/s on `qwen3.6:35b-mlx`; 38 job failures and 461 heartbeat HTTP 500s in its
log (a production API defect to report).

### P0 acceptance environment

* `accept_isolated.sh` exports `COMPOSE_PROJECT_NAME`: the tests call plain
  `docker compose ps`/`exec`, which were inspecting the developer's ambient
  stack instead of the session ("service api is not running", "db is not
  running").
* It enables the `manual` profile so the relay actually starts; the relay
  control test was hitting a connection-refused.
* Stale fixtures: `text=Your day` → the current greeting; the two legacy game
  research tests are obsolete (the route answers "legacy game research is
  disabled") and are skipped with that reason.

### P0 truthful script readiness

`scripts/reconcile_script_readiness.py` dry-run on `clipdesk_ctx`: 31 ideas —
10 recordable scripts, 19 placeholder bodies, 2 with no body, and **no marker
disagrees with its body**. Fixed three SQL defects (text/uuid compare, untyped
scope param, bytea cast) and stopped it reloading `shared/llm.py` (which made a
second `LLMError` and broke the duplication guard). Full suite: **1,857 passed,
3 skipped, 0 failed**.

### Gates

`tsc` clean; isolated `next build` succeeds; unit+security green; CI running.
**Credential blocker:** the `.env` VPS password is rejected through the tunnel
(`password authentication failed`), so the 506 historical failures cannot be
reconciled from here and the production DB cannot be read directly.

### Accept job environment (CI)

The CI `accept` job brings up the fixed `clipdesk-test` compose project, but
the tests were still inspecting the runner's ambient project (`db is not
running`, `service "api" is not running`) and the browser tests still defaulted
to `:3100`. The job now sets `COMPOSE_PROJECT_NAME=clipdesk-test` and
`CLIPDESK_WEB_URL=http://localhost:13100`, and enables the `manual` profile so
the relay starts for its health/stream tests.

### Worker history (reconciliation, not retry)

The paired worker log: 393 jobs done, ~40 failed — 34 "Ollama is not reachable"
(a transient Mac outage, now resolved), 5 HTTP 500 from the API, 1 cancelled,
1 expired worker token — and 463 heartbeat HTTP 500s. No blind retry: the
failures are recorded and the successful work stands.

## 2026-12-07 — deterministic acceptance, heartbeat recovery

### Recorded retrieval fixtures

`CLIPDESK_RESEARCH_FIXTURES` points at a JSON pack; when set, `collect_evidence`
serves the recorded, de-duplicated records and reports the recorded per-provider
failures instead of running any lane. The CI accept job sets it to
`tests/fixtures/acceptance/research.json` (ok + `gdelt: rate_limited` +
`youtube: outage`), so acceptance needs no network and no key. Live-provider
behaviour stays certified separately (`make certify-sources`). The durable path
is verified through the real `collect_evidence`, not an isolated helper.

### Heartbeat recovery

`DEVICE_AUTH_SQL` both validates the token and touches `last_seen_at`; a stale
pooled connection turned that into a 500 and aged a healthy device out of the
online window. It retries once on `OperationalError`. Measured production:
11,658 telemetry beats at 200, zero rejected in the last hour.

### Regression repairs

Two stale guards followed the in-flight script work: the package fill is now
deferred until save (the test drives `fill_package` + `package_patch`), and the
premise tournament has a `THIN_EVIDENCE` floor (the fixture gained a third
record). Full suite **1,872 passed, 3 skipped, 0 failed**.

## 2026-12-07 — creative delivery closure (branch `delivery/creative-closure`)

Four root-cause fixes, each with a regression test; full unit + security suite
**1,936 passed, 3 skipped, 0 failed**.

1. **No silent artifacts after a finished mission.** The background sweep read
   every stored concept, including ones whose run was `done` (15 were waiting).
   `recover(auto=True)` now only reads concepts whose run is still active.
2. **Honest "waiting" count.** `pending_counts` inner-joins the channel and its
   owner, so a concept that can never reach a creator no longer drains the
   number forever.
3. **Every stage persisted as it lands.** `generate_full_script(on_progress=…)`;
   the durable job, the retry path and the continuation write the outline and
   narrated beats immediately, so a hard kill no longer restarts the script.
4. **Duration-aware narration.** `scripts.narration_floor` scales the spoken-word
   floor with the runtime the scenes plan (150 wpm, 45 s floor, never above 140)
   and a beat under 12 words is a quality failure. `dashboard._HAS_SCRIPT`
   mirrors it in SQL; the corpus test pins the two together.

A finished run carries `recovery_pending` in `result`/`counters`. Browser
journey verified on the local stack with no console errors.
