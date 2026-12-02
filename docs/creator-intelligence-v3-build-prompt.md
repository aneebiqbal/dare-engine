# Creator Intelligence Engine V3 — build prompt

Status: **DRAFT FOR NEXT BUILD** · Branch `product-reset-sprint` · hand this file to the next session as its brief.

This is the implementation prompt the owner asked for, after live-testing the breakthroughPulse →
DaVinci Resolve run. It replaces generic instructions with concrete file-level work, grounded in
what this codebase actually is today — not a rewrite, not a second framework.

Do not merge/push/deploy without authorization. Do not rotate Neon credentials or revoke the
GitHub token without the owner doing it directly — both are prepared and documented
(`docs/product-reset/neon-credential-rotation.md`) but owner-only actions.

---

## 0. What is already true — do not redo this

- Architecture: FastAPI + Postgres (Neon in prod) API, Next.js 15 / React 19 frontend, Tauri
  desktop shell. One Postgres job queue (`FOR UPDATE SKIP LOCKED`, leases, heartbeats,
  checkpoints). A paired local-worker protocol (`api/app/worker_protocol.py`,
  `local/worker_client.py`, LaunchAgent `com.clipdesk.worker`) lets the owner's Mac claim typed
  inference jobs under `EXECUTION_MODE=REMOTE_WORKER`.
- The research pipeline is real, not stubbed: plan → retrieve → extract → cluster → qualify →
  script → claim-validate (`api/app/intelligence.py`). It actually queried YouTube (20 sources)
  and produced one qualified idea with a complete 733-word script for breakthroughPulse ×
  DaVinci Resolve. Hacker News is disabled in this build on purpose.
- Local models: `qwen2.5-coder:14b` is the current default text/creative model. A `qwen3:27b`
  class model tested as a sharper, more specific concept generator but much slower — this is
  the real tradeoff behind "it's generic" vs. "it's slow." Treat as a routing decision (§5), not
  a single global swap.
- **Fixed this session**: the dashboard's channel list was a one-time snapshot, only counter-patched
  afterward, never revalidated — so a channel deleted/disconnected/merged elsewhere kept a stale
  card whose link 404'd. Fixed in `api/app/creators.py` (wired the documented
  `dashboard.invalidate(user_id)` hook into every channel write path — it was never called) and
  `web/components/dashboard.tsx` (45s periodic full resync so a long-lived tab can't drift). If
  "channel not found" still reproduces after this, it is a **new** bug — re-trace from
  `web/components/channel-detail.tsx` (`channelApi.list()` → client-side `.find()` by id), don't
  assume it's the same cause.
- `api/app/dashboard.py:invalidate()` is the one cache-invalidation contract; `ideas.py` already
  calls it correctly. Any new write path that changes something the dashboard shows must call it
  too — this class of bug (stale UI, not a backend 404) is the most likely shape of future
  "X doesn't work" reports.
- No general skill registry exists. `skills/clip-scoring/` is the only precedent — editable
  rubric/prompt files for one scorer, not infrastructure. Build §3 on that pattern, don't invent
  a parallel executor.
- No Reddit, X, or Google Trends integration exists — no credentials, no adapter. YouTube Data
  API, curated RSS, reference channels, and GDELT (flaky) are the only live sources today
  (`api/app/connectors.py`).

---

## 1. Why the ideas are weak — root-cause before more prompting

The phase-2 certification already diagnosed this: ideas drift from the research question instead
of answering it, and most needed fact-checking before approval. The fix is not a better one-shot
prompt. It is:

1. **Single-pass generation → tournament.** Today a run goes straight from research to script.
   Add a cheap qualification gate between "candidate premises" and "full script": generate 8–12
   compact concept stubs (title + one-line premise + evidence refs, no script), reject the
   generic/unsupported/undifferentiated ones with deterministic checks, only script the 3–4
   survivors. This is the single highest-leverage change — it stops spending inference on weak
   ideas and stops the model's first guess being the final answer.
2. **No curiosity check exists.** Add one deterministic-ish evaluation pass per surviving concept:
   does it name a specific unknown, does the premise differ from "generic topic + exciting word,"
   is the payoff something the evidence can actually support. Reject concepts that pass only
   because of sensational phrasing ("you won't believe," "nobody tells you").
3. **No originality comparison exists against the channel's own history.** Before scripting,
   diff the candidate's premise/payoff/demonstration against this channel's prior ideas (approved,
   rejected, and in the current batch) — not just title text. "Research more" today likely
   regenerates synonyms of the same idea; this is why.
4. **No freshness/version check exists.** "Why is YouTube still showing a Django tutorial for a
   version two majors old" is exactly the opportunity type the owner wants surfaced, and nothing
   in `intelligence.py` currently classifies evidence as `STILL_VALID` / `OUTDATED_IN_PART` /
   `SUPERSEDED` / etc. Add this as an extraction-stage classifier, not a creative-stage guess.

Build these four as the core of the "skills" work in §3 — they are the actual difference between
"generic AI wrapper" and what the owner is asking for, more than any new data source.

---

## 2. Agent control — real actions on real state, everywhere

The owner's core complaint: "AI is driving, but I'm not steering." Today the live-execution view
is read-only except for an unreliable delete. Fix by exposing actions that map onto state the
job-queue model already has — do not add actions the backend cannot actually perform.

| Action | Backend hook (exists or needs adding) | Semantics |
| --- | --- | --- |
| Pause | New: a `paused` flag checked at the next safe checkpoint in `intelligence.py`'s stage loop | Blocks the *next* stage from starting; does not kill an in-flight model call that can't be safely cancelled — show `PAUSE_REQUESTED` until it lands |
| Resume | Clears the flag; pipeline continues from its last persisted stage/checkpoint | Never re-runs a stage that already completed |
| Stop/Cancel | Already partially exists (`dashboardApi.cancel`) — audit that it actually releases the lease and marks the run terminal, not just hidden client-side | Preserve completed evidence; invalidate anything mid-flight |
| Retry | New: retry only the failed stage, reusing persisted inputs from earlier stages | Must not re-spend a completed research stage's budget |
| Add instruction | New: a small `run_instructions` table (run_id, text, created_at), read by the next stage's prompt assembly | Applies at the next safe checkpoint; never silently rewrites a finished script |
| Research more | Already exists (`research_deepen.v2`) — verify it actually opens a new direction instead of re-running the same query; tie into §1's originality diff |

Every one of these must be wired to the **same** lease/fencing model already built for the single
physical-worker guarantee (`execution-engine-recovery.md`) — a paused/stopped run must never let a
late result land after the fact. Build this on the existing `research_events.py` timeline
(already durable, already has the right event shape — `model_loading`, `device_lease`,
`model_running`, `pipeline_completed`, `lease_released` — it's just unused in the web UI yet).
Surface it there before inventing a new status model.

Do not add a control that isn't backed by one of the rows above. A button that doesn't do
anything is worse than no button.

---

## 3. Skills — formalize the four checks from §1, not a framework rewrite

Put each of the following in `skills/<name>/` next to the existing `skills/clip-scoring/`
pattern — a versioned rubric/prompt/schema file read by the pipeline stage, not a new executor:

- `skills/candidate-qualification/` — the 8–12-stub generator + deterministic reject rules (§1.1)
- `skills/curiosity-check/` — the sensationalism/specificity evaluator (§1.2)
- `skills/originality-diff/` — premise/payoff/demonstration comparison against channel history (§1.3)
- `skills/freshness-check/` — version/date classifier for software/tool topics (§1.4)
- `skills/claim-validation/` — already partially exists via the claim validator; formalize its
  `SUPPORTED/PARTIALLY_SUPPORTED/DISPUTED/UNSUPPORTED/CREATOR_VERIFICATION_REQUIRED` states as a
  versioned skill with fixtures, since it's the main anti-hallucination gate

Each skill file: purpose, input/output schema, model requirement (fast local model vs. creative
specialist — see §5), timeout, what "fail" returns (a real error, never a fabricated success).
Add one Settings page listing these with last-run status and a "run a real test" button — reuse
the existing Pipeline Center pattern (`api/app/pipeline_catalog.py`) which is already an honest
read-only projection; extend it, don't duplicate it.

---

## 4. Admin source-integrations center

Build one real page (extend `web/components/settings-hub.tsx`'s existing research-sources panel
rather than starting over) with a card per provider:

| Provider | Current state | What the card must do |
| --- | --- | --- |
| YouTube Data API | Live, quota-tracked | Show actual quota from the configured project, not an assumption; show today's usage |
| Reddit | Not integrated | Add key input, in-product setup steps (dev app → OAuth → scopes), test button that runs one real search, honest `NOT_CONFIGURED` until a real key is saved |
| X / Twitter | Not integrated | Same pattern; flag usage-based cost, require an explicit spend cap before enabling |
| Quora | No official search API | Card says so plainly; offer only indexed discovery through an existing web-search provider, or owner-supplied links — never claim "Quora searched" when it wasn't |
| Google web search | Legacy Custom Search JSON API is retiring | Use a current supported broad-web provider (e.g. Brave Search) instead of adding a new dependency on the retiring one |

Every card: connection status (`NOT_CONFIGURED` / `CONFIGURED_UNTESTED` / `CONNECTED` /
`RATE_LIMITED` / `QUOTA_EXHAUSTED` / `AUTHENTICATION_FAILED` / `DISABLED`), last successful test
timestamp, mask the credential, never log it, never put it in a script or evidence record. A
provider is "Connected" only after a real test call succeeds — not because a key field is
non-empty.

---

## 5. Model routing (the "too slow" complaint)

Don't swap the default model globally. Route by task, reusing what's already installed:

- Fast/local model (`qwen2.5-coder:14b` or smaller): query planning, evidence extraction,
  classification, the §1.1 candidate-stub pass, the §1.4 freshness classifier.
- Creative specialist (the larger model already tested, e.g. `qwen3:27b`): only for the 3–4
  concepts that survive qualification, and for the §1.2 curiosity check on those survivors.
- Script specialist: full script writing only for approved concepts.

This directly answers "generic AND slow" — today the slow model (or the fast one) is asked to do
every stage; after §1's tournament, the expensive model only ever touches the handful of ideas
that already passed cheap filters, so total latency per *useful* idea goes down even though the
creative pass itself is slower per call. Deliver the first qualified concept to the UI as soon as
its script is ready — don't block the dashboard on every concept finishing.

---

## 6. Dynamic onboarding + continuous trend radar

- Onboarding (`api/app/onboarding.py`, `web/components/channel-wizard.tsx`) already supports
  multi-niche/multi-scenario selection — extend its question set to skip anything already
  answered and allow editing a prior answer without losing later ones (currently flagged as
  partial).
- Topic suggestions: tag every suggested topic `AI_SUGGESTED` / `RESEARCH_SUPPORTED` /
  `USER_ADDED` / `EMERGING_SIGNAL` — don't let a merely-generated topic look researched.
- Trend radar: build as **staged**, not one job every 30 minutes:
  - Stage A (cheap, every 30–60 min if enabled): check configured sources for anything new vs.
    last check.
  - Stage B (cheap): qualify — relevant and new, or noise/duplicate.
  - Stage C (bounded): only promising signals get real research.
  - Stage D (expensive, rate-limited): full concept + script generation, gated by a per-channel
    daily budget (requests, inference, max new opportunities, max full scripts, quiet hours).
  One scheduler only — do not add a second cron system next to the existing job queue.

---

## 7. Acceptance checklist for the next build

- [ ] Channel open/refresh/re-navigate works from every entry point without a false 404 (verify
      the fix in §0 holds under a real multi-tab/multi-device test, not just unit tests).
- [ ] Pause/Resume/Stop/Retry/Add-instruction each do the literal thing in the table in §2, proven
      against a real local run, not just rendered in the UI.
- [ ] A deep research run on a real topic shows which of YouTube/Reddit/X/Quora/web search were
      actually queried vs. skipped-for-missing-credential vs. not applicable — never a fabricated
      "searched" badge.
- [ ] At least one run demonstrates the §1 tournament: N candidate stubs in, a shortlist survives
      curiosity + originality + freshness checks, only the survivors get full scripts.
- [ ] Every script's factual claims are in one of the five validation states; no unresolved
      `UNSUPPORTED` claim reaches "ready for approval."
- [ ] Admin integrations page shows real, tested status for every provider — no provider marked
      Connected without a passing test this session.
- [ ] Trend radar runs on a bounded schedule without spawning a second heavy job on the owner's
      Mac while one is already running (the existing single-lease guarantee must still hold).

Report honestly against this checklist — `IMPLEMENTED` / `UNIT_TESTED` / `LIVE_VERIFIED` /
`BLOCKED` per item, same convention as prior reports in this repo. Don't mark something live
without actually running it against the owner's Neon deployment.
