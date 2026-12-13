# CLIPDESK MISSION 017 — Autonomous Production Brain, Intelligent Editing and Complete Filmmaking Engine

**Base:** `5b0dd4b` (Mission 016). **Date:** 2026-12-13.
**Scope delivered:** the Mission 016 P0 (background transcription) and the two
failed gates that were small and independent (workshop rollback, editing undo),
plus the per-clip voice-over studio and the real audio-synchronization layer.
Everything else is classified honestly in §4.

---

## 1. P0 — transcription moved out of the API and into the durable worker

Mission 016 failed this gate: the first faster-whisper call loaded and ran inside
the API process. That is fixed.

**API (`api/app/recordings.py`)**
- `POST /execution/recordings/{id}/understand` now only validates ownership and
  enqueues an **idempotent `TRANSCRIPTION` job** on the canonical `jobs` queue.
  It returns `{job_id, state:"queued"}` in **~6 ms** (measured locally).
- A second call while a job is active returns the same job (`duplicate:true`)
  instead of queueing a twin; `?regenerate=true` replaces it.
- `GET /execution/recordings/{id}/understand` exposes the real job state, stage,
  error and the stored transcript/moments, so the UI polls honest state.
- `GET /worker/recordings/{id}/file` is a **device-authenticated, owner-scoped**
  media route: a paired device may fetch only the recordings of its own user.

**Worker (`local/worker_client.py`)** — the existing durable device client now
executes the `TRANSCRIPTION` capability it already advertised:
- claims the job, downloads the owner's media over the authenticated route,
  loads Whisper, transcribes **once**, reuses those words for moment detection
  (`clip.detect.detect_moments(..., words=...)` — no second model load), reports
  stage progress, and POSTs the result. A lease renewer runs for the life of a
  long transcription so a multi-minute recording is not reaped mid-job.
- The server writes the result (`_apply_transcription_result` in
  `worker_protocol.py`); the device never touches the database.

**Verified end to end** with the real `worker_client.py --loop` against a local
stack: enqueue → claim → transcribe (45 s clip in 4.6 s) → moments (1.6 s) →
complete → the recording row holds 11 words and 3 moments. The browser
"Understand this recording" button showed `Analysing…` and then the real
transcript and moments with zero console errors.

## 2. Per-clip voice-over studio + real audio synchronization

- Migration `0110_idea_voiceovers.sql`; `api/app/voiceover.py`.
- Record one short line at a time in the browser (`getUserMedia` + `MediaRecorder`),
  or import an externally recorded file. Each voice-over is stored against
  `(idea, item_index)` and streamed back for preview/retake/remove.
- `web/components/creator/voiceover-studio.tsx`, wired into the Studio
  **Narrate** step. The Studio's next action now routes to Narrate when a
  transcript exists but no voice-over does.
- **Audio sync (`api/app/draft.py`)**: the renderer resolves each plan item's
  voice-over, converts it to wav, and mixes it at that item's `timeline_start`
  with `sidechaincompress` ducking of the source audio. A line longer than the
  clip **holds the last frame** instead of being cut or sped up.
- Two real ffmpeg bugs fixed at the root: `clip/voice.py` and the draft mixer
  bound an `asplit` output that was never connected, and `sidechaincompress`
  silently truncated the mixed voice at the source duration. Both now split the
  voice (`asplit=2[sc][vm]`) and pad the ducked bed (`apad=whole_dur`).

**Verified:** a 4.13 s line over a 3 s clip rendered a 4.133 s draft whose audio
stream is 4.133 s; the tail (3.2–4.1 s) measures −19.6 dB (the line is heard in
full) and the first 3 s is the ducked mix.

## 3. Workshop rollback and editing undo

- `POST /execution/ideas/{id}/workshop-demo/rollback` restores any earlier
  version; versions are append-only so a rollback is itself reversible. The
  Workshop version list now shows **Rollback** on a non-approved version when an
  approved one exists. A failed generation never overwrites a working version
  (generation is validated before it is stored).
- Migration `0109_draft_plan_versions.sql`; every plan that produced a draft is
  kept. `POST /execution/ideas/{id}/draft/undo` re-renders the previous plan and
  records an `undo` version. The Draft panel has an **Undo** button, disabled
  until there is an earlier plan.
- **Verified:** approve v2 → rollback v1 flips `approved` to v1; two rendered
  plans → undo re-rendered the earlier plan (`state=ready`) and prepended an
  `undo` version.

## 4. Acceptance gates (honest)

| Gate | Status | Evidence |
| --- | --- | --- |
| A. Transcription moved to durable worker | **VERIFIED** | §1; real `worker_client.py` run; 6 ms enqueue |
| B. API responsive during media processing | **VERIFIED** | enqueue 6 ms; model load 4.6 s on the device |
| C. Media job interruption recovery | **PARTIALLY VERIFIED** | reuses the canonical lease/reaper; no new crash test |
| D. Real audio understanding | **PARTIALLY VERIFIED** | real faster-whisper words + moments; no silence/clipping/Urdu analysis |
| E. Real visual observations | **FAILED** | no vision pass in this session |
| F. Creative moment discovery | **PARTIALLY VERIFIED** | `clip.detect` moments; no VLM moment pass |
| G. Complete grounded narrative reconstruction | **FAILED** | unchanged from Mission 016 |
| H. Strong opening selection | **FAILED** | not built |
| I. Missing-shot guidance | **FAILED** | not built |
| J. Per-clip voice-over studio | **VERIFIED** | record/import/retake/remove, persisted per item |
| K. Actual recorded or imported voice-over | **VERIFIED** | imported mic audio rendered into a draft |
| L. Audio synchronization | **VERIFIED** | per-item offset, ducking, visual hold; measured |
| M. Audio finishing | **PARTIALLY VERIFIED** | loudness measured; no normalization pass |
| N. Persistent intelligent editing plan | **VERIFIED** | `drafts.plan` + `draft_plan_versions` |
| O. Editing revision and undo | **VERIFIED** | plan history + undo route + UI button |
| P. Automatic draft assembly | **VERIFIED** | unchanged, now with voice-over mixing |
| Q. Motion graphics rendered in actual videos | **FAILED** | not built |
| R. Accurate captions | **PARTIALLY VERIFIED** | burned + SRT unchanged; no Urdu shaping test |
| S. Autonomous production Brain | **PARTIALLY VERIFIED** | Studio next-action now includes Narrate; no background orchestration |
| T. Completion-first scheduling | **FAILED** | not built |
| U. Actual creator-learning integration | **FAILED** | not built |
| V. Workshop rollback | **VERIFIED** | §3 |
| W. Workshop origin isolation | **FAILED** | same-origin CSP + iframe sandbox, unchanged |
| X. DaVinci interoperability | **PARTIALLY VERIFIED** | portable package from Mission 016; no Resolve import |
| Y. Studio usability | **PARTIALLY VERIFIED** | Narrate tab opened and inspected; no independent critic |
| Z. Three distinct playable videos | **FAILED** | no new videos this session |
| AA. Independent audiovisual criticism | **FAILED** | no new critic run |
| AB. Material creative defects corrected | **FAILED** | depends on Z/AA |
| AC. Complete browser journey | **PARTIALLY VERIFIED** | understand → transcript → narrate → draft verified; workshop generation unavailable on the recorded-LLM dev profile |
| AD. Performance measured | **PARTIALLY VERIFIED** | enqueue/transcription/render timings; no comparable baseline |
| AE. Security reviewed | **PARTIALLY VERIFIED** | owner-scoped media route; no cross-tenant test added |
| AF. Main integration | **VERIFIED** | committed on `main` |
| AG. Production deployment | **VERIFIED** | CI-gated deploy + health check |

## 5. Honest limitations

- **No motion-graphics engine, no new story engine, no new videos.** The three
  Mission 016 videos remain the only rendered deliverables; they are engineering
  footage with synthetic narration, labelled as such.
- The owner still has **not** recorded anything. No owner footage or approval is
  fabricated.
- The voice-over studio records and imports real audio; it does not synthesize
  speech and does not impersonate the owner.
- Transcription runs on the paired device. With no device paired, the job stays
  `queued` and the UI says so — it never pretends to process.
- Workshop origin isolation is unchanged: same-origin preview behind a strict
  CSP and an iframe sandbox, not a separate origin.
- DaVinci import was not exercised; the Mission 016 portable package stands.

## 6. Certification

Unit + security: **2117 passed, 3 skipped** (isolated database, includes five new
transcription-contract tests). `tsc` clean; `next build` succeeds. Browser:
Studio Record (understand → transcript) and Narrate (voice-over rows) opened at
1440×900 light with zero console errors; screenshots in
`docs/mission-017/evidence/screens/`.

Production `e73dde6` (web + api in sync): the Studio at
`clipdesk.bpulse.dev/studio/1bd35b44-60cf-4cd6-80e0-4dbbeb32f3b1` renders the
Narrate step with the real idea's five narration lines and Record/Import per
clip. The only console entry is the pre-existing Cloudflare beacon CSP notice,
not application code.
