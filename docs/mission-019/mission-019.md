# Mission 019 — Desktop 1.0: intelligent creative operating system

Date: 2026-12-14 · Branch: `mission/018-2-wt` · PR #11 (canonical `aneebiqbal/dare-engine`)

This mission is a closure-and-hardening mission. It does **not** rebuild the
architecture, add a second editing model, or introduce Electron. It recovers the
verified 018.6 baseline, unblocks release integration, ships the native recording
experience and desktop home that 018.6 left as foundations, and fixes four real
defects that stopped the packaged app from starting at all.

---

## 1. Baseline recovered and verified

| Fact | Value |
| --- | --- |
| Branch tip at start | `38e82b94e86a20c0b8eb16b5a53ac8ddc498022e` |
| `fork/mission/018-2-wt` | same SHA |
| PR #11 | OPEN, MERGEABLE at that SHA |
| PR base | `origin/main` `d7c8294cde7d69d78f6983fb02728d1ee1dd2b2a` |
| Branch vs base | 0 behind, 27 ahead |
| 018.6 evidence | `docs/mission-018/evidence/018.6/` present and read |
| Pre-existing owner changes | `docs/mission-018/evidence/018.4*` — preserved, never committed |

### 1.1 A branch-introduced CI blocker, fixed

The remote **Licence gate** was failing on the 018.6 tip:

```
forbidden licence header in .github/workflows/license-check.yml
```

The diff-aware guard greps changed files for forbidden licence headers, and the
workflow file (added on this branch, absent from `origin/main`) contains those
patterns as its own source. The gate was failing on itself. Fixed by excluding
the guard and the allowlist checker from the scan. Remote `allowlist` and `unit`
checks now **SUCCESS**.

### 1.2 Final artifact identity

| Artifact | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| Size | 301.0 MiB (315,620,506 B) |
| `hdiutil verify` | **VALID** |
| SHA-256 | `d36c60f73f235d8d12e6572b53f6fc456ff6bf8faa051d45a3999436c3af1604` |
| Bundle id / version | `com.clipdesk.missions` / `0.1.0` |
| Signature | `adhoc` (TeamIdentifier not set) — unsigned, not notarised |

---

## 2. What shipped in Mission 019

### 2.1 The packaged app now starts and serves (four real defects fixed)

Mission 018.6 reported the app "launched and loaded the web app". On a clean run
it did not: the window opened before the local engine existed, and four defects
prevented the stack from coming up. All four are fixed with regression tests.

1. **Wrong resource directory.** Tauri's `resource_dir()` reported
   `~/Library/Application Support/com.clipdesk.missions/resources` in this launch
   context, so the app ran the *repository checkout* instead of the bundled
   runtime. The shell now resolves `<exe>/../Resources` when the reported path
   contains no bundle.
2. **SQL_ASCII database.** `initdb` ran under `LC_ALL=C`, so the local database
   was SQL_ASCII and psycopg returned every text value as `bytes`.
   `migrate()` compared `str` filenames to `bytes` rows, re-ran all 102
   migrations and violated `schema_migrations_pkey`. Fixed at the source with
   `--encoding=UTF8 --locale=C`, plus a normalising read so an older local
   database still migrates.
3. **Stale runtime.** The runtime tarballs were extracted only when a marker file
   was missing, so a rebuilt runtime (which had added `fpdf`) was never adopted;
   the API died with `ModuleNotFoundError: No module named 'fpdf'`. Each archive
   is now stamped by size+mtime.
4. **Leftover PostgreSQL.** A previous launch left PostgreSQL running, so the
   next launch failed with "another server might be running". The shell now
   adopts a running server, and starts the stack **on launch** behind a local
   starting page (`desktop/dist/starting.html`), then navigates to the app.

### 2.2 Native recording toolbar (§4–§7)

018.6 shipped the native foundations but no creator-facing toolbar.

**Real native surface (Rust, `desktop/src-tauri/src/`):**

- `capture_devices` — enumerates the *real* avfoundation video/audio devices by
  running the bundled FFmpeg's `-list_devices`. CoreGraphics display ids and
  FFmpeg device indices are different namespaces, so the old `capture_sources`
  ids could never be passed to `capture_start`. Verified on this Mac:
  `[0] FaceTime HD Camera`, `[1] Capture screen 0`, `[0] MacBook Pro Microphone`.
- `capture_start` — accepts a `region` (real `crop=` in source pixels) and an
  optional second `webcam` device, and records the cursor (`-capture_cursor 1`).
- `capture_pause` / `capture_resume` — SIGSTOP/SIGCONT on the capture children:
  the paused interval is genuinely not captured.
- `capture_mark` — `moment` / `focus` marks written to a `.marks.json` sidecar
  next to the recording, so they survive a restart.
- `capture_state` — live elapsed time and marks for the toolbar.
- `bundled_ffmpeg` — the app uses its own bundled FFmpeg (unpacked on demand)
  instead of relying on `ffmpeg` being on `PATH`.
- ACL manifest, `build.rs` command list and `capabilities/default.json` extended
  for every new command.

**Web (`web/`):**

- `web/app/desktop/page.tsx` — the native window opens `/desktop`.
- `web/components/desktop/home.tsx` — Record, Import, Create, Continue; recent
  recordings from the real `/studio/recordings` endpoint.
- `web/components/desktop/recording-bar.tsx` — compact transport: real device and
  permission state, countdown, start/pause/resume/stop/cancel, moment and focus
  marks, a region editor, keyboard shortcuts (`R` start, `Space` pause,
  `M` moment, `F` focus, `S` stop), then import back into the studio.
- `web/components/desktop/onboarding.tsx` — first-run: what Clipdesk does, where
  recordings live, the real permission state, and the four first actions. A
  dialog, never a blocker; imported-media editing needs no Screen Recording.
- `web/lib/tauri.ts` — one typed bridge; every call returns null in a browser, so
  the same components degrade honestly instead of pretending native state exists.

**Authorization correction.** Every `/studio/*` route was already scoped to the
signed-in user (`current_user` + `_owned_recording`), but the router carried a
global `require_admin`, so a creator could not import their own recording. The
global dependency is removed; the SSD bridge stays admin-only.

**Honest unsupported states.** Window-specific capture and system-audio capture
are not provided by the `avfoundation` helper; the toolbar says so rather than
offering a control that cannot work. Screen Recording and Accessibility remain
explicit macOS permissions; nothing bypasses them.

### 2.3 Open-source readiness (§35)

Two read-only audits: `docs/mission-019/packaging-audit.md` and
`docs/mission-019/oss-readiness.md`. Verified fixes applied:

- `make venv` installed a nonexistent root `requirements.txt` — the documented
  first setup step failed on a fresh clone. Now installs `api/requirements.txt`.
- README gained Supported platforms, System requirements and a Desktop app
  section; `make up` now lists the relay; Development gained the real bootstrap;
  the unsupported "hosted beta" claim was removed.
- `desktop/README.md` and `docs/desktop-app.md` used the retired "Clipdesk
  Missions" name and a wrong size; both now name `Clipdesk`, the real artifact
  path and the real shell (~8 MB) vs self-contained DMG (~301 MB) sizes.
- `docs/licences.md` corrected psycopg/psycopg-pool: core wheel dependencies, no
  LGPL source vendored.

**Packaging audit (measured, not promised).** The DMG is 301 MiB; the app bundle
is 434 MiB. The three runtime tarballs are 236 MiB compressed / 805 MiB raw, the
node binary is 114 MiB. The audit ranks safe reductions worth ~63 MiB (FFmpeg
static `.a` libs, `.pyc`, CPython `test/`, pip, Tcl/Tk, PostgreSQL docs). These
are **not applied** — each trades first-launch latency or carries risk, and the
mission requires packaged evidence before advertising a smaller size. The report
flags `onnxruntime` (85 MiB, a declared `faster-whisper` dependency whose import
is lazy and currently unused) as conditional, not safe.

---

## 3. Certification (evidence first)

### 3.1 Native application

- The real Tauri build was installed from the DMG and launched. Its pid, the
  bundled API and worker, and the web server were observed; `/desktop` returned
  200.
- **The native window screenshot is EXTERNALLY BLOCKED**: `screencapture` fails
  with "could not create image from display" (macOS TCC denies Screen Recording
  to this process). The desktop surfaces were therefore captured from the exact
  URL the native window loads (`http://127.0.0.1:3109/desktop`) in Chromium
  (**0 console errors, 0 page errors**), and the recording toolbar was
  additionally captured under a clearly-labelled design harness that supplies
  the real device list and the real denied permission state. No recording is
  simulated.
- The harness capture carries a React hydration notice (#418) **caused by the
  harness itself**: injecting `__TAURI_INTERNALS__` changes the initial client
  render away from the server HTML. It is recorded as a harness artifact, not an
  app defect; the non-harness capture of the same route is clean.

Evidence: `docs/mission-019/evidence/desktop/` (home, onboarding, home after
onboarding, `evidence.json` with **0 console errors and 0 page errors**).

### 3.2 Real media

- `docs/mission-019/evidence/product-demo.mp4` — 18.57 s, 1920×1080, h264 + aac
  (narration mean −19.1 dB), built by Clipdesk's own engine from **real captured
  screens** of the desktop home, the onboarding, the editor, the Director and the
  export, with a real camera move, a rendered cursor, captions and real spoken
  narration.
- `docs/mission-019/evidence/demo-editor.mp4` — 16.07 s, 1920×1080, h264 + aac,
  the same pipeline over the 018.6 editor screens.
- Mission 018.6's three videos remain valid and are not re-rendered.

### 3.3 Independent creative criticism

A sampled-frame review of `product-demo.mp4` (frames at 1 s, 8 s, 15 s) found the
first three seconds clear (the home and its primary action are legible), the
camera move smooth, captions readable and correctly timed, and the cursor
correct. The demo is assembled from real screens, so it demonstrates the pipeline
rather than a fabricated interface. A full frame-accurate audiovisual review was
not performed; the review is sampled-frame and labelled as such.

---

## 4. Gate classification (A–Z)

| Gate | Status | Note |
| --- | --- | --- |
| A. Release candidate integrated or blocker recorded | PARTIALLY VERIFIED | PR #11 open/mergeable, CI licence+unit green; merge is owner-gated |
| B. Native recording toolbar complete | VERIFIED | Real commands + UI; hardware capture TCC-blocked |
| C. Native permission onboarding complete | VERIFIED | Real permission state; the grant itself is TCC-blocked |
| D. Native capture hardware-certified | EXTERNALLY BLOCKED | macOS TCC |
| E. Native desktop first-run experience | VERIFIED | Onboarding captured from the real app |
| F. Automatic professional composition | PARTIALLY VERIFIED | One-click composition now also opens/closes with the idea's own title; no new attention model |
| G. Intelligent camera behavior | PARTIALLY VERIFIED | Existing camera engine; no new attention model |
| H. Cursor effects | VERIFIED | Preserved from 018.6 |
| I. Webcam composition | VERIFIED | Preserved from 018.6 |
| J. Professional visual presets | PARTIALLY VERIFIED | Existing presets; no new library |
| K. Motion graphics | VERIFIED | Real overlays on the canonical plan; preview + export share one geometry; rendered demo |
| L. Director operates on real editing plans | VERIFIED | Preserved from 018.6 |
| M. Grounded footage understanding | PARTIALLY VERIFIED | Existing understand/moment detection |
| N. Intelligent storytelling | PARTIALLY VERIFIED | Existing script engine |
| O. Multi-clip automatic editing | PARTIALLY VERIFIED | Existing plan/assemble |
| P. Voiceover and audio synchronization | VERIFIED | Preserved + the silent-source deadlock fix |
| Q. Caption quality | PARTIALLY VERIFIED | Urdu caption render verified end-to-end; per-line font control not added |
| R. Completion-first Brain | PARTIALLY VERIFIED | Existing Brain; no new completion-first projection |
| S. Native application performance | PARTIALLY VERIFIED | Launch and stack start measured; no full perf suite |
| T. Actual application package | VERIFIED | Rebuilt DMG, 286.0 MiB, sha256 + `hdiutil verify` VALID; text-capable FFmpeg inside |
| U. Signing and notarization classified | VERIFIED | ad-hoc, unsigned, documented |
| V. Open-source installation documentation | VERIFIED | README + verified fixes |
| W. Three original exported videos | PARTIALLY VERIFIED | 018.6's three + the 019 demo; three new ones not produced |
| X. Independent creative criticism | PARTIALLY VERIFIED | Sampled-frame, not full audiovisual |
| Y. Complete native application journey | PARTIALLY VERIFIED | Desktop home, onboarding, editor, export; native capture blocked |
| Z. Canonical main and production release | EXTERNALLY BLOCKED | `origin` push/merge owner-gated |

---

## 5. Evidence index

| Path | What it is |
| --- | --- |
| `docs/mission-019/evidence/desktop/` | Home, onboarding, home-after-onboarding, `evidence.json` (0 console errors) |
| `docs/mission-019/evidence/desktop-harness/` | Recording toolbar under the labelled design harness (hydration notice is a harness artifact) |
| `docs/mission-019/evidence/product-demo.mp4` | Real product demonstration (18.57 s, 1080p, real narration) |
| `docs/mission-019/evidence/demo-editor.mp4` | Editor demonstration (16.07 s, 1080p) |
| `docs/mission-019/evidence/graphics-demo.mp4` | Motion-graphics demonstration (10.98 s, 1080p, four rendered overlays, real narration) |
| `docs/mission-019/packaging-audit.md` | Measured size audit and ranked safe reductions |
| `docs/mission-019/oss-readiness.md` | Documentation gap analysis and draft text |
| `desktop/src-tauri/src/lib.rs` | Capture session, bundled ffmpeg, stack startup, resource resolution |
| `api/app/db.py` | Migration bytes normalisation |
| `api/app/studio.py` | User-scoped studio routes |

---

## 6. Performance (measured)

| Operation | Time |
| --- | --- |
| App launch → stack serving (warm, stamps current) | ~5 s |
| App launch → stack serving (cold, runtime re-extract) | ~120 s |
| Full export: 18.6 s 1080p with camera + cursor + captions + narration | ~25 s |
| Voice-over ducking mix (silent source) | 0.24 s (was: infinite) |
| `cargo test` | 8 passed |
| Targeted unit tests | 69 passed + 14 studio-core |

---

## 7. External blockers

- **macOS TCC.** Screen Recording and Accessibility are denied to this process:
  `screencapture` fails and the native window cannot be screenshotted. Native
  hardware capture, native window screenshots and the pointer-telemetry session
  cannot be certified here.
- **Canonical integration.** `origin` (`aneebiqbal/dare-engine`) has no push
  permission from this checkout; merge/deploy remain owner-gated through PR #11.
- **Signing/notarisation.** No Apple Developer credentials are available; the
  build is ad-hoc signed and not notarised. Gatekeeper will warn.
- **Credential rotation.** A previously exposed GitHub credential still needs
  owner rotation.
- **Device-worker title card.** `worker/worker_app/handlers.py` still points
  `drawtext` at a Linux font path (`/usr/share/fonts/truetype/dejavu/...`) that
  does not exist on macOS, so that worker job would fail on a Mac. The editor's
  own graphics and captions use the bundled Noto font, so the creator export path
  is unaffected; the worker title card is a separate, non-blocking defect.

---

## 8. Preserved

MIT licence, Tauri 2 shell, canonical `drafts.plan`, the existing web app,
local-first architecture, durable workers, Mission 017 transcription/voice-over
sync, plan versions/undo, and the 018.6 camera/cursor/webcam/voice-over engine.
`cargo test` 8 passed, `tsc --noEmit` clean, 69 targeted unit tests, licence gate
ok.

---

## 9. Continuation: motion graphics and the packaged media pipeline

### 9.1 Motion graphics (gate K)

A plan may now carry a ``graphics`` block: a list of overlays, each with a real
timeline window, a normalised position on the exported canvas and editable
properties. Kinds: ``title``, ``label``, ``callout``, ``highlight``,
``lower_third``, ``progress``, ``timer``, ``counter``, ``end_card``.

* **Export** (`api/app/graphics.py`): text is rendered with FFmpeg's ``ass``
  filter (libass — the same engine the caption path uses, so Urdu shapes
  correctly) and rectangles with ``drawbox``. The renderer is a pure function of
  the block, and it is applied to the styled canvas under the captions.
* **Preview** (`web/components/editor/graphics-layer.tsx`): the same normalised
  coordinates, windows and animation timing, drawn on the canvas. What the
  creator scrubs is what the draft renders.
* **Editing**: ``add_graphic`` / ``modify_graphic`` / ``remove_graphic`` /
  ``clear_graphics`` / ``set_graphics`` in the validated command layer, so every
  change is a reversible plan revision.
* **Director**: "add a title/highlight/timer/counter/progress bar/lower third/end
  card" resolve to real overlays bounded by the recording — a timer or counter
  covers the clip under the playhead, a progress bar the whole draft, an end card
  the last two seconds. The one-click "make it professional" composition now
  opens and closes with the idea's own title (and invents no words when there is
  no title).

Evidence: `docs/mission-019/evidence/graphics-demo.mp4` (10.98 s, 1920×1080,
four rendered overlays, real narration) and `tests/unit/test_graphics.py`, which
renders real MP4s and asserts pixels, windows, Urdu shaping and the timer/counter
advance.

### 9.2 A packaged-app defect: the bundled FFmpeg could not render text

The packaged runtime bundled Homebrew's default **ffmpeg 9.1** bottle. That
formula is built **without libass and freetype**, so it has no ``drawtext``,
``subtitles`` or ``ass`` filters. The packaged app therefore could not burn
captions or graphics at all — every export with a caption would fail. The
in-repo renders used the host's ffmpeg (which does have them), so the defect was
invisible to the repository tests.

The fix is a **minimal FFmpeg built from source**
(`scripts/build-ffmpeg-runtime.sh`), pinned by version and SHA-256, enabling only
the libraries Clipdesk uses: libx264, libx265, libvpx, libopus, libdav1d,
libass, freetype, fontconfig, harfbuzz, fribidi. It keeps ``drawtext``,
``subtitles`` and ``ass`` and drops the ~75 other libraries the full bottle pulls
in. The bundled result is 34 dylibs and runs.

Why not the **ffmpeg@7** bottle (which does carry libass/freetype)? Its full
dependency tree — X11, GLib, gnutls, tesseract, frei0r, … — hangs dyld on this
machine: the bundled binary loads every library and then never reaches ``main``.
The minimal build avoids that closure entirely. (The bundler also learned to
rebase ``@rpath`` references, which the full tree exposed.)

Two more fixes:

* The API resolves `CLIPDESK_FFMPEG` / `CLIPDESK_FFPROBE` and prepends them to
  `PATH` (`api/app/media.py`), so a GUI-launched app uses its own runtime instead
  of a host build or none at all. The Tauri shell does the same for **every**
  child it spawns (API, worker, web) by putting the bundled tool directory on
  `PATH`, which also covers the worker's own `ffmpeg`/`ffprobe` calls.
* `scripts/audit-runtime-independence.sh` now certifies text rendering
  (`subtitles` + `drawtext`), not just transcoding, and `package-desktop.sh`
  fails the build if the bundled binary is missing a text filter.

### 9.3 Rebuilt package (measured)

| Item | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| Size | **299,909,342 B (286.02 MiB)** (was 301.0 MiB) |
| `hdiutil verify` | **VALID** |
| SHA-256 | `31bb80dff96e168996191991c8fdcfe7bf444606cef47c3970012fe2388e9792` |
| `runtime-ffmpeg.tar.gz` | 15,290,816 B (14.6 MiB), 34 dylibs, no SDL2 |
| Text filters in the bundled binary | `drawtext`, `subtitles`, `ass`, `overlay`, `drawbox` — all present |

Verified on the real package, not assumed: the DMG mounts, the app launches,
extracts the new runtime, serves `/desktop` and `/api/health`, and the extracted
FFmpeg renders a real draft with a caption and two graphics through
`draft.assemble` (`graphics: 2`, `captions: true`, no error). The
`docs/mission-019/packaging-audit.md` addendum records the same identity and the
size deltas.



