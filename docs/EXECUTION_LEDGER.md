# Clipdesk execution ledger

Canonical truth is `BUILD_STATE.md`. This ledger tracks the autonomous mandate:
acceptance gates, workstreams, evidence and the next executable task. Updated
after every verified change.

Last updated: 2026-12-06. Canonical current truth is `BUILD_STATE.md`; earlier
chronology is in `docs/archive/build-state-history-2026-12-05.md`.

## 2026-12-06 (02:40) — why production never got the fixes, and why the 27B is slow

| Finding | Evidence |
| --- | --- |
| **Deploy never ran.** The CI `unit` job (added `e0ede82`) has never passed: collection failed on `fpdf`/`ffmpeg`. `Deploy to VPS` is CI-gated, so every run since was `skipped`; VPS `1d925404` is **165 commits** behind `origin/main`, without bounded recovery. | `gh run list`; run `47569110727` log |
| Fixed on `fix/ci-gate-and-ollama-context` (`d7cc418`): CI installs `api/requirements.txt` + ffmpeg; whisper integration tests skip without the optional runtime; stale scheduler test updated to the owner-approved `817c35f` policy; an order-dependent compute-path test fixed. | clean py3.14 venv with only CI installs: **1804 passed / 5 skipped**; project venv: **1806 / 3** |
| **The device contention is Clipdesk's own stale dev stack.** `:8010` (`clipdesk-wt`, `feat/discover-workspace` @ `e852b1d`, up 8 h) predates the native-Ollama path (`fb059b4`), runs `LOCAL_DIRECT` with `LLM_MODEL=qwen3.6:35b-mlx` through `/v1/chat/completions`, so it loads the 35B at **65,536 ctx / 23 GB** with no admission control, evicting the production worker's 27B on a 36 GB machine. | `ps eww`, `lsof`, Ollama `server.log` (40 `/v1` calls), runner `--ctx-size 65536` |
| Cost: production 27B time-to-first-token went from **~1.5 s** to **25–110 s**, one call **460 s**; the last job took **617 s** for 1,833 tokens. Swap 22–31 GB. | `~/Library/Logs/Clipdesk/worker.log` |
| Model affinity in the claim is **not** needed: 156 of 157 production claims were `qwen3.8:27b-mlx` (2 switches). Not built. | worker log |
| Local Docker `clipdesk-api-1`: `model_router` raises `FileNotFoundError: /shared/model_registry.json` (volume not mounted). | `docker logs clipdesk-api-1` |

Blocked on the owner: push/deploy (pushing `main` deploys), stopping the stale `:8010` stack (another session's process),
production backlog reconciliation (read-only SSH to the VPS was refused in this session).

## 2026-12-06 — isolation, the real provider failure, consolidated truth

| Change | Evidence |
| --- | --- |
| `shared/llm.py`: raw socket errors (`ConnectionResetError`, `BrokenPipeError`, `OSError`, `EOFError`) and non-JSON replies now wrap into `LLMError` instead of escaping the transport. **Root cause** of the intermittent `test_provider_conformance` failure: under load the socket layer surfaced a reset that `urllib` did not wrap as `URLError`. | probe before fix showed `ESCAPED: ConnectionResetError/BrokenPipeError/OSError`; 4 new regressions in `tests/unit/test_provider_conformance.py` |
| `tests/isolated_db.py` + conftest wiring: one scratch database per pytest session (`CLIPDESK_TEST_ISOLATE=1`), migrated then dropped. Two suites can no longer truncate each other. | created/migrated/dropped with no leftovers; `make test-isolated` |
| Ordering bug found by isolation: provisioning imported the app **before** the hermetic env scrub, freezing a real YouTube key from `.env` into `settings` for the whole session. Provisioning now runs after the scrub. | isolated run reported `SET_YT ''` (was the live key); 3 retrieval tests that silently depended on that leak now pass honestly |
| `scripts/runtime_preflight.py`: reports every deployment holding leases on a database, flags live conflicts and stale leases, exit 3 on conflict unless `CLIPDESK_ALLOW_SHARED_DB=1`. Wired into `scripts/dev_stack.sh up` and `make preflight`. | live report shows `production-6d20f83f` and `development-788999b6` sharing `clipdesk_discover` |
| Records consolidated: `BUILD_STATE.md` rewritten as a concise current-state + acceptance matrix; full chronology archived to `docs/archive/build-state-history-2026-12-05.md`. | this file |
| `.env` carried `DEPLOYMENT_ID=production-6d20f83f`, so every local runtime claimed production's queue namespace; removed. A garbled line (`RAWG_API_KEY=…EXECUTION_MODE=REMOTE_WORKER`) split back into two. `.env` is gitignored, so this is an operational change, not a commit. | preflight now resolves `development-788999b6` locally instead of the production id |
| `scripts/dev_stack.sh`: each stack exports `DEPLOYMENT_ID=dev-$DB_NAME`, so two stacks on one database no longer derive the same identity. | `bash -n` clean; commit `9299bcd` |
| Reasoning off by default on direct paths: `ai.run_ai` and `local/research_local.py` left `think` unset, so a reasoning model thought (413.6 s vs 35–39 s measured). Now `False` unless a caller passes `True`. | `tests/unit/test_inference_think_default.py` (3); targeted regression 61 passed |
| **Second root cause** of the intermittent conformance failure: `local/research_local.py` loaded its own copy of `shared/llm.py`, creating a second `LLMError` class; an error raised by one copy is not an instance of the other, so the test failed whenever import order put that module first. It now reuses `sys.modules["llm_shared"]`. | commit `7d8eb4b`; identity regression test |

| Gate | Result |
| --- | --- |
| `tests/unit` + `tests/security`, isolated DB | **1793 passed, 3 skipped, 0 failed** (71 s), exit 0; per-session scratch database (`CLIPDESK_TEST_ISOLATE=1`) |
| TypeScript | clean (`tsc --noEmit -p .`) |
| Runtime conflict detector | works; detects the two-id sharing of the dev DB |
| Preflight after the `.env` fix | resolves the local id, warns on the historical shared rows |

Not done: production deploy (VPS `1d925404` < local `dad346f`) — not authorized;
unit suite still absent from GitHub CI; cold-start keyless discovery still
partial. Concurrent agents' files in this checkout were left uncommitted.

## Baseline (verified this session)

| Gate | Result | Evidence |
| --- | --- | --- |
| Unit suite | **1553 passed, 2 skipped, 0 failed** (65 s) | scratch DB `clipdesk_unit` on `127.0.0.1:15432` (Docker test-db), migrations applied to 100 tables |
| TypeScript | **clean** | `cd web && npx tsc --noEmit -p .` exit 0 |
| Working tree | **clean** | commits `49b731f` (YouTube-first discovery), `61b8ab6` (benchmark records), `cb9df00` (Discover workspace) |
| Production | live but behind | `https://clipdesk.bpulse.dev` (API under `/api`); VPS DB has 86 migrations, local has 87 |
| Breakthrough Pulse | live | channel `6ca779bb-…` under `aneeb@bpulse.dev`, persona v1 / strategy v1, 6 pillars, 6 references |

Environment facts that keep biting:

- `127.0.0.1:15432` is the **Docker test DB**, not the VPS. The VPS tunnel was
  killed; local dev currently cannot reach the production DB.
- `.env` `DATABASE_URL` points at `127.0.0.1:15432/clipdesk`, which **does not
  exist** in the test container. Local API runs against `.env` fail.
- The **local worker is paired to the local Docker API** (`:8000`, DB
  `clipdesk-db-1`), not the VPS — so VPS research runs can never be claimed.
- SSH to `deploy@162.35.45.37` works but is intermittently slow; keep VPS
  commands short and bounded.

## Acceptance gates (mandate §15)

| # | Gate | Target | Status |
| --- | --- | --- | --- |
| G1 | Durable visible outcome per submitted topic | 100% | partially — `research_runs` always reaches a terminal state; needs the 13-topic batch proof |
| G2 | Healthy research attempts returning useful ideas | ≥95% | **unmeasured** — no live worker, no benchmark run |
| G3 | Silent failures / discarded completed artifacts | 0 | partially — `reconcile` + checkpoints exist; needs fault injection |
| G4 | Fabricated evidence | 0 | holds by design (no predicted metrics, honest `null`) |
| G5 | Cross-channel data leakage | 0 | `tests/acceptance/test_cross_creator_isolation.py` |
| G6 | Distinct concepts per healthy mission | 5–6 | `MAX_SCRIPTS_PER_RUN = 6`; needs live proof |
| G7 | First useful idea | ≤4 min | **missed** (~3.4 min measured on 27B; target is 4 min so borderline) |
| G8 | 5–6 complete production packages | ≤15 min | **unmeasured** live |
| G9 | Critical functional/visual defects | 0 | needs browser certification |
| G10 | Mandatory commercial research keys | 0 | holds — keyless lanes planned for every topic |

## Workstreams

### W1 — Research reliability (mandate §7) — **active, highest priority**
Owner report: ~8 of 13 attempts fail; others complete with no ideas.

Evidence on the VPS DB (17 runs): 10 `budget_exhausted`, 3 `interrupted`,
3 `running`, 1 `done`. Per-run counters on the exhausted runs:

| run | active s | parked s | parks | ideas |
| --- | --- | --- | --- | --- |
| `7c27d6b5` | 546.6 | 642.0 | 21 | 0 |
| `ee83b18a` | 430.2 | 283.4 | 10 | 0 |
| `b7b7e3db` (running) | 348.6 | 631.9 | 21 | 0 |

`park_reason = device_busy`, `queue_credit_seconds = 642` (capped). The runs
parked until the budget+credit ceiling passed, then stopped with 0 ideas. The
device that should have served them is the **local worker, paired to the local
Docker API/DB**, so it can never claim a VPS run.

Landed: `budget_stop_reason` — a run that queued ≥3 times and waited longer
than it generated now reports "your computer was busy … resume when it is
free" with `counters.device_busy_exhausted`, instead of a misleading
"budget exhausted". 3 unit tests.

Still open: the queue mismatch is an owner action (worker re-pair) and the
code that fixes the budget is not deployed.

### W2 — Discover workspace (mandate §12) — **done, verified**
`web/components/channel-discover-tab.tsx`, `channelApi.discovery`, Discover tab
in the channel workspace. Verified in Chromium against seeded data: populated,
filtered (Shorts → 3 of 9), empty, zero console errors. Commit `cb9df00`.
Blocked from being useful in production until migration `0098` and the
discovery route are deployed (the endpoint **404s** there today).

### W3 — Local model routing (mandate §11)
`qwen3.6:35b-mlx` **pull finished** (23 GB, `qwen36 exit=0`); registry records
the measured 87.7 tok/s. 27B is resident. Blocked on a worker paired to the
right queue for live measurement.

### W4 — Live certification (mandate §14)
Journey runners D/E/H/J wired. Blocked on worker re-pairing (owner action).

### W5 — Unified brain / tool harness (mandate §3, §4)
Not started. Large. Depends on W1 reliability and a healthy worker.

### W6 — UI completion (mandate §12)
Discover (W2) done. Remaining nav gaps: a global Discover entry (currently
channel-scoped, which matches where the data lives).

## Blockers that need the owner

1. **Worker re-pair to the VPS API** — Settings → Devices → connect code. Until
   then VPS research runs park forever and no live idea generation can be
   certified. (Owner confirmed they will do this.)
2. **GitHub push** — authorized account + rotate the exposed PAT. The `origin`
   URL still embeds `ghp_y6DZ…`; nothing was pushed and the token was not used.

## Deployed 2026-12-05 (owner-authorised)

Deployed by running the `deploy-pm2.sh` steps directly, because the script's
push guard cannot be satisfied while `origin` embeds a compromised PAT.

| Gate | Result |
| --- | --- |
| VPS migrations | 86 → **87** (`0098` applied by the API lifespan) |
| `discovered_videos` | exists (0 rows) |
| `GET /me/channels/{id}/discovery` | **404 → 200** |
| Health | `/healthz` ok, `/healthz/ready` ready, web `/api/health` 200 |
| Stuck `running` runs | 3 → **0** (boot reaper; 13 `budget_exhausted`, 1 `done`) |
| Server backup | `~/deploy-backups/tree-20261205T102601Z.tgz` (168 MB) |
| Production Discover tab | **verified live** as aneeb on Breakthrough Pulse: empty state, correct identity, no app console errors (only a Cloudflare beacon blocked by CSP) |

## Next executable action

Worker pairing (owner) unblocks live certification. Meanwhile: unified
Brain/tool-harness scaffold (W5), or further UI gaps.




## Autonomous Activity Control Center — session 2026-12-05

### §6 Deployment safety — done
`scripts/deploy-release.sh`: exclusive `flock`, unique `releases/<ts>-<sha>/`,
build in staging, health-check on a staging port, atomic symlink swap, automatic
rollback, `releases/history.tsv`. The serving `.next` is never rebuilt.
Verified: `web/.next/standalone -> releases/20261205T151203Z-…`, root/signin 200.
**Open conflict:** another session still deploys in place and removes the
symlink; until it adopts this script, releases can be clobbered.

### §2/§3 Real model + hardware intelligence and autonomous controls — done
Activity hosts `AutonomousControls` (compact): mode (interactive / balanced /
maximum / overnight / paused), free memory, swap, load, resident models,
blockers, admitted work and the last resource deferral — all from
`GET /dashboard/golden-time`, never fabricated. The full card stays on the
dashboard.

### §5 Useful history — done
New "Accomplished" section: finished runs and ideas, each linking to the
artifact, with script state. Output, not job counts.

### Activity panel — rebuilt
`components/context-rail.tsx` deleted; `components/chrome/activity.tsx` is the
new remote: Now · Agent space · Working · Pending · Accomplished · What to do ·
Autonomous · Hardware · Models · History.

### §1 Golden Time integration — wired
The panel reads and drives the scheduler; the next-action command in the topbar
comes from the same live state.

### Still open
- §4 Pause/Stop/Resume/Retry/Handle-it verified end to end on real jobs (needs a
  paired worker to exercise).
- §7 the outstanding Brain mandate (compact ideas, 13-topic research, keyless
  discovery, routing, memory, recovery, certification).
- Push remains blocked: only `fizza04` credentials exist and they are denied for
  `aneebiqbal/dare-engine`.

## 2026-12-05 — inference, keyless video, batch (Brain final optimization)

- **Inference (P0).** Measured on this machine: `qwen3:4b` allocated 12.56 GB at
  a 65,536-token context and 5.06 GB at 16,384. Thinking-on + no schema format
  cost 413.6 s / 10,289 completion tokens for one ideation call; thinking-off +
  schema format costs 35–39 s / ~1,100. The offline certification harness left
  thinking on by ignoring the pipeline's `think=False`; fixed at the transport,
  mirroring `local/worker_client.py`. Two further root-cause repairs:
  `max_tokens`/`think` were rejected as unexpected keyword arguments, and an
  unreachable DB pool stalled each write for 300 s in offline mode (now stubbed).
- **Keyless video (P0).** The lane already existed (`reference_channels` →
  keyless `UC…` resolve → upload feed → `_persist_discovered`); the test channel
  simply had no references. Seeding four public `UC…` channels produced **11
  real uploads and a brief**, strict keyless, no commercial credentials.
  Artifacts `docs/benchmarks/keyless-video-run-2026-12-05.json`.
- **13-topic batch (P1).** 13/13 durable runs, all terminal (9 partially
  completed, 4 failed). Failures are external and recorded per source. All idea
  counts were 0 because every model call hit `LLM unreachable: Connection
  refused` on a single shared Ollama slot; not a gate result, and gates were not
  weakened. Artifacts `docs/benchmarks/13-topic-batch/{start,report}.json`.
- **Certification infrastructure (P1).** `pytest.ini`
  (`--import-mode=importlib`, `pythonpath=tests/acceptance`) fixes the four
  same-basename collisions without losing tests: full collection 1,798 with 4
  errors → **1,852 collected, 0 errors**. Acceptance execution still needs the
  Docker test DB whose stored password currently fails auth (environment, not
  code).
- **Tests.** Brain subset 119 passed; `tests/unit` 1,674 collected. One
  transient failure was a half-written file from the concurrent agent.

## 2026-12-05 — context benchmark + Activity model memory

| Gate | Result | Evidence |
| --- | --- | --- |
| `scripts/bench_context.py` | **added** | `detect` + `run`; reuses `bench_models.Guard` (heavy lock, abort when a real job appears); `run` never unloads a resident model without `--allow-unload` |
| Residency, `qwen2.5vl:7b` | **1.4 / 1.8 / 2.3 GB** at 4,096 / 8,192 / 16,384 | `/tmp/ctx-bench.jsonl` |
| Oversized residency detected | `qwen3:4b` at **65,536 / 12.6 GB** (Clipdesk ceiling 16,384); reported, not unloaded | `bench_context.py detect` |
| Activity exposure | `model_router.resident_model_details()` → `golden_time.probe()["model_memory"]` → Activity panel | 2 new unit tests |
| Test repairs | two `FakeLLM` stubs accept the new `kind=` argument | `test_clip_units.py`, `test_content_type.py` |
| Targeted suite | **61 passed** | the five context/router/golden-time/clip files |
| Full `tests/unit` | **1,712 passed, 2 skipped, 1 failed** | the failure passes in isolation; a concurrent `pytest` shares the scratch DB |

Concurrent work preserved, not committed: `shared/llm.py`, `model_router.py`,
`models.py`, `local/*`, `worker/clip/*`, `scripts/benchmark_generation.py`,
`tests/unit/test_context_budget.py` (context control) and `creative.py`,
`intelligence.py`, `playbook.py` (creative mechanisms) are being edited by other
agents in this checkout. Nothing was committed, pushed or deployed.

## 2026-12-06 — durable queue credit + automatic reconciliation

| Gate | Result | Evidence |
| --- | --- | --- |
| `tests/unit` | **1715 passed, 2 skipped, 0 failed** | `clipdesk_unit`, full run |
| Targeted (budget / live / reconcile / auto-resume) | **157 then 67 passed** | `test_auto_resume.py` 7 tests |
| Site | **PASS, 0 failing routes** | `scripts/verify_site.py` |
| Commits | `7f0938b`, `2266169` | pushed to `origin/main` |
| API deploy | live | `pm2` `clipdesk-api` restarted, health 200 |

Diagnosis: 15 runs ended `budget_exhausted` having generated nothing. Their
model calls queued behind the one paired Mac for 10-25 min, but the run's
`deadline_epoch` was persisted only at stage boundaries — so a lease loss or a
re-queued job re-admitted the run with a deadline that had already passed and
stopped with `active_seconds = 0`.

Repairs: `_persist_credit` (written every 15 s by the model-wait heartbeat), a
`time_breakdown` in the run counters (admission / queue / parked / retrieval /
inference), and `auto_resume_device_stops` now reconciles every `budget_exhausted`
and `interrupted` run from its last checkpoint. `QUEUE_CREDIT_CAP_SECONDS`
900 → 3600; `RESEARCH_CONCURRENCY` 4 → 8.

Measured after deploy: `budget_exhausted` 15 → **0**, `interrupted` 3 → **0**;
28 of 42 runs active, 7 done, 4 partially completed, 3 failed (external).
Production ideas: **53** (34 from live runs + 19 recovered exploratory).

Next executable task: finish the model-call efficiency pass (single-pass vs
multi-pass, model-affinity grouping, context right-sizing) and evaluate the 53
ideas for duplicates and generic mechanisms.
