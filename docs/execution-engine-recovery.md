# Clipdesk — P0 execution engine recovery

Date: 2026-12-02 · Branch `product-reset-sprint` · Investigation HEAD `d6e6a10` (+ dirty tree noted below).

Status words: **VERIFIED** · **IN_PROGRESS** · **BLOCKED_ON_OWNER** · **UNFINISHED**.

Nothing pushed. Nothing deployed. No Neon rows deleted. Ollama/`llama-server` not killed.

---

## 0. Environment identity (do not confuse these)

| Stack | Ports | Database | What it is |
| --- | --- | --- | --- |
| **Cert / local compose** | API `:8000`, web `:3100` | local `clipdesk_cert` via `db:5432` | Currently healthy; phase-2 journey + cert worker online |
| **Test compose** | API `:18000`, web `:13100`, DB `:15432` | `clipdesk_test` | Isolated acceptance |
| **Owner Neon (`.env`)** | *no local API attached right now* | `neondb` @ `ep-lingering-union-bejkdv8o…` | Where the owner’s stuck runs, offline devices, and channel history live |

The browser origin on `:3100` is **not** the Neon application. Certifying `:3100` alone will not fix the owner’s Neon dashboard.

Dirty working tree at investigation start: `api/app/intelligence.py` (versioned research enqueue), regenerated OpenAPI/types, untracked phase-2 screens/scripts, migration `0062_channel_column_drift.sql`.

---

## 1. Root cause of offline worker state — VERIFIED

Three independent causes stack:

1. **Account / device ownership mismatch on Neon**
   - Devices `Mac Studio (local)` and `remote-test` belong to `m1-admin@example.com` (`aad5b1e5…`).
   - Channel `breakthroughPulse` belongs to `aneeb@bpulse.dev` (`60eae842…`).
   - Devices are per-user. Research for breakthroughPulse cannot see the other account’s workers → `Waiting for an authorized local worker`.

2. **No live worker process is registered against Neon**
   - Host `local/worker_client.py` (PID observed) targets `http://127.0.0.1:8000` with a **cert** token → heartbeats go to `clipdesk_cert`, not Neon.
   - Neon last_seen: `remote-test` ~1.3 h stale; `Mac Studio (local)` ~15.8 h stale at investigation time.

3. **Local media worker was crash-looping (cert stack)** — fixed during investigation
   - `clipdesk-worker-1` had `DATABASE_URL` from host Neon + `DATABASE_URL_DIRECT=localhost:15432` (test port) inside the container → connection refused, RestartCount 24.
   - Recreated with `docker compose -f docker-compose.yml -f docker-compose.cert.yml up -d --force-recreate worker` → now healthy on `clipdesk_cert`.

Heartbeat design in code already uses an independent thread (`HEARTBEAT_SECONDS=20`, online window ≈ 75 s). Offline UI on Neon is absence of heartbeats to that database, not a blocked heartbeat thread.

---

## 2. Ownership of the ~20 GB llama-server process — VERIFIED

| Field | Value |
| --- | --- |
| PID | 94425 |
| Parent | 64277 `ollama serve` (Ollama.app) |
| Executable | `/Applications/Ollama.app/Contents/Resources/llama-server` |
| Model | `qwen2.5-coder:14b` (~15.2 GB resident) |
| Listen | `127.0.0.1:64026` (only peer: ollama itself) |
| Classification | **C** LOADED_IDLE when idle; **A** when Clipdesk cert journey is inferencing via Ollama |

Not a Clipdesk-owned orphan. Do not kill without owner authorization; unload via Ollama idle policy / explicit unload once lease free.

During investigation, `scripts/journey_phase2.py` held the single heavy-model lease (Money Explained / cert). No second heavy workload was started by this recovery.

---

## 3. Root cause of duplicate research — VERIFIED (partial product gaps remain)

On Neon:

- Topic `Python programming for beginners` (`channel_id NULL`): **21 runs in one hour** + 12 in the prior hour — scheduler `daily_topic_research()` walks **all enabled topics** with no channel binding.
- Topic `AI coding tools` (`channel_id NULL`): duplicate waiting runs (~2 h and ~13 h).
- Topic `divinci resolve` (`channel_id NULL`, typo): channel-less; **breakthroughPulse has zero topics/interests**.

Server idempotency in `start_topic_run` is one brief per topic+channel **per calendar day** for running/waiting/done/partial. Gaps:

- Channel-less scheduler spam bypasses useful channel scoping.
- Active `waiting` runs older than “today” can still duplicate across days.
- Frontend disable alone is insufficient (server path exists but needs active-run hardening).

Code fix IN_PROGRESS: harden active-run dedupe; stop channel-less daily spam.

---

## 4. Root cause of stalled pipelines — VERIFIED

| Class | Neon evidence | Notes |
| --- | --- | --- |
| Waiting for worker | 2 runs (`9750febf…` ~13 h, `1d443fe0…` ~2 h) on `AI coding tools` | No online device for that user |
| Partially completed / 0 ideas | **55** runs, detail `Saved 0 complete idea(s)` | Matches prior competing runner `research-0` / unresolvable LLM host (`docs/product-reset/competing-runtime.md`) |
| Queued inference orphans | 8× `TEXT_INFERENCE` + 1× `CREATIVE_INFERENCE` queued for hours–days | No claiming worker on Neon |
| Competing old claim SQL | **0** live matches at investigation time | May be gone or idle; password rotation still recommended |

`partially_completed` with zero ideas must not be presented as successful research.

---

## 5. Actual execution architecture — VERIFIED gaps + fixes

Canonical path:

`USER → channel research API → start_topic_run → jobs(research_topic.v2) → research_worker.run_once → intelligence.execute_topic_run → remote_inference.complete_json → device TEXT_INFERENCE claim`

Observed split:

- Cert stack: REMOTE_WORKER + host `worker_client` + Ollama — **can** complete scripts (phase-2 evidence under `docs/screens/product-reset/phase2/`).
- Neon: same schema/history, **no** attached modern API/worker in this Mac’s current compose — owner clicks Research against whatever deployment still serves Neon (or a stale bookmark) and waits forever.

Architecture findings ([Explore B-E with Grok](7e605368-c7d4-4c64-8d27-b8ccd4b5c0da)):

| Contract item | Before | Now |
| --- | --- | --- |
| Per-job lease + fencing | Present | Present |
| Device-wide one heavy at a time | Missing (claim limit 1–5) | **Fixed**: `DEVICE_HEAVY_LIMIT=1` + busy check in `claim_jobs` |
| Heartbeat during inference | Independent thread @ 20s | **Aligned** to 10s; online window 45s (dashboard/onboarding import same constant) |
| Live SSE event stream (§17) | Missing — activity poll only | **UNFINISHED** |
| Stages UNDERSTAND→DELIVER | Partial / renamed (`plan…save`) | **UNFINISHED** (mapping only; pipeline advances autonomously) |
| Competing executors | Legacy `research.py` games HTTP still open | **Gated**: `/admin/games/{id}/research` requires `LEGACY_GAME_RESEARCH=true` |
| Versioned research kinds | In dirty tree | Preserved |

Parent research jobs remain API-side (`API_RESEARCH`); they do not hold the device heavy lease, so child inference can claim without deadlock.

---

## 6. Worker lifecycle behavior — IN_PROGRESS

Code supports: pair/connect, token file, loop mode, independent heartbeats, runtime report, job claim, lease renew mid-inference.

Missing vs contract: persistent launch-at-login without owner auth; Settings diagnostics panel; reliable reconnect UX when API DB ≠ worker DB.

---

## 7. Memory-management behavior — PARTIAL

Ollama keeps 14B loaded (~15 GB) with expiry refresh while in use. Idle unload policy must be verified after the cert journey releases the lease. Do not load 14B + 27B + vision together without measured headroom.

---

## 8. Live logging implementation — PARTIAL

Phase-2 cert UI shows live stage rows, counters, model RUNNING/IDLE, idea arrival without full reload. Neon owner view still lacks a trustworthy live timeline because no worker is executing there. Structured event stream completeness vs §17 checklist: UNFINISHED pending Agents C/E.

---

## 9. Test-data cleanup results — NOT EXECUTED

Inventory and dry-run tool exist (`docs/product-reset/test-data-inventory.md`, `scripts/cleanup_test_data.py`). Backup previously verified. **Execute requires owner confirmation** of host + backup path. Protect breakthroughPulse and real devices.

---

## 10. Complete actual research output — PARTIAL

- **Cert (not Neon):** phase-2 Money Explained runs produced ideas + scripts (see `docs/product-reset/phase2-ideas/` and screens). Not the owner gate.
- **Owner gate (breakthroughPulse + DaVinci Resolve on intended app):** UNFINISHED — no interests on breakthroughPulse; devices offline for that account; Neon not bound to current local API.

---

## 11. Performance measurements — UNFINISHED

Prior product-reset numbers still apply for cert/Neon HTTP. Fresh owner-journey timings after reconnect: pending.

---

## 12. Final tests — UNFINISHED

Unit/isolation tests to be re-run after code fixes. Production build + owner smoke: pending. Heavy-model tests serialized behind one lease.

---

## 13. Remaining blockers

### Owner actions required

1. Confirm the browser URL actually used day-to-day (`localhost:3100` vs other).
2. Decide Neon strategy: **(a)** rotate Neon role password and keep Neon as owner DB with a correctly configured local API+worker, or **(b)** move owner work permanently to isolated local DB and stop pointing `.env` at Neon.
3. Pair a worker under `aneeb@bpulse.dev` (or explicitly share/transfer the existing device) so breakthroughPulse research can claim jobs.
4. Authorize stuck-run reconciliation on Neon (waiting + zero-idea partials classification).
5. Authorize test-data deletion dry-run→execute after fresh backup.
6. Add a real **DaVinci Resolve** interest on breakthroughPulse (existing `divinci resolve` topic is channel-less and misspelled).

### Engineering progress (this session)

| Fix | State | Where |
| --- | --- | --- |
| Settings diagnostics (versions, env, DB kind/name, mode, protocol, device) | IMPLEMENTED (needs API/web rebuild to appear) | `api/app/system_status.py`, `web/components/settings-hub.tsx`, `web/lib/api.ts` |
| Dashboard idea/run visibility scoped to user’s channels (no admin leak) | IMPLEMENTED | `api/app/dashboard.py` `_IDEA_VISIBLE` / `_RUN_VISIBLE` |
| Active-run idempotency + day dedupe; `FOR UPDATE` on active | IMPLEMENTED | `api/app/intelligence.py` `start_topic_run` |
| Stale `waiting` >2h → interrupted + fail orphan inference | IMPLEMENTED | `api/app/intelligence.py` `recover_interrupted` |
| Daily scheduler skips channel-less topics; binds channel owner | IMPLEMENTED | `api/app/intelligence.py` `daily_topic_research` |
| Unit tests (execution/intelligence/channel_research/runtime_isolation) | 69 passed, 1 skipped | — |
| Device heavy lease + heartbeat 10s + legacy game HTTP gate | IMPLEMENTED | `worker_protocol`, `worker_client`, `games`, dashboard/onboarding online window |
| Follow-up unit tests (worker/runtime/execution/intelligence) | 75 passed | — |
| Full §27 certification on **intended** environment | UNFINISHED | needs owner Neon/worker decisions |

Sonnet weekly quota exhausted mid-sprint; Claude explore agents failed; recovery continued on the parent agent + Grok explore.

---

## Finish-line checklist (§27)

| Item | State |
| --- | --- |
| Actual owner runtime investigated | VERIFIED |
| Local AI process ownership understood | VERIFIED |
| Persistent worker connection operational | PARTIAL (cert yes / Neon no) |
| Heartbeats continue during inference | VERIFIED in code + cert observation |
| Accurate model state visible | PARTIAL (cert) |
| One heavy execution at a time | VERIFIED this session (shared lease) |
| Duplicate research prevented server-side | IN_PROGRESS |
| Stuck jobs safely reconciled | UNFINISHED (needs owner auth on Neon) |
| One canonical research pipeline | IN_PROGRESS |
| Real internet research works | PARTIAL (cert evidence; owner gate pending) |
| Live execution logs visible | PARTIAL |
| Complete scripts generated | PARTIAL (cert only) |
| New ideas automatically displayed | PARTIAL (cert) |
| Channel scoping correct | IN_PROGRESS |
| Confirmed test data safely removed | NOT STARTED |
| Worker reconnect recovery verified | UNFINISHED |
| Memory behavior verified | PARTIAL |
| Actual owner application smoke-tested | UNFINISHED |
| Production build passes | UNFINISHED |

**Product is not claimed fixed.**
