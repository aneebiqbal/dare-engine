# Clipdesk AI research lab

Reproducible local-model experiments. No private recordings or protected source
data belong here; datasets are small, labelled fixtures with a provenance note.

## Layout

- `configurations/` — named model/runtime configurations (JSON).
- `datasets/` — versioned task inputs and reference outputs.
- `results/` — machine-written result JSON, one file per experiment run.
- `reports/` — human-readable comparisons (`scripts/compare_experiments.py`).

## Experiment record

Every run records: experiment id, git commit, date, hardware, OS, runtime,
model identity and revision, quantization (as reported by the runtime), context
length (as reported), prompt version, dataset version, input fingerprint, seed
where supported, configuration, per-run latency/tokens/throughput, peak memory
sample, structured-output validity, quality checks, failures and final decision.

## Commands

```sh
# Long structured generation benchmark (cold + warm, repeats)
MODEL=qwen2.5-coder-16k:latest TASK=script VARIANT=full REPEATS=3 \
  .venv/bin/python scripts/benchmark_generation.py

# Prompt-compression variant on the identical input
MODEL=qwen2.5-coder-16k:latest TASK=script VARIANT=compact REPEATS=3 \
  .venv/bin/python scripts/benchmark_generation.py

# Compare two result files
.venv/bin/python scripts/compare_experiments.py results/a.json results/b.json

# Short-prompt inference certification (existing harness)
MODEL=qwen2.5-coder:14b .venv/bin/python scripts/benchmark_local_model.py
```

Heavy inference runs are serialized: only one benchmark should drive Ollama at
a time. The script unloads the model between cold runs and samples resident
memory; it never downloads a model.

## Measured (2026-11-29, M3 Max 36 GB)

| Config | Task/variant | Median wall | Output tokens | Schema valid | Peak resident |
| --- | --- | --- | --- | --- | --- |
| qwen2.5-coder-16k:latest | script/full (3 runs) | 29.68 s | 760 | 1.0 | 11.9 GB |
| qwen2.5-coder-16k:latest | script/compact (3 runs) | 17.29 s | 468 | 1.0 (assembly 1.0) | 11.9 GB |
| qwen2.5-coder:14b | script/full (3 runs) | 39.28 s | 766 | 1.0 | 15.2 GB |

Result JSON: `results/gen-script-*.json`. Compare with
`scripts/compare_experiments.py --allow-variant <full.json> <compact.json>`.
