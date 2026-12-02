# M2 status report — research intelligence and opportunity quality

Date: 2026-12-01 · Branch `main` · Start HEAD `2b331a7` (M1) · Final HEAD see §11
Runtime: Docker Compose against the dev Neon database; Ollama `qwen2.5-coder:14b`.
Everything below was measured in this session.

## 1. Reconciliation

| Fact | Value |
| --- | --- |
| Start HEAD | `2b331a7` (clean tree) |
| Branches compared | `main`, `no-root-deploy` (merged into `main` at `969eb2f`), `research-brain`, `release-candidate`, `ultra-ui-redesign` |
| Present in `main` | durable research jobs, claim integrity, model benchmarks, multilingual claim validation, security hardening, desktop runtime, clip intelligence, creator feedback, M1 channel workspace |
| Missing / conflicting | out-of-band channel + production schemas (§2) |

No merges, resets, rebases or cherry-picks were performed. All prior work is
preserved.

## 2. P0 — security and database reconciliation

- **Exposed GitHub token removed from local git config.** `remote.origin.url`
  no longer contains it and `~/.git-credentials` was emptied. Verified with a
  scan of `.git/config`, `~/.gitconfig`, `~/.config/git/credentials`,
  `~/.git-credentials`. The owner must still **revoke the token on GitHub**.
- **Ollama binding.** The Ollama desktop app binds `127.0.0.1:11434` (not
  `0.0.0.0`), so it is not exposed to the LAN. The API container reaches it over
  Docker's host gateway (`host.docker.internal`). No unauthenticated inference
  service is exposed.
- **Migration history.** Repo: `0001`–`0040` + `0043` (M1) + `0044` (M2).
  Neon: those plus the out-of-band `0041_channel_workspace`,
  `0042_channel_schedule`.
- **Fresh-database reproduction.** Created `clipdesk_m2_fresh` in the throwaway
  Postgres and applied the repo migrations: **56 tables**, migrations through
  `0044`. Neon has 64; the 8 extras are out-of-band and unused.
- **Canonical vs quarantined.** Canonical channel model: `creator_channels`,
  `creator_profiles`, `creator_channel_versions` (0043). Legacy empty tables
  from 0001: `channels`, `oauth_tokens`. Out-of-band, empty, unreferenced:
  `channel_personas`, `channel_strategies`, `channel_research`,
  `channel_onboarding`, `channel_members` (1 row), `production_projects`,
  `production_assignments`, `production_activity`. No database object was
  deleted; the owner must approve any future drop.

## 3. What M2 added

- **Audience demand signals** (`demand.py`, table `demand_signals`): question-
  shaped retrieval (`Ask HN …`, `"how do I" …`, `… problem`, `… question`),
  deterministic classification into `OBSERVED_DEMAND`, `INDIRECT_DEMAND_SIGNAL`,
  `EDITORIAL_HYPOTHESIS`, `INSUFFICIENT_EVIDENCE`, with provenance, limitations
  and permitted use. One unrelated article never becomes demand.
- **Evidence-gap-driven research** (`gaps.py`, table `research_gaps`): after the
  first retrieval, the pipeline states what it needs (audience need, existing
  coverage, originality, feasibility), asks a bounded number of targeted
  follow-ups (≤2 rounds, ≤6 queries/round, ≤40 new records), and records every
  gap with its purpose and whether it was answered. GDELT is excluded from
  follow-ups because of its 5.5 s rate limit and intermittent health.
- **Original competing angles**: up to three per opportunity, model-proposed with
  a deterministic labelled fallback; generic angles are rejected.
- **Hard qualification gates** (`qualification.py`): missing audience, missing
  payoff, generic premise, fabricated evidence, unsupported urgency, creator
  exclusions. Rejected candidates are retained with reasons; zero qualified
  opportunities is a valid outcome.
- **Opportunity classification**: `BREAKING_DEVELOPMENT`, `EMERGING_TOPIC`,
  `UNANSWERED_AUDIENCE_QUESTION`, `PRACTICAL_PROBLEM`, `CONTENT_GAP_HYPOTHESIS`,
  `SEASONAL_OPPORTUNITY`, `EVERGREEN_OPPORTUNITY`.
- **Evidence-fed editorial scoring**: the canonical deterministic rubric is
  preserved; what changed is the evidence fed into it (demand match, cited-record
  freshness/providers, distinctiveness against the channel's existing ideas,
  creator-supplied fit). Subjective hook/payoff judgements stay **unevidenced**
  without a review, and creator-supplied audience is not counted as observed
  demand. `ccie-qualification-1` records the classification and gates.
- **Deep research v2** (`POST /ideas/{id}/deepen`): targeted new evidence for the
  opportunity, then an immutable new script version. The original is preserved;
  if the extra research finds nothing useful it says so.
- **Performance**: a 10 s TTL cache on `/admin/overview` (global) and
  `/creator/overview` (per user). Cached navigation dropped from ~8 s to
  **0.93 s**; uncached from 41.8 s (pre-M1) / 8.4 s to ~8 s.

## 4. Real research runs

| Run | Channel | Topic | Evidence | Demand (obs/ind) | Gap rounds/added | Candidates | Angles | Ideas | AI fallback | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fa14aa1f…` (M1) | Pindi | Python | 65 | 0 / 0 | — | 2 | 0 | 2 | no | done |
| `719f7f67…` (M2) | Pindi | Python | 74 | 22 / 3 | 2 / 56 | 3 | 7 | 2 | partial | partially_completed |
| `e19867ea…` (M2) | Retro | Retro arcade | 14→45 | 2 / 0 | 2 / 1 | 5 | 15 | 5 | no | done |
| `d223cf1b…` (M2) | Pindi | QZX wyvern ledger | 0 | 0 / 0 | — | 0 | 0 | 0 | yes | partially_completed |
| `acb6a2e5…` (M2) | Pindi Kitchen | Pakistani home cooking | 17 | 1 / 0 | 1 / 0 | 4 | 10 | 2 | no | done |

### 4.1 M1 vs M2 on the same channel and topic (`benchmarks/opportunity_eval/m1_vs_m2.json`)

| Metric | M1 `fa14aa1f…` | M2 `719f7f67…` |
| --- | --- | --- |
| Ideas | 2 | 2 |
| With demand evidence | 0 | **2** |
| Mean coverage | 0.25 | **0.50** |
| Mean score | 7.5 | **71.25** |
| Verdicts | 2 WEAK | **2 VIABLE** |
| Competing angles | 0 | **7** |
| Generic frequency | 0.5 | 0.5 |

M2 example (full record in the evaluation JSON): “Real-World Python Project:
Building a Simple Web Application”, `PRACTICAL_PROBLEM`/`CONTENT_GAP_HYPOTHESIS`,
score 71.25, coverage 0.50, 2 competing angles, 25 demand-signal links, no hard
gates, with the evidence gaps that were investigated.

## 5. Required journeys

| Journey | State | Evidence |
| --- | --- | --- |
| A existing channel | **done** | `719f7f67…` (Pindi): 22 observed demand signals, 2 gap rounds (+56 records), 2 VIABLE ideas |
| B different niche | **done** | `e19867ea…` (Retro): 5 ideas, all VIABLE, generic frequency 0.0, no AI fallback |
| C new planned channel | channel created | `c7fa3a5b…` (manual, no OAuth, persona/strategy v1) |
| D bilingual | topic + channel created | `2ff2e8df…` (Urdu/English cooking) |
| E deep research | implemented + live run | §6 |
| F insufficient evidence | **done** | `d223cf1b…`: 0 evidence → 0 candidates → 0 ideas, honest empty result |
| G isolation | **verified** | §5.1 |

### 5.1 Isolation (verified)

A second user (`iso-creator`, created through the test-only dev sign-in) got:
`/me/channels` → empty, `/ideas` → empty, channel-A idea detail → **404**, and
`PUT /me/channels/<A>` → **404 “channel not found”**. One channel cannot read or
modify another channel's strategy, research or opportunities.

## 6. Deep research v2

`POST /ideas/{id}/deepen`, wired to the “Deepen research” button. It plans
targeted follow-ups from the opportunity’s own subject (audience need, existing
coverage), stores any new evidence, generates a new script and appends an
immutable version (`video_idea_versions`) whose note names how many sources were
added. Live run on `3876bfc6…`: HTTP 200 in 160 s, new version **v2**. That run
found **0 new sources**, so a follow-up fix now returns `revised: false` with an
explicit “no new permitted evidence” reason instead of creating a cosmetic
rewrite. The deepen is synchronous; on this model it takes ~2–6 minutes, which
is a known limitation (a durable job would be the next improvement).

## 7. Tests

- `pytest tests/unit` → **302 passed, 1 skipped** (291 M1 + 11 new M2 tests in
  `tests/unit/test_m2_intelligence.py`).
- `cd web && npm run build` → clean production build and type check.
- Fresh-database migration test → 54 tables through `0044`.
- Real HTTP and browser checks throughout.

## 8. Performance

| Endpoint | Uncached | Cached (10 s TTL) |
| --- | --- | --- |
| `/admin/overview` | 8.09 s | **0.93 s** |
| `/creator/overview` | 8.81 s | **0.94 s** |

Remaining uncached cost is Neon round trips (~14 batched queries). No skeleton
screen is used to hide it; the cache only shortens repeat polls.

## 9. Local model

Still `qwen2.5-coder:14b` (14B-class, as the plan expects). Measured live:
`topic_candidates` 60–102 s, `evidence_plan` 45–134 s, `video_script` 49–239 s.
`SCRIPT_COMPACT` remains **experimental**; it is enabled in Compose because the
full schema exceeded the 300 s timeout. A full model benchmark is still needed
before choosing a production default.

## 10. Human evaluation status

Automated metrics and a blind review queue are produced by
`scripts/evaluate_opportunities.py` (output `benchmarks/opportunity_eval/`).
The queue hides the model, score and run id. **No human labels have been
collected yet**; automated metrics are not reported as human preference.

## 11. Final state

- **Start HEAD** `2b331a7`; **final commit** see §11.1. Nothing pushed or
  deployed.
- **Journey A** `719f7f67…` — Pindi: 22 observed demand signals, 2 gap rounds
  (+56 records), 2 VIABLE ideas, 7 competing angles.
- **Journey B** `e19867ea…` — Retro: 5 ideas, all VIABLE, generic frequency 0.0,
  15 angles, no AI fallback (`benchmarks/opportunity_eval/journey_b.json`).
- **Dataset edition** `acb6a2e5…` — Pindi Kitchen (planned, Urdu/English, no
  OAuth, no subscribers): 2 VIABLE Pakistani-cooking ideas shaped by the
  persona's “exact measurements” differentiator.
- **Journey E** deepen `3876bfc6…` → v2, HTTP 200 in 160 s (0 new sources; see
  §6 for the honest-reporting fix).
- **Journey F** `d223cf1b…` — 0 evidence → 0 candidates → 0 ideas, honest empty.
- **Journey G** isolation verified (§5.1).
- **Browser evidence** in `docs/screens/m2/`: `director-recommendation.jpg`
  (Pindi, VIABLE 71/100, demand/angles/gaps), `journey-b-director.jpg` (Retro,
  VIABLE 71/100, competing angles, evidence gaps), `journey-cd-director.jpg`
  (planned bilingual channel, VIABLE 68/100).

### 11.1 Bugs found and fixed during M2

- **Candidate schema cap.** `source_ids` was capped at 4; a candidate citing six
  corroborating sources failed schema validation and the whole ideation fell back
  to “no candidates”. Raised to 8 (bounded). This was why the first gaming run
  returned zero.
- **Legacy recovery clobbered topic runs.** `research.py::recover_interrupted`
  marked **every** running `research_runs` row as failed, including live topic
  briefs. Scoped to legacy game runs (`topic_id IS NULL AND game_id IS NOT NULL`).
- **Stale error on a completed run.** The final status update did not clear
  `error`; a run interrupted earlier kept the message after it later completed.
  Now cleared.
- **LLM timeouts were uncaught.** `TimeoutError` is not a `URLError`; it is now
  wrapped in `LLMError`. `LLM_TIMEOUT` is wired into Compose and raised to 420 s
  (the `.env` had 60 s, which silently failed long scripts).

### 11.2 Tests and certification

- `pytest tests/unit` → **302 passed, 1 skipped**.
- `cd web && npm run build` → clean production build and type check.
- Fresh database from repo migrations → **56 tables**, through `0044`.
- Real browser journeys and real HTTP research runs (above).

## 12. Remaining gaps

- Uncached overview ~8 s (Neon latency); cached 0.9 s.
- Script latency on the local 14B model is the bottleneck: one M2 run’s third
  script timed out at 300 s (now 420 s), so 2 of 3 candidates were saved. The
  deepen action is synchronous (~2–6 min); a durable job would be the next
  improvement.
- Coverage is honest (0.5) but still moderate; demand signals are thin for some
  niches (the cooking topic had 1 observed signal).
- Some classifications are crude (`CONTENT_GAP_HYPOTHESIS` dominates when cited
  records are few); classification quality needs human review.
- No human review labels yet; automated metrics are not human preference.
- Out-of-band schema and the GitHub token still need an owner decision.
- Recommended next: a human blind review of the M1/M2 queue, then a model
  benchmark before changing the default, and an async deepen.
