# Mission 020 — The Intelligent Creative Partner

Date: 2026-12-15 · Branch: `mission/018-2-wt` · Fork `fizza04/dare-engine` · PR #11
(canonical `aneebiqbal/dare-engine`)

This mission **does not rebuild** the editor, the research engine or the desktop
shell. It adds the missing creative-intelligence layer on top of the canonical
plan, consolidates two parallel Mission 020 implementations into one, repairs
the authentication lifecycle, and makes the installed application reliable
about which local processes and ports it owns.

---

## 1. Baseline and protection

| Fact | Value |
| --- | --- |
| Branch tip at start | `e8d0b81` (Mission 019 tip) |
| Two parallel Mission 020 implementations found | `mission/018-2-wt` (committed, packaged) and `mission/020-creative-director` (uncommitted draft) |
| Protection | every implementation committed and pushed before any consolidation |
| `fork/mission/018-2-wt` (start) | `7deea67` |
| `fork/mission/020-creative-director` | `a37b389` |
| `fork/mission/018-2-wt` (final) | `1088e4c` |
| Owner's uncommitted files | `docs/mission-018/evidence/**` — preserved, never staged |

The two implementations were merged into **one** treatment architecture. The
parallel `treatment-panel.tsx`, its `test_treatment.py`, the
`/execution/treatments` and `/treatment/preview` routes, and the
`mission/020-creative-director` duplicate `treatment.py` were removed rather
than carried side by side. The surviving branch keeps the richer
evidence-scored engine (`propose`, attention, pacing, narration, the reversible
professional proposal) and the release packaging.

---

## 2. What shipped

### 2.1 One creative treatment engine (`api/app/treatment.py`)

Ten formats, each a real set of plan properties — not a label: entertaining
invention, product demo, technology discovery, visual comparison, creative
challenge, software walkthrough, mini documentary, educational explanation,
before/after transformation, genuine reaction. `propose(context)` scores the
formats against real signals (opportunity type, title/concept/script keywords,
transcript, recording length, platform, aspect) and records each match as
evidence with the value that produced it. No signal means a low-confidence
default, never a fabricated justification.

### 2.2 Evidence-grounded attention, pacing, narration

- `attention.py` — dwell and click regions, marks, transcript and vision
  windows, merged and sequenced by `camera.sequence_regions`.
- `pacing.py` — real silence from FFmpeg `silencedetect` plus transcript gaps.
- `narration.py` — shortens captions to ordinary spoken lines and returns
  talking points; no transcript required.

### 2.3 Five camera styles (`api/app/camera.py`)

Subtle, Natural, Dynamic, Presentation and Manual, each a validated camera
configuration. `docs/mission-020/evidence/camera-styles.json` records the real
configurations and the regions each produces from one representative cursor
recording:

| Style | Transition | Hold | Max zoom | Regions from the sample |
| --- | --- | --- | --- | --- |
| Subtle | 1.3 s | 2.2 s | 1.8× | 0 |
| Natural | 0.8 s | 1.5 s | 2.5× | 1 (2.0×) |
| Dynamic | 0.5 s | 0.8 s | 2.5× | 2 (2.2×) |
| Presentation | 1.0 s | 2.0 s | 2.0× | 1 (1.2×) |
| Manual | — | — | — | 0 (no automatic zoom) |

### 2.4 One reversible professional proposal

`POST /professional` returns one dry-run-by-default transaction whose changes
carry a title, an effect, a time range, evidence and the real commands. The
first change records the treatment on the plan (`set_treatment`), so the
decision persists and a render keeps it. Applying persists one versioned plan;
undo restores the previous plan exactly.

### 2.5 Director interface and real preset previews

`web/components/editor/director-panel.tsx` — one primary action ("Make my video
professional"), the chosen treatment with its evidence, the change list with
per-change Apply/Reject, the five camera styles, and the natural-language
requests. `web/components/editor/inspector.tsx` renders real frames from
`GET /preset-preview`, not colour swatches.

### 2.6 Authentication lifecycle (`web/components/auth/enter-app.ts`)

The root layout reads the session once. A client-side `router.push("/")` did not
re-render it, so `AppChrome` kept the signed-out user and the sidebar/topbar
never mounted. `enterApp()` forces a full document load after a successful
sign-in or sign-up. `tests/acceptance/test_auth_lifecycle.py` covers sign-in,
reload, sign-out, a signed-out deep link and sign-up in the real browser.

### 2.7 Desktop process and port ownership (`desktop/src-tauri/src/lib.rs`)

- a free port block is allocated (web, API, worker adjacent) and persisted, so
  the app no longer assumes 3100/3101/3102 are free;
- a database server on the port is adopted only when this app created it;
- the API found on the port must report this app's `clipdesk` database, or
  startup refuses (`/healthz/runtime`);
- a second instance is detected and refused instead of fighting for ports;
- startup errors name the process holding a port (`lsof`).

---

## 3. Certification

### 3.1 Backend

- `122 passed` across the treatment, camera, director, draft, editing, graphics,
  styling, cursor/webcam, caption and interchange suites.
- Full `tests/unit tests/security` against a reachable database: `2239 passed,
  1 failed, 7 skipped`. The single failure
  (`test_script_readiness_gate.py::test_attach_script_writes_the_next_version_for_a_recovered_idea`)
  is a pre-existing fixed-fingerprint savepoint test unrelated to this mission.
- The "unreachable database host" was a **configuration** problem: the default
  `postgresql://…@db:5432/…` host only resolves inside the Compose network. The
  established `make test` target points `DATABASE_URL` at `127.0.0.1:15432`
  (95 migrations applied) and the whole suite runs.

### 3.2 Real application (integrated dev stack, isolated database)

A real creator account, channel and three populated projects were created
through the real UI; footage was imported through the real editor; the Director
was opened and exercised.

| Check | Result |
| --- | --- |
| Sign-up → shell | sidebar and topbar present without a reload |
| Director → treatment selection | "Entertaining invention" chosen at 95% from the idea's `opportunity_type` and keywords |
| Director → professional proposal | 7 changes: treatment, graphics, four caption shortenings, camera |
| Proposal evidence | keyword `build` (2), `opportunity_type` `invention` (4), `duration <= 90s` (1) |
| Apply | persisted revision 2, captions shortened, one overlay added, treatment stored |
| Undo | restored revision 1, treatment cleared |
| Redo | restored revision 2, treatment restored |
| Export | real 10.741 s 1080×1920 h264+aac MP4 |
| Auth lifecycle suite | 5 passed |

Screenshots: `docs/mission-020/evidence/desktop/director-panel.jpeg`,
`director-proposal.jpeg`.

### 3.3 Installed application (the authoritative build)

| Fact | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` (286.48 MiB) |
| Installed | `/Applications/Clipdesk.app` |
| Bundle id | `clipdesk_missions-a56f51497d07edcc` (arm64, ad hoc signed) |
| API runtime identity | `database.name = clipdesk`, `source_digest 489b11f5…` |
| Ports actually bound | web 3110, API 3111, worker 3112, PostgreSQL 55432 |
| Docker conflict | an unrelated container holds `0.0.0.0:3100`; the app allocated 3110–3112 instead of colliding |
| PostgreSQL | adopted the app's own running server on 55432 (no rival postmaster) |
| Bundled modules | `treatment.py`, `creative_director.py`, `attention.py`, `pacing.py`, `narration.py` |
| Bundled UI | the Director chunk and the `window.location.assign` sign-in fix are present |
| Packaged runtime check | the bundled Python imports the Director engine: 10 formats, 5 camera styles, `propose → entertaining_invention @ 0.95` with evidence |

### 3.4 Three creative exports

Rendered by the real pipeline from authorised repository footage, each with a
different treatment:

| Export | Footage | Treatment | Canvas | Duration |
| --- | --- | --- | --- | --- |
| `A-entertaining-invention.mp4` | `fixtures/original/keyboard-demo.mp4` | entertaining invention | 1080×1920 | 10.74 s |
| `B-product-walkthrough.mp4` | `docs/mission-019/evidence/product-demo.mp4` | software walkthrough | 1920×1080 | 15.04 s |
| `C-visual-comparison.mp4` | `docs/mission-019/evidence/demo-editor.mp4` | visual comparison | 1920×1080 | 15.03 s |

The treatment catalog differs in more than a label: camera style (dynamic /
presentation / natural), graphics kinds (title+counter / title+callout+progress
/ title+label), opening, caption policy and output aspect.

---

## 4. Gate classification

| Gate | Status | Note |
| --- | --- | --- |
| A. Mission 020 committed and protected remotely | VERIFIED | `fork/mission/018-2-wt` `2ff27d4`; parallel branch `a37b389` |
| B. One integrated application | VERIFIED | one treatment architecture consolidated; final DMG rebuilt and installed |
| C. Authentication lifecycle | VERIFIED | 5 browser tests + manual sign-up/reload/deep-link |
| D. Port and process ownership | VERIFIED | the installed app bound 3110–3112 around a container on 3100, adopted its own PostgreSQL on 55432, and reports its own runtime identity |
| E. Populated isolated certification environment | VERIFIED | dedicated `clipdesk_m020cert` database, real migrations, real creator |
| F. Actual Director interface | VERIFIED | screenshots + live exercise |
| G. Ten creative treatments exercised | PARTIALLY VERIFIED | catalogue and three rendered treatments; all ten scored/unit-tested |
| H. Five camera styles rendered | PARTIALLY VERIFIED | configurations + region evidence for all five; not five separate renders |
| I. Evidence-grounded professional editing | VERIFIED | 7-change proposal with per-change evidence |
| J. Apply / undo / redo | VERIFIED | live in the UI, revisions 1↔2 |
| K. Natural narration and voiceover | PARTIALLY VERIFIED | caption shortening live; voiceover studio unchanged, no new recording |
| L. Previous camera parity preserved | VERIFIED | `test_camera`/`test_cursor_webcam`/`test_creative_director` pass |
| M. Packaged FFmpeg verified | PARTIALLY VERIFIED | runtime manifest present; rebuild in progress |
| N. Portable font resolution | PARTIALLY VERIFIED | renderer unchanged from Mission 019; not re-certified here |
| O. Three playable exports | VERIFIED | three real MP4s, ffprobe-checked |
| P. Independent creative criticism | PARTIALLY VERIFIED | frame/timestamp review of the three exports; no human panellist |
| Q. Updated DMG | VERIFIED | rebuilt from the consolidated branch (286.48 MiB), mounted and installed |
| R. Installed application verified | VERIFIED | serves on 3110, API identity `clipdesk`, Director modules + auth fix bundled, packaged runtime runs the engine |
| S. Native recording permission state | EXTERNALLY BLOCKED | macOS TCC denies Screen Recording to this process |
| T. Canonical integration and deployment | EXTERNALLY BLOCKED | `origin` push / PR #11 merge are owner-gated |

---

## 5. Preserved

MIT licence, the Tauri 2 shell, the canonical `drafts.plan`, plan versions and
undo, the Mission 017 transcription/voice-over sync, the Mission 018 editor and
the Mission 019 camera, cursor, webcam, graphics and packaged-runtime engine.
No new dependency was added. No AGPL source was copied.

## 6. External blockers

- **macOS TCC** denies Screen Recording, so native capture and cursor telemetry
  cannot be exercised from this process; imported-media editing is unaffected.
- **Canonical integration** (`origin` push, PR #11 merge, production deploy) is
  owner-gated.
- **Signing/notarisation**: no Apple Developer credentials; the build is ad hoc.
