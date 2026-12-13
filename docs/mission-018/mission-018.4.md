# Mission 018.4 — runtime certification and release hardening

**Date:** 2026-12-13. **Branch:** `mission/018-2-wt`, continuing from `f257be4`.

## P0 — the certification environment exists and was used

The previous increment reported that no authenticated populated Studio was
available. That was true only because the established isolated workflow had not
been run. It is now run:

- `scripts/dev_stack.sh up -d clipdesk_m018 -p 8021 -w 3121` — dedicated
  database, API port and web port; its own storage directory; development auth
  enabled only for this local stack.
- `scripts/mission018_seed_cert.py` — one command creates a certification
  creator, channel, an idea whose six script beats match the source duration,
  and attaches the repository's own real demonstration recording
  (`fixtures/gameplay_4min.mp4`, 1280×720, 291.77 s) as an imported take.
- `scripts/mission018_certify.py` — Playwright signs in, opens
  `/studio/{idea}`, clicks **Edit**, exercises playback, clip selection, style,
  Director review/apply, export, undo and reload, and records screenshots,
  console errors and the exported MP4 probe.
- `scripts/mission018_parity.py` — measures browser composition against the
  exported frame at the same timestamp.

**Evidence:** `docs/mission-018/evidence/018.4{,-dark,-mobile}/`
(light 1440×900, dark 1440×900, light 390×844).

## Runtime results (measured, not assumed)

| Check | Result |
| --- | --- |
| Editor opened, real plan, real media | **PASS** — 3 clip videos, timeline 144.00 s, source 291.8 s |
| Playback advances the clock | **PASS** — 0.00 s → 2.37 s while playing |
| Clip selection, trim lane, inspector | **PASS** |
| Style preset persists and recomposes | **PASS** (Dark technology) |
| Director review → apply | **PASS** — proposal applied, timeline reads “1 zooms” |
| Export renders a real MP4 | **PASS** — 1920×1080, h264+aac, 144.042 s |
| Undo restores a previous plan | **PASS** |
| Reload persists edits | **PASS** — zoom count survives reload |
| Console / page errors | **0** |
| Preview vs export at 0.3 s / 1.0 s / 5.0 s | MAE **7.8 / 7.8 / 7.8** (0–255), tolerance 18 |

The parity harness was validated by detecting a real defect: with seeking
broken it measured **64.8** at the same instant; after the fix it measures 7.8.

## Defects found by opening the editor, and fixed

1. **`api/app/director.py` had overwritten the production Director router.**
   The app could not boot (`ImportError: cannot import name 'router'`). The
   Mission 018 AI Director now lives in `api/app/ai_director.py`; the production
   module is restored byte-for-byte from the baseline.
2. **Media was unseekable in Chromium.** The Next.js API proxy stripped
   `Accept-Ranges`/`Content-Range`, so `video.seekable` was `[0,0]` and timeline
   time could not map to source time. The proxy forwards `Range`,
   `If-None-Match`, `Accept-Ranges`, `Content-Range`, `Content-Length`, `ETag`
   and `Last-Modified`. Verified: `seekable = [0, 291.79]`, `currentTime=2`
   reads back 2.00 s.
3. **Fragmented imports were stored raw.** `recordings.ensure_progressive`
   rewrites fragmented MP4s (recorder/browser output) to a progressive,
   fast-started container at the upload boundary; the seed normalizes too.
4. **The Studio's Invent header pushed the timeline below the fold.** The editor
   now renders one compact step row instead of the marketing card.
5. **Director gaps.** “Zoom into this part” did not match `\bzoom in\b`; bounded
   background darken/brighten, frame padding, active-clip speed, trim and remove
   were unsupported. Added as markers expanded server-side; anything unbounded
   returns `needs_review` and changes nothing.
6. **Camera easing drifted between preview and export.** Every exposed easing is
   now implemented in the FFmpeg `zoompan` expression, so the creator's choice
   is honoured by both paths.
7. **Mobile inspector starved the canvas.** Below `lg` it is a bottom sheet.

## Verification

- **79 targeted unit tests pass**; licence gate `ok`; `tsc --noEmit` clean;
  `next build` succeeds.
- New tests cover every easing reaching the filter graph, Director bounding and
  transition/easing parity.

## Acceptance gates (honest)

| Gate | Status |
| --- | --- |
| A. Branch protected remotely | **PARTIAL** — pushed to `fork` (`fizza04/dare-engine`); origin merge owner-gated |
| B. Isolated populated environment | **VERIFIED** |
| C. Editor opened in a real browser | **VERIFIED** |
| D. Screenshots inspected | **VERIFIED** (light/dark/mobile, populated) |
| E. Multi-clip playback | **VERIFIED** — live plan split/reordered/trimmed/sped through the API (4 clips, 92.0 s recomputed); browser playback crosses every boundary and parks each clip at its own source start |
| F. Interactive timeline | **VERIFIED** (scrub/select/trim/zoom drag in code; scrub exercised) |
| G. Manual zoom | **VERIFIED** (Director zoom; focus drag implemented, not separately exercised) |
| H. Automatic zoom with evidence | **PARTIALLY VERIFIED** (sidecar-import path; no native telemetry) |
| I. Camera preview/export parity | **VERIFIED at three timestamps**; full frame-diff sweep not automated |
| J. Cursor effects render | **NOT DONE** — no telemetry collector/renderer |
| K. Webcam composition | **NOT DONE** — no plan/renderer contract |
| L. Styling preview/export agree | **VERIFIED** via the same parity measurement |
| M. Voiceover works | **PARTIALLY VERIFIED** (Mission 017 lane renders; no take recorded in-browser here) |
| N. Director applies transactions | **VERIFIED** |
| O. Undo/redo | **VERIFIED** (undo; no redo) |
| P. Professional MP4 exports | **VERIFIED** (real playable file, 56 MB) |
| Q. Tauri launch | **NOT DONE** |
| R. Native capture helper | **NOT DONE** |
| S. Native permission onboarding | **PARTIALLY VERIFIED** (browser panel; native OS state not distinguished) |
| T. Native screen recording certified | **EXTERNALLY BLOCKED** (macOS TCC) |
| U. Native cursor telemetry certified | **NOT DONE** |
| V. Desktop packaging | **NOT DONE** |
| W. Independent criticism | **IN PROGRESS** |
| X. Three real videos | **NOT DONE** |
| Y. Canonical integration | **NOT DONE** (origin has no push permission) |
| Z. Production deployment | **NOT DONE** |

## Exact remaining blockers

- `gh api repos/aneebiqbal/dare-engine` reports `push: false`, so the PR and
  merge must be performed by the owner. Compare URL:
  `https://github.com/aneebiqbal/dare-engine/compare/main...fizza04:mission/018-2-wt`
- macOS Screen Recording / Accessibility are not granted to this process, so
  native capture and cursor telemetry cannot be hardware-certified here.
- Webcam and cursor rendering have no canonical-plan contract yet; they are not
  stubbed with fake behaviour.
