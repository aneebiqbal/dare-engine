# UI restyle ledger

The authority is the launch page (`web/app/landing/`, `web/components/landing/`)
and the `clipdesk-ui` skill. This ledger records what has actually been
screenshotted and inspected, and what has not. It is not a claim of completion.

## Foundation — done 2026-12-05

| Item | State |
| --- | --- |
| `web/app/globals.css` tokens | porcelain `#F5F2EA`, paper `#FBF9F4`, sand `#EBE6DA`, graphite `#151515`/`#1F1F1D`/`#2B2A27`, lime `#D4FF45`, coral `#FF725E`, lavender `#B9A7FF`; radii 6/10/14/20/28; hard offset shadows |
| `hi` / `hi-ink` | added to `web/tailwind.config.ts` |
| Bricolage Grotesque + Instrument Serif | self-hosted OFL files loaded in `web/app/layout.tsx`; `h1`–`h3` use the display face, body stays Geist |
| Shared components | not rewritten; they inherit the tokens above |

## Pages reviewed after the foundation change

Screenshots in `benchmarks/screenshots/ui-2026-12-05/` (dark + light, 1440×900),
**0 console errors**, and `/discover` passes axe at phone/desktop × dark/light.

| Page | File | Reviewed | Notes |
| --- | --- | --- | --- |
| Discover | `web/app/discover`, `web/components/discover.tsx` | yes | the workspace built this sprint |
| Reference detail | `web/app/discover/[videoId]` | yes | |
| Today | `web/components/today.tsx` | yes | |
| Channels | `web/components/channels.tsx` | yes | |
| Research | `web/components/research-feed.tsx` | yes | |
| Creative Lab | `web/components/lab.tsx` | yes | |
| Landing | `web/app/landing/page.tsx` | yes | the reference; not edited |

## Not reviewed

Every other route in the skill's list — `/signin`, `/signup`, `/reset`,
`/verify`, `/production`, `/clips`, `/export`, `/settings` and its sub-pages,
`/admin` and its sub-pages, `/help`, `/privacy`, `/terms`, `/welcome`,
`/pricing`, `/styleguide`, `/lab` detail states. They inherit the token
foundation but have not been individually screenshotted in both themes at both
sizes, and `/styleguide` does not yet show every component from the skill in
both themes.

`/landing/film` and `/landing` are the concurrent session's work and are
referenced, not edited.
