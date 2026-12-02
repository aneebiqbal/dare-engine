# Product reset — Phase 2 certification report

Date: 2026-12-02 · Branch `product-reset-sprint` · Start HEAD `e375daa` · Final
HEAD: the commit that adds this file (see `git log`). **Not merged, not pushed,
not deployed.**

Status words: VERIFIED · IMPLEMENTED_NOT_VERIFIED · PARTIALLY_COMPLETED · BLOCKED.

## 1. Verdict

The core journey now works through the browser, on an isolated certification
database, with real internet evidence and real local inference:

create channel → AI-personalised niches, scenarios and persona → one interest
("Who controls the worldwide money?") → research → three ideas with complete
scripts → Research more → three further ideas → approve → dossier PDF → Recent
work. Results persist across an application restart. VERIFIED.

What is not good enough yet:

- **Idea relevance and quality.** The six ideas are about FedNow, the ECB, Fed
  rate-setting and remittance currency risk. They are adjacent to the owner's
  question, not a direct answer to "who controls the worldwide money". Titles
  are plain. Five of six ideas carry 1–6 unsupported or disputed claims and
  were not approvable without fact-checking; one was approved.
- **Each run produced 3 ideas, not 4.** Nothing was padded.
- **The old deployment is still attached to the shared Neon database.** Current
  jobs are now fenced from it, but only rotating the database credential
  removes it.

## 2. Competing runtime

Full evidence: `docs/product-reset/competing-runtime.md`.

- Identity: research worker `research-0`, code at commit `a4c9d7c` (its live
  claim statement is the single-kind form that only exists in that range). The
  commit was never pushed, so the copy came from this Mac's tree or an image
  built here.
- Activity: alive today (completed a run at 09:17 UTC; claim statement sampled
  live at about 09:42 UTC). Daily scheduler at 05:00 UTC. Linux, model host
  unresolvable there.
- Location: not on this Mac (containers, host processes, pm2, launch agents,
  desktop apps, worktrees and colima all checked). Host unknown: Neon shows its
  proxy address only.
- **Owner action: rotate the Neon role password**, then give each environment
  its own database.

## 3. Runtime isolation

- Research jobs use versioned kinds `research_topic.v2` / `research_deepen.v2`,
  stamped with `deployment_id` and contract version; the runner claims only its
  own deployment and contract.
- VERIFIED on real Postgres 16: the old worker's claim, reaper and boot-sweep
  SQL match zero v2 rows; the new runner skips another deployment's job and
  legacy-kind jobs. The old copy's exact single-kind statement was covered by
  the same argument, not executed.
- Certification ran on a local database (`make up-cert`, database
  `clipdesk_cert`, deployment `cert`), never on Neon.

## 4. Startup

`make up` now resolves an execution mode by itself in development
(`REMOTE_WORKER` when no cloud provider is configured), never sends the cloud
`LLM_MODEL` to a local device, and prints mode, deployment, database and worker
readiness. `GET /system/status` exposes the same for the UI. `make up-cert`
VERIFIED; plain `make up` against the owner's `.env` IMPLEMENTED_NOT_VERIFIED
(not run, to keep the certification stack up).

A database built only from migrations lacked five channel columns present on
Neon; the dashboard returned 500 until migration `0062` added them.

## 5. Device pairing and model execution

- VERIFIED: signed-in user requests a connect code, runs one command, device
  "This Mac (certification)" appears online with four real local models. Token
  stored in a private file; the owner's keychain token was not touched.
- VERIFIED: dashboard showed `qwen2.5-coder:14b` IDLE (loaded), then RUNNING
  during research, from worker reports. 20 inference jobs completed in run 1.
- Sharing a device across users: IMPLEMENTED_NOT_VERIFIED, default private.
- Defect: the worker exited once with "token rejected" while the API was
  restarting and had to be restarted by hand.

## 6. AI onboarding

VERIFIED in the browser, no reload: niches switched from "Curated starting
points" to "Personalised by local AI · qwen2.5-coder:14b" after 18 s; scenarios
after 50 s; persona showed six "AI suggested" and six "You selected" fields.

## 7. Research certification

Channel `fe1ed96e…` "Money Explained", interest "Who controls the worldwide money?".

| | Run 1 `8701ff46…` | Run 2 (Research more) `d947116c…` |
| --- | --- | --- |
| Duration | 15 min 12 s | 12 min 32 s |
| Evidence | 85: official 37, authoritative 45 (incl. official), news 3, video 37 | 85 |
| Sources that answered | YouTube; 11 RSS feeds (Federal Reserve ×3, ECB ×2, Bank of England ×2, CEPR, PIIE, FRBSF, Guardian economics) | same |
| Failed | GDELT (TLS timeout) | GDELT (rate limited) |
| Not available | Reddit (no credentials); X, Instagram, TikTok, Google Trends (not integrated) | same |
| Hacker News | not selected, not queried | not selected, not queried |
| Generated → qualified | 6 → 3 | 8 → 3 (1 rejected as already covered) |

Ideas (spoken words · claims/flagged):

| Run | Idea | Script | Claims | State |
| --- | --- | --- | --- | --- |
| 1 | The FedNow Service: How Instant Payments Are Changing the U.S. Financial System | 557 | 6/5 | needs fact-check |
| 1 | How the FedNow Service Aims to Transform Instant Payments | 997 | 9/9 | needs fact-check |
| 1 | How Does the ECB Control European Money? A New President's Insight | 847 | 5/4 | blocked |
| 2 | How Currency Risk Affects Remittance Fees: A Real-World Example | 804 | 2/1 | **approved v1** |
| 2 | Monetary Policy in Europe: Insights from the New ECB President | 829 | 3/1 | blocked (disputed) |
| 2 | The Federal Reserve's Decision-Making Process: How Interest Rates are Set | 722 | 6/5 | blocked |

All six carry hook, audience and problem, angle, structure, visual
instructions, shot list, b-roll, thumbnail direction, alternative titles,
Shorts, recording prep and sources. Full JSON and scripts:
`docs/product-reset/phase2-ideas/`.

Progressive delivery: concepts appeared on the dashboard about 2 min after
start marked "Script generating", then each script turned ready one at a time
(about every 4 min), with NEW badges and a finish toast, without reload.
Run 2's ideas landed above run 1's. The three concepts of a run arrive together
in one poll, not one by one.

Why Phase 1 produced nothing (measured): a scheduler bug let one slow provider
starve all RSS feeds; ideas were saved only after a script succeeded; the model
saw six video titles as its evidence; one model reply stops near 950 tokens, so
scripts are now written in sections.

## 8. Approval, dossier, Recent work

VERIFIED: idea `4c168fec…` approved at v1 through the UI after its one blocking
claim (an "Imagine Maria…" illustration) was resolved with the UI's
opinion/hypothesis action; acknowledgement override not used. PDF downloaded
from the UI: 36,563 bytes, 4 pages (`…-dossier.pdf`). Recent work showed the
dossier, the approval, both runs and the scripts. After restarting the API and
web containers the channel, six ideas, approval, NEW state and PDF were intact.

## 9. Performance

| | Before | After |
| --- | --- | --- |
| Idea detail, Neon | P50 5,178 ms over HTTP (about 19 round trips) | P50 606 ms, handler timed in-process against Neon (1 round trip) |
| Idea detail, certification stack | — | 4–5 ms API; 0.09 s to content in the browser |
| Dossier, Neon | P50 6,962 ms | P50 1,192 ms (in-process) |

The new detail endpoint was not timed over HTTP against Neon. Dashboard timings
from Phase 1 were not re-measured.

## 10. Test data cleanup

Executed on the development Neon database after a dry run that matched the
revalidated inventory, host confirmation and a fresh verified backup
(`~/.clipdesk/backups/clipdesk-ep-lingering-union-bejkdv8o-20261202T093454Z.dump`).
One transaction; 0 orphaned references; protected rows unchanged. The script now
reads `.env` with python-dotenv instead of shell-sourcing.

**288 rows deleted:** users 16, sessions 42, demand_signals 31, research_gaps 22,
evidence_items 21, ai_usage 19, jobs 19, research_runs 15, projects 14,
studio_recordings 10, mission_sources 10, tour_progress 10, pipeline_candidates 9,
assignments 8, clips 6, missions 6, invites 4, topics 3, games 3,
pipeline_runs 3, channel_interests 2, creator_channel_versions 2, marks 2,
studio_candidates 2, worker_tokens 2, worker_devices 2, streams 2, attempts 1,
long_forms 1, creator_channels 1 (the Phase 1 sprint-check channel).

**Preserved:** 10 users, the 5 original channels, 17 ideas, 7 topics, 88 runs,
5 original recordings, all keys and settings. Storage objects untouched.

**Owner decision still open:** four of the five original channels and 14–17
ideas trace to earlier verification journeys (evidence in
`docs/product-reset/test-data-inventory.md` §8–9); `breakthroughPulse` looks
real. They were not deleted. Until the old deployment is cut off it can
recreate runs for any enabled topic. One real profile has daily research on
and starts 8 runs each morning.

## 11. Tests

- Unit: 526 passed, 2 skipped.
- TypeScript clean; production web build compiled.
- Acceptance, isolated stack and throwaway database: **89 passed, 20 failed,
  2 skipped.** No earlier baseline exists (the suite was not run in sprint 04
  or Phase 1), so regressions cannot be separated from pre-existing failures:
  - 1 contract test — fixed afterwards by regenerating the OpenAPI contract; not re-run.
  - 5 production-lifecycle tests — "no scripted idea available": they rely on a
    recorded-provider run seeding a scripted idea, which no longer happens.
  - 9 Playwright tests of the retired creator/gaming UI, tour and admin assign flow.
  - 5 environment-dependent (storage path, relay stream, caption words, projects stage, studio).
- Browser journey: 10 of 11 steps passed; 0 console errors, 0 non-2xx API
  responses after the 0062 fix. Step 5 failed one check (coverage not rendered).

## 12. Remaining defects

1. Ideas drift from the question and titles are generic; thematic repeats pass
   Research more (two "new ECB president" ideas). Only exact titles are caught.
2. Five of six ideas need fact-checking before approval; the validator treats an
   illustrative sentence as a factual claim; some claims cite evidence ids not
   attached to the idea.
3. Evidence coverage is returned by the API but not rendered (shape mismatch in
   `dashboard-sections.tsx`).
4. "Top pick" on `/research` can show a blocked idea.
5. Counter inconsistencies in a run (YouTube evidence 26/30/37; requests 22 vs 23 of 24).
6. Live row shows the model as humanised text and a stale child label.
7. Persona review exposes internal fields (cadence JSON, scenario id).
8. PDF downloads as `pdf.pdf`.
9. Acceptance failures in §11.

## 13. Repository note

A second agent identity (`clipdesk-agent`) committed to this branch during the
phase (`b232bc4` and four `fix(release)` commits) and had uncommitted edits in
worker, dashboard, settings and API client files when this report was written.
Those edits were left untouched and are not part of this phase's commit.
