# Model registry

Status: candidates below are **candidates**, not installed defaults. The live
engine manager (`api/app/models.py`) lists Ollama models and the MLX Whisper
bridge; it records install state and size but has no benchmark columns yet.

## Runtime tiers

| Tier | Hardware | Notes |
| --- | --- | --- |
| Primary | Apple Silicon macOS, ~32 GB unified memory | MLX Whisper on Metal; one heavy model resident at a time |
| Secondary | Apple Silicon, smaller memory | smaller quantization, reduced context |
| Tertiary | Windows compatible hardware / CPU fallback | Ollama + whisper.cpp; MLX does not run on Windows |

## Candidates

| Task | Candidate | Runtime | Licence check | State |
| --- | --- | --- | --- | --- |
| Transcription | `mlx-community/whisper-large-v3-mlx` | MLX (Metal) | model licence must be checked per revision | used today |
| Transcription | `mlx-community/whisper-large-v3-turbo-mlx` | MLX | check | candidate |
| Transcription | whisper.cpp large-v3 | CPU/GPU | check | candidate |
| English only | NVIDIA Parakeet TDT 0.6B v3 | Transformers | **no Urdu support — never the universal engine** | rejected as universal |
| Text reasoning | Qwen3-8B quantized / `qwen3:8b` via Ollama | Ollama | Apache-2.0 family; verify exact build | used today |
| Vision | `qwen2.5vl:7b` (Apache-2.0) | Ollama + bridge | Apache-2.0 | optional pass |

## Registry fields required

Model id, task capabilities, provider, runtime, quantization, exact revision,
model-weight licence (separate from the inference library), download size,
expected/actual memory, benchmark results, integrity metadata, supported
languages, known limitations, installation state.

## Download discipline

Never auto-download very large models. One recommended configuration for
ordinary creators; accurate byte progress, resume where possible, integrity
check, storage validation, cancel/retry, explicit licence display, uninstall.
Bundled executables must be lawfully redistributed (see `docs/licences.md`).
