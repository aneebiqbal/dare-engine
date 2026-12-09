# Clipdesk restyle ledger

Persistent ledger for the Clipdesk UI adoption. One row per independently
executable page or state. Screenshots live in `docs/ui/screenshots/{before,after}/`
(`<slug>-<theme>-<w>x<h>.png`). Order follows `.claude/skills/clipdesk-ui/SKILL.md` §9.

Environment for the captures: `web` dev server on `:3000` (`API_URL=http://127.0.0.1:8000`,
`NEXT_PUBLIC_DEV_AUTH=1`) against the local Compose API/Postgres. Development
sign-in as `Admin`. Every route was captured at 1440×900 and 390×844 in light
and dark. A horizontal-overflow sweep at 390px is clean (0 routes overflow).

| # | Page | Files changed | Before | After | Status | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Foundation: tokens, Tailwind, fonts, shared components | `app/globals.css`, `tailwind.config.ts`, `app/layout.tsx`, `app/landing/layout.tsx`, `components/ui.tsx`, `components/work.tsx`, `components/shell.tsx`, `components/nav.tsx`, `components/page.tsx`, `components/theme.tsx`, `components/app-page.tsx`, `components/dashboard-sections.tsx`, `components/channel-chip.tsx`, `components/context-rail.tsx`, `components/{channels,models,admin,clips,production-board,production-plan,connect-computer,ready-to-record,assistant-dock,projects,calendar}.tsx`, `app/styleguide/page.tsx` | — | `after/` (all routes) + `landing-check/` | done | Tokens exactly per §2; `hi`/`hi-ink` (plus `coral`/`lavender` for the §5 status dots) added to Tailwind; Bricolage + Instrument loaded once in the root layout and the duplicate loading removed from the landing layout; app type roles `.app-h1/.app-h2/.app-h3`; `.cd-status`, `.cd-index`, `.cd-mark`; 2.5px ink focus ring + 5px lime shadow; motion tokens/keyframes per §6; primary buttons are the lime fill. `/landing` re-captured and visually unchanged. |
| 2 | `/signin` | foundation | `before/signin-*` | `after/signin-*` | done | Two-card auth layout; dev sign-in card only in development. |
| 3 | `/signup` | foundation | `before/signup-*` | `after/signup-*` | done | |
| 4 | `/reset` | foundation | `before/reset-*` | `after/reset-*` | done | |
| 5 | `/verify` | foundation | `before/verify-*` | `after/verify-*` | done | |
| 6 | `/` dashboard | `components/dashboard.tsx`, `components/dashboard-today.tsx`, `components/todays-opportunities.tsx` | `before/home-*` | `after/home-*` | done | Brain (`network`, theme-matched) in the header while research runs; section titles on the app scale. |
| 7 | `/channels` | `components/channels.tsx` | `before/channels-*` | `after/channels-*` | done | |
| 8 | `/channels/[id]` + tabs | `components/channel-detail.tsx` | `before/channels--<id>-*` | `after/channels--<id>-*`, `…_discover-*`, `…_research-*`, `…_ideas-*` | done | Overview, Discover, Research and Ideas tabs captured. The dev API has no `/discovery` route, so Discover renders its empty state; the UI handles the 404 honestly. |
| 9 | `/research` | `components/research-feed.tsx` | `before/research-*` | `after/research-*` | done | Brain in the research empty state; idea rows; pill filter tabs. |
| 10 | `/research/ideas/[id]` | — | — | — | blocked | The development database has no idea rows, so the Script Studio cannot be rendered. Needs a real idea id. |
| 11 | `/production` | `components/production-board.tsx` | `before/production-*` | `after/production-*` | done | Board, plan and teleprompter routes share the work kit. |
| 12 | `/production/[projectId]`, `/production/teleprompter/[ideaId]` | — | — | — | blocked | No project/idea rows in the development database. |
| 13 | `/clips` | `components/clips.tsx` | `before/clips-*` | `after/clips-*` | done | |
| 14 | `/clips/[id]` | `components/clip-review.tsx` | `before/clips--<id>-*` | `after/clips--<id>-*` | done | |
| 15 | `/export/[id]` | `components/export-package.tsx` | `before/export--<id>-*` | `after/export--<id>-*` | done | |
| 16 | `/settings` + sub-pages | `components/settings*.tsx`, `components/models.tsx`, `components/local-workers.tsx` | `before/settings*` | `after/settings*` | done | Hub, Devices, Organization, Pipelines. |
| 17 | `/admin` + sub-pages | `components/admin*.tsx`, `components/{admin-operations,models,calendar,topics,platform-rules,local-workers}.tsx` | `before/admin*` | `after/admin*` | done | 390px overflow on `/admin/models`, `/admin/calendar` and `/admin/long-form` found and fixed (`grid-cols-1` + header `min-w-0`). API 429/500s in the log are pre-existing backend state, not restyle defects. `next.config.mjs` redirects `/admin/topics` and `/admin/ideas` → `/research`, `/admin/pool` → `/production`, `/admin/games` → `/`; those shots show the destination. |
| 18 | `/help`, `/privacy`, `/terms`, `/welcome`, `/pricing` | `components/help.tsx`, `app/{privacy,terms,welcome,pricing}/page.tsx` | `before/{help,privacy,terms,welcome,pricing}-*` | `after/…-*` | done | |
| 19 | `/styleguide` | `app/styleguide/page.tsx` | `before/styleguide-*` | `after/styleguide-*` | done | Every §5 component (buttons, status labels, type, inputs, cards, nav, tabs, table, states, work kit, dialog/toast, motion) with a theme toggle. |
| 20 | `/lab` | foundation | `before/lab-*` | `after/lab-*` | done | Live route outside the skill list; audited for completeness. |

## Blocked

- `/research/ideas/[id]` — no idea rows in the development database.
- `/production/[projectId]` — no project rows.
- `/production/teleprompter/[ideaId]` — no idea rows.
- The dashboard header Brain is wired but only renders while research is actually
  running; the development stack has no paired worker, so that state cannot be
  captured here. The Brain itself is verified in the `/research` empty state.

## Skill gaps / decisions

- §2 does not list `--coral`/`--lavender` as app tokens, but §5's status dots need
  them; added as tokens + Tailwind colours (values from the §2 palette).
- §3's app scale was applied by mapping Tailwind `text-base` → 0.9375rem (body) and
  `text-sm` → 0.8125rem (small) so the whole app adopts it without touching every
  dense list row. Meta text still uses the app's existing `text-xs` (0.75rem), the
  nearest existing pattern.
- §5's primary button is the lime fill; several pages had local "primary" buttons
  on `--accent` (ink in light). They now use the lime primary.
- §6's `MotionRoot` is launch-page-only; the app uses the §6 tokens/classes
  (`animate-entry`, `animate-pop`, `animate-live`) and does not mount `MotionRoot`.
- Chromium computes the 2.5px focus outline as 2px; the ring is visible (2px ink +
  3px offset + 5px lime shadow).
- No new dependencies. No routes, data fetching, API calls or behaviour changed.

## Audit passes

Two read-only audit agents re-checked every route against the skill after the first
pass. Fixed from their findings:

- `/channels/[id]` second `<h1>` → `app-h2`; channel tabs are now the pill bar.
- Contrast: `Badge` success/danger and the warn `Notice` now put the coloured text
  on `--surface` (≥4.5:1); the ghost button is the §5 ghost.
- Touch targets: `Button sm`, theme toggle, top nav, tabs, rail buttons and the
  mobile menu button are ≥44px; custom CTAs are pills.
- Focus ring: removed the `outline-none` / `ring-white` overrides on the rail,
  assistant, run-controls, discover and platform select controls.
- `/admin` now highlights Operations; the signature rule is a 1px `--border` line.
- `/pricing` is asymmetric (wide Community + two stacked); `/settings` first card is wide.
- Page main CTAs on `/signin`, `/signup`, `/reset`, `/help` are 56px; the dashboard
  title carries the highlighter mark; duplicate lime CTAs reduced to one per view.
- `Progress` and the sidebar no longer animate `width`; motion durations use the
  §6 tokens; idea rows pop in with `animate-pop` + 55ms stagger.
- `/production/teleprompter` off-palette hexes replaced with `--coral`, `--success`,
  `--needs`, `--danger`, `--text`.
- Regenerated `manifest.json` for both phases from the files on disk.

## Recovery and completion pass, 2026-12-05 (second session)

### Environment recovered (not UI defects)

| Fact | Fix |
| --- | --- |
| `web/node_modules` was a symlink to an empty directory, so `tsc`, `next build` and the dev server were dead | `cd web && npm ci` (115 packages from the lockfile) |
| The API container had no `/shared/model_registry.json`, so `GET /dashboard/runtime` returned 500 on every page that reads the local runtime | `docker cp shared/model_registry.json clipdesk-api-1:/shared/` (additive; the router resolves that path) |
| The previous capture set was taken while the above was broken: `/styleguide`, `/lab` and the first idea/teleprompter/project shots were `/signin` or 500 pages | Re-captured against the healthy stack |
| Two `next dev` servers shared `web/.next` (the concurrent agent's on `:8012` and this one on `:3000`), which corrupted the webpack cache and made the `/api` proxy intermittently 404 | Cleared `web/.next`, ran the build/sweep against a single server |
| `next start` on this repo answers some `/_next/static/*` requests `400 text/html` (the standalone-config warning), which left a few captures unstyled | Re-captured against a clean `next dev` server, where the CSS serves `200 text/css` |

A second, concurrent agent was working in this same tree (a resumed Claude Code
process). Its in-flight work is preserved, not reverted: a new auth shell
(`components/auth/auth-layout.tsx`, `animated.tsx`), a new `/forgot` route,
and the removal of the redundant `/welcome` route (with `robots.ts` /
`sitemap.ts` updated to match). No references to `/welcome` remain.

### Image-budget discipline

Every visual review ran in a fresh subagent that received at most six PNGs and
returned text only. The orchestrator never opened a screenshot. All PNGs are on
disk under `docs/ui/screenshots/{before,after,landing-check}/`; the capture
harness is `scripts/ui_capture.py` (signs in once, reuses Playwright
`storage_state`, and retries the dev sign-in until the session cookie exists —
on a busy dev server a click can land before React hydrates) and the index is
regenerated with `scripts/ui_manifest.py`. Every manifest row records
`final_url` and an `auth_fail` flag, so a capture that silently became the
sign-in page is visible rather than counted as a pass.

### Route coverage (accessible routes, excluding `next.config.mjs` redirects)

`/`, `/signin`, `/signup`, `/reset`, `/verify`, `/forgot`, `/help`, `/privacy`,
`/terms`, `/pricing`, `/styleguide`, `/lab`, `/channels`, `/channels/new`,
`/channels/[id]`, `/research`, `/research/ideas/[id]`, `/production`,
`/production/[projectId]`, `/production/teleprompter/[ideaId]`, `/clips`,
`/clips/[id]`, `/export/[id]`, `/settings`, `/settings/devices`,
`/settings/organization`, `/settings/pipelines`, `/admin` + 17 admin sub-pages,
`/creators/[id]`, `/m/[slug]`, `/discover`, `/discover/[videoId]` (and
`/landing`, `/landing/film` as the approved reference). Redirect-only routes
(`/create`, `/today`, `/director`, `/missions/[id]`, `/leaderboard`, `/live`,
`/remote`, `/history`, `/results`, `/admin/topics`, `/admin/ideas`,
`/admin/games`, `/admin/games/[id]`, `/admin/pool`) are not independently
accessible and are not certified as pages.

The three previously "blocked" routes are now populated and captured: an idea
with a 4-scene script (`e10ee320-…`) and a project (`a4e3f96e-…`) were seeded
into the isolated dev database, so `/research/ideas/[id]`,
`/production/teleprompter/[ideaId]` and `/production/[projectId]` render real
content instead of an error.

Final index: 292 after PNGs across 82 route slugs (light/dark at 1440×900 and
390×844), 180 before PNGs, 4 landing-check PNGs. No manifest row has
`auth_fail: true`; every authenticated capture reached its route.

### Repairs made this pass

- `/` (signed-out front door) rendered `LandingPage` without the `.cd` wrapper
  or `landing.css`, so it was unstyled and its marquee overflowed the viewport
  (1592px at 1440). `app/page.tsx` now imports the stylesheet and wraps the
  page in `.cd`; overflow is gone.
- `/production/teleprompter` was dark-only with hardcoded `#000`, `#0D0D0D`,
  `white/*` and coral. It now uses `--bg`, `--surface-2`, `--text`, `--muted`,
  `--border`, `--coral-ink`/`--coral`; light mode is porcelain and the notes are
  legible. The 36px controls are now 44px; "Mark scene recorded" is the lime
  primary.
- `/settings` "Advanced" was a uniform 3-column grid of 13 identical cards
  (§4 breach). It is now a divided single-column list.
- `/m/[slug]` empty state used a bare sentence; it is now the §5 `EmptyState`
  (ink illustration + sentence). Creator/mission result numbers are right-aligned
  mono.
- The public nav collapsed its marketing links below `sm`, so the 390px nav no
  longer pushes the theme toggle off-screen.
- `/channels` "Add existing" is now a ghost pill like the other secondary
  actions; `/channels/new` explains its disabled Continue; the rail's
  "Connect your computer" is the §5 ghost; `/help` no longer runs two lime
  elements (the "Ask the guide" badge is muted).
- `/styleguide` now renders a dialog preview, a toast preview, the Logo and the
  line-icon set, so every §5 component is visible in both themes.
- `Kinetic as="p"` no longer emits `aria-label` on a `<p>` (30 axe
  `aria-prohibited-attr` violations on the auth screens); heading usages are
  unchanged.
- App content bottom padding is 80px so the assistant FAB cannot cover the last
  row.
- Accessibility: the top-bar "next action" link and the account-menu button now
  have accessible names, the logo link uses its visible text as its name, and
  the assignment due-date input has a label (axe `link-name` / `button-name` /
  `label-content-name-mismatch` / `label`).
- Teleprompter mobile: the notes panel is capped at 45vh so the script stage is
  visible at 390px; the scene stepper and size slider are 44px targets.
- Admin operations: the "Workers online" tile now spans the full width at phone
  width (the other four sit two-up), removing the grid of identical cards.
- `/discover` crashed on `data.briefs.length` when a channel had no briefs
  (`TypeError` before first paint). It is now `data?.briefs?.length`; the
  workspace and `/discover/[videoId]` render, and a reference row was seeded so
  the detail shows real metadata instead of "not found". The same guard was
  applied to every unguarded `.length` on API fields in `discover.tsx` and
  `video-reference.tsx` (`matched_terms`, `channels`, `quota`), which the local
  API image does not always return.

### Verification

| Gate | Result |
| --- | --- |
| TypeScript | `cd web && ./node_modules/.bin/tsc --noEmit -p .` exit 0 |
| Production build | `cd web && npm run build` exit 0 — all 60+ routes emitted, including `/forgot`, `/production/teleprompter/[ideaId]`, `/research/ideas/[id]`, `/landing/film` |
| Overflow sweep (Playwright, 38 routes × 1440/390, production build) | **0 page-level overflows** |
| axe sweep (wcag2a/2aa/21a/21aa, same matrix) | **0 violations**, one `h1` per page |
| Final sweep (same matrix, clean dev server) | **76 checks, 0 findings** |
| `/discover` + `/discover/[videoId]` (added by the concurrent pass) | 0 violations, one `h1`, no overflow at 1440 and 390 after the crash fix |
| `/admin` after the stat-grid fix | 0 violations, one `h1`, no overflow at 1440 and 390 |
| Console errors | 0 on the re-captured app routes except the local API's missing `/health` and `/system/golden-time` probes (the local Docker API predates those routes; the topbar handles them and shows "Idle"). `/settings` also logs one 422 (backend route conflict, below) |
| Screenshots | 292 after PNGs across 82 route slugs, light/dark at 1440×900 and 390×844 |

Known non-UI blockers, unchanged by the restyle:

1. `GET /admin/research/searxng` returns 422 because `GET /admin/research/{run_id}`
   (games router) is mounted first and parses `searxng` as a UUID. Backend
   route-order defect; the UI catches it and shows "not configured". Not touched
   (the restyle must not change `api/`).
2. Landing-page contrast: `cd-prob-frag__label` is porcelain on coral (2.4:1)
   and a lime link on porcelain (2.14:1). The landing page is the approved
   reference and is out of scope for the app restyle; recorded, not changed.
3. The auth screens mount `MotionRoot` (launch runtime) inside `.auth-scope`
   rather than using the app's `animate-*` classes. The concurrent auth pass
   chose this deliberately; recorded as a deviation from the earlier ledger
   decision.
4. `/landing/film` logs a React hydration error (`<div>` inside `<p>`, from the
   `f-markbg` highlight in `components/landing/film/film.tsx`). It is a landing
   file and therefore out of scope for the app restyle; recorded, not changed.
5. `/welcome` was removed by the concurrent pass (the signed-out `/` now serves
   the launch page), so it is no longer an accessible route.



---

## Added by the Discover branch (2026-12-05)

The ledger above was produced before the Discover workspace existed. The
branch adds two routes and re-captured them:

| # | Page | Files | Screenshots | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| — | `/discover` | `app/discover/page.tsx`, `components/discover.tsx` | `benchmarks/screenshots/discover-2026-12-05/` (12 states, five widths) | done | populated, reference detail, loading, partial, rate-limited, error, no-channel; axe PASS at phone/desktop x dark/light; 0 real console errors |
| — | `/discover/[videoId]` | `components/video-reference.tsx` | same set | done | metadata, research context, related references, and an explicit "what this is not" panel |

`components/right-rail.tsx` was fixed for an axe `link-in-text-block`
violation (a link inside a sentence is now underlined, not colour-only).

---

## Added by the Brain control-room rebuild (2026-12-06)

| # | Page | Files | Screenshots | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| — | `/admin/brain` | `app/admin/brain/page.tsx`, `components/admin/brain-room.tsx`, `brain-core.tsx`, `brain-visuals.tsx`, `brain-feature.css`; `components/landing/brain-canvas.tsx` (real `energy` prop + paused still frame) | `docs/ui/screenshots/brain-feature/` (1440×900 + 390×844, light + dark) | done | six sections (Overview, Live, Missions, Agents, Golden time, Output); the organism is driven by the canonical `brainStateFor` projection shared with Activity Remote, with `BRAIN_META` as the single label source; real streaming through `LiveOutput`; server-listed actions only; validated script counts via `dashboard._HAS_SCRIPT` in `/admin/command`; Lighthouse accessibility / best-practices / SEO all 1.0; `tsc` + `next build` green |

## Clipdesk 3.0 — `/scripts` workspace (2026-12-07)

| # | Page | Files | Screenshots | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| — | `/scripts` | `components/creator/scripts-workspace.tsx`, `components/creator/scripts-thumbnail.tsx` | `docs/ui/screenshots/scripts/` (1440, light + dark) | done | Editorial flagship + two picks; abstract thumbnail direction art (not text-in-a-box); in-page script reader; library/saved/archived views + channel tabs; grid library cards; plain film labels. Activity is a collapsed-by-default disclosure (`ACTIVITY n`) and research/execution sits behind a collapsed `RESEARCH AND EXECUTION` panel, so an ordinary creator view carries no technical metadata. Added the missing **Finish** action (creator approval) on a finished, not-yet-saved script. Fixed a real crash: `scripts-thumbnail.tsx` used a signed `h >> 5` shift, so any idea whose seed exceeded 2^31 indexed `FRAMES[-1]`, rendered `undefined` and blanked the whole card; it now uses `>>>`. Verified in the browser at 1440 in light and dark with 0 console errors; 390×844 captures still to take. |

---

## Mission 005 — permanent design intelligence + mobile touch repair (2026-12-09)

| # | Page / surface | Files | Screenshots | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| — | Permanent skill | `.claude/skills/clipdesk-ui/SKILL.md` | — | done | Upgraded to **v2.0.0**: added Part 2 (product design intelligence, interaction rules, creator-surface map, engineering requirements, mandatory visual certification protocol, anti-pattern list, version/evolution log). Part 1 tokens unchanged. |
| — | Global chrome (every page) | `chrome/topbar.tsx`, `shell.tsx`, `chrome/activity.tsx`, `first-visit-hint.tsx`, `tour.tsx` | `docs/mission-005/browser/` (72 captures, 4 sizes × 2 themes) | done | Next-action pill, account button, Activity button, "Got it" and "Skip tour" raised to a 44px hit area. Phone small-target counts fell 16→2 (idea), 10→1 (production), 6→2 (today), 5→1 (discover), 8→1 (scripts), 7→3 (teleprompter). |
| — | `/research/ideas/[id]` | `components/research-idea.tsx` | same | done | Breadcrumb links, optional-feedback chips and evidence source links given 44px hit areas. |
| — | `/scripts` | `components/creator/scripts-workspace.tsx` | same | done | Channel/view filter pills 40→44px. |
| — | `/production` | `components/production-board.tsx` | same | done | "Approve more ideas", "Open Research", "Connect a computer", "All clips", "Research" given 44px hit areas. |
| — | `/production/teleprompter/[ideaId]` | `components/production-teleprompter.tsx` | same | done | Back link and text-size +/- buttons given 44px hit areas. |
| — | Shared CTA | `components/dashboard-sections.tsx` (`LinkButton`) | same | done | `LINK_BTN` raised to `min-h-[2.75rem]`. |

Audit: `scripts/mission005_browser_audit.py` — 78 routes inventoried, 9 key routes
certified at 1440×900 / 1280×800 / 768×1024 / 390×844 in light and dark. **Zero
horizontal overflow on every route and size.** The only sub-44px control left on
the certified routes is the intentional `sr-only` "Skip to content" link, which
is 1×1 until focused by a keyboard user. Full evidence: `docs/mission-005/browser/audit.json`.
