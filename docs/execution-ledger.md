# Execution ledger

Persistent task ledger for the Clipdesk Brain mandate. Updated as work lands.
States: **DONE** (implemented and verified), **PARTIAL** (some of it, with the
gap named), **BLOCKED** (genuine external dependency).

Current branch: `feat/discover-workspace` in the isolated worktree
`/Users/mac/Desktop/products/clipdesk-wt`.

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

## Next independently executable

1. Finish the 13-topic batch with the fair scheduler and report per-topic outcomes.
2. Run a credential-free (keyless) certification and confirm a video brief.
3. Confirm a real run now saves ideas (the schema fix should make the candidate
   call succeed); then measure the time to the first idea against the 4-minute
   target and remove or parallelise the second model call.
4. Continue the clipdesk-ui per-route review, writing `docs/ui/restyle-ledger.md` rows.
