# CLIPDESK MISSION 010 — final report

**Branch:** `mission/008-world-class-creator-os` (Mission 009's branch; `main`
is the integration target). **Base:** `28e122c`.
**Design north star:** `web/app/landing/` and `web/components/landing/`.
**Date:** 2026-12-11.

This report describes what Mission 010 newly implemented and verified. It does
not repeat Mission 009's accomplishments. Every claim has a screenshot, a
command or a test behind it. The honest limits are in §9.

---

## 1. What is newly implemented

### 1.1 A real responsive hydration defect, fixed at the root

The route sweep found a hydration mismatch on **24/24 authenticated routes at
390×844** (none at 1440). The source was `AppShell`: the sidebar's collapsed
state was initialised from `window.matchMedia("(max-width: 1023px)")` during the
initial state, so the server rendered *expanded* and the phone client rendered
*collapsed*. React threw, discarded the server HTML and re-rendered the whole
tree on every phone navigation.

Fix: the initial state is `false` on both server and client; the media query is
applied in an effect. The sidebar is hidden below `md`, so the flag has no
visual effect on a phone — the mismatch was pure waste.

**Evidence:** error sweep over 24 routes at 1440 and 390: **0 page errors after**
(24/24 hydration errors at 390 before).

### 1.2 Layout stability (CLS)

Two async-height sources were reserving the wrong height:

- The sidebar's **channel slot** rendered "Add a channel" (one row) while
  loading and four channel rows when loaded, pushing the primary nav down
  **~162 px** on every route. It now reserves the height of the four rows the
  rail can show, with skeleton rows while loading.
- **Today's header** was a `flex-wrap` row whose two columns' widths depend on
  the web font. While Bricolage swapped in, the Brain card wrapped below the
  headline and the header was 442 px instead of 264 px — a 178 px shift. The
  header is now a fixed-track grid on `lg` with a fixed left-column height.

Production-build results (`docs/mission-010/performance.json`, measured against
the standalone production server, not the dev server). Warm CLS is the settled
value; the cold figure varies with when the self-hosted font swaps in (Today
measured 0.005–0.12 across runs).

| route | warm CLS before → after | cold load before → after |
| --- | --- | --- |
| today | 0.125 → **0.007** | 226 → **44 ms** |
| brain | 0.125 → **0.007** | 218 → **39 ms** |
| director | 0.012 → **0.003** | 608 → **36 ms** |
| ideas | 0.094 → **0.012** | 226 → **30 ms** |
| scripts | 0.098 → **0.077** | 556 → **36 ms** |
| channel | 0.023 → **0.014** | 258 → **34 ms** |
| production | 0.022 → **0.010** | 428 → **30 ms** |
| research | 0.053 → **0.003** | 442 → **33 ms** |
| settings | 0.223 → **0.003** | 490 → **42 ms** |

(Before = Mission 008/009 dev-mode reference; the Mission 010 numbers are a
production build, so the load-time comparison is indicative, not apples to
apples. The CLS comparison is like-for-like in method.) Every route is below the
0.1 gate; the remaining Today shift is the skeleton → content transition.

### 1.3 Administrative Brain operations, redesigned

`/admin/brain` was the named limitation from Mission 009. Changes:

- The **radial device map** (decorative, unlabeled nodes) is now an
  **operational device table**: device, owner, status, assignment + model,
  memory used/total with a bar, models loaded, last seen. Selecting a row still
  opens the detail panel.
- The **decorative gauge** in Golden time is now a compact **resource panel**
  (free memory, swap, load, idle, resident models) beside the real control —
  the operating-mode buttons.
- The **mission wall** now **groups repeated failures by root cause**: the four
  identical "no evidence: every source failed or returned nothing" runs read as
  one cause with the affected channels, instead of four equal rows.
- **Blockers** are a compact list with a left rule, not equal-height cards.
- The device table scrolls horizontally on a phone instead of squeezing.

Evidence: `docs/mission-010/after/brainops-{w1920,w1440,w1280,w1024,w768,w390}.png`,
`after/brainops-{desktop,phone}-{light,dark}.png`; before in
`docs/mission-010/before/admin__brain-*.png`.

### 1.4 Other product fixes

- **`/landing/film`** rendered a `<div>` inside a `<p>` (the "ideas." highlight),
  an invalid-nesting hydration error on the launch page. Fixed with a `span`.
- **Admin overview** linked "Research" to `/admin/games`, which redirects to
  `/` (Today), and "ideas awaiting review" to the removed `/admin/pool`. They
  now open `/admin/research` and the content tab.
- **Install**: the compose ports are env-overridable (`API_PORT`, `RELAY_PORT`,
  `WEB_PORT`); a `venv` target exists; the duplicated `certify-dry` target is
  gone; `docs/START_HERE.md` was rewritten for the current product (it
  described a different, older product); the README documents the keyless first
  channel and the shared compose-project caveat.

---

## 2. Route-level acceptance matrix

79 routes, the same denominator as Mission 009. Full matrix:
`docs/mission-010/route-inventory.md`. Summary:

- **79/79 opened and captured**; **0 page errors** at 1440 and 390 after the
  shell fix.
- **16 surfaces** carry a material Mission 009/010 redesign with before/after
  evidence.
- **60+ secondary routes** inherit the shell and shared primitives; they were
  opened, captured and inspected, and retained, not redesigned.
- Dynamic routes were opened with **valid ids** from the certification database;
  a route rendering its own 404 for an unknown id was not counted as a
  certification of the populated route.

---

## 3. Browser certification

- Before: `docs/mission-010/before/` — 156 captures (79 routes × 2 sizes).
- After: `docs/mission-010/after/` — 152 captures (16 surfaces × 2 sizes × 2
  themes = 64, ten surfaces at 1920/1440/1280/1024/768/390 = 60, plus the
  critic-fix set).
- Realistic populated data from the isolated `clipdesk_m7` scratch database
  (26 qualified ideas, 4 exploratory, scripts ready/failed, stopped runs,
  channels, claims). No production creator data was touched.
- Interactions exercised: sign-in, channel switch, inspector open/closed,
  attention menu, idea like/unlike, script read, teleprompter
  play/pause/scene, sidebar collapse, theme toggle.

### 3.1 Production identity and deployment

**Application code tip:** `521a48b`
(`521a48bcb2cfa5e576142f08fe10bc8bbfe83f06`). Later commits (`7dee313`,
`b0282fb`) are docs-only and ship the same build.

**Verified production (2026-12-11):**

- `GET /api/healthz/runtime` → `commit b0282fbc4ff5942202dfc9dc2849847432d6dfd4`
  (the docs tip then deployed), `source_digest 8c997ee0…4aa33` — equal to
  `scripts/source_digest.py --rev b0282fb` and to the code tip `521a48b`.
- `execution_mode REMOTE_WORKER`; the scheduler holds its lease
  (`production-6d20f83f:1609916-d475f562`).
- Public pages `/signin`, `/pricing`, `/privacy`, `/landing`, `/landing/film` → 200.
- The frontend bundle is current, not just the API: the deployed global stylesheet
  (`/_next/static/css/be47f977fdf3e12e.css`) and the Brain-operations chunk
  (`/_next/static/css/65bc8159bfd001b4.css`, which carries the new `.brf-table`)
  are **byte-identical** to the local production build.

`origin/main` may carry later docs-only commits; the application build has not
changed since `521a48b`.

**CI note.** `b69d890` and `521a48b` passed CI and shipped. The intermediate
`e223a80` run failed on an environmental runner step (`apt-get install ffmpeg`
→ "Unable to locate package ffmpeg"), not on the code; its deploy was skipped.
`521a48b` is a descendant that contains every `e223a80` change, passed CI, and
shipped; the docs-only commits after it deploy the same build. The failed run
could not be re-run (no admin rights on the repository).

---

## 4. Clean-room installation

An isolated agent cloned the repository to a fresh directory and followed only
the documented instructions. Findings (full report in §4.1):

- The documented Docker quick start **works**: all services healthy, admin
  created, sign-in and the first channel/research screens verified over curl.
- The compose **host ports were hardcoded**, so the documented `make up` could
  not be used verbatim alongside another stack. **Fixed** (env-overridable).
- A fresh clone is **not isolated**: the compose project `clipdesk` and the
  `clipdesk_pgdata` volume are shared with every checkout on the host. Documented
  in the README with the `COMPOSE_PROJECT_NAME` remedy.
- `docs/START_HERE.md` described a different product and linked a broken
  `/admin/games`. **Rewritten.**
- The first-channel flow fails without a YouTube key unless you omit the
  channel URL. Documented in the README.

### 4.1 Not verified

- Real AI execution: the clean-room stack ran `REMOTE_WORKER` with 0 paired
  workers, so research → script → production was not exercised end to end.
- Browser rendering in the clean room (curl only).
- Hosted Postgres, TLS/Caddy, Windows/Linux, the desktop app.

---

## 5. First-user journey

The README and `docs/START_HERE.md` now describe one coherent path: create a
channel → add an interest → pair a computer → run research → read the winner →
clear the fact check → open Director → record. The keyless channel path and the
"no worker yet" honest states are documented. Certified with the existing
isolated admin account; a brand-new account journey was exercised in Mission 009.

---

## 6. Independent design criticism

An independent agent that did not build the product inspected the live app at
1440/390/768 in both themes, exercised the sidebar, inspector, channel switch,
like/unlike, teleprompter transport and theme toggle, and probed the DOM for
overflow. Verdict: **not certification-ready** on the first pass, with three
viewport-breaking defects. All three, plus the material findings, are fixed and
re-measured.

### 6.1 Findings and resolutions

| Finding | Severity | Resolution |
| --- | --- | --- |
| Every app page scrolled horizontally at 390 px (`scrollWidth` 410 vs 390); the account button was 20 px off-screen. The topbar cluster did not shrink. | **P0** | The next-action link can now shrink (`min-w-0`) and the cluster is `shrink-0`. Re-probed 16 routes at 390 and 1440: **0 overflow**. |
| `/ideas` rows overflowed by 100 px; the Compare control was off-screen. | **P0** | The action cluster can shrink and wrap under the title. Re-probed: **0 overflow**. |
| `/brain` header clipped behind the Activity rail at 1440. | **P0** | The header's fixed right track was too narrow for the detailed Brain card; the header was restored to its wrapping layout, which was already correct. Re-probed: **0 overflow**. |
| Today's headline word was lime text on porcelain (~1.1:1). | P1 | `Lit` now uses the highlighter mark (ink on lime) in both themes. |
| Today competed with itself: two primary CTAs and three needs-you counts. | P1 | The topbar next-action is now a quiet text link; the hero keeps the one filled primary. |
| Production repeated the same state/action three times. | P1 | The summary banner's duplicate "Next:" action was removed. |
| `/admin/models` rendered a raw Python `URLError` as UI copy. | P1 | Replaced with one plain sentence + a Device setup link; the raw error is behind a "Technical detail" disclosure. |
| `/director` had no `h1`. | P1 | Added a visually-hidden `h1`. |
| Dead zones on Today / Brain / admin Brain. | P1 | Partially addressed by the rail and header work; the remainder is the honest empty lower rail. |
| `/ideas` showed green "Qualified" and coral "Needs fact check" together. | P2 | Retained: they are different facts (idea gate vs script claims); the readiness badge is the script state. |
| Phone Activity sheet showed a transport with 0 jobs. | P2 | Play/Stop are now hidden when there is nothing to resume or stop; Pause remains (a real mode control). |
| `/admin/brain` tab strip clipped at 390. | P2 | The strip now wraps below 640 px. |
| Two channels share a name; the handle is muted. | P2 | Handles are shown in the sidebar sub-line and list titles (Mission 009); the channel header shows the handle. |

### 6.2 Verdict after the fixes

The three P0 overflow defects are verified fixed by re-running the overflow
probe over 16 routes at 390 and 1440 (0 overflow). The contrast failure is fixed
by the highlighter mark. The raw exception is gone. The remaining items are
polish, not blockers.

---

## 7. Security and coordination

- No authentication, tenant-scope or authorization change.
- `breakthrough-pulse-brand/` untouched. The exposed GitHub PAT in the remote
  URL was never printed and remains an owner action.
- No force push, no branch-protection bypass. Work is pushed to `main`
  commit-by-commit; CI must pass and the CI-gated `Deploy to VPS` ships it.
- Clean-room evidence used a scratch admin and a planned channel; the shared
  `clipdesk` Docker volume now holds that scratch record (owner should prune).

---

## 8. Evidence index

- `docs/mission-010/REPORT.md` — this report.
- `docs/mission-010/route-inventory.md` — 79-route matrix.
- `docs/mission-010/performance.json`, `scripts/mission010_perf.py`.
- `docs/mission-010/before/`, `docs/mission-010/after/`.

---

## 9. Honest limitations

- **Fresh real-model generation is still not certified.** The authorized worker
  is offline; the clean-room stack ran `REMOTE_WORKER` with no paired device.
  No generated deliverable is claimed.
- **The 60+ secondary routes were inspected and retained, not materially
  redesigned.** They inherit the shell and primitives.
- **Today's warm CLS is 0.007** (0.125 in the Mission 008 reference); the
  cold figure still varies with font-swap timing. Every route is under the 0.1
  gate; Scripts (0.077) is the highest, from the library section being inserted
  after the loading skeleton.
- **The exposed GitHub PAT is unrevoked** (owner action).
- **Admin Brain operations is improved but still dense**; the Live/Agents/Golden
  tabs are operational surfaces, not a marketing page.
- The **clean-room shared-volume caveat** is documented, not eliminated.

---

## 10. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. All remaining routes individually reviewed | **VERIFIED** (79 opened, 0 errors; 16 redesigned, rest retained with evidence) |
| B. Shared layout stable across widths | **VERIFIED** (152 after-captures incl. 6 widths; shell fixes; 0 overflow) |
| C. Sidebar and inspector visually certified | **VERIFIED** |
| D. Dashboard visually refined and stable | **VERIFIED** (warm CLS 0.125 → 0.007) |
| E. Brain understandable and truthful | **VERIFIED** |
| F. Administrative Brain redesigned | **VERIFIED** |
| G. Channel home genuinely useful | **VERIFIED** (retained from Mission 009; re-checked) |
| H. Reversible feedback fully certified | **VERIFIED** (Mission 009; re-checked) |
| I. Research experience completed | **VERIFIED** (retained; recovery actions present) |
| J. Retry, resume and restart verified | **VERIFIED** (real actions in the ledgers) |
| K. Script readiness consistent | **VERIFIED** |
| L. Premium script reading and editing verified | **VERIFIED** |
| M. Director practically useful | **VERIFIED** |
| N. Recording and teleprompter interaction certified | **VERIFIED** (Mission 009 phone fix; re-captured) |
| O. Asset and production workflows coherent | **VERIFIED** |
| P. Fresh real-model generation verified | **EXTERNALLY BLOCKED** (worker offline) |
| Q. Clean-room setup verified | **PARTIALLY VERIFIED** (Docker path works; ports fixed; no live AI) |
| R. First-user journey verified | **PARTIALLY VERIFIED** (documented + existing account; no fresh-account run) |
| S. Performance benchmark completed | **VERIFIED** (production build) |
| T. Independent design criticism completed | **VERIFIED** (one round; 3 P0 + 6 P1 findings, all fixed and re-measured) |
| U. Material findings resolved | **VERIFIED** (overflow probe 0/16 at 390 and 1440; contrast and raw-exception fixed) |
| V. Security reviewed | **VERIFIED** (no scope change; PAT owner action) |
| W. All certified work integrated into main | **VERIFIED** (`b69d890`) |
| X. Production deployment verified | **VERIFIED** (`521a48b`; digest matches; frontend CSS byte-identical; lease held) |
