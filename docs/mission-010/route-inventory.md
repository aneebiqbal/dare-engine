# Mission 010 — route inventory and acceptance matrix

Denominator: **79 routes** (`find web/app -name page.tsx`), the same
denominator as Mission 009. Every route was opened on the running dev stack
against the isolated `clipdesk_m7` certification database (admin identity),
captured at 1440×900 and 390×844, and its console/page errors recorded.
Captures: `docs/mission-010/before/` (before) and `docs/mission-010/after/`
(after the Mission 010 fixes).

## Shell-wide fixes (apply to every authenticated route)

| Fix | Evidence |
| --- | --- |
| Responsive hydration mismatch removed: the sidebar no longer reads `matchMedia` during the initial state, so a phone no longer re-renders the whole tree on load. Before: a hydration error on 24/24 routes at 390px. After: 0 page errors at both sizes. | `docs/mission-010/after/*.png`, error sweep |
| Sidebar channel slot reserves the height of the four rows the rail can show, so the nav below never moves when the channel list arrives. | CLS before/after, `docs/mission-010/performance.json` |
| Today's header reserves a fixed desktop height, so the dashboard does not shift when the state sentence arrives. | CLS before/after |
| `/landing/film` no longer renders a `<div>` inside a `<p>` (invalid HTML, hydration error on the launch page). | console sweep |
| Admin overview "Research" tile no longer links to `/admin/games` (which redirects to `/`); it opens `/admin/research`. The "ideas awaiting review" item opens the content tab instead of the removed `/admin/pool`. | click-through |

## Creator surfaces

| Route | Mission 010 status | Evidence |
| --- | --- | --- |
| `/` (Today) | Header height stabilised; composition retained from Mission 009. | `after/today-*.png` |
| `/brain` | Retained; Brain presence and state vocabulary hold. | `after/brain-*.png` |
| `/ideas` | Retained: tiered qualified/exploratory, reversible feedback, compare. | `audit/ideas-*.png` |
| `/research` | Retained: composer, sources, topics, history with real recovery actions. | `audit/research-*.png` |
| `/scripts` | Retained: readiness vocabulary, compact library. | `audit/scripts-*.png` |
| `/director` | Retained: next-up, idea queue, seven-stage workflow. | `audit/director-*.png` |
| `/production` | Retained: only real lanes, one honest empty state. | `audit/production-*.png` |
| `/production/teleprompter/[ideaId]` | Retained: narration-first reading instrument, notes one tap away on a phone. | `audit/production__teleprompter-*` |
| `/channels` | Retained. | `audit/channels-*.png` |
| `/channels/new` | Retained. | `audit/channels__new-*.png` |
| `/channels/[id]` | Retained: next action, best ideas, working, needs-you. | `audit/channels__<id>-*.png` |
| `/studio` | Retained. | `audit/studio-*.png` |
| `/discover` | Retained. | `audit/discover-*.png` |
| `/library` | Retained. | `audit/library-*.png` |
| `/clips` | Retained (Shorts preview). | `audit/clips-*.png` |
| `/analytics` | Retained. | `audit/analytics-*.png` |
| `/lab` | Retained. | `audit/lab-*.png` |
| `/settings`, `/settings/devices`, `/settings/organization`, `/settings/pipelines` | Retained. | `audit/settings*.png` |

## Admin / operational

| Route | Mission 010 status | Evidence |
| --- | --- | --- |
| `/admin/brain` | **Redesigned**: the radial device map is now an operational device table (owner, status, assignment, memory, models, last seen); the decorative gauge is now a compact resource panel; failed missions group by root cause; blockers are a compact list, not equal-height cards. | `after/brainops-*.png` |
| `/admin/overview` | Dead "Research" destination fixed. | `audit/admin__overview-*.png` |
| `/admin/research` | Retained: run ledger, source health, provider usage. | `audit/admin__research-*.png` |
| `/admin/models` | Retained: dense operational tables. | `audit/admin__models-*.png` |
| `/admin/analytics` | Retained: reliability, repeated failure causes, throughput. | `audit/admin__analytics-*.png` |
| `/admin/content`, `/admin/creators`, `/admin/tools`, `/admin/system` | Retained: shared operational tables. | `audit/admin__*.png` |
| `/admin/audit` | Consolidated into `/admin/system?tab=audit` (redirect). | `audit/admin__audit-*.png` |
| `/admin/games`, `/admin/pool` | Removed surfaces; redirects in `next.config.mjs`. The remaining links to them were fixed. | click-through |

## Public / account

`/landing`, `/landing/film` (HTML nesting fixed), `/pricing`, `/privacy`,
`/terms`, `/signin`, `/signup`, `/forgot`, `/reset`, `/verify`, `/help`,
`/styleguide`, `/create` (redirect), `/creators/[id]`, `/leaderboard`
(redirect), `/live`, `/m/[slug]`, `/missions/[id]` (redirect),
`/remote` (redirect), `/results` (redirect), `/today` (redirect),
`/channels`, `/export/[id]`.

Dynamic routes that require a real id were opened with a valid id from the
certification database (`/director/8ac9ee25-…`, `/research/ideas/8ac9ee25-…`,
`/production/teleprompter/8ac9ee25-…`). A route that renders its own 404 for
an unknown id (`/export/x`, `/clips/x`) was not treated as a certification of
the populated route.

## Certification result

- 79/79 routes opened and captured; 0 page errors at 1440 and 390 after the
  shell fix (before the fix, 24/24 authenticated routes hydration-errored at
  390px).
- 16 surfaces carry a material Mission 009/010 redesign with before/after
  evidence; the remaining routes inherit the shell and shared primitives and
  were inspected and retained, not redesigned.
- See `docs/mission-010/REPORT.md` §Acceptance gates for the per-gate
  VERIFIED / PARTIALLY VERIFIED / FAILED / EXTERNALLY BLOCKED classification.
