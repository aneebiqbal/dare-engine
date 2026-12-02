# Creator OS V4 — audit remediation report

Date: 2026-12-03 · Starting HEAD `6acd93a` → `e8183eb` → `d7271a6` → `59be14e`
→ `f13a660` → `ff582b1` on `main`. Nothing pushed or deployed.

This is a bounded pass against the 60-hour audit remediation mandate. It is
**not** complete. Items are classified per §23; nothing is inflated.

---

## 1. Concurrent implementation reconciled (§4)

A second session changed `remote_inference.complete_json` to return
`(result, usage)` and threaded device-reported token/latency usage into
`ai_usage` (`api/app/ai.py`, `provider.py`, `admin.py`, `remote_inference.py`,
`local/worker_client.py`, `studio.py`).

- Audited every caller: `remote_inference.complete_json` has exactly one caller
  (`ai.py:139`), and it already unpacks `(result, device_usage)`. The contract
  is consistent; no incompatible caller was found.
- `ai.py` records `prompt_tokens` / `completion_tokens` / `latency_ms` from the
  device when reported, and preserves the `fallback` / `error` behaviour.
- Those files are uncommitted and were left untouched.

Classification: **IMPLEMENTED** (by the concurrent session) / **UNIT_TESTED**
(combined suite 578 passed, 2 skipped).

## 2. Critical defects resolved in this pass

### 2.1 SocialCrawl reservation race (§9, P0)
`IMPLEMENTED / UNIT_TESTED`.
- The daily-budget check and the reservation are now one `pg_advisory_xact_lock`
  transaction, so two concurrent identical requests cannot both pass the budget.
- A reusable duplicate is looked up before spending budget headroom, so an
  exhausted day never blocks an already-paid result.
- `_finish` is idempotent (only a row still in flight is finalized and counted),
  so a concurrent duplicate cannot double-count its charge.
- Tests: `test_socialcrawl.py` (10 tests) cover the lock, the in-lock budget
  check, duplicate reuse, insert, and count-once.

Known limit: the daily table has no "reserved" column, so two concurrent *new*
requests for the same query can both reserve before either finishes; the
provider idempotency key plus the idempotent finish bound the charge. A
`socialcrawl_daily.credits_reserved` column is the clean upgrade.

### 2.2 Reddit OAuth token survived credential rotation (§10/§11)
`IMPLEMENTED / UNIT_TESTED`. The token cache is keyed by a hash of
`client_id:secret`; saving/removing a reddit/brave/socialcrawl key clears the
source-plan cache and the token. Tests in `test_reddit_brave_connectors.py`.

### 2.3 Carried from the prior V4 session (`e8183eb`)
`IMPLEMENTED / UNIT_TESTED`: per-mode hard execution budget (300s standard)
with truthful `budget_exhausted`; cross-host redirect credential stripping;
time-bucketed SocialCrawl reuse; capped/attributed trend-radar Stage A; daily
ledger counts charged-but-failed calls.

### 2.4 Backend audit P0 security/correctness (`ff582b1`)
`IMPLEMENTED / UNIT_TESTED`.
- Chunked-upload path traversal / storage-key escape contained (32-hex token +
  resolve-under-root).
- Ownerless ideas are admin-only; assignees can open their assigned idea.
- `production-review` approve enforces the same approval/recording gates as
  `patch_idea`; `record_publication` requires a currently approved version,
  stores it, and advances a ready project to `published`.
- SSD bridge filename containment + bridge token.
- `save_profile` serializes jsonb; `projects.delete` no longer lies; N+1 in
  `/admin/projects`; non-UUID ids are 422, not 500.

Still open from the same audit: unvalidated `video_ideas.recording_id`
(no FK/ownership), duplicate projects for one recording, clip render idempotency
key omits `template_id`, render failures never set `failed`, `run_project`
claims the globally oldest queued project, queue_position is cross-tenant, and
the canonical-lifecycle / idea→project version binding.

## 3. Not done (mandate §23 checklist is not met)

- **True deadline propagation (§5/§6).** The parent budget is enforced at stage
  boundaries and persisted, and retrieval is now bounded by the remaining run
  budget (`collect_evidence(deadline=...)`). Still outstanding: the remaining
  budget is not yet passed into every model/Ollama call, remote-inference wait,
  polling and persistence path, and the deadline regression suite only covers
  the stage-boundary and retrieval primitives.
- **Provider HTTP status (§10/§11).** 401/403/429 are still swallowed as
  "no response"; unauthorized vs rate-limited vs network is not distinguished.
  The negative credential cache still conflates a lookup timeout with a missing
  key.
- **Real research-backed topic suggestions (§13).** `suggest_interests` still
  echoes the channel's own pillars.
- **Creative quality (§14/§15).** No new candidate tournament or script-quality
  work; no human evaluation.
- **Trend radar budgets (§16).** Daily provider/inference budgets, quiet hours
  and global/channel pause are not implemented; automation stays off by
  default.
- **Live agent control (§17).** Instructions are still applied at the ideation
  checkpoint only, not at every relevant stage.
- **Provider router (§12).** No per-provider selection by quality/freshness/
  remaining budget; Tavily/Exa/Firecrawl are not integrated.
- **Live owner certification (§20/§21).** No run against owner-neon /
  breakthroughPulse / this Mac; no browser journeys.

## 4. Verification

| Gate | Result |
| --- | --- |
| `pytest tests/unit` (combined tree) | 583 passed, 2 skipped |
| `e8183eb` isolated worktree | 570 passed, 2 skipped |
| `794a3b5` isolated worktree | 574 passed, 2 skipped |
| `tsc --noEmit` | 0 errors |
| `npm run build` | exit 0 |

## 5. Owner-dependent blockers

Real recording media, the paired Mac worker, provider credentials/allowances,
and human creative judgement. No live provider call was made and the owner
Neon database was not modified.
