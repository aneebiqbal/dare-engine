# Mission 009 — route inventory

79 routes (`find web/app -name page.tsx`). Every route is listed with its
Mission 009 status. "Redesigned" means a material layout/visual change in this
mission; "Audited" means opened and inspected against skill v6 and left as is
because it already holds, with the evidence named.

## Creator surfaces — redesigned

| Route | Change | Evidence |
| --- | --- | --- |
| `/` (Today) | Restrained header, signature Brain presence, 2-column dashboard, "Ready for you" rail, one primary action | `after/today-*.png` |
| `/brain` | Signature Brain presence (detailed), adaptive 2-column work/attention layout | `after/brain-*.png` |
| `/production` | Empty lanes removed; one useful empty state; only real work shown | `after/production-*.png` |
| `/admin/brain` | Capability metrics no longer squeeze to one column on a phone | `after/brainops-*.png` |

## Creator surfaces — audited, retained

| Route | Why retained |
| --- | --- |
| `/ideas` | Tiered qualified/exploratory ledgers, reversible feedback, compare; density is the design |
| `/research` | Objective, real stage, partial findings, recovery |
| `/scripts` | Readiness vocabulary, compact library, honest placeholders |
| `/director` | Idea queue + project state; the Director is a workflow |
| `/channels/[id]` | Next-action, best ideas, working, needs-you; full-width |
| `/studio`, `/discover`, `/library`, `/clips`, `/analytics`, `/lab` | Shared shell and primitives; inspected at 1440/390 |
| `/settings`, `/settings/*` | Dense operational; CLS fixed in Mission 008 |
| `/production/teleprompter/[ideaId]` | Focus mode, no app chrome |

## Admin / operational — audited

`/admin` (overview, analytics, audit, brain, calendar, channels, content,
creators, games, ideas, invites, jobs, local-workers, long-form, models,
platform-rules, pool, projects, research, setup, studio, system, templates,
tools, topics, users, wizard) — the shared shell, sidebar and topbar apply;
the operational tables and ledgers use the full width. `/admin/brain` is the
one admin surface materially changed.

## Public / account — audited

`/landing`, `/landing/film`, `/pricing`, `/privacy`, `/terms`, `/signin`,
`/signup`, `/forgot`, `/reset`, `/verify`, `/help`, `/styleguide`, `/create`,
`/creators/[id]`, `/leaderboard`, `/live`, `/m/[slug]`, `/missions/[id]`,
`/remote`, `/results`, `/today`, `/channels`, `/channels/new`,
`/director/[ideaId]`, `/production/[projectId]`, `/export/[id]`.

## Shell-wide (applies to every authenticated route)

- The inspector width is no longer double-counted (the content was ~430px wide
  whenever the inspector was open; it is now the full workspace minus the
  inspector).
- Sidebar: the creator's order of work (Create → Studio → More), a single
  channel selector, a collapsible secondary group.
- Topbar: an attention control that names categories; the assistant moved into
  the bar; no floating launcher.
- Signature Brain orb bound to the canonical execution projection.
