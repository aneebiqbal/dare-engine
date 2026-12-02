# M0 / M1 status report

Date: 2026-12-01 · Branch: `main` · HEAD at start: `969eb2f` (clean tree)
Runtime: Docker Compose (`db`, `api`, `worker`, `web`, `relay`) against the
development Neon database from `.env`. Local model: Ollama `qwen2.5-coder:14b`.
Everything below was measured in this session. Older documents are cited as
prior evidence only.

## 1. Repository reconciliation

| Fact | Value |
| --- | --- |
| Branch / HEAD | `main` @ `969eb2f`, clean at start |
| Commits this session | none yet (working tree only; no push) |
| Migrations in repo | `0001`–`0040` |
| **Applied in the dev DB but absent from the repo** | `0041_channel_workspace`, `0042_channel_schedule` |
| Tables those create | `channels`, `channel_personas`, `channel_strategies`, `channel_research`, `channel_onboarding`, `channel_members`, `oauth_tokens` |
| Rows in them | 0 (except `channel_members` = 1) |
| Code references | none |

**Finding — parallel schema.** A previous session applied two migrations to the
live database and never committed the files. They build a second, unused channel
model keyed to the canonical `creator_channels`. This is the parallel product
the master plan warns against. They are empty and unread, so they were
**quarantined, not deleted**: retained, documented, and the canonical per-channel
model was built on `creator_channels` in new migration `0043`. Owner decision
needed on dropping them later.

**Security — pre-existing.** `origin` remote URL contains a live GitHub token
(`ghp_…`). Nothing was pushed. Revoke it on GitHub and choose a safe remote
(`docs/launch.md`).

## 2. Root causes found and fixed

1. **Broken Refresh / admin overview (CD-001).** `GET /admin/overview` took
   **41.8 s**. Root cause: `project_state()` ran ~6 queries per project in a
   loop (17 projects) over a ~0.33 s Neon round trip. The UI polled every 5 s
   and rendered a full-page skeleton each time, so the page never painted and
   Refresh stayed disabled. Fixed with a batched `project_states()` and a quiet
   poll. Measured after: **6.5–8.4 s**, no skeleton on poll, Refresh enabled.
2. **Shadowed route (CD-006).** `GET /admin/research/runs` was captured by the
   older `/admin/research/{run_id}` in `games.py`; `runs` was parsed as a uuid
   and the request 500'd (`invalid input syntax for type uuid: "runs"`). Moved
   the list to `/admin/research-runs`.
3. **Resume blocked by a zombie lease.** Run `914e1f9f…` was interrupted by a
   restart; its job stayed `running`, so "Resume from checkpoint" returned a
   duplicate and did nothing. `recover_interrupted()` now reclaims stale
   research leases at boot.
4. **Empty channel routes (CD-002/CD-003).** `web/app/channels/**` held only
   empty directories; `/channels` and `/channels/new` were broken, and the nav
   had no Channels/Today entry. Fixed with real pages and a channel-first nav.
5. **Local AI unreachable (CD-006).** The stored provider pointed at
   `http://host.docker.internal:11434/v1`, but no Ollama server was running, so
   every call failed in ~6 ms (`ai_fallback`). Started Ollama (the desktop app
   is now serving on the host) and set the model to the installed 14B-class
   `qwen2.5-coder:14b`; the container reaches it at `host.docker.internal`.
6. **Script generation timed out.** With the full `SCRIPT_SCHEMA`, the local
   14B model exceeded the 300 s LLM timeout on the first script. Enabled the
   measured compact script path (`SCRIPT_COMPACT=true`, wired into
   `docker-compose.yml`); a script then completed in ~49 s. Also removed the
   hardcoded generic thumbnail/title the compact assembler used.
7. **Cancel was broken (pre-existing typo).** The `ResearchCancelled` handler
   built `... finished_at = now()', counters = %s ...` — a stray quote made the
   SQL invalid, so a cancellation raised inside its own handler, the job failed
   and the run stayed `running` forever. Fixed the quote; `recover_interrupted()`
   then cleared the three runs this had already stranded.

## 3. Provenance audit of the generic / unassigned / test-looking ideas (CD-004)

The 25 candidate "ideas" in the admin pool are **not** research output:

| Evidence | Value |
| --- | --- |
| Source | `audit_log` → repeated `questions.write` (admin "Write cards"), `fallback: false`, 2026-11-28 |
| Content | the same three GTA V dares repeated across runs |
| `missions.type` | empty; `game_id` = GTA titles |
| `mission_sources` | youtube 15, reddit 14, news 7 |
| Assignments | none |
| Test-looking games | `Research Test Game`, `Filter Test Game` — now disabled |

No data was deleted. The two test games were disabled (reversible). The repeated
GTA cards remain for the owner to quarantine or delete.

## 4. Implemented (ticket mapping)

- **CD-001** `force` on `POST /admin/topics/{id}/research`; UI separates
  "Research now" (today's brief, deduped) from "New run" (forces a fresh durable
  run); quiet reload; cancel/resume.
- **CD-002** Workspace nav: Today, Channels, Research Lab, Opportunities, AI
  Advisor, then the existing Plan/Create/Manage groups.
- **CD-003** `/channels/new` guided interview; versioned persona + strategy on
  the channel (`0043`) with immutable history; planned channels need no external
  account.
- **CD-005** runs and ideas carry `channel_id`; the channel persona/strategy is
  the research context; the Today page defaults to the channel's own topic.
- **CD-006** `/admin/research-runs?channel_id=…`.
- **CD-008/CD-009** opportunity detail (approve / reject / regenerate / review /
  claim resolution / production states) plus a **Deepen research** action and
  deep links from Channels and Opportunities.

## 5. Real channel creation evidence

| Channel | ID | Persona | Strategy | Created via |
| --- | --- | --- | --- | --- |
| Pindi Coding Club | `3a8cfd3c-c474-4aac-978a-b5a5d2d8c86a` | v1 | v1 | API (backend check) |
| Retro Arcade Gaming | `ccba4260-b434-4f32-8d94-cdb3ef649d94` | v1 | v1 | browser `/channels/new` |

Topics: `Python programming for beginners` (`75ffa3e7-c42e-4042-9afa-698c84e26c64`),
`Retro arcade and classic games` (`5f449e17-e131-443b-85f8-4792273759c2`).

## 6. Real research runs and opportunities

| Run | Channel | Mode | Evidence | Candidates | Ideas | AI fallback | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `6ea660bc…` | Pindi | daily | 52 | 0 | 0 | yes (Ollama unreachable) | partially_completed |
| `eb3ef43b…` | Pindi | daily | 75 | 3 | 0 | script timeout | failed |
| `fa14aa1f-663a-4386-bffa-c82fbd640c7d` | Pindi | daily | 65 | 2 | 2 | **no** | done |
| `5c5cc85e-93e2-4cb6-9344-8a30fe1e8a37` | Retro | daily | 32 | 3 | 3 | **no** | done |
| `4f604cb1…` | Pindi | deep | — | — | — | no | started then cancelled |
| `3f8e2a17…` | Pindi | daily | — | — | — | no | **cancelled cleanly** (cancel fix verified live) |

### Channel A — Pindi Coding Club (`fa14aa1f…`)

| Idea | Title | Score | Status |
| --- | --- | --- | --- |
| `d172311b…` | Real-World Python Projects for Beginners | 7.5 | **approved** (v1, claim acknowledged) |
| `a3345128…` | Python Interview Preparation: Essential Questions and Tips | 7.5 | candidate |

### Channel B — Retro Arcade Gaming (`5c5cc85e…`)

| Idea | Title | Score | Status |
| --- | --- | --- | --- |
| `aa569088…` | Speedrun Showcase: Classic Arcade Games | 8.75 | candidate |
| `b17d1845…` | Restoring a Vintage Arcade Cabinet: A Step-by-Step Guide | 2.5 | candidate |
| `dc471a17…` | The Evolution of CRT Displays in Retro Gaming | 2.5 | candidate |

**Isolation:** every idea carries its own `channel_id`; `/ideas?channel_id=…`
and the channel detail page return only that channel's rows. The two channels
received different, niche-specific titles from the same pipeline.

**Editorial honesty:** all five opportunities score low (2.5–8.75/100, verdict
WEAK) because most dimensions are unevidenced; the UI shows the breakdown and
coverage rather than a bare number. Approval of `d172311b…` was blocked with
HTTP 409 until the one unsupported claim was explicitly acknowledged; the
acknowledgement is recorded in `claim_resolutions` and the claim's validation
status stayed UNSUPPORTED.

## 7. Tests actually executed

- `.venv/bin/python -m pytest tests/unit -q` → **291 passed, 1 skipped** (~40 s).
- `cd web && npm run build` → compiled, type-checked, production build OK.
- Real HTTP: `/healthz/ready`, `/admin/overview` (timing), `/creator/overview`,
  `/me/channels` POST/PUT, `/admin/topics` POST, `/admin/research-runs`,
  `/admin/games/{id}` PATCH.
- Browser: normal administrator sign-in (email + password), channel creation,
  research start, live progress, opportunity open/deepen/approve. The Deepen
  button issued a `deep` run for the idea's channel (`88ba7134…`, then
  cancelled); the cancel returned `cancelled` cleanly.

## 8. Screenshots (`docs/screens/m1/`)

- `admin-overview-after.jpg` — overview paints real data, Refresh enabled,
  Workspace nav present.
- `research-running.jpg` — live run: 75 evidence, 3 candidates, script stage.
- `opportunity-detail.jpg` — opportunity dialog with readiness, rules, claims.
- `opportunity-approved.jpg` — APPROVED badge after the claim acknowledgement.
- `channel-b-today.jpg` — channel B's Today defaults to its own topic and shows
  its own best opportunity.
- `channel-b-detail.jpg` — persona/strategy v1, one run, three opportunities.
- `opportunities-list.jpg` — Opportunities list with channel labels.

Before/after for the overview: the "before" state was captured during
reproduction (full-page skeleton, Refresh disabled, five stacked
`GET /admin/overview` requests all `pending`, 41.8 s server time).

## 9. Commits / push

One local commit on `main`: `ffb6132` (working tree clean). **No push, no
deploy.** The `origin` remote still carries an exposed token, so nothing was
pushed.

## 10. Remaining gaps / recommended next milestone

- **Performance:** `/admin/overview` 6.5–8.4 s and `/creator/overview` ~7 s are
  usable but not fast; both are bounded by Neon round trips. A short server
  cache or fewer round trips is the next lever.
- **Editorial quality (M2):** scores are low and coverage is thin (25%); the
  pipeline needs better evidence planning and the M2 gap loop. The local model
  is slow (~49 s/script, ~60–90 s/ideate).
- **Phantom schema + exposed token:** owner decision.
- **Not done here (later milestones):** production assignment/PDF, media,
  scheduled research, G5 distribution.
- **Recommended next milestone: M2** (research quality), after the owner
  confirms the M1 journey is usable.
