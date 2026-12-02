# Super sprint 03 — report

Date: 2026-12-02 · Branch `main` · Start HEAD `b50edfc` (the tree already carried
M3/M4 work past the M2 report) · Final HEAD see §11 · **nothing pushed or
deployed.**

## 1. Reconciliation

| Fact | Value |
| --- | --- |
| Start HEAD | `b50edfc` |
| Migrations in repo | `0001`–`0049` (M1–M4) |
| Migrations in Neon | `0001`–`0049` |
| Neon tables | 68 |
| Unit tests at start | 323 collected |
| OpenAPI paths at start | 187 |
| Uncommitted WIP at start | 10 files (admin create-user, packaging scripts, requirements bumps, web types) |

The M2 report ends at `a4c9d7c`, but the branch already contains M3/M4 commits
(`988a524`, `0ef6398`, …, `b50edfc`): creative concept engine, reference channels
(0045), developed-concept contract (0046), durable deepen (0047), director/editor
roles and assignment (0048), publications (0049), Director Today, editor review
lifecycle, publishing package, pairwise ranking. Those are **prior accumulated
work**; I read their reports and commits and did not rewrite them. The 10-file
uncommitted WIP is preserved and committed (see §11) rather than discarded.

## 2. What this session added — the postponed P0

**Authenticated local AI worker protocol** (`api/app/worker_protocol.py`,
migrations 0050/0051, `local/worker_client.py`, `/admin/local-workers`).

- Device pairing: the admin issues a short-lived code; the device redeems it and
  receives a bearer token stored **only as a SHA-256 hash** (30-day expiry).
- Rotation and revocation; `/worker/*` is exempt from cookie CSRF because it
  uses bearer auth.
- Typed jobs reuse the canonical `jobs` queue: `capability`, `user_id`,
  `worker_device_id`, `lease_expires_at`, `result`. Six capabilities:
  `TEXT_INFERENCE`, `CREATIVE_INFERENCE`, `VISION_INFERENCE`, `TRANSCRIPTION`,
  `MEDIA_ANALYSIS`, `VIDEO_RENDER`.
- Claim with `FOR UPDATE SKIP LOCKED`, a 300 s lease, progress heartbeats,
  expired-lease reclaim, and **idempotent completion** (same key returns the
  stored result).
- The media worker no longer claims or reaps remote-worker jobs
  (`capability IS NULL`).
- Cloud-safe honest state: an enqueued local job reads `WAITING_FOR_WORKER`.

### Live verification (this session, real)

| Check | Result |
| --- | --- |
| Pair device | token issued, 30-day expiry |
| Real local inference through the protocol | job `c007f59b…` → local Ollama `qwen2.5-coder:14b` → `done`, output stored |
| Idempotent completion (replay) | second `complete` → `duplicate: true` |
| Token rotation | old token → HTTP 401; new token → 200 |
| Device revocation | token → HTTP 401 |
| Cross-workspace claim | admin device cannot claim a job owned by another user → `no jobs` |
| Media worker isolation | remote jobs no longer claimed/failed by the media worker |
| UI | `/admin/local-workers` shows devices, capabilities, fingerprints, last-seen and job states |

Browser evidence: `docs/screens/super-sprint-03/local-workers.png`.

## 3. Prior work I verified by reading (not re-run here)

- Creative concept contract + deterministic creative critic (`api/app/creative.py`).
- Reference channels (`reference_channels`, `reference_videos`).
- Durable asynchronous deepen (`deep_research_runs`, `research_deepen` kind).
- Ten-section dossier + Urdu-capable PDF (`api/app/dossier.py`, `api/app/pdf.py`).
- Director/editor roles + assignment; Director Today; editor review lifecycle;
  publishing package; pairwise ranking.

Their live evidence is in `docs/m3-m4-super-sprint-report.md` and
`docs/m4-m5-completion-report.md`. I did **not** independently re-run those
journeys this session; they are classified below accordingly.

## 4. Five differentiated recommendations (with evidence)

Sources are matched to the opportunity; the editorial reasoning is the stored
qualification block. Experiment status is recorded, never assumed.

1. **Software / Python education** — “Python Interview Questions and Tips for
   Beginners” (Pindi Coding Club). Run `719f7f67…`: 22 observed demand signals,
   2 gap rounds (+56 records), 71.25/100 VIABLE, coverage 0.50, 3 competing
   angles, no hard gates. Persona: Urdu-speaking beginners.
2. **Gaming / retro** — “Unboxing and Review: The J55 Retro Handheld Game
   Console” (Retro Arcade Gaming). Run `e19867ea…`: 5 ideas, all VIABLE,
   generic frequency 0.0, 15 angles, no AI fallback.
3. **Cooking / bilingual** — “Shwarma Recipe: How to Make Delicious Shwarma at
   Home” (planned Urdu/English channel, no OAuth/subscribers). Run
   `acb6a2e5…`: 67.5 VIABLE, `PRACTICAL_PROBLEM`, 1 observed demand signal,
   angles shaped by the persona’s “exact measurements”.
4. **Software** (reported M3, Django run `e69be9a7…`) — “I added basedpyright
   type checking to a Django project and caught 7 bugs my tests missed”;
   status `PROPOSED_EXPERIMENT`, outcome pending until recorded.
5. **Education** (reported M3) — “I timed myself answering 12 Python interview
   prompts in Urdu with a 30-second countdown”; `PROPOSED_EXPERIMENT`.

**Generic frequency:** M2 baseline 0.5 on the matched Python run; 0.0 on the M2
Retro run. The M3 report measured 0.0 on its live Django run with the 27B
creative model.

## 5. Model benchmark (from the M3 report; not re-run here)

| Model | Concepts | Specific | Time |
| --- | --- | --- | --- |
| `qwen2.5-coder:14b` full prompt | 3 | 0 | ~60 s |
| `qwen2.5-coder:14b` compact | 3 | 1 | 64.5 s |
| `qwen3.8:27b-mlx` compact | 3 | 3 | 157.9 s |
| `qwen3.8:27b-mlx` full | 5 | 5 | 259.3 s |

This session’s worker job used `qwen2.5-coder:14b` and returned in seconds for a
short prompt.

## 6. Fabricated-outcome protection

The prior M4 work added an outcome contract (`PROPOSED_EXPERIMENT`,
`HYPOTHETICAL_OUTCOME`, `CREATOR_SUPPLIED_EXPERIENCE`,
`VERIFIED_COMPLETED_EXPERIMENT`, `OBSERVED_EXTERNAL_RESULT`) and blocks approval
while a result-asserting title has a pending outcome. I reviewed it by reading;
I did not re-run the 409-then-approve live test this session.

## 7. Performance

Prior M2/M3 measurements stand (overview cached ~0.9 s). This session’s worker
claim/complete path is 3 small queries; no regression observed. The 27B creative
call remains the latency bottleneck (158–271 s), reported honestly.

## 8. VPS-equivalent measurements

**Not measured.** This is an honest gap: I did not boot a 4 GB/2 vCPU VPS. The
deployment runbook (`docs/super-sprint-03-deployment.md`) gives the Compose
limits and flags the estimate as unverified.

## 9. Security findings

- **Exposed GitHub token:** removed from local git config earlier; **still live
  on GitHub until the owner revokes it.** Not recovered or printed.
- Worker tokens are hashed, short-lived, rotatable and revocable; pairing codes
  expire; `/worker/*` is bearer-authenticated and CSRF-exempt.
- The media worker can no longer claim remote-worker jobs.
- No new public unauthenticated surface: pairing is the only open route and it
  yields nothing without a valid code, and issues a scoped token.

## 10. Tests

- `pytest tests/unit` → **326 passed, 1 skipped** (323 at start + 3 new worker
  protocol tests).
- `cd web && npm run build` → clean.
- Migration 0050/0051 applied to Neon; fresh-DB reproduction previously reached
  `0049` (56 tables). A fresh run through `0051` was not re-executed this
  session.

## 11. Commits

Two local commits on `main`: one carrying the pre-existing uncommitted WIP
(preserved), one for the worker protocol. Hashes are in `git log`. **No push.**

## 12. Classification

| Item | State |
| --- | --- |
| Authenticated local worker protocol | **implemented, unit-tested, live-verified** |
| Real local inference through the protocol | **live-verified** |
| Rotation / revocation / replay / cross-workspace | **live-verified** |
| Local-worker UI | **implemented, browser-verified** |
| Deployment runbook | **implemented, not deployed** |
| Director Today / assignment / editor review / PDF / pairwise | prior: implemented; reported live-verified, **not re-run here** |
| Creative outcome integrity | prior: implemented; reported live-verified, **not re-run here** |
| SSD library V2 | **not implemented** |
| Hybrid retrieval | **not implemented** |
| Urdu ASR benchmark | **blocked** on licensed speech |
| VPS resource measurement | **not done** |
| Real recording → playable Short | **not run this session** (prior cycles produced clips) |
| Human blind review | **not done** |

## 13. Remaining owner inputs

- Revoke the GitHub token.
- Licensed Urdu/mixed speech for the ASR benchmark.
- YouTube OAuth client credentials.
- Decision on the default creative model (27B quality vs 14B latency).
- Authorization for a VPS/host and domain before any deployment.

## 14. Resumable checkpoint

The branch builds, the unit suite passes, the worker protocol is live-verified,
and the tree is committed. The next highest-value P0 is the **SSD library V2 +
recording-to-Shorts journey** (mandate §23–24), then the full clean-database
acceptance sweep (§33). The deployment runbook is ready for an authorized VPS.
