# Mission 019 — Desktop 1.0: intelligent creative operating system

Date: 2026-12-14 · Branch: `mission/018-2-wt` · PR #11 (canonical `aneebiqbal/dare-engine`)

This mission is a closure-and-hardening mission. It does **not** rebuild the
architecture, add a second editing model, or introduce Electron. It recovers the
verified 018.6 baseline, unblocks release integration, and ships the native
recording experience and desktop home that 018.6 left as foundations.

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
checks now **SUCCESS**; `accept` is the long job.

### 1.2 Artifact identity (018.6, re-verified)

| Artifact | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| Size | 301.03 MiB (315,654,437 B) |
| `hdiutil verify` | **VALID** |
| SHA-256 | `1b8c8f711b051e2eda7a551b3d565049ee8fdc94c1c0968769ea9e1933862b3f` |
| Bundle id / version | `com.clipdesk.missions` / `0.1.0` |
| Signature | `adhoc` (TeamIdentifier not set) — unsigned, not notarised |

---

## 2. What shipped in Mission 019

### 2.1 Native recording toolbar (§4–§7)

018.6 shipped the native foundations but no creator-facing toolbar. This mission
ships it.

**Real native surface (Rust, `desktop/src-tauri/src/`):**

- `capture_devices` — enumerates the *real* avfoundation video/audio devices by
  running the bundled FFmpeg's `-list_devices`. This matters: CoreGraphics
  display ids and FFmpeg device indices are different namespaces, so the old
  `capture_sources` ids could never be passed to `capture_start`. The creator now
  picks a screen or camera by its actual FFmpeg index.
- `capture_start` — accepts a `region` (real `crop=` in source pixels) and an
  optional second `webcam` device, and records the cursor (`-capture_cursor 1`).
- `capture_pause` / `capture_resume` — SIGSTOP/SIGCONT on the capture children:
  the paused interval is genuinely not captured.
- `capture_mark` — `moment` / `focus` marks written to a `.marks.json` sidecar
  next to the recording, so they survive a restart.
- `capture_state` — live elapsed time and marks for the toolbar.
- `bundled_ffmpeg` — the app now uses its own bundled FFmpeg (unpacked on
  demand) instead of relying on `ffmpeg` being on `PATH`, which the packaged app
  could not guarantee.
- ACL manifest, `build.rs` command list and `capabilities/default.json` extended
  for every new command.

**Web (`web/`):**

- `web/app/desktop/page.tsx` — the native window now opens `/desktop`.
- `web/components/desktop/home.tsx` — Record, Import, Create, Continue; recent
  recordings from the real `/studio/recordings` endpoint.
- `web/components/desktop/recording-bar.tsx` — compact transport: real device and
  permission state, countdown, start/pause/resume/stop/cancel, moment and focus
  marks, a region editor, keyboard shortcuts (`R` start, `Space` pause,
  `M` moment, `F` focus, `S` stop), then import back into the studio.
- `web/components/desktop/onboarding.tsx` — first-run: what Clipdesk does, where
  recordings live, the real permission state, and the four first actions. It is a
  dialog, never a blocker; imported-media editing needs no Screen Recording.
- `web/lib/tauri.ts` — one typed bridge; every call returns null in a browser, so
  the same components degrade honestly instead of pretending native state exists.

**Honest unsupported states.** Window-specific capture and system-audio capture
are not provided by the `avfoundation` helper; the toolbar says so rather than
offering a control that cannot work. Screen Recording and Accessibility remain
explicit macOS permissions; nothing bypasses them.

### 2.2 Open-source readiness (§35)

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

---

## 3. Certification

### 3.1 Native application (real Tauri build)

Pending — see §5 for the exact evidence denominator.

### 3.2 Browser-rendered desktop surfaces

Pending.

### 3.3 Real media

Pending.

---

## 4. Gate classification (A–Z)

Pending final evidence.

---

## 5. Evidence index

Pending.

---

## 6. External blockers

- **macOS TCC.** Screen Recording and Accessibility are denied to this process,
  so `screencapture` fails with "could not create image from display" and the
  native window cannot be screenshotted. Native hardware capture, native window
  screenshots and the pointer-telemetry session cannot be certified here.
- **Canonical integration.** `origin` (`aneebiqbal/dare-engine`) has no push
  permission from this checkout; merge/deploy remain owner-gated through PR #11.
- **Signing/notarisation.** No Apple Developer credentials are available; the
  build is ad-hoc signed and not notarised. Gatekeeper will warn.
- **Credential rotation.** A previously exposed GitHub credential still needs
  owner rotation.

---

## 7. Preserved

MIT licence, Tauri 2 shell, canonical `drafts.plan`, the existing web app,
local-first architecture, durable workers, Mission 017 transcription/voice-over
sync, plan versions/undo, and the 018.6 camera/cursor/webcam/voice-over engine.
`cargo test` 8 passed, `tsc --noEmit` clean, 69 targeted unit tests, licence gate
ok.
