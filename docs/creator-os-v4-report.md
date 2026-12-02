# Creator OS V4 — actual session report

Date: 2026-12-02 → 2026-12-03 · Starting HEAD `6acd93a` (`main`) · Report HEAD
`6acd93a` (see §6: **nothing committed** — a concurrent session is editing the
same working tree).

This is a bounded, honest pass against the V4 mandate. The mandate is ~280
engineering hours across nine workstreams; one session cannot deliver that. What
follows is what was actually verified and changed, classified per §99. No
capability is claimed above what the evidence supports.

---

## 1. Actual starting state (verified, not assumed)

| Fact | Value |
| --- | --- |
| Branch / HEAD | `main` at `6acd93a` (the reported `product-reset-sprint` / `186d218` are ancestors; `main` is 4 commits ahead) |
| Working tree at start | clean |
| Unit suite at start | **560 passed, 2 skipped** |
| Live app | Docker API `:8000`, web `:3100`, Ollama `:11434`, `local/worker_client.py` running under `aneeb@bpulse.dev` |
| Migrations in repo | `0001`–`0067` (`0058` was never numbered; no gap in applied schema) |
| Owner research | previously completed once (`a7d639dc…`, DaVinci Resolve); not re-run here |

The repo already contains the V3/V3.1 work (agent control, trend radar,
Reddit/Brave/SocialCrawl, curiosity/freshness skills, durable pipeline). This
session did **not** rebuild or replace it.

## 2. Central performance promise was concretely broken — fixed

`RUN_BUDGET_SECONDS = 45 * 60` and it was checked **only before each script**.
A run could exceed 45 minutes on a single model call and still report `done`.

Changed in `api/app/intelligence.py`, `api/app/config.py`:

- Per-mode hard ceilings: quick `90s`, standard/daily `300s`, deep `900s`
  (`run_budget_seconds`, `quick_run_budget_seconds`, `deep_run_budget_seconds`).
- The deadline is fixed at admission, persisted on the run
  (`counters.deadline_epoch`), and **never reset by an automatic retry**. A
  deliberate user resume clears it and grants a fresh ceiling
  (`resume_topic_run`). Parked-before-admission time is reported separately as
  `queued_seconds` and never charged to the active budget.
- `_check_control` now enforces the budget at **every** stage boundary (13
  checkpoints), not only before scripts.
- New truthful terminal state `budget_exhausted` (with `partially_completed`
  retained for script-level failures). The run keeps every persisted idea,
  fails only the still-`generating` scripts with the real reason, emits
  `pipeline_budget_exhausted`, and is resumable.
- Runs now report `budget_seconds`, `budget_remaining_seconds`,
  `active_seconds`, `queued_seconds`, `wall_seconds`. The dashboard projects
  them and the Live Execution row shows "Ns of Ms left".

Classification: **IMPLEMENTED / UNIT_TESTED**. Not live-verified against Neon.

## 3. Provider security and cost defects — fixed

From an independent audit of `connectors.py` / `socialcrawl.py` / `trend_radar.py`:

1. **Credential forwarding on redirect (security).** `_raw_fetch` re-sent
   `Authorization` / `X-Subscription-Token` on every redirect hop regardless of
   host. Now only same-host redirects keep credentials; a cross-host hop gets
   only generic headers. `IMPLEMENTED / UNIT_TESTED`.
2. **SocialCrawl results reused forever (correctness).** The idempotency key
   had no time component, so a daily brief on an unchanged topic never got fresh
   evidence and trend radar could never see a new signal for it. The key now
   carries a coarse time bucket (`SOCIALCRAWL_REUSE_TTL`, default 3600s), so a
   retry/park is free but a later run is fresh. `IMPLEMENTED / UNIT_TESTED`.
3. **Trend radar Stage A was an uncapped paid sweep (cost).** It fetched every
   active interest and only stopped when a research run had started. Now at most
   `MAX_STAGE_A_FETCHES = 3` paid fetches per scan, attributed to the channel
   (`channel_id` attached) and written to the usage ledger (`record_usage`).
   `IMPLEMENTED / UNIT_TESTED`.
4. **Daily ledger missed charged-but-failed responses (cost).** `_finish` only
   counted `status == "ok"`; now any `credits_used > 0` is counted, and when the
   provider omits usage the reserved amount is assumed charged (conservative).
   `IMPLEMENTED / UNIT_TESTED`.

Not fixed (reported, not hidden): Reddit token cache not invalidated on credential
rotation; SocialCrawl reserve/attach race; HTTP status swallowed so 401/429 look
like network errors; negative credential-cache conflating a lookup timeout with
"no key"; `research_sources_configured` ignores SocialCrawl/Brave. See §7.

## 4. Frontend stability defects — fixed

From an independent audit of the channel workspace:

1. Deep-research rows polled `GET /me/research-runs/{id}/events` every 2s with a
   **deep_research_runs** id, which 404s (that route only resolves
   `research_runs`). Timeline now renders only for `research_run` rows. Stops a
   request storm.
2. "Show older" failure replaced the loaded idea list with an error. Now a
   separate `moreError` beside the button; the list is kept.
3. Adding a reference replaced state with the non-archived list, hiding archived
   cards. Now reloads with `include_archived`.
4. Destructive channel/reference deletes had no confirmation. Added
   `window.confirm` guards (channel delete also warns it revokes the account).
5. Optimistic interest reorder had no rollback. Restores the snapshot on failure.
6. Removed a dead "AI suggestions" branch (the endpoint always returns
   `job_id: null`).

Classification: **IMPLEMENTED**; `tsc --noEmit` clean, production build clean.
Not browser-verified this session.

Still open from the same audit: no idle/cross-tab refetch on the channel page;
no retry affordance on section load errors; Production/Learning tabs render no
channel-scoped data.

## 5. Verification actually performed

| Gate | Result |
| --- | --- |
| `pytest tests/unit` | **574 passed, 2 skipped** (baseline 560; +11 this session, +3 from the concurrent session) |
| `tsc --noEmit` | 0 errors |
| `npm run build` | exit 0 |
| New tests | budget primitives + retry-does-not-reset + exhausted-run; redirect header strip; SocialCrawl reuse bucket; trend-radar fetch cap |

No migration was written or run (no schema change was needed). Nothing was run
against the owner Neon database. No provider live call was made.

## 6. Concurrent work — not overwritten, not committed

A second session is actively editing the same working tree. At the time of
writing it had uncommitted changes in `api/app/ai.py`, `remote_inference.py`,
`provider.py`, `admin.py`, `local/worker_client.py`, `studio.py` and their tests
(device-usage reporting: `complete_json` now returns `(result, usage)`), plus an
additive `is_local_base_url` helper in `config.py`. Its files are not mine and
were left untouched. `config.py` is shared (my budget settings + its helper).

Because the tree is shared and mid-flight, **this session made no commit**. A
commit now would either sweep up the other session's uncommitted work or split a
shared file. Recommend the two sessions reconcile before committing.

## 7. Remaining mandate work (not done)

Large, unstarted or partially started items include: research-backed per-channel
topic suggestions (the current `suggest_interests` only echoes the channel's own
pillars); strategy-evolution proposals and the first-ten-videos plan; live
instructions applied at the script stage (today only at ideation); the full
provider router with per-provider budget ledgers and honest lookup-failure
states; Reddit/Brave status and cache-invalidation fixes; trend-radar quiet hours
and daily budget ledger; PDF/visual re-verification; real browser journeys A–L on
the owner app; creative-quality human evaluation. The V4 acceptance checklist in
§95 of the mandate is **not** met.

## 8. How to verify this pass

```sh
.venv/bin/python -m pytest tests/unit -q
cd web && ./node_modules/.bin/tsc --noEmit && npm run build
```

Budget behaviour is exercised hermetically in
`tests/unit/test_agent_control.py` and `tests/unit/test_intelligence_research.py`
(`test_an_expired_budget_stops_the_run_and_reports_the_real_reason`,
`test_a_retry_does_not_reset_an_expired_deadline`).
