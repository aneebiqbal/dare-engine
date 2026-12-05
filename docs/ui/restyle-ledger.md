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
