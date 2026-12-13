# Mission 017 evidence

## Durable transcription (P0)

Measured on a local stack (API 8010, `local/worker_client.py --loop`, 45 s
`tests/fixtures/standin_speech_45s.mp4`):

| Step | Measured |
| --- | --- |
| `POST /understand` enqueue | **6 ms** (second call: 3 ms, `duplicate:true`) |
| Device claim → media download | 1.56 MB over the device-authenticated route |
| faster-whisper transcription | **4.6 s** for 45 s of audio (11 words) |
| moment detection (reusing the words) | **1.6 s** (3 candidates) |
| `GET /understand` after completion | `state=done`, 11 words, 3 moments |

The API process never loads a model. The real `worker_client.py` claimed the
`TRANSCRIPTION` job and completed it; the server wrote the transcript and moments.

## Audio synchronization

A 4.13 s voice-over was placed on a 3 s clip:

| Measurement | Value |
| --- | --- |
| rendered draft | 4.133 s video, 4.133 s audio |
| first 3 s (ducked mix) | −19.3 dB mean |
| tail 3.2–4.1 s (voice-over only) | −19.6 dB mean |

The clip's last frame is held so the line is heard in full; the source audio is
ducked under it. Before the fix the tail was −91 dB (silent) because
`sidechaincompress` truncated the graph.

## Screenshots

- `screens/studio-record-understood.jpeg` — Record tab after "Understand this
  recording": the real transcript and detected moments.
- `screens/studio-narrate.jpeg` — Narrate tab with one recorded line on clip 1
  and Record/Import on clip 2.
- `screens/studio-narrate-empty.jpeg` — Narrate tab with no plan yet.

All captured at 1440×900, light theme, zero console errors.
