# Cycle 8 report

Date: 2026-11-29. Branch `no-root-deploy`. Machine: Apple M3 Max, 36 GB,
Metal 4, ffmpeg 7.1.1, Ollama 11434, MLX bridge 8798, PostgreSQL 17 (Homebrew),
Node 24. Nothing was pushed.

## 1. Git reconciliation (mandated first step)

| Item | Value |
| --- | --- |
| HEAD at start of Cycle 8 | `e2d8faf` (not `0b2e1c0`, not `f1f7e31`) |
| Tree at start | clean, ahead 77 of `fork/no-root-deploy` |
| Worktrees | one (`/Users/mac/Desktop/products/clipdesk`) |
| Push status | never pushed |

Cycle 7 left three commits beyond `f1f7e31` from a second workstream
(`ebd2de3`, `5befd58`, `f4d56fa`, `81491a6`, `e2d8faf`). All preserved; nothing
was reset, rebased or discarded.

**Parallel-work safeguard implemented:** after Cycle 7's shared-tree collision,
Cycle 8 ran all *writing* tasks sequentially in the main tree. Read-only agents
were used only where they touched no files. Every commit was inspected with
`git status`/`git diff` before staging, and only files owned by this workstream
were staged. Result: one clean checkpoint commit, `12470a4`, containing only
this workstream's files.

## 2. Implementation

### P0 — Tauri IPC boundary (mandate §4)

Commit `12470a4` rewrites `desktop/src-tauri/src/lib.rs`:

- **Filesystem confinement.** `read_file_b64` resolves the request, normalises
  `.`/`..` lexically, then canonicalises and requires the result to stay inside
  `~/.clipdesk/recordings`. Symlink escapes are rejected. Caller-supplied paths
  are never trusted.
- **Capture confinement.** `capture_start` ignores any caller-supplied output
  path and generates a file inside the recordings directory; the FFmpeg device
  id must match `^[0-9:]{1,16}$`.
- **Origin allowlist.** `app_url` only accepts loopback http(s) origins;
  `capabilities/default.json` grants the remote capability for exactly four
  loopback URLs (no wildcard).
- **CSP** replaced `null` with an explicit policy (`object-src 'none'`,
  `base-uri 'none'`, loopback connect-src only).
- `build.rs` command list corrected (it omitted `stop_stack`, which broke the
  ACL build).
- Rust unit tests cover traversal rejection, symlink-free containment,
  loopback-only URLs and device validation.

**Verified in the packaged application**, not just compiled: the shipped binary
was driven through its real webview with a probe page reporting over HTTP:

| Check | Result |
| --- | --- |
| `recordings_dir` | returned the app-data recordings path |
| read own recording | correct base64 (`hello-clipdesk-recording`) |
| read `/etc/passwd` | **REJECTED**: path escapes the recordings directory |
| `../../../../etc/passwd` | **REJECTED** |
| `capture_start` device `1:0; rm -rf /` | **REJECTED**: invalid capture device |

### P0 — Docker-free standalone runtime (mandate §5)

`start_stack` no longer runs Docker. It starts and tracks, as owned children:

1. PostgreSQL (initdb on first run into app data, `createdb`, port `55432`),
2. FastAPI (`3101`), 3. worker (`3102`), 4. Next standalone web (`3100`).

Migrations run through the API lifespan. Readiness is a bounded TCP poll; on
failure the command returns the tail of `logs/api.log` instead of a false
"started". `stop_stack` SIGTERMs each tracked child, escalates to SIGKILL after
3 s, then stops PostgreSQL with `pg_ctl -m fast`. No `pkill`/name matching.

**Live verification:** through the same packaged webview, `start_stack` reported
`starting (3 processes); database on port 55432`; external probes showed
`/healthz` = `{"status":"ok"}`, `/signin` = 200, proxied `/api/healthz` = 200,
and the migrated database had **53 tables**. `stop_stack` returned
`stopped 3 managed processes and PostgreSQL`, and no managed process or port
remained (the only surviving uvicorn was the unrelated pre-existing pm2 service
on 8010).

Two real defects found and fixed while doing this:

- `LocalStorage.ensure_bucket()` did not exist, so **any** `storage_driver=local`
  deployment failed at startup. Added; unit-tested.
- A stored-key path could escape the storage root via `..`/symlink in three
  routes. Replaced with one `storage.local_path()` helper used by studio, clips
  and pipeline; unit-tested including a symlink escape.

### P0/P1 — Security hardening

- Production boot now refuses a default `SESSION_SECRET` or `DEV_AUTH_ENABLED`
  (`Settings.assert_safe_for_production`), wired into the API lifespan.
- Both host bridges (`local/mlx_bridge.py`, `local/ssd_bridge.py`) bind
  **127.0.0.1 by default** (was `0.0.0.0`), reject non-loopback `Host` headers,
  and support an optional `CLIPDESK_BRIDGE_TOKEN` checked with
  `hmac.compare_digest`.

### P1 — Urdu captions (mandate §11)

- Bundled **Noto Naskh Arabic** (SIL OFL 1.1, licence file included) under
  `worker/clip/fonts/`; `fc-scan` confirms the Arabic block `0600–06FF`,
  covering `ہ` (U+06C1) and `ے` (U+06D2).
- ASS styles are generated per language: Urdu/Arabic use the Noto font and wrap
  text in an explicit RTL embedding; the render passes `fontsdir` so libass
  resolves the bundled font inside the worker container.
- **Render verified:** a synthetic 6 s clip with Urdu words and mixed
  English/Urdu rendered to `short.mp4` (6.04 s) without error.
- **NOT measured:** real Urdu ASR (WER/CER/timing) — no licensed sample was
  available. Glyph-level visual correctness is unverified by a human.

### P1 — Targeted claim repair (mandate §8)

New deterministic `repair_hint(claim, records)` exposed as `repair_hints` on
`GET /ideas/{id}` for blocking claims. It never invents a citation; it returns
`attach_evidence` (only when deterministic revalidation against the closest real
source would make the claim supported/partial), `creator_supplied` for
first-person claims, or `edit_script`. Unit tests cover all three paths.

### P1 — Distribution artifact

- Unsigned macOS artifact built from the final tree:
  `desktop/src-tauri/target/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg`
  (**2.94 MiB**, aarch64, `com.clipdesk.missions`).
- Signing/notarisation: **BLOCKED** — no Apple credentials in this environment.
  The artifact is labelled unsigned and is not a public release candidate.
- **Bundled runtime (Python/Node/Postgres inside the .app) is NOT complete.**
  The Rust side now supports `resources/app` + `resources/runtime` layouts, but
  the packaging script that vendors those runtimes is unfinished. Until it is,
  the .app depends on interpreters found on PATH. This is the single largest
  remaining desktop blocker.

## 3. Quality gates (this window)

| Gate | Result |
| --- | --- |
| Rust unit tests | 3 passed |
| Python unit suite | **287 passed, 1 skipped** (skip: no hardware encoder) |
| TypeScript | clean |
| Production `next build` | exit 0 |
| Packaged-app launch | verified (probe-driven) |
| Standalone stack E2E | verified (Postgres + API + worker + web, clean shutdown) |
| Full acceptance sweep | **Run 1:** 26F/71P/2S/4E (`LocalStorage` methods missing). **Run 2:** 99P/2F/2S (harness/env failures, pass on rerun). **Run 3:** 14F (stale `.next` manifest + compose-only check). **Run 5:** 95P/5F/3S (`NEXT_PUBLIC_DEV_AUTH` absent from rebuilt web; vision timeout). **Run 6:** 99P/2F/3S (test-fixture defects). **Run 7 (definitive, current code):** **101 passed, 3 skipped, 0 failed** in 15m51s against a freshly restarted native stack and a fresh production web build. Skips are the two optional Piper voice-over tests and the compose-only container health check that does not apply to the native stack. |
| Urdu ASR | NOT MEASURED |
| Windows | BLOCKED (no runner) |

## 4. Release verdicts (Cycle 8)

| Area | Verdict |
| --- | --- |
| Backend/API security | CONDITIONALLY READY — high findings fixed; medium findings open |
| Research pipeline | CONDITIONALLY READY — unchanged this window, prior live evidence stands |
| Claim validation | CONDITIONALLY READY — repair hints surfaced in the idea dialog; lifecycle acceptance green |
| Video engine | CONDITIONALLY READY — full pipeline and render acceptance green; no fresh owner-footage run |
| Caption rendering | CONDITIONALLY READY — Urdu font path verified once; no human glyph review |
| Urdu support | BLOCKED for ASR quality; rendering implemented but unverified visually |
| Desktop runtime | CONDITIONALLY READY — standalone start/stop proven; bundled runtimes missing |
| macOS installation | BLOCKED — unsigned, unbundled runtimes |
| Windows support | BLOCKED |
| Complete E2E journey | BLOCKED pending bundled runtime + first-run UI |
| Public release | BLOCKED |

## 5. Cycle 8 commits

`12470a4` confined Tauri IPC + Docker-free runtime + security/Urdu fixes ·
`fb0367e` bundled-resource layout + cycle-8 evidence docs ·
`ead101a` restored `LocalStorage` (acceptance-blocking) + repair-hint UI ·
`ded1f71` native storage env + release package ·
`8c0e291` honest compose-skip on native ·
`ede99f2` cross-creator isolation regression ·
`759e671` documented dev-auth web build ·
`1ecdd54` refreshed artifact checksum ·
`22c2049` lifecycle fixture correctness.
Nothing pushed; tree clean at the final commit.

## 6. Blockers / exact owner inputs

1. Finish `scripts/package-desktop.sh`: vendor CPython/Node/PostgreSQL into
   `resources/runtime` and the app code into `resources/app`, rebuild the .app,
   and verify a cold launch with PATH stripped. Maven Central was unreachable
   from this network, so the PostgreSQL binary source must be chosen first.
2. Apple signing/notarisation credentials; then build and notarise a real
   installer.
3. Owner decision on licence and public repository release.
4. Google OAuth client credentials for channel-OAuth certification.
5. Licensed Urdu speech samples and owner recordings.
6. Human labels for clips/claims/scripts and a human look at rendered Urdu
   captions before any quality claim.

## 7. Exact next three priorities

1. Bundle the runtimes and prove a cold launch with an empty PATH.
2. Run one real creator journey through the packaged app: research → script →
   claim repair → export.
3. Close the open medium security findings (OAuth revocation, deletion sweep,
   SSRF pin, relay control exposure, model-download integrity).
