# Mission 032.3 — Final Product Polish, Integration and 0.4.0: evidence report

Engineering scope: 30 h. Worktree `/Users/mac/Desktop/products/clipdesk-m032`,
branch `mission/032-creator-experience`, baseline `main` `458f1608`.
Nothing pushed. Nothing published.

Everything below was executed against a real runtime, not read from source.
Where a claim could not be exercised, it is labelled as such.

---

## 1. Authoritative implementation recovered

- `main` is `458f1608` (the merge of `release/0.3.0`). The mission branch is
  based exactly on it: `git merge-base main HEAD` = `458f1608`,
  `git rev-list --count HEAD..main` = **0**, and
  `git merge-base --is-ancestor main HEAD` confirms a **clean fast-forward**.
  `git merge-tree --write-tree main HEAD` produces a tree with **0 conflicts**,
  so the Mission 032 changes survive integration into the current `main`
  unchanged. Nothing was reverted; the Mission 018 snapshot was not merged.
- All eight Mission 032.1 commits (`329e5279`…`d683b839`) and all seven
  Mission 032.2 commits are present in `git log main..HEAD`.
- The Mission 018 snapshot (`mission/018-2-studio`, `97e58b67`) was **not**
  merged. The owner's worktree, its 26 staged files, the 3 stashes and the 13
  worktrees are untouched.
- The owner's production worker (PID 2911, `clipdesk.bpulse.dev`) is untouched.

## 2. Version consistency — 0.4.0

| Source | Before | After |
| --- | --- | --- |
| `web/package.json` | 0.3.0 | **0.4.0** |
| `web/package-lock.json` (root + `packages[""]`) | 0.3.0 | **0.4.0** |
| `desktop/package.json` | 0.3.0 | **0.4.0** |
| `desktop/package-lock.json` | 0.1.0 | **0.4.0** |
| `desktop/src-tauri/tauri.conf.json` | 0.3.0 | **0.4.0** |
| `desktop/src-tauri/Cargo.toml` | 0.1.0 | **0.4.0** |
| `desktop/src-tauri/Cargo.lock` | 0.1.0 | **0.4.0** |

- **Settings display** reads `web/package.json` (`WEB_VERSION`); the built
  Settings chunk contains `0.4.0`.
- **API version** is deliberately left at `0.6.0`. It is the API *contract*
  counter (`API_VERSION`, kept in sync with `FastAPI(version=…)`), not the
  application version; setting it to 0.4.0 would be a downgrade. Settings shows
  both, labelled differently.
- **Release manifest** (`web/releases/manifest.json`) and the marketing download
  metadata are **not** updated: the 0.4.0 artifact is not published, and the
  mission forbids replacing 0.3.0. They still describe the real 0.3.0 asset.
- No contradictory hardcoded version strings remain in app code.

## 3. Intelligence setup — four real states, exercised

`EXECUTION_MODE=REMOTE_WORKER` and the paired-device path are preserved. The
paired computer is `local/worker_client.py` with a per-file token; no keychain
entry, no owner credential, no threshold change.

| # | State | Observed | Recovery copy shown |
| --- | --- | --- | --- |
| 1 | Local intelligence available | `ready=true`, "A paired computer is online.", device `Mac (Mission 032.2)` online | — |
| 2 | Paired device offline | worker stopped; after the 45 s window `ready=false`, "Your paired computer is offline." | "Start the Clipdesk worker on that computer. Work already queued will resume by itself." |
| 3 | No intelligence configured | API recreated with `EXECUTION_MODE=UNAVAILABLE`; `ready=false`, "No inference mode is configured." | "Set EXECUTION_MODE=REMOTE_WORKER and pair a computer, or configure an authorized provider, then restart." |
| 4 | Resource-limited execution | `/system/golden-time` reports `Only 5.8 GB of memory is free; this call needs 6.0 GB.` and a stored `last_defer` with the same reason | Performance section shows the last deferral reason |

State 2 and state 3 were reproduced in the browser (Settings → Intelligence) and
captured. Basic media editing is independent of all four: the deterministic
render path needs no model (§8 exports with the provider unrequired).

## 4. Automatic demonstration preparation — fixed and really succeeding

Three real defects, each found by running the product:

1. **A schema-less model reply was parsed as JSON.** `run_ai(text=True)` had no
   remote path, so `complete_json` always ran `_parse_output`. A demonstration
   page's first `{` is CSS, so the parse failed and the workshop reported "the
   creative model is unavailable" **after the model had already generated
   3 867 characters**. `complete_json(..., text=True)` now returns the artifact
   verbatim, matching the local path.
2. **Automatic preparation ignored the creator's brief.** The runner built
   `idea = {title: "", concept: {}, …}` and `_prepare_demonstration` passed the
   empty concept, so the model answered an empty prompt with an unrelated
   "Reaction Timer" page. The runner now reads `title`, `angle`, `concept`,
   `script`, `editorial`, and both preparation and repair use
   `workshop.concept_of(idea)`, which falls back to the brief.
3. **The `skeletal_result` gate rejected a real write.** It accepted
   `textContent`/`innerText` but not `innerHTML`, so a page that composed its
   result with `innerHTML` was refused. `innerHTML` is now a write, while
   assigning an empty string is still a clear (the nine-identical-tiles sketch
   still fails).

**Result:** a genuine custom idea ("Paper bridge collapse") prepares in
**67.5 s**, `state=done`, `gates: []`, and the stored page is titled *Paper
Bridge Collapse* with real coins/stress/collapse behaviour. It is reachable in
the creator interface: the Prepare step renders it in an iframe with a working
`Add Coin` control. The Studio banner now reads "NEXT: REVIEW THE PREPARED
DEMONSTRATION, THEN RECORD IT." instead of "PREPARE YOUR DEMONSTRATION.".

Timed honestly: 67.5 s is model cold start + generation; no timeout was imposed
to make a test pass.

## 5. Native recording certification

**Not exercised.** The certification browser has no media devices and no Tauri
runtime, so no screen, microphone or webcam capture was performed and none is
claimed. The architecture was read, not run:

- `desktop/src-tauri/src/capture.rs` exposes `permissions()`
  (`CGPreflightScreenCaptureAccess`, `AXIsProcessTrusted`), `sources()`
  (online displays) and `request_screen_recording()`
  (`CGRequestScreenCaptureAccess`); `lib.rs` starts/stops FFmpeg screen capture
  confined to `~/.clipdesk/recordings`.
- The Permissions panel shows each macOS permission as an explicit state
  (Not requested / Granted / Denied) and states "These gate capture, not
  editing. Everything else works without them." Recovery is System Settings →
  Privacy & Security → Screen Recording / Microphone / Camera, then relaunch.

**Import remains a fully supported production path** and is what was certified
end to end (§8, §9).

## 6. Mobile defects

- **Floating Feedback control.** A static overlap could not be reproduced at
  390×844 on Create, Library, Settings or Discover (the main column reserves
  `pb-20` on phones). The real case is a focused field with the keyboard up:
  `position: fixed` does not move when the visual viewport shrinks. The control
  now hides while an `INPUT`/`TEXTAREA`/`SELECT` is focused and returns on blur.
  Verified: visible before focus, hidden while focused.
- **Mobile editor reachability.** At 390×844 the tool strip has 6 tools; tapping
  *Style* opens the bottom drawer with the same panels as the desktop column,
  the primary Export action stays visible, and horizontal overflow is **0 px**.
  Captured in `phone-editor-drawer.png`.

## 7. Library navigation

`/me/ui/recordings` now joins the latest `idea_recordings` row and returns
`idea_id`, `idea_kind`, `idea_title`, `idea_status`. Library rows link to
`/create?idea=<id>` with an **Open project** action and a readable status; a take
that was never attached says "Not attached to a project" and offers "Import into
a project". Verified: 56 project links, 28 "Open project" actions, 28 status
labels. No second project system.

## 8. Representative 30–60 s engineering video

Original 55.0 s take (`make_long_footage.py`): four narrated scenes, a deliberate
17.1 s dead-time hold (silence + frozen playhead, confirmed with
`silencedetect`), then the result. Not the owner's content.

The product did the work: real transcription (**51 spoken words, 2 moments**),
an evidence-carrying professional proposal (treatment *Before-and-after
transformation*, 8 applied commands), the baseline plan dropping the dead time,
then explicit manual edits — two real captions and a 1.6× zoom on the result.

**Export:** `export_long_engineering.mp4`, **37.83 s**, 1920×1080 H.264 + AAC,
2 278 983 B, real speech (−19.3 dB RMS, −4.7 dB peak). Review frames every 6 s
plus a before/after zoom pair confirm the progression, the captions and the
intentional zoom. Reproduce with `make_long_footage.py` + `make_long_export.py`.

Manual edits are reversible on the real plan: `set_caption` → `draft/undo`
restores the previous caption and re-renders, `draft/redo` re-applies it
(verified on this idea: "A drawer of tangled cables." → "UNDO TEST" → undo →
redo, `state=ready` each time).

## 9. Three creator journeys (final source)

Re-run against the rebuilt isolated runtime with real browser interactions.
Per-stage screenshots and `journeys-report.json` are in `evidence/`.

| Journey | Path | Analysis | Export | Console |
| --- | --- | --- | --- | --- |
| **A** | Discover → Make this video → Record → import → Understand → Edit → Export | 15 words, 1 moment | ready | clean |
| **B** | Create → Import footage → import → Understand → Edit → Export | 15 words, 1 moment | ready | clean |
| **C** | Create → Start with an idea → custom brief → Prepare → Record → import 55 s → Understand → Edit → Export | 96 words, 3 moments | ready | one transient preset-preview 422 |

Journey B's screenshot shows the real transcript on arrival ("The left keeps
every frame." / "The right cuts the dead time.") and journey A's editor is fully
populated (timeline, captions, style presets, Download MP4).

**Restart persistence:** opening journey C's idea, doing a full `reload()`, and
returning to the Record step shows the recording and its stored analysis on
arrival — "96 spoken words and 3 moments were found." — with no click
(`desktop-restart-persistence.png`).

An earlier run's journey B analysis timeout was a harness race (it read the
detail before the imported card existed); the recording's analysis was
independently verified complete through the API. With the harness fixed, all
three journeys pass.

## 10. Browser compatibility

Chromium stays the certified browser. Firefox 159 and WebKit 27.2 were installed
and exercised on authentication, navigation, media import, video playback,
timeline controls and export download (`browser_compat.py`,
`browser-compat.json`).

| Check | Chromium | Firefox | WebKit |
| --- | --- | --- | --- |
| Sign-in lands on Discover | yes | yes | yes |
| Library project links | 72 | 72 | 72 |
| Editor export action | 1 | 1 | 1 |
| Editor video / timeline | 2 / 2 | 2 / 2 | 2 / 2 |
| `download` attribute on the export | present | present | present |
| Console errors | none | none | none |

An earlier Firefox failure was traced to a real race in the **development**
sign-in — the button is live before the double-submit CSRF cookie has loaded —
not to a browser difference. With the cookie awaited, all three browsers agree.

## 11. Performance and resource cleanup

- Process ownership audited: the isolated stack is one Compose project
  (`clipdesk-iso-m032`, ports 21176–21182); its paired worker is one host
  process (`local/worker_client.py … --token-file /tmp/m032_worker_token`). The
  owner's production worker (PID 2911, `clipdesk.bpulse.dev`) and the other
  isolated stacks (m023, m0221, mission008, di3clipdesk) are **not** ours and
  were left running.
- The host was shared and heavily loaded during the session (load average peaked
  above 130); Docker registry metadata stalled twice and recovered. No Docker
  restart was performed (it would have disrupted the owner and other tenants),
  and no safety threshold was changed to obtain a passing result.
- Cleanup performed: the isolated Compose project was stopped and removed
  (`docker compose … down`), the per-file worker token and its host worker
  process were removed, and the temporary host web server was stopped. Ports
  21176–21182 are free. The owner's application (now 0.4.0, GUI running), its
  data, the keychain and the production worker (PID 2911) are untouched; the
  other isolated stacks and the owner's 26 staged files are untouched.

## 12. Canonical UI skill

`.claude/skills/clipdesk-ui/SKILL.md` **v11.2.0** (Part 14 extended, Parts 1–13
and v11.1.0 preserved). New verified sections: a demonstration is about the
creator's idea; a schema-less artifact is returned verbatim; Library opens the
real project; mobile editor reachability and floating controls; real
preparation status; real export downloads.

## 13. Integration and gates

- Commits on `mission/032-creator-experience` (nothing pushed).
- Unit + security: **2418 passed, 3 skipped**.
- `scripts/security_check.py` on the isolated runtime: **89 checks, 0 failed**.
- `scripts/check_licenses.py`: **ok** (14 allowlisted licences).
- `tsc --noEmit`: **clean**.
- Production build: `npm run build` succeeds (standalone).
- Browser acceptance: see below.

## 14. Clipdesk 0.4.0 desktop artifact — built and certified

The consolidated Apple Silicon artifact was produced with the repository's own
packaging and sealing workflow (`scripts/package-desktop.sh` for the runtime +
`npm run tauri build -- --bundles app`, then the script's seal-and-rebuild-DMG
steps).

| Fact | Value |
| --- | --- |
| File | `Clipdesk_0.4.0_arm64.dmg` |
| Size | **308 134 557 bytes** (294 MB) |
| SHA-256 | **`66a846519fa164fdfe5d13c343b57474f9003d520630ab61c3167971a2091be1`** |
| Bundle version | **0.4.0** (`CFBundleShortVersionString`), `com.clipdesk.missions` |
| Architecture | **arm64** (`lipo -archs`) |
| Signature | ad-hoc, `codesign --verify --deep --strict` passes; `Sealed Resources version=2 files=2707` |
| Notarization | **none** — Developer ID unavailable, so the **Developer Preview** label is retained |

Verified contents: **no** `llm_recorded.json` / `research_sample.json`, **no**
`__pycache__` / `.pyc`, **no** `.env`, **no** pairing token, secret, PEM or
keychain item. The database password is **per-install**: `read_or_create_db_password`
generates a random value into `~/.clipdesk/db_password` and
`upgrade_trust_database` applies it to the role — no reusable credential ships.
Fresh-install payload verified by mounting the DMG (app version, arch, seal, an
`Applications` shortcut). Startup verified by launching the bundle.

## 15. Owner's application updated

`/Applications/Clipdesk.app` was updated from **0.3.0 → 0.4.0**.

- The old bundle was backed up first
  (`…/T/opencode/m032-clipdesk-0.3.0-backup.app`, verified 0.3.0).
- The running stack was stopped **gracefully** (`pg_ctl stop -m fast`, then the
  API and worker), not killed.
- The new bundle was installed and launched. It started its own PostgreSQL
  (same 17.12, reusing the existing data directory), API and worker; the GUI is
  running and `/healthz` reports `ok`.
- **Data preserved** (read from the owner's database): 1 user, 1 channel,
  **25 ideas, 4 recordings, 15 workshop versions, 26 jobs**. Web `:3410`,
  API `:3411`, worker `:3412` all healthy.
- The owner's own authenticated clicks were **not** performed: the app is in
  production mode (`signup_open=false`, `invite_required=true`, dev sign-in
  refused) and no owner credential was available. The equivalent flows were
  verified end to end in the isolated runtime (§9). No creator approval is
  claimed.

## 16. Public release — not published

No release authorization was given for 0.4.0, and the mission forbids
overwriting 0.3.0. The artifact exists and is certified (§14); the download
manifest and the landing page still describe the real, published 0.3.0 asset.
No tag, release or asset was created.

---

## Final identity

- Branch `mission/032-creator-experience`, based on `main` (`458f1608`), every
  Mission 032.1 / 032.2 / 032.3 commit present, working tree clean. Nothing
  pushed. `main` is an ancestor, so the branch fast-forwards into the current
  `main`.
- Mission 032.1 (8) + 032.2 (7) + 032.3 (7) commits all present; `main` is an
  ancestor, so the branch is a clean fast-forward into the current `main`.
- Installed application: `/Applications/Clipdesk.app` **0.4.0**, `arm64`,
  `com.clipdesk.missions`, ad-hoc sealed, GUI running. Its API reports
  `source_digest 9095e92c…`, `source_files 266`,
  `latest_migration 0116_research_run_finalization.sql` — **equal** to
  `scripts/source_digest.py` on this worktree, so the installed binary is built
  from exactly this source.
- Artifact: `Clipdesk_0.4.0_arm64.dmg`, 308 134 557 bytes, SHA-256
  `66a846519fa164fdfe5d13c343b57474f9003d520630ab61c3167971a2091be1`.
- Owner's production worker PID 2911, owner's data (25 ideas, 4 recordings),
  3 stashes, 13 worktrees and the owner's 26 staged files: untouched.
- Gates: unit + security **2418 passed / 3 skipped**; `security_check.py`
  **89 / 0 failed**; licence **ok**; `tsc --noEmit` **clean**; browser
  acceptance **14 passed**; production build **ok**.

---

## Exact remaining blockers

- **Not published (§16).** No release authorization; the 0.4.0 artifact is
  certified but no tag, release or asset was created, and the 0.3.0 download
  manifest is untouched.
- **Native screen/microphone/webcam capture was not exercised** (no media
  devices and no separate Tauri runtime in the certification browser); import is
  the certified path (§5).
- **The owner's own authenticated session was not used** (production auth, no
  credential). The owner's app starts and its data is intact; the flows were
  verified as a test creator in the isolated runtime.
- The dev sign-in CSRF race (§10) is real but test-only.
- One transient `preset-preview` 422 in the API log was not reproducible; every
  preset preview renders today.
