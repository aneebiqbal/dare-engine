# Mission 032.2 — Production Intelligence Closure: evidence report

Engineering scope: 60 h. Worktree `/Users/mac/Desktop/products/clipdesk-m032`,
branch `mission/032-creator-experience`, baseline `main` `458f1608`.
All eight Mission 032.1 commits are preserved (verified: `git log main..HEAD`
starts at `329e5279` and ends at `d683b839` before this mission's commits).

Everything below was executed against a real runtime, not read from source.

---

## 1. Actual inference configuration and root cause

### What the environment actually has (probed, not assumed)

| Capability | Reality | Evidence |
| --- | --- | --- |
| Ollama | **reachable** from the isolated runtime at `http://host.docker.internal:11434` (HTTP 200) | `local/worker_client.py runtime` |
| Ollama models | `qwen3:8b`, `qwen3:4b`, `qwen2.5vl:7b`, `qwen2.5-coder:14b`, `qwen3.6:35b-mlx`, `qwen3.8:27b-mlx`, `qwen3-embedding:0.6b` | same |
| faster-whisper | **present** on the host (`1.2.1`), `ctranslate2` CPU int8 | `local/worker_client.py runtime` |
| FFmpeg / ffprobe | present (7.1.1 host, 7.1.5 in the API image) | same |
| MLX bridge | **not reachable** (nothing on `:8798`) | same |
| Remote provider | **none configured** in the isolated runtime (`LLM_API_KEY` empty, `LLM_PROVIDER=recorded`) | API container env |
| Paired device (before) | **none** — `worker_devices` 0 rows, `worker_tokens` 0 rows | isolated DB |

### Root cause of `execution_mode=UNAVAILABLE` and `inference.ready=false`

1. `api/app/execution.py::mode()` resolves the mode. The isolated stack set
   `EXECUTION_MODE=` (empty) and `docker-compose.test.yml` sets
   `EXECUTION_MODE_DEFAULT=UNAVAILABLE`, with `LLM_PROVIDER=recorded`.
   `recorded` is a non-production stand-in, so the provider branch is skipped
   and the fallback resolves to `UNAVAILABLE`.
2. `inference_status()` in `api/app/system_status.py` then reports
   `"No inference mode is configured."` — honest, but the runtime was in fact
   sitting beside a usable local model server.
3. The `understand` job is a durable `TRANSCRIPTION` job enqueued for a paired
   device (`api/app/recordings.py::_enqueue_transcription`). With **no device
   paired**, job `fc07678d-c154-4903-a381-ddb96b6f7267` stayed `queued`
   indefinitely. Nothing presented it as "waiting"; it looked like an active
   operation that never finished.

### Resolution (no new inference service, no bypass)

- Set `EXECUTION_MODE=REMOTE_WORKER` on the existing isolated stack (the
  documented production mode: the cloud enqueues, an authorized local computer
  runs the work).
- Paired the **installed** device client `local/worker_client.py` with a
  per-file token (`/tmp/m032_worker_token`, mode 0600) against
  `http://localhost:21176`. No keychain entry and no owner credential was
  touched; the owner's own worker (paired to `clipdesk.bpulse.dev`) is a
  different process and was left alone.
- The device advertised only real capabilities it probed:
  `TEXT_INFERENCE, CREATIVE_INFERENCE, VISION_INFERENCE, TRANSCRIPTION`.
- `GET /system/status` now reports `execution_mode=REMOTE_WORKER (explicit)`,
  `inference.ready=true`, `connected_device = Mac (Mission 032.2), online`.
- **The stuck job resumed by itself**: `fc07678d` was claimed and completed
  (`state=done`, 1 word, 1 moment) with no re-enqueue — the durable checkpoint
  worked. This is the "automatically resume eligible work" requirement,
  demonstrated rather than asserted.

Resource safety was not bypassed: the client logs `deferring claim: memory
pressure warning` and only claims when macOS pressure allows.

---

## 2. Offline import-to-export evidence (no generative provider needed)

A recording with **no script** used to fail export with
`409 "the recording leaves no usable footage for this plan"`, because the plan
was derived only from script scenes. `plan_from_idea` now falls back to one
deterministic **whole-take** clip (`basis: "whole take (no script scenes)"`),
so import → trim/split/reorder → render → export works with intelligence off.

Verified with the generative provider **not required for the edit path**: the
render engine is `ffmpeg cut+concat (deterministic)` and runs inside the API
container. `docs/mission-032/pipeline_evidence.py` reproduces it.

Waveform (a deterministic essential operation) was **broken** in the API image:
`api/app/media_analysis.py` imported `numpy`, which the image does not carry,
so the editor's audio waveform returned HTTP 500. It is now pure standard
library (`array`), verified: 40 real peaks for a real recording, zeros for
silence, `[]` for an unreadable file.

---

## 3. Automatic analysis evidence

With the paired computer, `POST /execution/recordings/{id}/understand` really
transcribes and detects moments:

- `m032_a_invention.mp4` → **16 spoken words** (`"This is a tiny machine that
  sorts light." / "Watch what happens when I change one rule."`), 1 moment
  (`0.0–6.1s, commentary`).
- `m032_b_comparison.mp4` → **15 spoken words** (`"The left keeps every
  frame." / "The right cuts the dead time."`).
- `m032_c_spontaneous.mp4` → **16 spoken words**.

The UI shows these on arrival (no click needed) and never presents a queued job
as a result: the transcript block renders only for `complete` /
`complete_silent`, and `complete_silent` says "No speech was detected in this
recording." rather than a generic failure.

---

## 4. Professional editing proposals

`POST /execution/ideas/{id}/professional` returns one reversible transaction.
Two real defects were found and fixed:

1. **The Director never saw the transcript.** `gather_context` checked
   `isinstance(row[8], dict)` while the recording stores a flat word list, so
   every story came back "no transcript". It now normalizes the real words into
   segments (unchanged, verbatim). The same idea now yields
   `read from 2 spoken segments` with real opening/main/ending beats.
2. **The title overlay was sized for the wrong canvas.** Graphics were sized
   from the plan's *previous* aspect, so a 9:16 treatment inherited a 16:9
   title (`font_size 0.0996` on a 1080×1920 canvas → text filling the frame).
   Overlays are now sized against the treatment's real aspect
   (`font_size 0.0315`); the exported title fits beside the footage.

The proposal distinguishes the AI creative treatment (`Creative challenge`,
with evidence and confidence) from the deterministic baseline.

---

## 5. Three playable exported videos

Original engineering footage, generated for this mission by
`docs/mission-032/make_footage.py` (ffmpeg + macOS `say`; **not the owner's
content**). All three were exported by the product and probed with `ffprobe`.

| Export | Treatment | Container | Command |
| --- | --- | --- | --- |
| `footage/export_A_director.mp4` | **AI-assisted**: Director professional proposal (Creative challenge treatment, title + timer overlays, 9:16) | 1080×1920, 6.13 s, 274,692 B | `make_exports.py` |
| `footage/export_B_manual.mp4` | **Manual deterministic**: split at 3.2 s, reorder, trim to 0.4–3.2 s, two manual captions | 1280×720, 6.03 s, 190,702 B | `make_exports.py` |
| `footage/export_C_spontaneous.mp4` | **Baseline + manual**: whole-take plan, manual caption, vertical style | 1080×1920, 7.23 s, 374,014 B | `make_exports.py` |

Frames extracted from each export are committed beside them
(`export_A_director.jpg`, `export_B_manual.jpg`, `export_C_spontaneous.jpg`).
The `.mp4` files themselves are gitignored by repo policy (`*.mp4`); the two
scripts regenerate them deterministically.

---

## 6. Settings screenshots

`docs/mission-032/evidence/desktop-{dark,light}-settings.png`,
`phone-{dark,light}-settings.png`.

Organisation: **Workspace · Intelligence · Recording · Editing · Daily
discovery · Performance · Advanced.** Diagnostics, research sources, gateway
quotas and the admin link list moved under Advanced (collapsed by default).

- **Intelligence**: real provider state ("Local intelligence ready" /
  "Local intelligence not configured" / "Waiting for computer resources" /
  "Optional remote intelligence available"), the paired computer with its real
  capabilities, a **Run the test** connection check that executes one small
  real prompt, and a standing **"Basic editing available without AI"** badge.
  It states plainly that footage is processed on the own computer and that a
  remote provider is optional and never uploads without authorization.
- **Performance**: the existing policies (Battery saver, Balanced,
  Performance, Hybrid, Manual) with creator-language explanations, the real
  free-memory / load / power readings, and the last deferral reason. No raw
  scheduler stages.
- **Editing**: the caption style, layout preference, default voice and
  voice-over default (extracted from the old account card).

---

## 7. Complete creator journey screenshots

`docs/mission-032/evidence/journey-{A,B,C}*.png`, captured in Chromium at
1440×900 with the console clean.

- **Journey A** — Discover → the comparison idea → Make this video → Record →
  import → Understand (real transcript shown) → Edit → editor → Export ready.
- **Journey B** — Create → Import footage → import → Understand → Edit → editor
  → Export ready.
- **Journey C** — Create → Start with an idea → custom brief → Record → import →
  Understand → Edit → editor → Export ready.

All three enter the same idea → studio → editor lifecycle. Restart persistence
was verified in Mission 032.1 (the recording and its state survive a reload)
and re-observed here: the Record step shows the stored transcript on arrival.

---

## 8. Independent review

An independent reviewer (a separate agent that wrote none of this code) drove
the real UI in Chromium at 1440×900, 768×1024 and 390×844, dark and light,
read all 34 evidence PNGs, probed all nine MP4s and re-generated
`export_B_manual.mp4` byte-identically. It confirmed the real parts:

- **Offline import → export is real**: fresh idea + `m032_b_comparison.mp4`,
  no Understand → badge `NO TRANSCRIPT`, editor `NOT RENDERED` → Export →
  `EXPORT READY` → a real H.264/AAC 1280×720 6.47 s MP4 that plays.
- **Analysis matches the footage exactly**: A=16, B=15, C=17 words, quoting
  only real lines; a queued job is never rendered as a result.
- **All three exports play**, with real speech audio.

Its material findings, and what happened to each:

| # | Finding | Severity | Action |
| --- | --- | --- | --- |
| 1 | "Download MP4" navigated the editor away instead of downloading (no `download` attribute; the proxy dropped `content-disposition`) | **blocker** | **Fixed**: the anchor carries `download`; the proxy forwards `content-disposition` |
| 2 | Discover's "Run today's discovery" failed silently (422: no channel interests) | material | **Fixed**: the feed now shows the server's message under the button |
| 3 | Studio "Next" banner contradicted the analysis state ("NEXT: UNDERSTAND…" while the card said "connect intelligence") | material | **Fixed**: `next` is derived from the analysis state; a disconnected computer now says "Connect a computer to transcribe — or edit this footage now." |
| 4 | The button read "Analysing…" while nothing could run | material | **Fixed**: it reads "Analysing…" only while a job runs, "Waiting…" while queued, "Checking…" otherwise, and the poll stops when nothing can run |
| 5 | Preset cards rendered text straight on a moving frame with no scrim | material | **Fixed**: the preview is a fixed box above the label/hint, on the surface |
| 6 | Mobile Record step was cramped (fixed player, one-word lines) | material | **Fixed**: the card stacks below `sm`, player full width, text full width |
| 7 | `export_B_manual.mp4` did not show the claimed split/reorder (both clips sourced the same segment) | material | **Fixed**: the export script trimmed the wrong index after the reorder; regenerated |
| 8 | "17 spoken words and 1 moment were found."; a real transcript was labelled "Basic analysis complete." | material | **Fixed**: pluralisation corrected; a transcript now reads "Analysis complete." |

Not changed, with reasons: the floating **Feedback** tab can overlap a field on
a phone (pre-existing global chrome, outside this mission's surfaces); Library
recording rows link to the generic `/production` board because
`/me/ui/recordings` does not expose an `idea_id` (would need an API change);
the Director card for a brand-new custom idea is necessarily generic until the
workshop plan exists.

The verified findings were written into the canonical skill as
`.claude/skills/clipdesk-ui/SKILL.md` **Part 14 / v11.1.0**: Settings organised
by the creator's task, honest derived machine state, media truth in every
image, and the offline evidence denominator.

All eight corrections were re-deployed and re-verified in the browser after the
build: the Download MP4 control fires a real browser download (158,985-byte
`…-draft.mp4`) and the editor URL is unchanged; Discover shows the server's
reason; the presets are legible; the mobile Record card stacks with one-line
status; the editor waveform renders.

---

## 9. Git and runtime identities

Branch `mission/032-creator-experience`; commits after `d683b839`:

- `b8a11c33` honest analysis states + offline baseline draft + Director transcript fix
- `8743e45d` creator-first Settings + readable analysis state + Director aspect fix + three exports
- `a85feafb` dependency-free waveforms + journey evidence
- `db2bdd78` settings hint names the new sections
- `96a2de55` the review's blocker and material findings corrected
- `983eaca2` evidence for the review corrections

Runtime `clipdesk-iso-m032` (Compose project), DB `clipdesk_iso_m032`,
deployment `iso-m032`, web `:21177`, API `:21176`, worker `:21178`, DB `:21179`.
API `/healthz/version` after the final deploy reports
`source_digest 582f0b97…` with `latest_migration 0116_research_run_finalization.sql`.
Owner's app, database, keychain and paired production worker untouched.

Gates after the final deploy: browser acceptance **14 passed**; unit
**2368 passed, 2 skipped**; security suite **47 passed, 1 skipped**;
`scripts/security_check.py` against the isolated runtime **89 checks, 0
failed**; `scripts/check_licenses.py` **ok** (14 allowlisted licences).

---

## 10. Exact remaining blockers

- **Release 0.4.0 (§18) was not published.** No release authorization was given,
  and 0.3.0 must not be replaced. The candidate is prepared in git only.
- **The reviewer could not open the paired-but-offline branch live** (the
  runtime has an online computer), so that state was reasoned from
  `analysis_state`, and the no-provider branch was exercised as a second user.
- **"Prepare demonstration" completion** was not confirmed within 40 s in the
  review runtime (the local model was still starting); the failure path and the
  honest copy are covered, the success path is not.
- **Webcam/screen capture** was not exercised (no media devices in headless);
  imported-media certification is the authorised path.
- **Firefox/WebKit** were not available; Chromium only.
- **Mobile editor panels** (Style/Presets/Captions) were not reachable at
 390 px in the review; not fixed here.
- **Known, not fixed:** the floating Feedback tab can overlap a field on a
  phone; Library recording rows link to the generic `/production` board.
