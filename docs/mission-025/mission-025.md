# Mission 025 — Production Lock

Date: 2026-12-16 · branch `mission/023-primary` · canonical `aneebiqbal/dare-engine`
· protected fork `fizza04/dare-engine` · PR #11 open and owner-gated.

A stabilization and creator-experience sprint. No new architecture, no new idea
collection. Evidence first.

---

## 1. Canonical release

| Fact | Verified value |
| --- | --- |
| Canonical `main` | `d7c8294` |
| Release branch `mission/018-2-wt` (fork) | `96ca62b` |
| PR #11 | OPEN, `MERGEABLE`, base `d7c8294`, head `96ca62b` |
| CI `accept` | SUCCESS |
| CI `unit` | SUCCESS |
| Licence gate | SUCCESS |
| Vercel | FAILURE — the GitHub authorization for the Vercel project is pending (`vercel.com/git/authorize`), not a code failure |
| Production `/api/health` | `release d7c8294`, `in_sync: true` |
| Owner data | 1 user, 1 recording, 105 migrations — preserved |

The `fizza04` token has **pull-only** access to `aneebiqbal/dare-engine`
(`permissions.push = false`), so the canonical merge is owner-gated. No
permission was bypassed. The Vercel CLI is installed but not logged in; the
authorization is an owner account step. The integration was **not** disconnected
(no authorization to do so).

---

## 2. Native recording certification

The native toolbar is complete: capture source selection, microphone, webcam,
region, countdown, start, pause, resume, stop, cancel, duration, interesting-
moment and camera-focus markers, and import to Studio. The onboarding dialog shows
the real Screen Recording / Microphone / Camera / Accessibility states and
requests them through legitimate macOS authorization.

**Exact blocker.** This process cannot grant macOS Screen Recording (TCC). The
toolbar and onboarding are implemented; the actual capture and telemetry require
the owner’s grant. Imported-media editing works without any permission.

**Recovery verified.** An interrupted production job was requeued by the reaper
and re-claimed by the worker; the action row is idempotent, so the second run
finished the job instead of repeating the work.

---

## 3. Everyday performance

Measured on the isolated desktop application (the packaged Tauri runtime with a
private data directory):

| Measurement | Result |
| --- | --- |
| Cold launch → API ready | **2.1 s** |
| Cold launch → web ready | under 5 s |
| API endpoints (health, brain, workshop, draft, actions) | **3–4 ms** each |
| 12 authenticated surfaces (DOM loaded) | **~1.2 s** each |
| API memory | **111 MB** |
| Web memory | **169 MB** |
| Draft render (24 s source, 3 clips) | **3.6 s** |
| Director proposal | **0.17 s** |

No surface exceeded 2 s. The draft render is the only multi-second operation and
it is the real ffmpeg pipeline.

**Bottleneck fixed.** The production worker borrowed the API’s request pool
(`max_size=8`). Eight busy requests could block a job mid-execution. The worker
now uses a direct connection, like the research runner.

---

## 4. Product craftsmanship

Inspected in the isolated desktop application with a populated project:

| Surface | Defect | Fix |
| --- | --- | --- |
| Director | “No video in the pipeline yet” while an approved idea with a recording and a draft existed | the active-video query now includes approved ideas with a recording or a draft |
| Director | the row said “Develop the script” for an idea that already had one | the list now carries `has_script` and says “Open Director” |
| Director | the empty-state copy contradicted the populated “Your videos” list | “No new opportunity to develop” |
| Director | the row said “Develop the script” for an idea that already had one | the list carries `has_script` and says “Open Director” |
| Recording coach | a screen-only concept was told “Ask the question to the lens” | the scene direction is face-aware; a screen-only concept says “Show the before state on screen” |
| Studio | the Workshop preview was empty until the creator pressed Preview | the approved version previews by default |
| Workshop | the outcome contract was not visible | an “Outcome contract” card shows payoff, stop, reset, progression and the certification state |
| Everywhere | no way to report a problem | the feedback button |

Before/after screenshots are in `evidence/desktop/` (the Director and the
recording coach were re-captured after the fixes).

---

## 5. Creator quality

The recording coach now tells the creator exactly what to do in one line, with
no face-camera instruction for a screen-only concept. The Today pick states the
premise, what the viewer sees, the effort, the camera and one primary action.
The owner package is one demonstration, five actions, a stop condition and a
payoff.

No new ideas were generated. The existing recommendations were not silently
changed.

---

## 6. Installed desktop certification

A **real isolated desktop environment** was created by launching the installed
Tauri application with a private `HOME`:

```
HOME=/tmp/clipdesk-cert /Applications/Clipdesk.app/Contents/MacOS/clipdesk-missions
```

The app created its own data directory, PostgreSQL (55433), API (3111), worker
(3112) and web (3110). A test creator and one real project were seeded into that
private database. Nothing touched the owner’s data.

The full journey ran in that desktop application:

| Step | Result |
| --- | --- |
| Draft create | ready, 24.033 s, 3 clips, 3.64 s |
| Director proposal | 4 changes, 0.17 s |
| Director apply | 7 commands |
| Undo / redo | 24.033 s → 23.233 s |
| Export | real 23.233 s 1920×1080 h264+aac MP4 (4,258,685 B) |
| Reopen | same duration |
| Moments | one real window (8.0–20.0 s, score 0.733) with a real frame |

**Defects fixed during certification.**

1. A production action job stayed `running` forever: the dispatch returned
   before the generic `finish()`, so the reaper re-claimed the same job in a loop
   and the UI showed a step that was already done. The dispatch now finishes the
   job. A test pins it.
2. The production worker borrowed the API’s request pool; eight busy requests
   could block a job mid-execution. It now uses a direct connection.

---

## 7. Owner handoff

`docs/mission-024/owner-video-package.md` (unchanged, still current): one working
demonstration, five DO/SHOW/DONE WHEN actions, optional narration, a real stop
condition, the prepared treatment, and the path through Today → Record →
Understand → Moments → Edit. Nothing is marked approved, recorded or complete.

---

## 8. Verification

- `tests/unit tests/security`: **2304 passed, 3 skipped, 0 failed**.
- TypeScript: clean.
- CI on PR #11: accept, unit and licence gate all SUCCESS.
- Owner data: 1 user, 1 recording, 105 migrations — preserved.

---

## 9. Exact remaining limitations

1. **Canonical merge is owner-gated** (`fizza04` is pull-only). Merge
   <https://github.com/aneebiqbal/dare-engine/pull/11> so `deploy-vps.yml` can
   deploy. `main` and production remain `d7c8294`.
2. **Vercel’s GitHub authorization is pending** — an owner account step.
3. **Native Screen Recording is TCC-blocked** for this process. The toolbar and
   onboarding are complete; the owner must grant the permission.
4. **The packaged runtime was reused**, not rebuilt from source.
5. **The owner’s first take does not exist yet.** The videos are engineering
   footage.

## 10. Updated application identity

| Fact | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| DMG size / sha256 | 301,475,775 B · `e37dcbce7190374203046701cf43e154f5ee18422c76f100f0e927598bbeafc5` |
| Installed | `/Applications/Clipdesk.app`, `com.clipdesk.missions` 0.1.0 |
| Installed source digest | `b00f31a9bcad…` |
| Installed API surface | **438 paths**, including `/feedback` |
| Owner data | 1 user, 1 recording, 105 migrations — preserved |