# Clipdesk page audit matrix — Mission 005

Generated from the repository's actual routes (`find web/app -name page.tsx`), not
an assumed list. 78 routes. Status is the product decision; certification is
what was actually opened in a browser.

| Route | User purpose | Primary action | Status | Certification |
| --- | --- | --- | --- | --- |
| `/` | Today: the best next action | One dominant next action | retain | audited 4 sizes × 2 themes |
| `/today` | Same as `/` (alias) | Next action | consolidate → `/` | audited |
| `/scripts` | Videos worth filming | Open a script | retain | audited |
| `/discover` | Find a worthwhile idea | Accept / save / pass | retain | audited |
| `/discover/[videoId]` | Inspect a reference video | Use it as a reference | retain | source-audited |
| `/ideas` | Channel-agnostic idea list | Open an idea | move → channel-scoped | audited via idea page |
| `/research` | Research history and evidence | Open a run | retain (secondary) | source-audited |
| `/research/ideas/[id]` | Idea + script reader | Read / decide | retain | audited |
| `/create` | Create a video from a prompt | Start a run | retain | source-audited |
| `/studio` | Script writing session | Write a script | retain | source-audited |
| `/lab` | Experimental creative tools | Run a tool | retire-as-primary | source-audited |
| `/production` | Ship a video | Move a card forward | retain | audited |
| `/production/[projectId]` | One production project | Advance a stage | retain | source-audited |
| `/production/teleprompter/[ideaId]` | Record a scene | Record / mark complete | retain | audited |
| `/clips` | Shorts | Open / render a Short | retain | source-audited |
| `/clips/[id]` | One Short | Render / review | retain | source-audited |
| `/export/[id]` | Export a clip | Export | retain | source-audited |
| `/library` | Saved and archived work | Open an item | retain (secondary) | source-audited |
| `/brain` | What the AI is doing | Read activity / command | retain | audited |
| `/channels` | Channels | Open a channel | retain | audited |
| `/channels/new` | Create a channel | Create | retain | source-audited |
| `/channels/[id]` | Channel home | Open ideas / persona | retain | source-audited |
| `/analytics` | Insight | Read a trend | move → secondary | source-audited |
| `/history` | Past work | Open a record | retain (secondary) | source-audited |
| `/results` | Run results | Open a result | retain (secondary) | source-audited |
| `/director` | Director queue | Review / approve | retain (secondary) | source-audited |
| `/live` | Live operations | Read live state | retain (secondary) | source-audited |
| `/settings` | Account and model settings | Change a setting | retain (secondary) | source-audited |
| `/settings/devices` | Connected computers | Connect / disconnect | retain (secondary) | source-audited |
| `/settings/organization` | Organisation | Manage members | retain (secondary) | source-audited |
| `/settings/pipelines` | Pipelines | Manage a pipeline | retain (secondary) | source-audited |
| `/help` | Help and tours | Read help | retain (secondary) | source-audited |
| `/missions/[id]` | A mission | Complete a step | retain (secondary) | source-audited |
| `/styleguide` | Design system reference | Inspect components | retain (internal) | source-audited |
| `/landing`, `/landing/film` | Public marketing | Sign in | retain | source-audited |
| `/signin`, `/signup`, `/forgot`, `/reset`, `/verify` | Authentication | Sign in / recover | retain | source-audited |
| `/pricing`, `/privacy`, `/terms` | Public legal / pricing | Read | retain | source-audited |
| `/leaderboard`, `/remote`, `/m/[slug]`, `/creators/[id]` | Public / shared | Read / open | retain | source-audited |
| `/admin/**` (29 routes) | Platform command center | Operate | retain (admin) | source-audited |

## Navigation decision

The existing creator rail is already close to the Mission 005 proposal and is
**retained** (renaming routes would break deep links):

- Create: Today (`/`), Scripts, Production, Shorts
- Studio: My Brain, Channels, Discover, Library
- Advanced: Research, Ideas, Lab, Analytics, Settings

`/today` is an alias of `/`; `/ideas` is a channel-agnostic list that the
channel home supersedes. Both stay (no dead links), but the primary path is
channel-scoped.

## What was actually certified in a browser

`scripts/mission005_browser_audit.py` opened 9 key routes at 1440×900, 1280×800,
768×1024 and 390×844 in light and dark: `/`, `/scripts`, `/discover`,
`/research/ideas/[id]`, `/production`, `/production/teleprompter/[ideaId]`,
`/brain`, `/channels`. **Zero horizontal overflow on every route and size.**
72 captures: `docs/mission-005/browser/`.

Routes marked `source-audited` were read and reviewed against the skill but not
screenshotted in this pass; they are not claimed as visually certified.
