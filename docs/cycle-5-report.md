# Cycle 5 final report

Date: 2026-11-29. Branch `no-root-deploy`. Every number below was produced on
this machine; unavailable measurements say NOT MEASURED.

## Implementation

- **Bounded, concurrent retrieval** (`api/app/intelligence.py`): independent
  providers run in a worker pool under `retrieval_deadline` (25 s) with
  per-request timeouts. A slow or dead source is reported as `deadline_exceeded`
  / `network` / `rate_limited` / `unauthorized` / `policy_restricted`; healthy
  sources are still returned. GDELT's five-second rate limit is now serialised
  across threads instead of racing.
- **Stage timing instrumentation**: retrieve, cluster, ideate and per-script
  seconds are persisted in `research_runs.counters`.
- **Claim validator v2**: Unicode term comparison (Urdu claims were previously
  scored as empty sets), universal quantifiers require near-complete citation
  coverage, present-tense claims may not rest on evidence older than the
  freshness window. Evaluation dataset v2: 190 synthetic pairs in 19 categories
  plus 10 real pairs pending human review.
- **Approval integrity** (`0036_claim_resolutions.sql`, `api/app/ideas.py`):
  remove / rewrite / attach evidence / creator-supplied / personally verified /
  opinion-hypothesis resolutions in an audit ledger. Resolutions clear the
  workflow gate but never rewrite external validation; only `attached_evidence`
  can change a status, via deterministic revalidation. Personal stories, comedy,
  opinion and creative demonstrations can be approved claim-free with an explicit
  recorded reason.
- **Provider robustness**: recorded and stub LLM clients accepted the router's
  `model` override (they raised `TypeError`, silently downgrading every
  recorded-mode call to a fallback).
- **Media generality**: `worker/clip/content.py` detects podcast, interview,
  education, tutorial, commentary, review, storytelling, comedy, live-stream or
  gaming language and injects type-specific guidance into beat selection, rubric
  scoring and the sampled vision prompt. Gaming is no longer the assumed centre.
- **Progressive delivery UI**: emerging opportunities reload as each script is
  saved; the run card says results arrive progressively.
- **Platform-rule explanation**: idea details return applied rule statements,
  evidence classes and source URLs; `docs/platform-rules-audit.md` records what
  is enforced versus merely documented.
- **Contract**: OpenAPI regenerated (165 paths, was 163) and web types refreshed.

## Before / after

| Metric | Cycle 4 | Cycle 5 measured |
| --- | --- | --- |
| Unit suite | 219 passed, 1 skipped | **243 passed, 1 skipped** |
| Claim eval dataset | 120 synthetic pairs | **190 synthetic pairs, version 2** |
| Claim eval result | recall 1.0, false acceptance 0.0, exact 1.0 | recall 1.0, precision 1.0, false acceptance 0.0, false rejection 0.0, exact 1.0 (synthetic; real pairs excluded) |
| Retrieval worst case | one 8-minute feed dominated a run | hard 25 s sweep deadline; short-deadline test 0.406 s with 4 recorded failures |
| Retrieval scheduler | sequential | median 1.006 s vs 4.0 s sequential lower bound (identical synthetic workload, 5 runs) |
| Approval gate | acknowledgement boolean | audited resolution ledger + explicit claim-free formats |
| Recorded-provider AI | `TypeError` on model override | fixed; games research acceptance passes |
| OpenAPI paths | 163 | 165 |
| Browser certification | dev server only | dev **and** production `next start`, zero console errors |

Performance targets A-E: **not met for full local research runs.** Retrieval is
now bounded, but long structured generation (~3 min/script on the local model)
still dominates; no percentage speed-up is claimed.

## Research

No new live creator-topic research journey was run this cycle. The Cycle 4
measured baseline stands: engineering run 118 evidence / 3 scripts / 15 claims
(4 unsupported); cooking run 49 evidence / 2 scripts / 2 claims (0 unsupported);
gaming run 99 evidence / 1 script / 8 claims (0 unsupported); aggregate
4/25 unsupported versus the 64% baseline. This cycle's research work was
scheduler hardening and validation, measured on synthetic retrieval workloads
and the acceptance suite, not on a fresh public-data run.

## Performance

- Model used for prior measurements: `qwen2.5-coder-16k:latest` (9 GB resident),
  with `qwen2.5-coder:14b` as default. Cycle 5 did **not** re-benchmark models;
  candidate models named in the mandate (Qwen3.5-9B, Qwen3-8B) are not installed
  and were not downloaded. NOT MEASURED this cycle.
- New stage timings exist in the schema but were not captured on a fresh live run.
- Retrieval benchmark (`scripts/benchmark_retrieval.py`, reproducible):
  4 queries × 4 slow calls (1 s each) + healthy peers; median 1.006 s,
  min 1.005 s, max 1.007 s over 5 runs; sequential lower bound 4.0 s.
  Deadline 0.4 s: 0.406 s elapsed, healthy records kept, 4 `deadline_exceeded`
  failures recorded.
- Peak memory: NOT MEASURED this cycle.

## Media

- Content-type awareness implemented; effect on clip quality is NOT MEASURED
  (no human-labelled clip set exists).
- Nine-stage pipeline preserved; no stage renamed or removed.
- Transcription: Urdu normalisation rules and WER/CER metric tests added;
  benchmark remains BLOCKED on licensed audio fixtures.
- SSD: symlink-escape and missing-mount regression tests added; physical drive
  certification remains blocked.

## Quality

- Unit: 243 passed, 1 skipped (skip reason: no hardware encoder on this machine).
- Post-change acceptance: **18 passed** — contract, durable research, production
  lifecycle (including both new claim-resolution tests), games research, and seven
  Chromium journeys against the production build.
- Full available suite executed across two passes (99 tests). Fixed defects:
  recorded/stub `model` override, stale OpenAPI, Playwright mission-pool
  assumption. Re-certified environmental browser failures against the production
  build. Remaining failures: MLX transcription bridge absent (pipeline and
  studio page), synthetic-audio caption wording, relay stream-connect timeout.
- TypeScript clean; production build exit 0.
- Security: the leaked GitHub token was removed from the `origin` remote URL.
  Owner revocation is still required; nothing was pushed.

## Experiments

| Experiment | Result | Decision |
| --- | --- | --- |
| Sequential vs bounded parallel retrieval | 4.0 s bound vs 1.006 s median | accepted |
| Short overall deadline | healthy sources kept, slow ones reported | accepted |
| Prompt compression | not run | deferred; risk to grounding |
| Additional modality fusion | not run | deferred; no cost/benefit measurement |
| Model residency changes | not run | one-heavy-model-at-a-time preserved |

## Commits

`3bd8951`, `f2038fe`, `c98cf6b`, `38ba2a2`, `711fe85`, `1202308`, `3eef57e`,
`340f92b`, `c403095`, `899a0c8`, `29d1403`, `537e87f`, plus this report.

## Blockers

- Owner audio fixtures (English/Urdu/mixed) for transcription certification.
- Physical external SSD for hardware certification.
- Google OAuth client credentials for end-to-end channel connection.
- Human editorial labels for ideas/scripts/clips.
- Local model throughput for full scripts; no paid inference used.

## Next

1. Re-run a full live creator journey with the new scheduler and capture
   per-stage timings; assess target A-D honestly.
2. Wire creator-editable platform-rule preferences and measure their effect.
3. Capture a real clip run with the content-type prompts and label a small
   held-out set.
4. Rebuild the `clipdesk-test-web` acceptance container so WEB suites run
   natively without the production-build workaround.
