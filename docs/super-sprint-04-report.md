# Super sprint 04 — report

Date: 2026-12-02 · Branch `main` · Start HEAD `3c94ecb` · Final HEAD `5c11958`
(this report; the feature commit is `ac887dd`) · **nothing pushed, nothing
deployed.**

## 1. Scope delivered

The sprint's P0 was to make the existing product operate as one system: remove
the recorded-provider production risk, route the real research pipeline through
the authenticated local worker, harden the worker lease/security model, and
complete the repeatedly-postponed SSD → recording → playable-Short journey.

| P0 item | State |
| --- | --- |
| No recorded inference in production | **IMPLEMENTED** (execution modes + startup guard) |
| Research pipeline uses remote workers | **IMPLEMENTED, LIVE_VERIFIED** |
| Script generation uses remote workers | **IMPLEMENTED** (same path; live script run not re-executed here) |
| Worker capabilities verified | **IMPLEMENTED** (client detects runtimes; pair intersects) |
| Lease renewal verified | **IMPLEMENTED** (heartbeat thread + `/renew`) |
| Stale-worker completion rejected | **IMPLEMENTED, UNIT_TESTED** (attempt fencing) |
| Offline recovery | **IMPLEMENTED** (`WAITING_FOR_WORKER` / run `waiting` + resume) |
| SSD library V2 | **IMPLEMENTED, LIVE_VERIFIED** |
| Authorized recording attached to production | **IMPLEMENTED, LIVE_VERIFIED** |
| Actual transcription completed | **LIVE_VERIFIED** |
| Actual playable Short exported | **LIVE_VERIFIED** (ffprobe) |
| Director/creator/editor browser journey | **NOT RE-RUN this session** |
| Publishing package generated | prior: implemented; **not re-run** |
| Production Compose | **IMPLEMENTED** (execution mode, limits, docs) |
| Reverse proxy | **DOCUMENTED, not certified on a real domain** |
| VPS resources measured | **NOT DONE** (no VPS) |
| Fresh-database migrations | **NOT RE-RUN end-to-end** (0052/0053 applied to dev) |
| Full acceptance suite | **NOT RUN** (see §9) |
| Security regression | partial (see §8) |
| Final production build | **RUN** (web build clean) |

## 2. Execution modes (§4)

`api/app/execution.py` resolves one mode at startup and `main.py` logs it:

- `LOCAL_DIRECT`, `REMOTE_WORKER`, `AUTHORIZED_CLOUD_PROVIDER`, `UNAVAILABLE`.
- `LLM_PROVIDER=recorded|stub` resolves to `UNAVAILABLE`.
- `assert_production_safe()` refuses to boot in production on a recorded/stub
  provider, and refuses to boot with no configured mode at all. An explicit
  `UNAVAILABLE` is allowed (honest offline state).
- `docker-compose.yml` passes `EXECUTION_MODE`, `WORKER_TOKEN_DAYS`,
  `REMOTE_WORKER_WAIT_SECONDS`, `REMOTE_WORKER_POLL_SECONDS`.
- Tests: `tests/unit/test_execution.py` (6 tests).

## 3. Remote research pipeline (§5)

`api/app/remote_inference.py` + `api/app/ai.py`:

- `run_ai(..., durable=True)` in remote mode enqueues a typed job on the
  canonical `jobs` queue and waits for an authorized device. The idempotency key
  is `(user, kind, model, system, prompt)`, so a resumed run reuses the same
  inference job instead of enqueuing a duplicate.
- No HTTP request is held open: the research runner is a background thread and
  heartbeats its own job lease through a `contextvars` callback while it waits.
- If no device is available inside the budget, `RemotePending` propagates; the
  run parks at its last checkpoint with status `waiting` and the pending job id.
  The research runner re-queues without counting a failure.
- The local worker executes the job, returns the raw output, and the cloud
  validates it against the same schema. The schema is included in the prompt so
  the model returns the exact shape; a bare array for a single-required-property
  object schema is normalised rather than discarded.

**Live verification** (run `d1f2c638-aba1-4bc2-a275-7d9787a67742`, topic
`75ffa3e7…` "Python programming for beginners", quick mode):

- `audit_log`: `research.execution_mode = {"mode": "REMOTE_WORKER", "remote": true}`.
- `ai_usage`: `topic_candidates` and two `original_angles` calls, all
  `provider=remote_worker`, `fallback=false`.
- Inference job `61ec74ea-237e-437b-ad6b-0906f5dc73a9` → `done`, model
  `qwen2.5-coder:14b`, real output `{"candidates": [{"title": "Build Your First
  Python Web App: From Zero to Deploy in 30 Minutes", ...}]}`.
- Run result: 2 candidates, 4 angles, 0 qualified (both rejected by a hard
  deterministic gate), `ai_fallback=false`. No fabricated result.

## 4. Worker protocol hardening (§6–§8)

- **Lease fencing** (migration `0052`): every claim issues a unique `attempt_id`;
  `/progress`, `/renew` and `/complete` must present it. A stale worker whose
  lease expired and whose job was re-claimed is rejected with 409 and cannot
  overwrite the newer result. `completed_attempt` records the winner.
- **Lease renewal**: the device client runs a heartbeat thread that renews the
  lease every 60 s during a long inference, so a 270 s generation is not reaped
  at the 300 s boundary. `/worker/jobs/{id}/renew` renews without a stage.
- **Capability conformance**: `local/worker_client.py` probes the actual
  runtimes (Ollama, a vision model, Whisper, FFmpeg) and advertises only those;
  the cloud intersects the device's report with the administrator's set. A device
  without Whisper cannot claim `TRANSCRIPTION`.
- **Security**: pairing codes expire in 10 min and lock for 15 min after five
  failed attempts; tokens are hashed, expire after `WORKER_TOKEN_DAYS`
  (default 30), rotate and revoke; the client stores the token in the OS keychain
  (macOS `security`), never in a shell history or process argument
  (`CLIPDESK_WORKER_TOKEN` / `--token-file` are the headless fallbacks).
- Tests: `tests/unit/test_worker_protocol.py`, `test_worker_client.py`,
  `tests/acceptance/test_worker_protocol.py` (fencing, stale completion,
  revocation, replay).

**Live fencing verification** (job `b2c0c30c-e26b-4f24-8cea-4f037e3951a6`):
claim attempt `21c37848…`, aged the lease, re-claimed as `f3b143a7…`; the stale
completion was rejected with HTTP 409 `this attempt no longer owns the job`, the
fresh completion stored `{"ok":"fresh"}` with `completed_attempt = attempt_id`.

## 5. SSD library V2 (§9–§11)

`local/ssd_bridge.py` + `api/app/ssd.py` + migration `0053`:

- Authorized roots only (`SSD_ROOTS`, default the mounted volumes). No recursive
  whole-computer scan. Symlinks that escape a root are refused.
- Scan metadata: duration, resolution, recording date (`ffprobe`
  `creation_time`), size, fingerprint (`size:mtime`), in-progress detection,
  duplicate detection, per-drive availability.
- Incremental: ffprobe results are cached by file identity, so re-opening the
  library does not re-probe every file.
- Import is idempotent and resumable: an interrupted copy is reused when the
  source identity matches. Originals are never modified; the inbox copy is
  released after the file is safe in storage.
- `studio_recordings` gains `source_fingerprint`, `source_path`, `drive`,
  `recorded_at`; import creates the production project and queues
  `detect_moments`.
- `GET /studio/ssd/scan` exposes token/search/drive filtering.

**Live verification**: imported `fixtures/gameplay_4min.mp4` from an authorized
root → recording `0366e0c7-…` (291.769 s, 1280×720, drive `TestSSD`,
fingerprint `33201383:1796158028`) → project `074a86a8-…` → `detect_moments`
ran real transcription and produced **5 ranked candidates** (top 246–258 s,
score 6.86).

## 6. Recording → playable Short (§12, §14)

- `POST /studio/generate` on the top candidate → clip `602c0f3b-…`.
- `render_clip` ran on the media worker and stored `short.mp4`, `captions.srt`,
  `thumb.jpg`, `metadata.json`.
- **ffprobe**: 1080×1920 (9:16 vertical), h264, 30 fps, AAC 44.1 kHz stereo,
  19.533 s, 3 680 025 bytes, 1 507 177 bit/s.
- Captions are real word-level SRT from the transcript. The metadata records the
  layout, template, caption style, beats and a `letterbox` spoiler flag (the
  source is 16:9 gameplay, flagged for review rather than silently dropped).

## 7. Security findings

- No new unauthenticated surface. `/worker/*` is bearer-authenticated and
  CSRF-exempt; pairing is the only open route and yields nothing without a valid
  code.
- The exposed GitHub token was removed from local git config earlier and **is
  still live on GitHub until the owner revokes it**. It was never recovered or
  printed.
- No recorded/stub provider can boot in production.

## 8. Tests

- `pytest tests/unit` → **344 passed, 1 skipped** (326 at the sprint start).
- `cd web && npm run build` → clean.
- Migrations `0052`/`0053` applied to the dev database; the schema is at 70
  tables. A fresh-database run through `0053` was **not** re-executed.
- The full acceptance suite was **not** run end-to-end this session.

## 9. Honest gaps

- **Environment interference:** an old research-runner process (old code, id
  `research-0`, empty `application_name`) is running on this machine against the
  same dev database and intermittently claims `research_topic` jobs before the
  container's runner, using the old direct-provider path. It is not part of this
  codebase (the container's runner is `api-research-0`). The verified run above
  was captured when the container's runner won the claim. This is a local
  environment artifact, not a product defect; production runs one control plane.
- **Not measured:** VPS CPU/memory; real domain TLS; reverse-proxy path prefix
  behaviour (documented, not certified).
- **Not run:** director/creator/editor browser journeys, publishing package,
  fresh-database acceptance sweep, hybrid retrieval, multimodal ablation, Urdu
  ASR (blocked on licensed speech), human blind review.
- **Standalone desktop compatibility:** not re-verified this session.

## 10. Owner inputs

- Revoke the GitHub token.
- Licensed Urdu/mixed speech for the ASR benchmark.
- YouTube OAuth client credentials.
- Decision on the default creative model (27B quality vs 14B latency).
- Authorization for a VPS/host and domain before any deployment.

## 11. Commits

Three local commits on `main`; nothing pushed or deployed.

- `ac887dd` feat(sprint-04): execution modes, remote research routing, lease
  fencing, SSD library V2
- `5eb31ee` docs(sprint-04): record final HEAD
- `4f636e1` docs(sprint-04): live fencing verification evidence

## 12. Deployment verdict

**DEVELOPMENT_ONLY.**

The remote research path, worker fencing, SSD ingestion and a real playable
export are implemented and live-verified on this machine. A production verdict
requires an authorized VPS, a measured resource budget, a certified reverse
proxy on a real domain, the full acceptance sweep and the owner's revocation of
the exposed token. `docs/super-sprint-04-deployment.md` is the runbook V2.
