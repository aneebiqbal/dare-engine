# Build state

Updated 2026-12-06. This is the **current-state** document: what is true now,
with evidence, and what is not done. The chronological record of how it got
here is archived in `docs/archive/build-state-history-2026-12-05.md`; the
change-by-change log is `docs/EXECUTION_LEDGER.md`.

## 2026-12-06 — the device context cap that never reached the device

The cloud has always computed a per-kind context budget (`shared/llm.py`
`CONTEXT_BUDGETS`), but it never reached Ollama: `local/worker_client.py` sends
`num_ctx` only when `CLIPDESK_OLLAMA_NUM_CTX` is set, and the worker's
LaunchAgent set nothing. The device ran `qwen3:4b` at the model's 65,536 default.

| Measurement | Before | After |
| --- | --- | --- |
| `ollama ps` residency, `qwen3:4b` | **12 GB @ 65,536** | **5.1 GB @ 16,384** |
| Load-seconds on 96 jobs (12 h) | 806 total, **799 in 5 jobs** (184/256/306/30/21 s) | 3 jobs since restart: avg **4 ms**, max 7 ms |

Fix: `CLIPDESK_OLLAMA_NUM_CTX=16384` in the worker LaunchAgent (the largest budget
any kind asks for), worker restarted. No code change, no quality change.

Measured, not applied (a quality/throughput trade-off for the owner): **76% of
jobs requested a 27B/35B model but ran the pinned `qwen3:4b`**; registry creative
quality **0.42 (4B) vs 0.86 (27B)**; removing the pin costs ~73 device-minutes/12 h.
Ranked levers: batch per-topic ideation (up to 12 `topic_candidates` jobs per run),
cut completion tokens (mean 1,361; eval ≈70% of wall), model-affinity scheduling.

## Current truth (verified)

| Fact | Value | Evidence |
| --- | --- | --- |
| Integrated commit | `dad346f` on `main`, local = `origin/main` | `git ls-remote origin refs/heads/main` |
| Deployed release | VPS `1d925404` — **behind local by several commits** | read-only `ssh deploy@162.35.45.37 git log -1` |
| Worktrees | 11 registered; 2 active branches (`feat/autonomous-creator-intelligence-v2`, `feat/discover-workspace`), 8 `agent-*` worktrees at older commits, `.claude/worktrees/brain` | `git worktree list` |
| Running runtimes | API `:8012` (this checkout) and `:8010` (`clipdesk-wt`) — **both on `clipdesk_discover`** | `lsof`, process cwd |
| Worker leases | deployment-scoped claim/reap/fence, contract v2 | `api/app/research_worker.py`, `tests/unit/test_runtime_isolation.py` |
| Local models installed | 7 (`qwen3.6:35b-mlx`, `qwen3:8:27b-mlx`, `qwen2.5vl:7b`, `qwen3:4b`, 2× coder, kimi cloud) | `ollama /api/tags` |
| Resident now | `qwen3:4b` @ 65,536 / 12.9 GB — above Clipdesk's 16,384 ceiling; externally loaded, not unloaded | `scripts/bench_context.py detect` |
| Measured context cost | `qwen2.5vl:7b`: 1.4 / 1.8 / 2.3 GB at 4K / 8K / 16K | `/tmp/ctx-bench.jsonl` |
| Inference setting | thinking off + schema format ≈ 35–39 s vs 413.6 s thinking-on | `docs/EXECUTION_LEDGER.md` 2026-12-05 |
| Content store | 17 `video_ideas`, 40 research runs in 24 h | `clipdesk_discover` counts |

## Acceptance matrix

Verified = measured on this machine with the named evidence. Partial = works
in a limited path. Blocked = needs an authorization or a resource only the
user can grant.

| # | Capability | State | Evidence / gap |
| --- | --- | --- | --- |
| 1 | Full unit + security suite, isolated DB | **verified** | `make test-isolated`; per-session scratch DB; see ledger entry 2026-12-06 |
| 2 | Provider conformance (one failure type) | **verified** | raw `OSError`/`EOFError`/bad JSON now wrap to `LLMError`; 4 new regressions |
| 3 | Runtime conflict detection | **verified** | `scripts/runtime_preflight.py`; wired into `dev_stack up`; reports the two-id sharing of `clipdesk_discover` |
| 4 | Deployment exclusivity | **verified (script)** | `deploy-release.sh` flock + atomic symlink swap; open risk: another session deploys in place |
| 5 | Release parity local ↔ VPS | **partial** | VPS `1d925404` < local `dad346f`; deploy not authorized this session |
| 6 | Keyless seeded research | **verified** | `docs/benchmarks/keyless-video-run-2026-12-05.json` (11 real uploads, strict keyless) |
| 7 | Keyless cold-start discovery (brand-new topic) | **partial** | no reference channels yet; lane exists (`channel_expansion`) but nothing seeds a first channel without credentials |
| 8 | Durable model responses | **verified (recovery)** | `candidate_recovery.py`, queue credit persistence, resume; late-response delivery still unproven end to end |
| 9 | Golden Time autonomy | **verified (panel/scheduler)** | Activity reads/drives mode, blockers, deferral; extended unattended operation not yet certified |
| 10 | Production packages (recording-ready) | **partial** | dossier PDFs exist from earlier journeys; target is 10 complete packages, count not yet audited |
| 11 | Clipdesk 2.0 page rebuild | **partial** | many pages rebuilt; no per-page completion audit yet |
| 12 | Repo quality (README/CI/contributing) | **partial** | CI runs acceptance + licence/mock checks only; **unit suite is not in CI**; docs scattered |

## Open items, in priority order

1. **Deploy authorization** — production is behind; `deploy-vps.yml` auto-deploys
   on push to `main`, so pushing local `main` triggers it. Decide deliberately.
2. **Cold-start keyless discovery** — a brand-new topic with no references has
   no keyless lane; needs permitted public indexes/feeds, not fabricated evidence.
3. **Production package count** — audit and finish 10 recording-ready packages
   from the best existing eligible ideas.
4. **Two runtimes, one database** — `:8010` and `:8012` share
   `clipdesk_discover` under different deployment ids. Preflight now detects it;
   resolve by giving each stack its own DB (or stopping one).
5. **Unit suite in CI** — currently only acceptance + `make check` run there.
6. **Stale worktrees** — 8 `agent-*` worktrees at old commits; prune when their
   branches are merged.

## How to verify the suite

```bash
CLIPDESK_TEST_ISOLATE=1 DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test \
  .venv/bin/python -m pytest tests/unit tests/security -q     # or: make test-isolated
.venv/bin/python scripts/runtime_preflight.py               # runtime conflicts
```
