# Local model benchmarks

Measured on this Apple Silicon Mac, 2026-11-28, with
`scripts/benchmark_local_model.py` (JSON mode, `num_predict=160`, Ollama
resident sampler). No model was downloaded this cycle.

| Model | Cold | Warm | tok/s (cold/warm) | JSON valid | Peak resident |
| --- | --- | --- | --- | --- | --- |
| qwen2.5-coder:14b | 48.5 s | 59.4 s | 19.9 / 20.1 | yes | 15.2 GB |
| qwen2.5-coder-16k:latest | **9.9 s** | **3.5 s** | 28.0 / 28.1 | yes | **11.9 GB** |
| qwen3.8:27b-mlx | 14.6 s | 4.7 s | 34.2 / 35.0 | **no** | 22.0 GB |

Notes:

- The 14b numbers were measured while a live research run competed for the GPU;
  treat them as a lower bound on speed.
- `qwen3.8:27b-mlx` answered quickly but ignored JSON formatting on this prompt
  and needs 22 GB resident, so it is not selected.
- `qwen2.5-coder-16k:latest` is the fastest valid candidate and is used for
  ideation, evidence planning and script writing when `SCRIPT_MODEL` is set.
  The default remains the configured model; routing is explicit, not hidden.

## Routing

`api/app/config.py`: `script_model` (ideation/plan/script override),
`verify_model` (claim verification), `research_evidence_limit` (14),
`script_limit` (5), `warm_model`, `claim_llm_verification` (off by default).
`shared/llm.py` accepts a per-call `model` override and reports the effective
model in `ai_usage`.

## Measured end-to-end effect

Cycle 3 baseline: 7 scripts, 1131 s, 12 requests, 21 unsupported claims.

Cycle 4 first full run (topic "Open source software", evidence limit 14, script
limit 3, script model 16k): 2 candidates, 2 scripts, 0 flagged claims; plan-bound
generation eliminated the unsupported-claim class on that run. The first
ideation call on the old 14b path took 382 s and 1750 completion tokens; after
routing ideation to 16k and capping candidates at 5, comparable calls are tens of
seconds. Exact per-run timings are in the final report.

## Long-output behaviour (honest correction)

The short benchmark above does not predict long generations. Observed on real
research prompts: ideation with the verbose ratings block took 110-382 s on the
14b model (one 1750-token call), and script generation ran 170-250 s per script.
`qwen3.8:27b-mlx` was fast but produced invalid JSON and 22 GB resident, so it
was rejected. Cycle 4 therefore also bounds output: candidates 5, script limit
3, narrative 4-12 beats, narration 700 chars, evidence 14 records. Short prompts
are not used as evidence of long-generation speed.

## Limits

- Peak memory is Ollama's reported resident size sampled during the call, not a
  process peak.
- Urdu script quality was not measured (no Urdu fixtures).
- One-heavy-model-at-a-time is preserved: research concurrency is 1.
- The 30-50% duration target is assessed on the final measured runs; short
  benchmark deltas alone are not claimed as end-to-end savings.
