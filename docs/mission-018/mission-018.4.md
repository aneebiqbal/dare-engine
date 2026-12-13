# Mission 018.4 — runtime certification, critique and release hardening

**Date:** 2026-12-14. **Branch:** `mission/018-2-wt`, continuing from `f257be4`.
**PR:** https://github.com/aneebiqbal/dare-engine/pull/11 (fork → origin).

## P0 — the certification environment exists and was used

The previous increment reported that no authenticated populated Studio was
available. That was true only because the established isolated workflow had not
been run. It is now run:

- `scripts/dev_stack.sh up -d clipdesk_m018 -p 8021 -w 3121` — dedicated
  database, API port, web port and storage directory; development auth enabled
  only for this local stack.
- `scripts/mission018_seed_cert.py` — one command creates a certification
  creator, channel, an idea whose six script beats match the source duration,
  and attaches the repository's own real recording (`fixtures/gameplay_4min.mp4`,
  1280×720, 291.77 s) as an imported take.
- `scripts/mission018_certify.py` — Playwright signs in, opens
  `/studio/{idea}` → **Edit**, exercises playback, clip selection, style,
  Director review/apply, export, undo and reload; records screenshots, console
  errors and the exported-MP4 probe.
- `scripts/mission018_parity.py` — measures browser composition against the
  exported frame at the same timestamp.

**Evidence:** `docs/mission-018/evidence/018.4-final{,-dark,-mobile}/`
(light 1440×900, dark 1440×900, light 390×844, all from one fresh seed).
Earlier sets `018.4*/` are retained for traceability.

## Runtime results (measured)

| Check | Result |
| --- | --- |
| Editor opened, real plan, real media | **PASS** — 3 clips, 144.00 s timeline, 291.8 s source |
| Playback advances the clock | **PASS** — 0.00 s → 2.37 s |
| Clip selection, trim lane, inspector | **PASS** |
| Style preset persists and recomposes | **PASS** |
| Director review → apply | **PASS** — timeline reads “1 zooms” |
| Export renders a real MP4 | **PASS** — 1920×1080 h264+aac, 144.042 s |
| Undo / reload persistence | **PASS** |
| Multi-clip reorder + trim + speed | **PASS** — live transaction recomputed the timeline to exactly 92.0 s; browser playback crossed every boundary |
| Stale revision refused | **PASS** — a transaction with `expected_revision` behind the stored plan is rejected and changes nothing |
| Console / page errors | **0** in every run |

### Preview/export comparison

Measured as mean absolute pixel difference (0–255) on the content window at the
same media time; tolerance 18.

| Plan | 0.3 s | 0.6 s | 1.0 s | 2.0 s | 5.0 s |
| --- | --- | --- | --- | --- | --- |
| Centred zoom, cubic easing | 7.8 | — | 7.8 | — | 7.8 |
| Off-centre focus (0.35, 0.40), smoother easing, transition 1.5 s | — | **59.5** | — | 12.9 | — |

The harness is discriminative: before the seek/range fix it measured **64.8**.
The off-centre **hold** converged to 12.9 after two fixes (focus mapped through
the content crop; export eases from the crop-mapped centre). The off-centre
**mid-fade** residual (59.5) is **not fixed** and is disclosed rather than
claimed as parity. Centred regions — the common case, and what the Director
generates — agree within tolerance at every measured instant.

## Defects found by opening the editor, and their fixes

1. **`api/app/director.py` had overwritten the production Director router** —
   the app could not boot. Restored byte-for-byte; the AI Director now lives in
   `api/app/ai_director.py`.
2. **Media was unseekable in Chromium** — the Next proxy stripped
   `Accept-Ranges`/`Content-Range`. Forwarded byte-range headers; verified
   `seekable=[0,291.79]`.
3. **Fragmented imports stored raw** — normalized to progressive fast-start MP4
   at the upload boundary and in the seed.
4. **Studio Invent header pushed the timeline below the fold** — compact step row.
5. **Timeline clipped Captions/Audio lanes** — lanes reduced to 32 px.
6. **Director gaps** — “zoom into” now matches; bounded background, padding,
   speed, trim and remove added; unbounded requests return `needs_review`.
7. **Camera easing drifted** — every exposed easing implemented in FFmpeg
   `zoompan`; focus mapped through the content crop in both paths.
8. **Default canvas letterboxed landscape media** — unstyled plans keep the
   source aspect in preview *and* export.
9. **Negative playhead / wrong clip parking** for reordered plans; **boundary
   detection against total duration** so playback never crossed clips; both
   fixed and re-verified on a 4-clip reordered plan.
10. **Optimistic “playing” state, silent render failure, Space double-handling,
    slider version spam, captions placement and labelling, toast covering the
    export bar, compare chip overlapping the clock** — fixed from the independent
    critic’s findings.

## Independent criticism

A separate reviewer inspected every screenshot and the editor source (findings
recorded in the commit message and ledger). Material findings 1–8 above are its
P0/P1 items; the evidence-integrity finding was also correct and the final set
was recaptured from one fresh seed with matching states. Its verdict: the core
is real, but certification was overstated until the crash, canvas and timeline
findings were fixed — those are now fixed and re-captured.

## Verification

- **81 targeted unit tests pass**; licence gate `ok`; `tsc --noEmit` clean.
- New tests: every easing reaches the filter graph; focus maps through the
  content crop; export eases from the mapped centre; an unstyled draft keeps the
  source frame size; `planned_duration_seconds` accounts for speed.

## Acceptance gates (honest)

| Gate | Status |
| --- | --- |
| A. Branch protected remotely | **PARTIAL** — pushed to `fork`; PR #11 opened on origin for the owner |
| B. Isolated populated environment | **VERIFIED** |
| C. Editor opened in a real browser | **VERIFIED** |
| D. Screenshots inspected | **VERIFIED** (fresh light/dark/mobile set) |
| E. Multi-clip playback | **VERIFIED** |
| F. Interactive timeline | **VERIFIED** |
| G. Manual zoom | **VERIFIED** |
| H. Automatic zoom with evidence | **PARTIALLY VERIFIED** (sidecar path only) |
| I. Camera preview/export parity | **PARTIALLY VERIFIED** — centred regions within tolerance; off-centre mid-fade residual 59.5 |
| J. Cursor effects render | **NOT DONE** |
| K. Webcam composition | **NOT DONE** |
| L. Styling preview/export agree | **VERIFIED** via the same measurement |
| M. Voiceover works | **PARTIALLY VERIFIED** (lane renders; no in-browser take recorded here) |
| N. Director applies transactions | **VERIFIED** |
| O. Undo/redo | **VERIFIED** (undo; no redo) |
| P. Professional MP4 exports | **VERIFIED** |
| Q. Tauri launch | **NOT DONE** |
| R. Native capture helper | **NOT DONE** |
| S. Native permission onboarding | **PARTIALLY VERIFIED** |
| T. Native screen recording certified | **EXTERNALLY BLOCKED** (macOS TCC) |
| U. Native cursor telemetry certified | **NOT DONE** |
| V. Desktop packaging | **NOT DONE** |
| W. Independent visual criticism | **VERIFIED** (findings fixed and re-captured) |
| X. Three real videos | **NOT DONE** |
| Y. Canonical integration | **PARTIAL** — PR #11 awaiting owner review/merge |
| Z. Production deployment | **NOT DONE** |

## Exact remaining blockers

- `aneebiqbal/dare-engine` grants the authenticated account no push permission;
  merge/deploy remain with the owner via PR #11.
- macOS Screen Recording / Accessibility are not granted to this process.
- Known defect: off-centre camera focus during a transition fade does not yet
  match between preview and export (measured 59.5 at t=0.6 s). Hold-state and
  centred regions match. This is the next camera-parity task.
- Webcam overlays and cursor effects have no canonical-plan contract; they are
  not stubbed with fake behaviour.
