# Model registry, routing and hardware verification — 2026-12-05

Evidence over claims: every model below was inspected on this machine
(`ollama show`) or on its official Ollama library page. Nothing is selected from
a leaderboard alone.

## Hardware (measured 2026-12-05)

| Fact | Value |
| --- | --- |
| Machine | Apple Silicon M3 Max, 36 GB unified memory |
| Free disk | 185 GB of 926 GB (80 % used) |
| Swap | 8.17 GB used of 9.2 GB — the owner's report is real |
| Ollama | running on the host; 33 GB of models pulled |
| Loaded at inspection | none (idle; the 27B runner had exited) |

A 23 GB and a 19 GB model cannot both be resident in 36 GB with a usable KV
cache, so the router treats residency as a hard constraint and never assumes two
large models are warm at once.

## Installed models (verified)

| Model | Params | Size | Context | Quant | Licence | Capabilities |
| --- | --- | --- | --- | --- | --- | --- |
| `qwen3.8:27b-mlx` | 27.8B | 18 GB | 256 K | nvfp4 | Apache-2.0 | creative, reasoning, vision, tools, thinking |
| `qwen2.5-coder:14b` | 14.8B | 9 GB | 32 K | Q4_K_M | Apache-2.0 | coding, reasoning, tools |
| `qwen2.5-coder-16k:latest` | 14.8B | 9 GB | 32 K | Q4_K_M | Apache-2.0 | coding, reasoning, tools |
| `qwen2.5vl:7b` | 8.3B | 6 GB | 128 K | Q4_K_M | Apache-2.0 | vision, reasoning |
| `qwen3:4b` | 4.0B | 2.5 GB | 256 K | Q4_K_M | Apache-2.0 | fast, reasoning, tools |
| `kimi-k2.6:cloud` | — | — | — | — | cloud | not a local model; never routed locally |

## Shortlisted candidates (verified on the official library)

| Model | Params | Size | Context | Licence | Status |
| --- | --- | --- | --- | --- | --- |
| `qwen3.6:35b-mlx` | 35B-A3B (3B active) | 23 GB | 256 K | Apache-2.0 | pulling 2026-12-05 |
| `qwen3.6:27b-mlx` | 27B | 19 GB | 256 K | Apache-2.0 | candidate, not pulled |
| `muse-glimmer:30b-mlx` | 30B | 19 GB | 128 K | Apache-2.0 (Meta) | pulling 2026-12-05 |
| `qwen3-embedding:4b` | 4B | ~3 GB | 32 K | Apache-2.0 | pulling 2026-12-05 |

Notes verified from the model cards: `muse-glimmer:30b-mlx` is Meta's agentic
30B with DFlash speculative decoding and MLX support; `qwen3.6` is the Qwen3.6
open-weight line with vision/tools/thinking. Both are Apache-2.0, so commercial
use is permitted. The currently working `qwen3.8:27b-mlx` is **not** removed.

## Router (`api/app/model_router.py`, `shared/model_registry.json`)

Skills declare a capability, never a model name. `kind_capability` maps each job
kind to a capability; the registry describes each model's licence, size,
context, capabilities and per-capability quality. Selection:

1. an explicit stage/config model always wins (backward compatible);
2. the model must fit `MODEL_AVAILABLE_GB` (default 36, measured live);
3. a model already resident is preferred, so a batch does not pay a reload;
4. the profile (`fast` / `balanced` / `quality` / `automatic`) sets the
   quality-speed trade-off; `automatic` uses the strongest model that fits and
   falls back to balanced;
5. capability fallback is explicit (creative → reasoning → coding → fast), and
   an embedding model is never used for creative work.

`plan_batch` groups a set of requests so each model loads once, resident model
first. The runtime status endpoint (`GET /dashboard/runtime`) now reports the
profile, measured free memory and the selected model per capability.

## Safety rules observed

* Downloads are sequential, largest first; the working 27B model is untouched.
* `scripts/bench_models.py` refuses to run while a real inference job is queued,
  takes the worker's `~/.clipdesk/heavy.lock`, and aborts the moment a real job
  appears.
* No Docker container, browser, editor or unrelated process is stopped; only
  Clipdesk's own worker lock is taken during a benchmark.

## First measurements (installed models, 3 channel-audit tasks, 2026-12-05)

| Model | Gen tok/s | TTFT (cold / warm) | JSON schema valid |
| --- | --- | --- | --- |
| `qwen3.8:27b-mlx` | 28.1 | 0.70 s / — | 3/3 |
| `qwen2.5-coder:14b` | 27.2–29.1 | 4.69 s / 0.36 s | 3/3 |
| `qwen3:4b` | 81.7–81.9 | 2.07 s / 0.12 s | 3/3 |

## Full 30-task Clipdesk router suite (installed models, 2026-12-05)

Source: `benchmarks/results/router_installed_2026-12-05.jsonl` (90 rows).

| Model | Tasks | Valid JSON | TTFT s (mean) | Gen tok/s (mean) | Wall s (mean) |
| --- | --- | --- | --- | --- | --- |
| `qwen3.8:27b-mlx` | 30 | 30/30 | 1.39 | 29.52 | 5.39 |
| `qwen3:4b` | 30 | 30/30 | 0.54 | 26.47 | 4.31 |
| `qwen2.5-coder:14b` | 30 | 30/30 | 0.91 | 16.96 | 7.28 |

Per capability (gen tok/s):

| Capability | 27B | 4B | 14B |
| --- | --- | --- | --- |
| creative (10) | 28.5 | 28.2 | 11.1 |
| reasoning (20) | 30.0 | 25.6 | 19.9 |

Routing implication (measured, not leaderboard): keep **27B resident for creative/quality**; use **4B for `fast`**; do **not** prefer 14B for creative batches — it is slower and weaker on these structured Clipdesk tasks. Re-bench after `qwen3.6:35b-mlx` / Muse Glimmer finish downloading. Registry `quality.speed` scores were updated to match.
