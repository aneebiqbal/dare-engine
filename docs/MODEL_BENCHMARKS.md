# Model benchmarks

Only measured numbers are recorded here. Each row lists hardware, input size,
model configuration, baseline, result, variability and tradeoffs. Figures from
prior sessions are marked as such and were **not** re-measured on 2026-11-26
(no Docker daemon; see `CURRENT_STATE_AUDIT.md`).

## Measured (prior session, this machine)

| What | Hardware | Configuration | Result |
| --- | --- | --- | --- |
| Transcription | Colima VM, 4 CPU, 8 GB | MLX Whisper, Metal, 4.9-min fixture, 593 words | 30.17 s (~5.6× realtime) |
| Clip render | same | 3 clips in parallel, software H.264 | 87.1 s wall (~29 s/clip) |
| Warm karaoke re-render | same | transcript + window cached | 6.6 s |
| Worker pool | same | 3 clips, parallel-4 vs serial | 119.8 s vs 188.7 s; warm 70.9 s |
| Moment detection | same | CPU int8, 4.9-min trailer | 26 s warm / 39 s cold |
| OBS live view | host | OBS 33.0.1 / WebSocket 5.7.6 | connected, 640×360 JPEG (4307 B) |
| SSD import | host | mounted DMG | 291.8 s, 1280×720, 33 MB listed and imported |
| Owner stream run | host | 2 h 21 m GTA stream, transcript-first engine | 11 Shorts, ~51 min |

## Required benchmark suite (not yet run as a reproducible command set)

Cold/warm start, peak memory, transcription RTF, tokens/s, structured-output
success rate, vision latency, decode speed, render speed, cache hit rate,
end-to-end time. Inputs: English, Urdu, mixed Urdu/English, Roman Urdu text,
noisy audio, multiple speakers, quiet speech, long streams, screen recordings,
face-camera recordings. Use owner-authorised or licensed material only;
synthetic fixtures are never reported as real-world benchmarks.

## Aspirational targets (engineering goals, not achieved results)

On supported 32 GB Apple Silicon: responsive UI during inference, shell ready in
a few seconds, faster-than-realtime transcription where achievable, no
sustained memory exhaustion, bounded memory for multi-hour recordings,
recoverable jobs after interruption.

## Variability

Report hardware, model revision, quantization and input size with every number.
Do not compare across configurations without noting the difference.
