# Clipdesk — P0 execution engine recovery

Date: 2026-12-02 · Branch `product-reset-sprint`

Nothing pushed. Nothing deployed externally. Ollama not killed.

---

## Owner environment — VERIFIED

| Layer | State |
| --- | --- |
| App | `http://localhost:3100` → API `:8000` |
| Database | Neon `neondb` (`DEPLOYMENT_ID=owner-neon`) |
| Execution | `REMOTE_WORKER`, protocol 2 |
| Account | `aneeb@bpulse.dev` |
| Device | **This Mac** (`a94d6a31…`) paired, LaunchAgent `com.clipdesk.worker` running |
| Models | Existing Ollama models reused (`qwen2.5-coder:14b`); no new downloads |
| Channel | breakthroughPulse → DaVinci Resolve interest/topic |

Settings → Diagnostics should show the connected device online for this account.

---

## What was completed this session

1. **Paired This Mac under `aneeb@bpulse.dev`** via the product connect-code flow (wrong interim Admin pairing revoked; not transferred).
2. **Stopped obsolete Clipdesk `worker_client`** (prior `m1-admin` loop). Ollama left alone.
3. **Installed LaunchAgent** `~/Library/LaunchAgents/com.clipdesk.worker.plist` — RunAtLoad + KeepAlive, heartbeat 10s.
4. **Fixed claim SQL** (`IndeterminateDatatype` on fingerprint params) so heavy lease claims work on Neon.
5. **Reconciled orphans** — `scripts/reconcile_stuck_research.py --execute --confirm-database ep-lingering-union` failed 10 queued orphan inferences; released one running orphan holding the heavy lease. Partial zero-idea runs preserved.
6. **Ran breakthroughPulse → DaVinci Resolve research** to terminal state.

### Research result (run `a7d639dc-daee-425e-aa15-85fde08e79ad`)

| Field | Value |
| --- | --- |
| Status | **done** |
| Detail | Saved 1 idea(s), 1 with a complete script |
| Sources | YouTube × 20 (Hacker News not used) |
| Ideas | 1 (qualification limited after `INSUFFICIENT_EVIDENCE` lifecycle — not padded) |
| Script | Complete (~733 words) |
| Live events | Persisted timeline including model_loading / device_lease / model_running / script / pipeline_completed / lease_released |
| Heavy lease | Exclusive during inference; released at finish |
| Model after | `qwen2.5-coder:14b` resident → **LOADED_IDLE** (not RUNNING) |

---

## Follow-ups after Studio V2 kickoff (2026-12-02 evening)

- LaunchAgent + **This Mac** under `aneeb@bpulse.dev` remain online.
- Admin **My computer** dual-worker (wrong account) revoked; do not redeem Admin connect codes on this Mac.
- Legacy `research_topic` rows still appear on Neon from a **competing producer** (unstamped). Current API only enqueues `research_topic.v2`. Neon password rotation still recommended.
- Research-more run `d4841fd5…` was interrupted by API recreate; re-enqueued as `research_topic.v2` (`7a75781a…`) to resume behind the single API research worker.
- API image rebuilds recreate the container and can orphan `api-research-*` leases until heartbeat is stale (`RESEARCH_STALE_SECONDS`, default 600) or an operator fails/requeues them.
- Studio V2 plan: `docs/channel-intelligence-studio-v2-plan.md`. Pipeline Center: `GET /pipelines`, `/settings/pipelines`.

## Remaining optional owner actions

1. Confirm dashboard UI: This Mac Online, idea in feed, Recent work updated.
2. Neon password rotation when ready (`docs/product-reset/neon-credential-rotation.md`).
3. Test-data cleanup after fresh backup (still not executed).
4. Explicit auth before merge / push / external deploy.
5. Prefer Settings → Connect this computer while signed in as **aneeb@bpulse.dev** (never Admin / `dev:admin`).

**Owner research journey on the intended Neon application completed for DaVinci Resolve.** Qualification returned one complete researched idea with a full script rather than fabricating more.
