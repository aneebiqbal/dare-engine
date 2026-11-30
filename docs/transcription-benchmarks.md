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

### Urdu normalisation rules (deterministic, before WER/CER)

Transliteration and diacritics are presentation, not lexical content, so the
script normalises both sides before scoring when a reference language is Urdu
(or Arabic-script `ar`/`fa`/`ps`/`sd`):

1. Unicode NFKC.
2. Strip Arabic harakat/tatweel (U+064B–U+0652, U+0670, U+0640).
3. Unify alef variants (U+0622/U+0623/U+0625 → U+0627) and final form U+0649 → U+06CC.
4. Unify Arabic yaa U+064A → Urdu yaa U+06CC and kaf U+0643 → U+06A9.
5. Collapse whitespace.

These rules never merge distinct words (`کتاب` vs `کتابیں` stays different), and
they are unit-tested in `tests/unit/test_transcription_bench.py`. They reduce
false transcription errors caused by spelling style; they do not measure accent,
code-switching or semantic preservation.

## What is measured

| Item | Status |
| --- | --- |
| English synthetic speech (macOS `say`, labelled synthetic) | **WER 0.0, CER 0.0**, 3.76 s wall for ~4 s audio on MLX large-v3 |
| English owner fixture | NOT MEASURED (no owner recordings) |
| Urdu | NOT MEASURED (no licensed Urdu fixture or Urdu TTS voice on this machine) |
| Urdu-English code-switching | NOT MEASURED |
| Technical vocabulary / proper names / noise / multi-speaker | NOT MEASURED |
| Peak memory | NOT MEASURED |

## Certification blocker

Owner recordings (English, Urdu, mixed, long stream) are required for a real
verdict. Until they exist, no Urdu accuracy claim is made. Parakeet V3 is not
used as an Urdu model; Whisper is the transcription engine and translation is an
optional derivative.
