# Transcription benchmarks (Urdu / English / mixed)

## Current implementation

- MLX Whisper bridge (`local/mlx_bridge.py`), `mlx-community/whisper-large-v3-mlx`
  by default; worker falls back to faster-whisper when the bridge is off.
- Transcript-first clip analysis, checkpointing and resume are preserved.
- Caption shaping/rendering and Urdu RTL are frontend concerns; no measured
  Urdu quality verdict exists.

## Reproducible benchmark

`scripts/benchmark_transcription.py` takes audio files plus reference transcripts
and reports WER, CER, timestamp alignment, runtime and peak RSS:

```sh
.venv/bin/python scripts/benchmark_transcription.py \
  --audio fixtures/transcription/ --references fixtures/transcription/references.json
```

The script refuses to guess: with no audio it prints `BLOCKED: no licensed audio
fixtures` and exits non-zero. Synthetic fixtures are labelled as such.

## What is measured

| Item | Status |
| --- | --- |
| English fixture through MLX bridge | NOT MEASURED (no permissioned fixture this cycle) |
| Urdu | NOT MEASURED (no owner recordings) |
| Urdu-English code-switching | NOT MEASSED |
| Technical vocabulary / proper names / noise / multi-speaker | NOT MEASURED |
| WER/CER/alignment/runtime/memory | NOT MEASURED |

## Certification blocker

Owner recordings (English, Urdu, mixed, long stream) are required for a real
verdict. Until they exist, no Urdu accuracy claim is made. Parakeet V3 is not
used as an Urdu model; Whisper is the transcription engine and translation is an
optional derivative.
