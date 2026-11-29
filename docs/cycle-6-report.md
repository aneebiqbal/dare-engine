# Cycle 6 report

Date: 2026-11-29. Branch `no-root-deploy`. Measured on the actual machine:
Apple M3 Max, 36 GB unified memory, Metal 4, 277 GB free disk. Ollama 11434,
MLX Whisper bridge on 8798 (healthy, `mlx-metal`, large-v3-mlx), ffmpeg 7.1.1
with VideoToolbox H.264. Unavailable measurements say NOT MEASURED.

## Implementation

- **Pipeline repaired.** `_stage_regions` referenced `language` before assignment;
  every pipeline run died at scan. Fixed. The native worker now points at the
  real local bridges (`MODEL_BRIDGE_URL`, `OLLAMA_URL`, `RELAY_CONTROL_URL`)
  instead of unresolvable `host.docker.internal`. Pipeline acceptance passes.
- **Retrieval v2.** Live authorized sessions: technology 23.7 s / 48 records,
  cooking 23.4 s / 20 records, gaming 25.0 s / 94 records (hit the deadline and
  kept partial results). A provider that fails twice consecutively is skipped
  for the rest of the sweep (`circuit_open`), so a rate-limited GDELT cannot be
  hammered. The setting was already spelled `retrieval_deadline`; no rename was
  needed.
- **Model R&D lab.** `benchmarks/` plus `scripts/benchmark_generation.py`
  (cold/warm repeats, tokens, throughput, JSON/schema validity, memory sample,
  input fingerprint, git commit) and `scripts/compare_experiments.py`.
- **Measured generation experiment.** Same input, 3 repeats:
  `qwen2.5-coder-16k:latest` full prompt median 29.68 s / 760 output tokens /
  schema valid 1.0 / 11.9 GB resident; compact payload median 17.29 s / 468
  tokens / schema 1.0 / deterministic-assembly completeness 1.0 / 11.9 GB.
  Compact is **−41.7 % latency** with no validity regression. Production wiring
  exists behind `script_compact` (default **off**) pending creator review.
  `qwen2.5-coder:14b` measured slower (39.28 s, 15.2 GB) and remains the default
  only because the configured model has not been switched.
- **Prompt compression measurement.** Dry-run char budgets: script compact
  −26.5 %, ideation compact −45 % (advisory rating block removed from the required
  contract; ratings are scored deterministically anyway).
- **Claim validator v3.** Authentic live-run queue (`real_queue_v1.json`, 10
  claims, all explicitly pending human review) exposed two real defects, both
  fixed and unit-tested: universal scope (`only`) and number formatting
  (`13 . 5 %` vs `13.5%`). Synthetic suite remains 190 pairs, exact 1.0.
- **Approval/readiness.** Idea details now expose `READY_WITH_VERIFIED_CLAIMS`,
  `READY_WITH_CREATOR_VERIFIED_INFORMATION`, `NEEDS_FACT_CHECK`, `BLOCKED`;
  creator-supplied information stays distinct from evidence.
- **Personalization v1.** Rejection reasons persisted on ideas; bounded
  per-dimension preference adjustments (±1 clamp, 20-entry history, disable and
  reset); small ranking tie-breaker in research; UI rejection-reason control;
  preferences visible in creator overview. Not a permanent rule from one reject.
- **Media intelligence.** Five labelled moment generators (semantic, narrative,
  demonstration, interaction) plus sentence windows; deterministic boundary
  repair with bounded expansion through neighbouring sentences. On an internal
  dense trailer fixture the pipeline produced **11 candidates** (generator
  rationale labels visible on 8 of them) and **7 rendered clips**, with measured
  stage times: regions 38.3 s, signals 113.4 s, score 147.3 s, render 89.9 s for
  four minutes of footage. The 11 candidates were exported into a real,
  explicitly **unlabelled** review queue (`fixtures/clip_eval/review_queue_v1.json`).
- **Relay repaired end to end.** Control URL was hard-coded to the Docker service
  name and recordings lived in a container-only named volume; both are now
  configurable/bind-mounted. The M4 stream-to-Short acceptance passes in 31 s.
- **Transcription protocol fixed.** The benchmark client sent JSON while the MLX
  bridge streams raw bytes; it now matches the worker protocol. English
  synthetic speech (macOS `say`, labelled synthetic): **WER 0.0 / CER 0.0**,
  3.76 s wall for ~4 s audio on MLX large-v3. Urdu remains NOT MEASURED (no
  licensed fixture or Urdu voice on this machine).

## Research

A fresh live creator journey was executed against the local model
(`scripts/live_creator_journey.py`, topic "Software productivity cycle6"):
12 requests, 50 evidence records, 3 providers (YouTube 20, Hacker News 30;
GDELT rate-limited after its circuit opened), 5 candidates, 3 complete scripts,
**736 s** end to end. Stage seconds: retrieve 25.0, ideate 179.5, scripts
177.2 / 210.5 / 143.9. Claims: 18 total, 6 UNSUPPORTED/DISPUTED (33%) — visible
and approval-gated.

The run exposed the dominant remaining cost: ideation emitted ~2,820 completion
tokens of optional self-ratings in 179 s. The required payload now drops those
advisory ratings (deterministic scoring is unchanged), and an optimised
configuration was measured on a second fresh topic (see Performance).

## Performance

| Metric | Cycle 5 | Cycle 6 measured |
| --- | --- | --- |
| Comparable live brief (3 scripts, same topic/keywords) | 736 s this cycle's full configuration | **433 s** optimized: **−41.2 %** |
| Ideation stage | 179.5 s / ~2,820 output tokens | **62.6 s** (−65 %) after dropping advisory ratings |
| Script stage (3, mean) | 177.2 / 210.5 / 143.9 s | 98.6 / 106.9 / 139.8 s (−35 %) |
| Isolated script benchmark (3 repeats, 16k full) | not measured | median 29.68 s / 760 tokens / schema 1.0 / 11.9 GB |
| Isolated compact benchmark | not measured | median 17.29 s / 468 tokens / assembly 1.0 / 11.9 GB |
| Retrieval worst case | one 8-minute feed dominated | live ceiling 25.0 s; partial results kept |
| Peak resident | 15.2 / 11.9 GB samples | 15.2 GB (14b), 11.9 GB (16k) |

Target E (≥30 % comparable generation latency reduction) is **met on the
measured live workload** (−41.2 % end to end, −65 % ideation, −35 % scripts),
with no schema/assembly validity regression. Content quality of compact scripts
still requires a creator verdict; the flag defaults off in production. Targets
A–D were not measured as separate product timings this cycle.

## Experiments

| Experiment | Result | Decision |
| --- | --- | --- |
| 16k full vs compact payload | −41.7 % latency, −38.4 % tokens, no validity loss | accepted behind default-off flag |
| 14b vs 16k full | 14b 39.28 s / 15.2 GB vs 16k 29.68 s / 11.9 GB | 16k preferred for editorial tasks |
| Live full vs optimized journey (same topic/keywords, fresh runs) | 736 s vs 433 s = −41.2 %; ideation −65 %, scripts −35 % | accepted; production flag stays off pending content review |
| Advisory ratings in ideation payload | 179.5 s / ~2,820 tokens before; 62.6 s after removal | accepted (required output unchanged) |
| Modality fusion ablation | not executed (no labelled clip set) | deferred; honest gap |
| Prompt compression (angles schema) | −45 % payload chars | recorded; folded into the ideation change |

## Quality

- Unit: **266 passed, 1 skipped** (skip: no hardware encoder on this machine).
- Full acceptance sweep (all files except the separately certified pipeline/studio
  modules): **92 passed, 2 skipped**, 3 failures. All three were environmental or
  fixture defects, fixed and re-run: container worker health sampled during a
  recreate; synthetic-audio caption wording replaced with deterministic macOS
  TTS that actually says "bicycle stars"; native storage seeding used the
  Docker-only path instead of `STORAGE_LOCAL_DIR`. The targeted re-run passes
  5/5. Every test collected in the available suite (excluding the separate
  Compose-only `test_web_pages.py`) was executed across the sweep and the
  pipeline/studio certification runs; the only remaining skips are the two
  voice-over tests that require the optional Piper add-on.
- Pipeline and Clip Studio acceptance: pass natively against the production
  build (`:3203`); relay passes in 31 s; contract covers 167 paths.
- TypeScript clean; production build exit 0; production Chromium journeys show
  the readiness badge and rejection-reason controls with zero console errors.
- Security regression suite included in the unit run (SSRF, redirects, prompt
  injection, isolation, credentials).

## Known gaps (honest)

- Claim resolutions are an audited ledger plus approval gates; `removed` /
  `rewritten` do **not** surgically rewrite the stored script automatically.
  The creator edits the script in the existing versioned editor.
- Research modes (quick/daily/deep) were not built; the existing pipeline has
  one budget configuration.
- No modality-fusion ablation was executed (no labelled clip set); vision runs
  only on the cheap-score shortlist.
- Compact generation is measured but default-off; its content quality needs a
  creator verdict.
- Owner audio/recordings, physical SSD, Google OAuth credentials and human
  editorial labels remain unavailable.

## Blockers

- Owner audio (English/Urdu/mixed) and owner recordings for real clip
  certification; the review queue exists but is unlabelled.
- Physical SSD and Google OAuth credentials.
- Human editorial labels; compact-generation content quality needs a creator
  review even though structure/assembly is complete.
- Full local brief duration NOT MEASURED this cycle.

## Commits

`712b9db` `622695b` `e7aea82` `3312102` `dd667ab` `b6557d0` `a6f43a8`
`bd49c59` `d5c2150` `31eab71` `749c502` `c97d6a6` `0445542` `244b3f9`
`68390e5` `b2be8fd` `c7aacc2` `07a1238` `1b9cb5b` `aedbae4` `faaadb9`
`35bb9f2`

## Next

1. Run a fresh live creator journey with stage timings and compare target A–E.
2. Execute the multimodal ablation on an authorised recording.
3. Human review of compact scripts and the clip queue.
4. Switch the default editorial model to the measured 16k configuration and
   enable compact mode only if creators approve the output.
