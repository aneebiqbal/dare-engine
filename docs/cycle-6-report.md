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

## Performance

| Metric | Cycle 5 | Cycle 6 |
| --- | --- | --- |
| Script generation, identical input, median of 3 | ~185–214 s observed in Cycle 4 on a competing GPU | **29.68 s (16k full), 17.29 s (compact)** |
| Output tokens per script | ~1,750 (Cycle 4 ideation example) | 760 full / 468 compact |
| Schema-valid rate | not measured | 1.0 both variants |
| Peak resident | 15.2 GB / 11.9 GB samples | 15.2 GB (14b), 11.9 GB (16k) |
| Full local brief | 5–24 min | NOT MEASURED this cycle |
| First useful evidence | unbounded | live sessions 23–25 s ceiling |

## Experiments

| Experiment | Result | Decision |
| --- | --- | --- |
| 16k full vs compact payload | −41.7 % latency, −38.4 % tokens, no validity loss | accepted behind default-off flag |
| 14b vs 16k full | 14b 39.28 s / 15.2 GB vs 16k 29.68 s / 11.9 GB | 16k preferred for editorial tasks |
| Modality fusion ablation | not executed (no labelled clip set) | deferred; honest gap |
| Prompt compression (angles) | −45 % payload chars | recorded; production switch not made |

## Quality

- Unit: **265 passed, 1 skipped** before the final generator additions; final
  count re-run at certification.
- Acceptance: pipeline + studio page pass natively; relay control path fixed;
  production-build Chromium journeys pass against `:3203`.
- TypeScript clean; production build exit 0; OpenAPI regenerated.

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

## Next

1. Run a fresh live creator journey with stage timings and compare target A–E.
2. Execute the multimodal ablation on an authorised recording.
3. Human review of compact scripts and the clip queue.
4. Switch the default editorial model to the measured 16k configuration and
   enable compact mode only if creators approve the output.
