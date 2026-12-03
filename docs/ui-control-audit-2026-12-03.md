# UI control audit — 2026-12-03

Branch `feat/production-board-fast-research`. Every visible button, link, toggle and form on the
signed-in pages below, with what it calls and whether it works. Calls are written as the FastAPI
route they reach (the web `/api/*` proxy strips `/api`). Every route was matched against its
`@router.<method>` decorator in `api/app/*.py`; every link against a page under `web/app` and the
redirects in `web/next.config.mjs`.

Status: **OK** works end to end · **FIXED** was dead or misleading, fixed in this change ·
**NEW** added in this change · **OPEN** still wrong, owned elsewhere (see the last section).

Verified on the isolated QA stack (API `clipdesk-qa-ui` on :18020 with `RESEARCH_ENABLED=false`,
`next dev` on :3210). Screenshots: `docs/screens/qa/ui-*.png`.

## Shell (every signed-in page)

| Control | Calls | Status |
|---|---|---|
| Sidebar: Dashboard / Channels / Research / Production / Settings | `/` `/channels` `/research` `/production` `/settings` | OK |
| Sidebar (admin): Operations | `/admin/overview` | OK |
| Sidebar collapse «/» · mobile menu | local state | OK |
| Replay tour, tour Back / Next / Finish / Skip | `POST /tours/{id}` | OK |
| Theme toggle ☀/☾ | toggles `dark` on `<html>`, kept in `localStorage` | **FIXED** (only flipped its own icon) |
| Account menu: Account settings / Help and tours | `/settings` `/help` | OK |
| Sign out · Sign out everywhere | `POST /auth/sign-out` · `POST /auth/sign-out-all` | OK |
| Public header (`nav.tsx`): links | current pages only | **FIXED** (linked /director, /create, /remote, /live, /results, /admin/topics — all redirects) |

### Activity rail (right, lg+; "Activity" sheet below lg)

| Control | Calls | Status |
|---|---|---|
| **Pipelines** section: daily discovery parent with child topic runs | `GET /me/ui/pipelines` (new read) | **NEW** |
| Daily parent: Stop · Open report | `POST /me/channels/{id}/daily/reports/{rid}/cancel` · `/channels/{id}#research` | **NEW** |
| Batch parent ("Research selected / all / again") with child runs · Dismiss | run states from `GET /me/ui/pipelines?runs=…`; Dismiss is local | **NEW** |
| Channel-audit parent: Cancel · Watch the AI write | `POST /me/channels/{id}/context/cancel` · `GET /me/jobs/{model_job_id}/live` | **NEW** |
| Per child run: Pause / Resume / Retry / Continue / Cancel / Guide (+ Send) | `POST /me/research-runs/{id}/pause|resume|cancel|instructions` | **NEW** |
| Per child: current stage, evidence count, ideas, "Next:" line | from the run rows | **NEW** |
| Running now: Pause / Resume / Cancel | server-provided `pause|resume|cancel` paths | OK |
| Running now: Guide (+ Send) on research runs | `POST /me/research-runs/{id}/instructions` | **NEW** |
| Running now: Watch the AI write | `GET /me/jobs/{id}/live` | OK |
| Next step card: Review today's N best ideas | `/channels/{id}#research` | **NEW** |
| Next step / Recently stopped: Resume · Retry · Continue · Restart | `POST /me/research-runs/{id}/resume` | OK ("Restart" resumes from the last checkpoint — label from the API, OPEN) |
| Connect your computer / Device setup | `/settings/devices` | OK |

## `/` Dashboard

| Control | Calls | Status |
|---|---|---|
| Run research → channel picker → channel | `POST /me/channels/{id}/research {mode: daily}` | OK |
| New channel | `/channels/new` | OK |
| Today's best opportunity: title · Review the script · All research | `/research/ideas/{id}` · `/research` | OK |
| Best opportunity empty: Run research / Create channel | picker · `/channels/new` | OK |
| Action required rows | server `href` | OK |
| Live execution: Pause / Resume / Cancel / Add instruction (+ Send / Cancel) / Watch the AI write | research-run routes, `/dashboard/jobs/{id}/cancel`, deepen cancel | OK |
| Scripts ready to record / Production next steps: row action (Start production / Write script / link) | `POST /projects/from-idea` · `POST /ideas/{id}/regenerate` · link | OK |
| Production board link | `/production` | OK |
| **Daily discovery** per channel: Discover · Follow · picks | `POST /me/channels/{id}/daily/run` · `/channels/{id}#research` · `/research/ideas/{id}` | **NEW** |
| Daily discovery honesty: "fewer than three qualified — not padded" | from the report | **NEW** |
| Suggested topics: channel select · Trending now · Add · Research | `POST …/interests/suggest` · `POST …/interests/trending` · `POST …/interests` · `POST …/research {interest_id}` | OK |
| Trending rows: source label, "views not reported", articles/pages for news/web | from the trending result | **FIXED** (showed views only when non-zero, no source) |
| Latest ideas: title · Retry | `/research/ideas/{id}` (+`POST /ideas/{id}/seen`) · `POST /ideas/{id}/regenerate` | OK |
| Channels: All channels · rows | `/channels` · `/channels/{id}` | OK |
| Recent work: rows · Resume/Retry/Continue/Restart | `href` · `POST /me/research-runs/{id}/resume` | OK |
| Runtime panel: Check again · Manage / Connect devices | `GET /dashboard/runtime` · `/settings/devices` | OK |

## `/channels`

| Control | Calls | Status |
|---|---|---|
| Add existing · Create channel (header and empty state) | `/channels/new?mode=existing` · `/channels/new` | OK |
| Channel card | `/channels/{id}` | OK |

## `/channels/[id]`

Header: ← Channels (`/channels`) OK · View on YouTube (external) OK · Refresh (`POST /me/channels/{id}/refresh`) OK.
Tab bar: Overview / Strategy / Topics / Research / Ideas / Scripts / Production / Learning — local state + `#hash`, OK.

### Overview

| Control | Calls | Status |
|---|---|---|
| **Today's best ideas** card: Discover today's best ideas · Stop · Open the report | `POST …/daily/run` · `POST …/daily/reports/{rid}/cancel` · Research tab | **NEW** |
| Channel health: Channel context and audit · Topics · Research runs · Review ideas | tab switches | OK (removed nothing real; labels say where they go) |
| Ideas feed (see Ideas tab) | | |

### Strategy

| Control | Calls | Status |
|---|---|---|
| **Audit channel** | `POST /me/channels/{id}/context/refresh` (shows the daily-limit message when refused) | **FIXED** (was "Refresh channel context"; a queued audit showed as idle and could be started twice) |
| **Cancel audit** (while queued/running) | `POST /me/channels/{id}/context/cancel` | **NEW** |
| **Watch the AI write** on the audit's model call | `GET /me/jobs/{context_audit.model_job_id}/live` | **NEW** |
| Context rows: Edit / Add → Save as my answer / Cancel | `PUT /me/channels/{id}/context` | OK |
| Suggested topics: Add as topic | `POST /me/channels/{id}/interests` | OK |
| Persona and strategy: all fields · Save new versions | `PUT /me/channels/{id}` | OK |
| Reference channels: Add reference / Edit / Save / Cancel / Save a video / remove / Archive / Unarchive / Remove | `POST|PATCH|DELETE /me/channels/{id}/references…` | OK |

### Topics

| Control | Calls | Status |
|---|---|---|
| Per-topic checkbox | local selection | **NEW** |
| **Research selected (n)** | `POST /me/channels/{id}/research/batch {interest_ids}` | **NEW** |
| **Research all** | `POST …/research/batch {all: true}` | **FIXED** (was "Research all active" through the single-run route, which refused while another topic ran) |
| **Research again (n)** / Research all again | `POST …/research/batch {…, again: true}` | **NEW** |
| Research this (per topic) | `POST …/research/batch {interest_ids: [id]}` | OK (now the batch route, remembered as a batch) |
| Add (topic or question) · ↑ / ↓ · Pause / Resume · Remove | `POST …/interests` · `PATCH …/interests/{iid} {priority|status}` · `DELETE …/interests/{iid}` | OK |
| Trending in your niche: Find trending topics / Check again · Research this · Add · evidence links | `POST …/interests/trending` · `POST …/interests` + batch | OK; source label line **FIXED** (claimed "YouTube views" for every source) |
| Suggest interests · suggestion chips | `POST …/interests/suggest` · `POST …/interests` | OK |
| **Batches**: parent (started / reused / not started, live count) · child rows · Dismiss | channel runs + remembered batch response | **NEW** |
| Batch child: Pause / Resume / Retry / Cancel / Guide / Research again | research-run routes · batch `again` | **NEW** |

### Research

| Control | Calls | Status |
|---|---|---|
| **Daily discovery**: Discover today's best ideas · Stop | `POST …/daily/run` · `POST …/daily/reports/{rid}/cancel` | **NEW** |
| Report picker (earlier reports) | from `GET …/daily` | **NEW** |
| Report view: stage stepper, deadline countdown, context note, topic-audit verdicts (research / reuse / skip + reason), child topic runs with live state | `GET /me/channels/{id}/daily` every 4 s while active | **NEW** |
| Child topic run: Pause / Resume / Retry / Cancel / Guide / Research again | research-run routes · batch `again` | **NEW** |
| Selected opportunities (links, "why it was picked") · "Fewer than three qualified … not padded" · Not selected (with reasons) | from the report | **NEW** |
| **Schedule settings**: Run automatically (opt-in) · Hour · Time zone · Quiet hours from/until · Deadline · Topics per day · Ideas in report · Topic runs per day · Save schedule | `PUT /me/channels/{id}/daily/settings` | **NEW** |
| Batches (as on Topics) | | **NEW** |
| Recent research rows: Pause / Resume / Retry / Continue / Cancel / Guide / Research again | research-run routes · batch `again` | **FIXED** (only Cancel existed) |

### Ideas / Scripts / Production / Learning

| Control | Calls | Status |
|---|---|---|
| Research more → feedback chips → Start a new run / Cancel | `POST …/research {more, feedback}` | OK |
| Filter chips | `GET /ideas/feed?channel_id&filter` | OK |
| Idea row title | `/research/ideas/{id}` (+ seen) | OK |
| Row: **Complete script** (no script) / **Retry script** (failed) / **Rebuild** (ready, confirms) / Writing… (disabled) | `POST /ideas/{id}/regenerate` | **FIXED** (only failed scripts had a button) |
| Show older | `GET /ideas/feed?before=` | OK |
| Scripts tab: All research ideas for this channel · feed (Recommended) | `/research?channel=` | OK |
| Production tab: Open the production board · In-production feed | `/production` · feed `in_production` | **FIXED** ("Director Today" → redirect; "Assigned to me" → `/create` → redirected to `/`) |
| Learning tab: **Channel memory** (counts, latest dated records with provenance, idea links) · task slice (Channel audit / Idea writing / Selection) | `GET /me/channels/{id}/memory?task=` | **NEW** (was a text card) |
| Learning: Review ideas | Ideas tab | OK |

## `/research`

| Control | Calls | Status |
|---|---|---|
| Channel select · Run research (header and per channel) | `POST /me/channels/{id}/research` | OK |
| Top pick | `/research/ideas/{id}` | OK |
| Filter tabs · Load more · Retry | `GET /ideas/feed` | OK |
| Row: Complete script / Retry script / Rebuild / Writing… | `POST /ideas/{id}/regenerate` | **FIXED** (failed only before) |
| Run rows: Pause / Resume / Retry / Continue / Cancel / Guide | research-run routes | **NEW** |
| Channel name · New channel | `/channels/{id}` · `/channels/new` | OK |

## `/research/ideas/[id]`

| Control | Calls | Status |
|---|---|---|
| Research (breadcrumb) · Open channel | `/research` · `/channels/{id}` | OK |
| **Complete script / Rebuild idea** (action bar, confirms a rebuild) | `POST /ideas/{id}/regenerate`; Script Studio below reloads and streams it | **NEW** |
| **Research "<topic>" again** (when the idea's topic is a channel topic) / Research again from the channel's topics | `POST …/research/batch {interest_ids, again}` · `/channels/{id}#topics` | **NEW** |
| Channel research | `/channels/{id}#research` | **NEW** |
| IdeaDialog: Script version · Edit script / Save new version / Cancel | `GET /ideas/{id}/versions` · `PATCH /ideas/{id}` | OK |
| IdeaDialog: claim actions · Attach suggested source | `PATCH /ideas/{id} {claim_actions}` | OK |
| IdeaDialog production stages | `PATCH /ideas/{id} {production_status}` | **FIXED** ("rejected" was offered as a production stage → 422; rejecting is the Reject button) |
| IdeaDialog "recording id" | saved on blur and sent with "recorded" | **FIXED** (never saved) |
| IdeaDialog: notes · checklist · platform drafts | `PATCH /ideas/{id}` | OK |
| Download production PDF · Preview / Hide dossier | `GET /ideas/{id}/pdf` · `GET /ideas/{id}/dossier` | **FIXED** (Hide did not hide) |
| Prepare / Hide publishing · platform · URL · Record publication | `GET /ideas/{id}/publishing` · `POST …/publishing/record` | **FIXED** (Hide did not hide) |
| Assign (role-gated) | `POST /ideas/{id}/assign` | OK |
| Approve as claim-free · Approve for production · Reject · Archive · Reject with reason | `PATCH /ideas/{id}` · `POST /ideas/{id}/feedback` | OK |
| **Rebuild idea / Complete script** (dialog footer) | `POST /ideas/{id}/regenerate` | **FIXED** (was "Regenerate script" for both cases) |
| Editorial review | `POST /ideas/{id}/review` | OK |
| Script Studio: Complete script · Improve hook · Use this hook · Rewrite beat · Verify claims · Research this idea further / Cancel · Download PDF · Watch the AI write | `/ideas/{id}/regenerate` · `/ideas/{id}/studio/*` · `/ideas/{id}/deepen` · `/me/jobs/{id}/live` | OK |
| Not the right idea? feedback chips · Research more · Follow it on the dashboard | `POST …/research {more, feedback}` · `/` | OK |

## `/production`

| Control | Calls | Status |
|---|---|---|
| Approve more ideas · Refresh · Try again · Open Research | `/research` · `GET /production/board` | OK |
| Search · channel filter · Blocked only · Select / Select all / Clear | local | OK |
| Bulk: Start production · Write script · Clear · Dismiss | `POST /production/bulk` | OK |
| Card: drag to lane · Move… → lane | `POST /production/move` | OK |
| Card: title · Prompter · PDF | `/research/ideas/{id}` or `/production/{pid}` · `/production/teleprompter/{id}` · `GET /ideas/{id}/pdf` | OK |
| Card action Start production / Write script / Retry script | `POST /projects/from-idea` · `POST /ideas/{id}/regenerate` | OK |
| Card action Resolve N claims / Review clips / Open project | `/research/ideas/{id}#claims` · `/production/{pid}` | OK |
| Card action Upload recording / Attach footage | `/production/{pid}` | **FIXED** on the target: the project's Recording tab now has a real Attach control |
| Running now: rows · Watch the AI write · Pause or cancel on the dashboard | `href` · `/me/jobs/{id}/live` · `/` | OK |
| Footer: All clips · Research | `/clips` · `/research` | OK |
| Team review (admin): Approve / Request changes / Reject · Compare selected · stat cards | `POST /ideas/{id}/production-review` · `POST /director/compare` | OK; "Overdue production" stat **FIXED** (went to /research) |

## `/production/[projectId]`

| Control | Calls | Status |
|---|---|---|
| Production breadcrumb · Teleprompter · Open the recording plan | `/production` · `/production/teleprompter/{id}` · Plan tab | OK |
| Header next action (Attach footage / Attach the source recording / Run analysis / Follow the analysis / Review clips / Export) | switches to a tab that now holds that action | **FIXED** (tabs had no attach or analysis control) |
| Recording tab: recording select · **Attach** | `GET /studio/recordings` · `POST /projects/{id}/attach` | **NEW** |
| Editing tab: **Run analysis / Analyse again** · live analysis state | `POST /projects/{id}/queue` · `GET /projects/{id}` every 5 s | **NEW** |
| Editing / Publish clip lists | `GET /me/ui/projects/{id}/clips` (new read: clips of this project's recording) | **FIXED** (listed every clip of the user; an admin saw everyone's) |
| Shorts tab | removed | **FIXED** (an exact copy of Editing) |
| Plan: Open teleprompter · Dossier PDF · scene and checklist boxes | `POST /production/ideas/{id}/checklist` | OK |
| Publish: copy buttons · Resolve claims · Record publication · Save outcome review · publication links | clipboard · `POST /ideas/{id}/publishing/record` · `POST /production/ideas/{id}/outcome` | OK |
| Teleprompter: all controls and keys; Mark scene recorded (R) | local · `POST /production/ideas/{id}/checklist` | OK |

## `/settings`

| Control | Calls | Status |
|---|---|---|
| This computer · Pipeline Center · Local AI models (admin) | `/settings/devices` · `/settings/pipelines` · `/admin/models` | OK for admins |
| Pipeline Center (non-admin) | `GET /pipeline` is admin-only → 403 | **OPEN** (settings-hub owner) |
| Advanced (admin) links | `/admin/*` pages | OK |
| Export my data | `GET /account/export` | OK |
| Delete account | `DELETE /account` without the password / phrase the API requires → 401/422 | **OPEN** (account settings owner) |
| Preferences · Save preferences · Change password | `PATCH /settings` · `POST /auth/change-password` | OK |
| Devices: Connect this computer · Copy · share · Disconnect / Keep | `POST /me/worker-devices…` | OK |
| Devices (connected): Choose a channel to research | `/channels` | **FIXED** (was "Start research" → `/`, starting nothing) |

## `/admin` (Operations)

| Control | Calls | Status |
|---|---|---|
| Refresh · issue links · job and run row actions (Cancel / Requeue / Resume) · Show all jobs · Manage workers | `GET /admin/operations` · server-listed actions | OK |
| **Daily pipelines (48 h)**: state counts, per-pipeline stage, topic runs (live), selected ideas ("fewer than three"), errors | `GET /admin/ui/pipelines` (new read, channel names only) | **NEW** |
| **Batch research requests (48 h)**: scope, requested, started, mode | same | **NEW** |
| **Channel audits in flight** | same | **NEW** |
| Budgets today (provider requests/units vs cap, SocialCrawl credits) | `GET /admin/operations` | OK (already present) |

## Still open (owned elsewhere)

- `web/components/settings.tsx` — Delete account sends no password/phrase; always fails (`api/app/account.py`).
- `web/components/settings-hub.tsx` / `pipeline-center.tsx` — Pipeline Center link shown to non-admins; its route is admin-only, and it lists clip/media runs only.
- `api/app/dashboard.py` — "Restart" on a cancelled run resumes from the last checkpoint; "Resume" would be the honest label.
- `api/app/production.py` — "Open export package" lands on the project Overview tab (no tab hash in the href).
- `dashboard-sections.tsx` `PrimaryActions` is never rendered (dead code, not a visible control).
