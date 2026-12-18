# Mission 032.1 — evidence report

Date: 2026-12-18. Branch `mission/032-creator-experience` (based on `main`
`458f1608`). Nothing pushed; no release action taken.

## 1. Commits (the existing work, recovered and committed)

| Commit | Contents |
| --- | --- |
| `329e5279` | `fix(mission032)`: nav Discover → `/`, Discover-feed contrast tokens, `?tab=script` deep link, `WEB_VERSION`, skill registry 1.2.0, `/welcome` removal finished |
| `ddeda0ff` | `feat(mission032.1)`: Create workspace, `POST /ideas`, studio `onRecorded`, broken tour removed, friendly library status, Tabs ARIA keyboard |
| `e0a291d4` | `test(mission032.1)`: browser acceptance restored, CI step, robots/sitemap, version from `package.json`, screenshots |
| `37699ab0` | `feat(mission032.1)`: recording director on the Record step |

The Growth feature patch (`docs/mission-032/growth-feature-preservation.patch`)
is preserved, not integrated. The Mission-018 snapshot was not merged. All
stashes and unrelated worktrees were left untouched.

## 2. Current-source runtime (§2) — operational and verified

Isolated Compose project `clipdesk-iso-m032`, own database `clipdesk_iso_m032`,
own ports (api 21176, web 21177, worker 21178, db 21179).

| Check | Result |
| --- | --- |
| Source commit | built from this branch (`458f1608` + 4 commits) |
| API identity | `/healthz/version` digest `accaeeb4…` **equals** `scripts/source_digest.py` on the worktree; 266 source files; latest migration `0116_research_run_finalization.sql` |
| Web identity | served from the same worktree build; the repaired nav (`a[href="/"]` Discover) renders |
| Database | `deployment_id=iso-m032`, `database=local`, 106 migrations applied |
| Auth | dev-auth (`DEV_AUTH_ENABLED`) with local test accounts Alice/Bob/Admin; no owner credentials |
| Owner app/data | untouched; unrelated stacks not terminated |

## 3. Browser acceptance (§3) — restored

`tests/acceptance/test_web_pages.py` was rewritten for the current product (it
previously drove the retired `/today`, `/live`, `/remote`, `/admin/pool`,
`/welcome`). CI gains a dedicated **Web page acceptance** step.

**Result against the isolated runtime: 14 passed** (phone + desktop), covering
public pages, real sign-in, the four destinations (`/` Discover, `/create`,
`/library`, `/settings`), active nav state (`aria-current="page"`), deep links,
browser history, and the four Create paths.

## 4. Implemented and runtime-verified

- **Create workspace (§5)** — `/create` without an idea is a chooser (Record /
  Import / Custom idea / Explore daily ideas) plus "Continue creating"; the
  retired research console is gone. Verified rendered in both themes.
- **Custom ideas (§7)** — `POST /ideas` stores the creator's brief verbatim and
  creates a draft idea; `/create` → describe → `/create?idea=<id>` verified end
  to end in the browser.
- **Unified recording (§8)** — `RecordingCapture.onRecorded` reloads the Studio
  when a recording is saved; the next-action line now reflects a recording even
  with no prepared demonstration (was stuck on "Prepare"). Importing a real
  6 s clip in the browser attaches it and offers "Understand this recording".
- **Recording director (§10)** — the Record step shows five real instructions
  from the idea's action plan (what to open / show / do / capture / when to
  stop). Verified rendered.
- **Discover (§4)** — contrast fix verified on a populated feed in dark and
  light, phone and desktop.
- **Onboarding (§14)** — the broken selector tour is removed; no phantom dialog.
- **Metadata (§16)** — `robots.txt` allows the marketing surface and disallows
  the signed-in workspace; `sitemap.xml` lists marketing pages only; Settings
  reads the version from `package.json`.
- **Accessibility (§15)** — Tabs have a roving tabindex and arrow/Home/End.

### Screenshots (actual, in `docs/mission-032/evidence/`)

`{desktop,phone}-{dark,light}-{discover,create,library,settings}.png` — 16
images, plus `director` and studio captures under `/tmp` during the run.

## 5. Measured performance (§19, isolated local runtime)

| Page | Heading visible | networkidle |
| --- | --- | --- |
| Discover `/` | 59 ms | 545 ms |
| Create `/create` | 37 ms | 556 ms |
| Library | 41 ms | 579 ms |
| Settings | 53 ms | 576 ms |
| Discover feed render after reload | 44 ms | — |

Import of a real 6 s / 640×360 clip was stored as a real recording
(`duration_seconds=6.0`, `has_audio=true`). Analysis admission returned a real
queued job.

## 6. Independent review (§18) and the corrections it drove

An independent reviewer drove the running app as Alice and read the artifacts.
Their findings, and what happened to each:

| # | Finding | Severity | Action |
| --- | --- | --- | --- |
| 1 | "Record something" / "Import footage" landed on the workshop, not recording | blocker | **Fixed**: both now open `/create?idea=…&step=Record`; the studio honours the entry step |
| 2 | "Prepare demonstration" 503s with the raw model error | blocker | **Fixed copy**: an unavailable model now explains the connection state instead of leaking the raw message. The 503 itself is the compute blocker in §7 |
| 3 | A queued understand job printed "No speech was detected" | material | **Fixed**: the transcript block only renders when the job is done or results exist |
| 4 | The lead Discover card had no "Make this video" | material | **Fixed**: the lead always offers it |
| 5 | The director duplicated the outcome and leaked the raw brief | material | **Fixed**: uses `build_or_try` / `tools`; "when to stop" is no longer a copy of the outcome |
| 6 | Settings is an integrator console | material | Not redesigned here (see §7) |
| 7 | Continue-creating mislabelled every row and fetched projects without rendering them | minor | **Fixed**: real readiness label; projects render |
| 8 | Mobile Discover clipped the lead button and wrapped row meta one word per line | minor | **Fixed**: rows stack below `sm`; the in-panel prepare button is hidden below `sm` |

The reviewer also confirmed the honest parts: real recording attach/import, a
real `understand` job admission, a substantial editor, and honest empty states
("No approved demonstration yet", "NO TRANSCRIPT", "Clipdesk does not publish
for you"). They flagged that the editor/export path could not be exercised
because analysis never completes — the same compute blocker as §7.

## 7. Honest blockers — not done

- **Automatic footage analysis (§11), professional editing (§12) and three
  exports (§17) are not verified.** The isolated runtime reports
  `execution_mode=UNAVAILABLE` with no worker models, no paired device and no
  compute path, so the `understand` job stays `queued` (verified: job
  `fc07678d…` never leaves `queued`). This is an environment/compute gap, not a
  product claim. Producing real exports needs an authorized compute path; the
  mission forbids bypassing model-admission and thermal safety.
- **Editor usability (§13)** was not re-certified on a populated editor,
  because no clip can reach `clips_ready` without analysis.
- **Settings is still an integrator console (§4/§9)** — diagnostics, research
  sources and gateway quotas dominate the creator's settings page. Not
  redesigned here; it needs a creator-first information architecture.
- **Release 0.4.0 (§20)** was not prepared or published: no release
  authorization was given, and the mission forbids replacing 0.3.0.
- **Owner's installed application and data were preserved**; no release asset
  was touched.
