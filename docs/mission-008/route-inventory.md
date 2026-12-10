# Mission 008 — Route inventory and ownership

79 routes (`find web/app -name page.tsx`). State legend:
**M** materially changed in Mission 008 · **R** reviewed with real populated data
and retained · **I** inherited the shared shell/primitive changes only ·
**U** not materially reviewed.

| Route | Purpose | Owner | State |
| --- | --- | --- | --- |
| `/` | Today / creative command center | orchestrator | R (hero priority from M007; shell context added) |
| `/today` | legacy alias → `/` | — | I |
| `/brain` | What the Brain is doing, needs attention | orchestrator | **M** |
| `/director` | Creator project destination | orchestrator | **M** |
| `/director/[ideaId]` | Seven-stage production Director | orchestrator | R (M007 build, reviewed) |
| `/channels` | Channel list | orchestrator | R |
| `/channels/[id]` | Channel home | orchestrator | **M** |
| `/channels/new` | Create a channel | — | R |
| `/ideas` | Opportunity inbox + reactions | orchestrator | **M** |
| `/scripts` | Script library | orchestrator | R (reviewed, retained) |
| `/research` | Research composer / lab / history | orchestrator | R (reviewed, retained) |
| `/research/ideas/[id]` | Idea + Script Studio | orchestrator | R |
| `/studio` | Concept comparison | — | R |
| `/production` | Production board | orchestrator | R |
| `/production/[projectId]` | Production project | — | R |
| `/production/teleprompter/[ideaId]` | Recording instrument | orchestrator | R (reviewed at phone) |
| `/clips`, `/clips/[id]`, `/export/[id]` | Shorts / export | — | U |
| `/discover`, `/discover/[videoId]` | Discovery | — | U |
| `/library`, `/history`, `/results`, `/lab`, `/analytics` | Secondary | — | U |
| `/create`, `/missions/[id]`, `/live`, `/remote` | Legacy / niche | — | U |
| `/settings`, `/settings/*` | Settings | — | U |
| `/signin`, `/signup`, `/forgot`, `/reset`, `/verify` | Auth | — | U |
| `/landing`, `/landing/film`, `/m/[slug]`, `/creators/[id]` | Public | — | U |
| `/pricing`, `/privacy`, `/terms`, `/leaderboard`, `/help`, `/styleguide` | Public / help | — | U |
| `/admin/**` (38 routes) | Command center | — | U |

## Honest coverage denominator

- **Materially changed and browser-verified (desktop + phone, light + dark):**
  `/`, `/brain`, `/director`, `/channels/{id}`, `/ideas`.
- **Reviewed with real populated data and retained:** `/scripts`, `/research`,
  `/production`, `/production/teleprompter/{ideaId}`, `/director/{ideaId}`.
- **Not materially reviewed:** the remaining routes. They inherit the shared
  shell, sidebar, rail and primitive changes; they were not re-designed.
