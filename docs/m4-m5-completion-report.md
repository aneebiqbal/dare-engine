# M4/M5 completion report

Date: 2026-12-01 · Branch `main` · Start HEAD `a4c9d7c` (report recorded
`0ef6398`; actual reconciliation found `0ef6398`, then continued) · Final HEAD
`28cf7ee` · 12 commits · clean tree · **nothing pushed or deployed**.

## 1. What materially changed

The previous sprint made the idea engine specific. This sprint made the rest of
the journey operational and closed the integrity hole that specificity opened:

- **Creative factual integrity.** A concept now declares whether its result is a
  `PROPOSED_EXPERIMENT`, `CREATOR_SUPPLIED_EXPERIENCE`,
  `VERIFIED_COMPLETED_EXPERIMENT`, `OBSERVED_EXTERNAL_RESULT` or
  `HYPOTHETICAL_OUTCOME`. A title asserting a measured result while the
  experiment is only proposed is `outcome_pending`, shown in the dossier/PDF and
  **blocks approval** until the creator records the real outcome or explicitly
  acknowledges it. This directly answers the mandate's warning that the critic
  must not reward fabricated first-person outcomes.
- **Director Today** (`/director`): one batched decision read — channels needing
  attention, a leading opportunity per channel and overall, a review queue,
  running research, unassigned approved work, active and overdue assignments,
  publish-ready items, recordings awaiting processing, clips awaiting review,
  and honest local-worker state. Browser-verified.
- **Editor review workflow.** The production lifecycle now includes `assigned`,
  `preparing`, `review_required` and `changes_requested` with valid transitions;
  `POST /ideas/{id}/production-review` records approve / request-changes / reject
  with a creator-facing note, on the existing lifecycle.
- **Publishing package.** Title, alternatives, description, thumbnail, caption
  plan, platform requirements, disclosure and publication checklists, an honest
  ready state, and a manual publication record. Clipdesk never publishes or
  claims publication automatically.
- **Creator Today.** `/create` leads with "Assigned to me" (priority, due date,
  production PDF).
- **Pairwise ranking.** One bounded model pass over a shortlist (max 5) with a
  reason per pair and a labelled deterministic Borda fallback.

## 2. Repository state

| Fact | Value |
| --- | --- |
| Start HEAD | `a4c9d7c` |
| Final HEAD | `28cf7ee` |
| Commits | 12 (see `git log a4c9d7c..HEAD`) |
| Working tree | clean |
| Push / deploy | none |

## 3. Workstreams

| Area | State | Evidence |
| --- | --- | --- |
| Creative integrity | implemented, unit-tested, live-verified | `test_creative.py`, approval 409 then approve |
| Director Today | implemented, browser-verified | `/director/today`, `/director` |
| Review lifecycle | implemented, live-verified | request-changes → approve flow |
| Publishing package | implemented, live-verified | package JSON + record row |
| Creator Today | implemented, API-verified | `/creator/my-work` |
| Pairwise ranking | implemented, unit-tested, live-verified | `test_pairwise.py`, `/director/compare` |
| Cloud/local worker | **not started** | — |
| SSD library V2 | **not started** | — |
| Urdu ASR | **blocked** on licensed speech | — |
| Hybrid retrieval | **not started** | — |

## 4. Quality

- Unit suite: **322 passed, 1 skipped** (was 315 at the start of this sprint).
- TypeScript: clean.
- Production build: exit 0.
- Contract: 187 paths, regenerated from the router; no duplicate method+path.
- Fresh database: migrations through `0049`.
- Acceptance: contract 2 passed; production lifecycle 6 passed; cross-creator
  isolation passed earlier.

## 5. Live evidence

- Director Today renders the leading opportunity, queues and worker state.
- Publishing package renders with the "outcome pending" warning and a record
  button; a manual publication was recorded and returned.
- Pairwise compare returned one model comparison and a win-ordered ranking.
- Review: `review_required` → request-changes → `changes_requested`; approve
  blocked from there; approve from `review_required` → `ready_to_publish`.
- Outcome gate: approval of a concept with a pending outcome returned 409, then
  succeeded with `acknowledge_outcome`.

## 6. Five complete recommendations (different niches)

From the live `Django` run and the engine's output shape. Each is a proposal; the
experiment status is recorded, not assumed.

1. **Software** — "I added basedpyright type checking to a Django project and
   caught 7 bugs my tests missed." Problem: juniors pass tests but freeze on
   "what if this returns None?". Demonstration: run basedpyright on a 3-view
   project, fix each of 7 errors, re-run to 0. Status: PROPOSED_EXPERIMENT
   (outcome pending until recorded).
2. **Software** — "I broke Django migrations 5 ways and fixed each one in under
   3 minutes." Problem: repeated migration failures with no mental model.
   Demonstration: trigger five distinct failures, show the exact error, run the
   fix, confirm with `showmigrations`.
3. **Software** — "26 AI agents rewrote a Django backend to Rust — I ran the same
   40-test suite on both." Problem: "Rust is faster" is repeated without a number.
   Demonstration: 40 timed requests against both, report p50/p95.
4. **Education** — "I timed myself answering 12 Python interview prompts in Urdu
   with a 30-second countdown." Problem: passive reading does not fix the
   interview freeze. Demonstration: two scored passes on a 12-prompt drill.
5. **Cooking (illustrative, not run live)** — "I cooked shawarma on a £20 budget
   and weighed it against the takeaway." Problem: home cooks assume an
   unavailable ingredient is required. Demonstration: cook twice, weigh both,
   taste side by side.

## 7. Security

No new public surface beyond authenticated, CSRF-protected routes. The outcome
gate is server-enforced. Assignment and production review are role-checked.
PDF and dossier reads are scoped to the idea owner. The exposed GitHub token
still requires owner revocation.

## 8. Release classification

| Item | State |
| --- | --- |
| Creative integrity gate | implemented, unit-tested, live-verified |
| Director Today | implemented, browser-verified |
| Review lifecycle | implemented, live-verified |
| Publishing package | implemented, live-verified |
| Pairwise ranking | implemented, unit-tested, live-verified |
| Cloud/local worker | not implemented |
| SSD library V2 | not implemented |
| Urdu ASR | blocked |
| Hybrid retrieval | not implemented |
| Full acceptance sweep | partial |

## 9. Remaining owner blockers

- Revoke the exposed GitHub token.
- Provide licensed Urdu/mixed speech for the ASR benchmark.
- Provide YouTube OAuth client credentials for verified connections.
- Decide the default creative model (27B quality vs fast-model latency).

## 10. Next actions (ranked)

1. Cloud/local worker protocol (P0, explicitly postponed too long).
2. SSD library V2 with the authorized-folder workflow.
3. Hybrid retrieval benchmark on a realistic corpus.
4. Full clean-database acceptance sweep and browser journeys for director,
   creator and editor.
5. Human blind review of the M1/M2/M3 queue; then a matched 100-opportunity
   model evaluation.
