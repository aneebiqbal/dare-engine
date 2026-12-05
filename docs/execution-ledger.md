# Execution ledger

Persistent task ledger for the Clipdesk Brain mandate. Updated as work lands.
States: **DONE** (implemented and verified), **PARTIAL** (some of it, with the
gap named), **BLOCKED** (genuine external dependency).

The Discover branch was merged to `main` (merge commit `0ad270f`, plus
`631259a` and `3389691`) and **pushed to `origin/main`** at `58d4534` on
2026-12-05. `origin` is scrubbed of credentials.

## Model inventory (mandate §1), 2026-12-05

Installed and measured (Ollama, MLX, Apple silicon):

| Model | Params | Quant | Resident | Context | Licence | Measured | Schema |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `qwen3.6:35b-mlx` | 36.0B (3B active) | nvfp4 | 23 GB | 262,144 | Apache-2.0 | 87.7 tok/s benchmark; **~31 tok/s in production under load** | 30/30 |
| `qwen3.8:27b-mlx` | 27.8B | nvfp4 | 18 GB | 262,144 | Apache-2.0 | 28.5 tok/s creative | 30/30 |
| `qwen2.5-coder:14b` | 14.8B | Q4_K_M | 9 GB | 32,768 | Apache-2.0 | 11.1 tok/s creative | 30/30 |
| `qwen2.5vl:7b` | 8.3B | Q4_K_M | 6 GB | 131,072 | Apache-2.0 | not measured | — |
| `qwen3:4b` | 4.0B | Q4_K_M | 2.5 GB | 262,144 | Apache-2.0 | 28.2 tok/s creative | 30/30 |
| `qwen2.5-coder-16k:latest` | 14.8B | Q4_K_M | 9 GB | 32,768 | Apache-2.0 | not measured | — |
| `kimi-k2.6:cloud` | — | — | — | — | — | cloud; not local | — |

Not installed: `muse-glimmer:30b-mlx`, `qwen3.6:27b-mlx` (registry entries only).
Embedding: `qwen3-embedding:0.6b` is in the registry but **not installed**.

The full inventory — including per-model usage over 30 days and the live
task-to-model assignment — is now served by `GET /admin/models` and shown on the
Models page.

## Router correctness and Golden Time, 2026-12-05

**Adaptive router (§3) — two measured faults fixed.**

1. `premise_tournament`, `topic_candidates`, `topic_candidates_legacy`,
   `story_treatment`, `production_package`, `production_package_fill`,
   `lab_invent`, `lab_invent_retry`, `audience_opportunity`, `editorial_review`
   and `research` were absent from `kind_capability`, so the flagship creative
   calls fell through to the generic `reasoning` capability and the balanced
   profile. `cards`, `chat_answer`, `channel_context` and `pairwise_rank` were
   also unmapped. A test now scans the codebase for every kind passed to
   `run_ai`/`complete_json` and fails if the map drifts.
2. `select` rejected any model larger than the measured free memory, including
   one already resident. A loaded model is already paid for, so under pressure
   the router discarded a warm creative model and fell back to the 4B.
   `for_stage` now reads the real resident set from Ollama (`/api/ps`, cached
   5 s) and a resident model bypasses the fit check.

Measured before/after on this machine: with the 35B resident at 10 GB free,
`ideate` → 35B (was 4B); `suggest` → 4B (unchanged).

**Golden Time (§6/§7) — DONE.** `api/app/golden_time.py` observes real
resources (free memory, swap, load, power, human idle time, resident models),
maps queued jobs to priority classes P0–P7 and admits them by operating mode
(`interactive`/`balanced`/`maximum`/`overnight`/`paused`). Heavy *background*
work (P2+) is additionally gated on free memory, swap and load; a person's own
request (P0) and interrupted work resuming (P1) are never resource-gated. The
scheduler consults admission before each background sweep, and a claimed job
the machine cannot take is returned to the queue unattempted. Exposed at
`GET`/`PUT /system/golden-time` and on the dashboard's Autonomous card.

Live reading: 4.5 GB free, 27 GB swap in use, AC power, load 8.45 → balanced
mode reports the memory and swap blockers and defers heavy background work.

### The router was fitting on weights, not on what a model loads

Measured 2026-12-05 with the model resident (`/api/ps`):

| Model | Weights (`resident_gb`) | Actual load (`size_vram`) | Context |
| --- | --- | --- | --- |
| `qwen3:4b` | 2.5 GB | **12.56 GB** | 65,536 |

Ollama allocates the whole context window up front, so a fit check on the
weight size understated the real cost by **5×** and let the router choose a
model the machine could not hold — which is the thrashing seen all day (swap
29.7 GB of 30.7 GB). `model_router.footprint_gb` now models the load: a measured
`footprint_gb` from the registry when there is one (the 4B, 12.6 GB), otherwise
the weights grossed up by a KV margin. The Models page shows the load figure and
marks an unmeasured one "est".

## Creative direction: curious videos with reach potential, 2026-12-05

Owner direction, verbatim: *"it could be any idea but we need to make it like a
curious video"* and *"each idea generated on our platform should have potential
to reach million views"*.

- **Curiosity became a gate.** `qualification.CURIOSITY_FLOOR = 2`: a candidate
  whose `creative.quality_scores` curiosity rating is under 2/4 is preserved
  with the `low_curiosity` gate and retry advice rather than leading. The
  concept contract and the premise tournament now ask for *a question whose
  answer is not obvious, never a subject overview*.
- **Reach potential is scored and ranked.** A new 0-4 `reach_potential`
  dimension (broad curiosity, a scale a stranger can feel, an everyday subject,
  a payoff that travels) feeds `rank_premises`, and Breakthrough Pulse lists it
  as a creative requirement and a certification measure.
- **It is an assessment, never a promise.** The mandate and the UI system both
  forbid guaranteeing views, so a title containing "million views", "viral" or a
  view count is now a `GENERIC_TITLE` defect, and the contract says "potential,
  not a promise: never claim, predict or imply a view count". No UI shows a
  predicted number.
- The prompt contract grew ~195 characters for the two owner-directed rules;
  the compactness ceiling moved once, 5100 → 5400, documented in
  `test_ideation_instructions_are_compact_and_keep_every_rule` rather than
  silently.

## Keyless video discovery was unreachable, 2026-12-05

Certifying §10 found a real blocker: a reference channel could only be created
through the YouTube Data API, so with no key a deployment could never add the
reference its video lane depends on — the lane was silently empty. A channel id
or `youtube.com/channel/UC…` URL now resolves keylessly (the public upload feed
is derivable from it); a bare handle still uses the API.

Measured keyless run (`clipdesk_keyless`, `YOUTUBE_API_KEY=`): 29 evidence items
from `github_issues`, `searxng` and `exa`, **0 videos**, so no brief. SearXNG's
approved engine list is deliberately API-permitted engines only
(`wikipedia`, `wikidata`, `wikinews`, `arxiv`, `github`, `stackoverflow`, …),
so it carries no video lane by design; reference feeds are the keyless video
source. Commercial credentials are still present in `.env`, so this is not yet
the credential-free certification the mandate asks for.

## This mandate

| # | Requirement | State | Evidence / gap |
| --- | --- | --- | --- |
| 1 | Fix the intelligence bottleneck | **PARTIAL** | instrumented every call; the tournament 204.7→177.4 s; the candidate call went from 359.8 s **and a schema failure that saved zero ideas** to 195–249 s with real candidates. Two production-shaped calls still cost ~473 s at the ~31 tok/s this machine sustains under load, so the 4-minute idea target is not met. Next lever: one compact call, or the two calls concurrently. |
| 2 | Never discard useful AI output | **DONE** | `creative_candidates` + `persist_creative`; premises/concepts written before ranking/gating; Discover "Stored concepts" with validation state |
| 3 | Fix all research modes | **DONE** | quick/standard/complete/deep/autonomous; `daily` alias; ideas-only modes never script |
| 4 | Parallel multi-topic research | **PARTIAL** | durable jobs per topic exist; fair scheduling/heartbeat done. A 13-topic batch has not been run. |
| 5 | Genuinely keyless video research | **PARTIAL** | reference-channel upload feeds now produce real video references with no key; commercial credentials still present in the env, so a credential-free certification has not been run. |
| 6 | Repair stalled jobs | **PARTIAL** | independent per-job heartbeat added and observed beating during a long model call (a lease that used to freeze at claim time now updates every 20 s). The original stall was not reproduced to a root cause. |
| 7 | Integrate Discover with the Brain | **PARTIAL** | creator memory (signal in and shown), lab/production links, stored candidates. Personas, competitor intel, originality and continuous learning are not connected. |
| 8 | Complete open-source tool integrations | **PARTIAL** | SearXNG integrated and fixed; Ollama profile; nothing else adopted (each needs the measure-then-adopt pass). |
| 9 | Complete the approved UI system | **PARTIAL** | foundation tokens + fonts; 7 routes reviewed, restyle ledger written; the skill's remaining routes are unreviewed and `/styleguide` is incomplete. |
| 10 | Complete the creator journey | **PARTIAL** | add channel → interests → research → ideas exists; choose idea → script → recording → production → Shorts is not verified end to end. |
| 11 | Reconcile worktrees safely | **DONE** | 5 commits; the concurrent session's files are uncommitted and untouched; no credential reuse. |
| 12 | Live performance + quality certification | **PARTIAL** | one real-model run measured (564 s, zero ideas, now fixed); no 13-topic batch, no keyless-only run, no interruption/memory-pressure certification. |
| 13 | Browser + visual certification | **PARTIAL** | Discover certified (12 states/widths, a11y pass); the other routes are not. |
| 14 | Autonomous continuation | **DONE** | this ledger + BUILD_STATE.md |

## Environment note

`web/node_modules` is empty in the main tree (the concurrent session is
reinstalling it) and this worktree symlinks to it, so `next dev` / `next build`
cannot run here. The API (port 8010) is healthy and all backend work continues.

## Memory, keyless and theme repairs, 2026-12-05 (later)

| Blocker | Root cause (measured) | Fix |
| --- | --- | --- |
| The model could not run; 24% memory free, 30.6 GB swap | `qwen3:4b` was resident at **12.56 GB** because Ollama's OpenAI-compatible endpoint **ignores `num_ctx`** and always allocates the model's 65,536-token window | use native `/api/chat` with `OLLAMA_NUM_CTX` (16,384): **3.88 GB at 8,192**, 61–78% memory free afterwards |
| "Keyless" runs still used six commercial keys | Pydantic reads `.env` at import, so scrubbing the process environment did nothing | `CLIPDESK_ENV_FILE` (a credential-free profile) **and** `KEYLESS_MODE=1` making `keys.resolve()` return nothing |
| Every `bg-<theme>/<n>` scrim/tint was invisible and every themed ring was blue or absent | Tailwind **v3** cannot apply `/20` to a bare `var(--x)`, and its ring palette does not inherit the theme names — both failures are **silent** | colours declared as `rgb(var(--x-rgb) / <alpha-value>)` for both themes, explicit `ringColor`; a source-scanning test guards it |

**Keyless video-first certification: PASSED.** A reference channel added from a
bare `UC…` URL with no API key, run under strict keyless: 19 real videos, 19
channels, formats `{long: 4, shorts: 15}`, brief written.

**Golden Time recovery**: `recover()` now releases the models Clipdesk owns when
heavy work is blocked and nothing is running, then reassesses — and refuses to
release under an active job or in a stopped mode.

## Next independently executable

1. Finish the 13-topic batch with the fair scheduler and report per-topic outcomes.
2. Run a credential-free (keyless) certification and confirm a video brief.
3. Confirm a real run now saves ideas (the schema fix should make the candidate
   call succeed); then measure the time to the first idea against the 4-minute
   target and remove or parallelise the second model call.
4. Continue the clipdesk-ui per-route review, writing `docs/ui/restyle-ledger.md` rows.

## Dashboards rebuild (2026-12-05)

| Step | State | Evidence / gap |
| --- | --- | --- |
| Audit routes, permissions, contracts | **DONE** | 62 page routes, `requireAdmin` / `require_admin`, `/admin/operations`, `/dashboard` |
| Information architecture | **DONE** | `web/components/chrome/nav-model.ts` |
| Admin command center (10 sections) | **DONE** | `web/components/admin/*`, `web/app/admin/{overview,brain,models,tools,creators,channels,research,content,analytics,system}` |
| Creator desk (Today, My Brain, Ideas, Studio, Library, Analytics) | **DONE** | `web/components/creator/*` |
| Shared Activity panel preserved | **DONE** | `chrome/activity.tsx` untouched; dashboards link to it instead of repeating its controls |
| Role isolation | **DONE** | 74 checks, 0 failed |
| Screens, build, TypeScript | **DONE** | see BUILD_STATE.md |
| Interaction certification | **PARTIAL** | reject confirmed; other idea actions refused on seed rows; admin run actions wired but not clicked |
| Full unit suite, axe sweep | **NOT RUN** | next pass |

Merged to local `main` by fast-forward. Not pushed, not deployed.

## Idea delivery (2026-12-05)

| Item | State | Evidence / gap |
| --- | --- | --- |
| Trace candidate lifecycle | **DONE** | write-only table; see BUILD_STATE.md |
| Recover existing concepts | **DONE** | 8 exploratory ideas created locally, idempotent, 28 held |
| Progressive delivery at run end | **DONE** | both run endings call `candidate_recovery.deliver_for_run` |
| Quick mode budget and stage reserve | **DONE (unit)** | not yet certified with a live model run |
| Research failures (no evidence) | **DIAGNOSED** | provider failures listed; no fix yet |
| Late model replies after a stopped run | **OPEN** | job result is not read back |
| Hide duplicate Activity sections on dashboards | **DONE** | |
| Remaining dense pages, Golden Time, live certification | **NOT STARTED** | |

## Zero lost intelligence (2026-12-05)

| Item | State | Evidence / gap |
| --- | --- | --- |
| Late model replies read back | **DONE (offline)** | ledger + sweep; not yet seen with a real device job |
| Cancel vs timeout vs deletion | **DONE** | `decide`; cancelled and deleted are never revived |
| Automatic concept recovery | **DONE** | background pass, capped per topic, off when paused |
| Quick is quick | **DONE (live, function level)** | 8.6 s for 3 saved ideas on `qwen3:4b` |
| No-evidence fallback | **DONE (unit)** | context-only exploratory ideas |
| Provider breakers, cached evidence reuse, keyless video discovery | **OPEN** | |
| Golden Time scheduling of model work | **OPEN** | recovery pass is DB-only |
| Remaining pages, full live certification | **NOT STARTED** | |
