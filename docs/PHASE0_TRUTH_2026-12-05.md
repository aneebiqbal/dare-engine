# Phase 0 — Repository and production truth

Date: 2026-12-05. Branch: `main` @ `4bf90e3` (plus Phase 1 work in this session).
Method: parallel code audits, live production SSH, local runtime inspection,
digest comparison. Evidence over claims.

## Repository

| Fact | Value |
| --- | --- |
| Branch | `main` tracking `origin/main`, clean working tree at audit start |
| HEAD | `4bf90e3` — empty-sources keyless fallback test |
| Remotes | `origin` → `aneebiqbal/dare-engine`; `fork` → `fizza04/dare-engine` |
| Migrations | Through `0095_channel_directions.sql` |
| Skills | 33+ registered under `skills/` with real code targets |
| Unit suite (prior session) | 1457 passed / 2 skipped / 4 failed on scratch DB |

**Security:** The local `origin` remote previously embedded a GitHub PAT. It was
removed from the URL this session. **Rotate that token** — it appeared in shell
output and may be compromised.

## Production (verified SSH 2026-12-05)

| Fact | Value |
| --- | --- |
| Host | `vps3837992.trouble-free.net` (`deploy@162.35.45.37`) |
| Shape | PM2: `clipdesk-api`, `clipdesk-web`, `relay`, `clipdesk-watchdog` — all **online** |
| Health | `/healthz` ok, `/healthz/ready` ready, web `/api/health` ok |
| Version | `GET /healthz/version` → digest `5c3102ab…`, migration `0095`, 196 source files |
| Git on host | Reports `1d925404` (rsync deploys; git SHA can lag file content) |

### Digest match (prod ↔ local)

Matching: `invention.py`, `assistant.py`, `directions.py`, `research_gateway.py`,
`reconcile.py`, `research_worker.py`, `intelligence.py`, `watchdog.py`,
`build_info.py`, `skills/registry.json`.

Diverging: `local/worker_client.py` (local has newer warm-up / telemetry fixes;
Mac worker runs locally, so this is the worker machine's concern).

**Conclusion:** Critical 2026-12-05 recovery code is already on the VPS via
rsync even though the host git pointer is older. Remaining gap is mainly web UI
rebuild / any files changed after the last rsync (directions UI, settings
gateway panel, etc. — verify with `scripts/source_digest.py --compare`).

## Local Mac runtime

| Fact | Value |
| --- | --- |
| Ollama | Running; models include `qwen3:4b`, `qwen3.8:27b-mlx`, vision/coder variants |
| `worker_client.py` | **Not running** at audit time — paired device must be started for inference |
| Hardware target | Apple Silicon (M3 Max 36 GB class per mandate) |

## Historical defect status (verified in code + docs)

| Issue | Status |
| --- | --- |
| Indefinite waits / park-as-done | **Mitigated** — park keeps job queued; stale waiting sweeps; MAX_PARKS |
| 38–44 jobs ahead / FIFO starvation | **Mitigated** — research concurrency 4, priority + fairness |
| Parks counted as attempts (max 44) | **Fixed** — park decrements attempts; historical rows remain |
| Zero model calls / zero evidence | **Fixed** — keyless lanes + fallback (`d84a917`) |
| Orphaned children under terminal parents | **Fixed** — reconcile + watchdog; prior inventory 0 actionable |
| Worker version mismatch | **Mitigated** — deployment stamp + HTTP 426 min client version |
| Unfenced research runner | **Fixed** — attempt_id fencing |
| Lab / competitor secondary workers | **Repaired this session** — attempt_id + deployment-scoped claim |
| Synthetic progress % bars | **Repaired this session** — Activity/Today show stage labels only |
| Production vs local version drift | **Mostly closed** for API recovery files; confirm full web digest |

## Capability map vs mandate

| Area | Truth |
| --- | --- |
| Channel intelligence + strategy approval | Implemented (versions, proposals, directions) |
| Adaptive onboarding | Two layers; **not** yet audit-evidence-fed |
| Six research directions | Implemented end-to-end |
| Free-first research gateway + SearXNG | Implemented; SearXNG optional when `SEARXNG_URL` set |
| Topic research → ideas → scripts → PDF | Implemented; **hard cap 4 scripts/run** |
| Daily pipeline 3–5 ideas across topics | Implemented |
| Durable jobs + reconcile + watchdog | Implemented |
| Memory-pressure admission control | Telemetry only — **not** yet scheduling policy |
| YouTube OAuth analytics | Unproven (no Google OAuth credentials) |
| Multi-persona per channel | Missing |
| Learning → strategy re-evaluation | Missing |
| 5–6 scripts in 10–15 min on 27B | **Not met** by measured latency (~3.4 min first idea, ~8.5 min first script) |

## Parallel audit agents

- Orchestration: agent `774e3c7f-edc3-4ae7-a969-77132c8daed4`
- Channel intelligence: agent `7a488182-bb61-48f9-9aab-13dcb3db88ee`
- Research providers: agent `28175d57-f17b-4449-936f-1040c1ff7c4d`
- Frontend: agent `8951c8c8-99d0-4073-8592-0950fe792e32`
- Creative + inference: agent `0ab21069-1453-421f-84e0-0b35ca06240d`

## Phase 1 started this session

1. Lab worker `attempt_id` fencing + poison refusal
2. Competitor intel deployment-scoped claim + fencing
3. Reconcile stale requeue excludes `API_RESEARCH` (owns reaper)
4. Honest stage labels in Activity rail and Today (no fake %)
5. Origin remote credential scrub

## Blockers for full certification

1. Start local `worker_client` against production for Journeys A–J
2. Rotate exposed GitHub PAT
3. Redeploy/rebuild web if digest comparison shows UI lag
4. Brave key and/or SearXNG for free-first web coverage
5. Faster creative model or smaller pools to approach 15-minute full-package target
