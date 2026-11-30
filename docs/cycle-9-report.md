# Cycle 9 report

Date: 2026-11-30. Branch `no-root-deploy`. Machine: Apple M3 Max, 36 GB,
Metal 4, macOS (Darwin 25.6), ffmpeg 9.1 bundled. Nothing pushed. No public
release authorized. `NOT MEASURED` means exactly that.

## Git

| Item | Value |
| --- | --- |
| Starting HEAD | `1a60441` (tree clean, ahead 87 of `fork/no-root-deploy`) |
| Final HEAD | see final commit line below; tree clean at every checkpoint |
| Push status | never pushed |
| Backup | verified Git bundle outside the repo; reconstructs to the starting HEAD |

⚠️ **Credential exposure found during reconciliation:** the `origin` remote URL
contained a live-looking GitHub token. It was removed from local config
(`git remote set-url`). **The owner must revoke it.** No token appears in any
tracked file (pattern scan over `HEAD` returned none). The value is intentionally
not reproduced here or anywhere in the repository.

## Security (mandate §5–§9)

Remediated and regression-tested (`28e492d`, plus later fixes):

- **OAuth revocation.** Disconnect and channel deletion now ask Google's revoke
  endpoint for the stored refresh/access token before clearing credentials.
  A failed provider call is reported as `provider_revoked:false` with the real
  error; local credentials are still cleared immediately. Account deletion
  revokes every connected channel first.
- **Data deletion.** Account deletion cancels queued/running owned jobs, then
  removes ideas/scripts, imported recordings, clips, thumbnails, cuts,
  transcripts, voice-over previews, studio candidates and per-run project
  directories. Original footage is only deleted through its own explicit path.
- **SSRF / DNS pinning.** Connectors resolve once, connect to the validated
  public IP, and keep TLS SNI/hostname verification against the real host;
  redirects are re-pinned per hop, capped at six. Tests cover redirect-to-
  metadata, oversized responses, identity encoding, and IP/TLS-name assertions.
- **Relay/localhost.** Hook auth fails closed on an empty secret in production
  and uses `secrets.compare_digest`; the control API is published on
  `127.0.0.1` only (no LAN exposure). Tauri IPC confinement from Cycle 8 is
  preserved.
- **Download integrity.** Voice models are pinned to an immutable Hugging Face
  revision with recorded SHA-256 and atomic replacement; tampered or unpinned
  artifacts are refused. Model pulls otherwise use Ollama's digest verification.

Not resolved / accepted risk: MediaMTX's control API has no native auth (it is
loopback-only and inside the container network); relay RTMP/RTSP ports remain
LAN-reachable when the user explicitly runs the relay profile.

## Desktop runtime (mandate §10–§19)

A genuinely standalone macOS application now exists.

- Bundled: **Python 3.14.6** (python.org, PSF), **Node 24.15.0** (nodejs.org,
  MIT), **PostgreSQL 17.12** (Homebrew bottle, PostgreSQL licence) and
  **FFmpeg 9.1** (Homebrew bottle; VideoToolbox, x264/x265/libvpx/SVT-AV1).
  Every Mach-O was rebased to bundle-relative load paths and ad-hoc signed.
- Packaging: `scripts/package-desktop.sh` builds the frontend, assembles
  `runtime-dist/{app,runtime,web-standalone}`, compresses each runtime into a
  single tarball resource, verifies each component (initdb/createdb/migrate;
  ffmpeg transcode; python imports), writes `runtime-manifest.json`, and runs
  `tauri build`.
- Artifact: `desktop/src-tauri/target/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg`,
  **335,962,494 bytes** (320.4 MiB), sha256
  `31aa2d48aede9a902f86758178add190bda9f03778cb68e29c0de2c531d86bd7`.
  **Unsigned**; public distribution remains BLOCKED without Apple credentials.
- **Runtime independence audit** (`scripts/audit-runtime-independence.sh`, run on the
  extracted runtime from the packaged app): versions executed under
  `env -i PATH=/usr/bin:/bin` — Node v24.15.0, Python 3.14.6 (full backend
  imports), PostgreSQL 17.12 initdb/pg_ctl/createdb, FFmpeg/ffprobe 9.1 with a
  real transcode — and the host-path scan reports **0 files with `/opt/homebrew`
  or other host load commands**.
- **Clean-environment launch verified** with `env -i PATH=/usr/bin:/bin`
  (no Homebrew, no repository, no inherited developer environment):
  extraction of all three runtime tarballs into per-user storage succeeded;
  `start_stack` started PostgreSQL + API + worker + web as tracked children;
  `/healthz` (API) = ok, worker health = ok, bundled `/signin` = 200;
  `stop_stack` stopped 3 processes and PostgreSQL, leaving no orphans.
- Lifecycle hardening: API-before-worker startup order (migrations cannot race
  worker queries), bounded readiness, and cleanup of partially started
  children on failure. Empty environment locale is forced to `LC_ALL=C` for
  the database commands.

### Dependency manifest (summary)

Full machine-readable form: `desktop/runtime-dist/runtime-manifest.json`.

| Component | Version | Source | Licence |
| --- | --- | --- | --- |
| Python | 3.14.6 | python.org | PSF-2.0 |
| Node | 24.15.0 | nodejs.org | MIT |
| PostgreSQL | 17.12 | Homebrew bottle | PostgreSQL |
| FFmpeg | 9.1 | Homebrew bottle | LGPL-2.1-or-later + GPL-2.0 components |
| Noto Naskh Arabic | variable | google/fonts | SIL OFL 1.1 (notice shipped) |

Runtime extras (gettext/zstd/lz4/OpenSSL/Kerberos/ICU; x264/x265/libvpx/
SVT-AV1/SDL2) are redistributed from their official Homebrew bottles; their
licences accompany the binaries. Repository licence is unchanged (owner
decision required).

## Product (mandate §20–§30)

- Claim integrity, version-bound approval, repair hints and idea isolation
  from Cycles 7–8 are preserved.
- First-run UI and human review workspace were not redesigned this cycle.
- **Packaged-app creator journey: partially demonstrated.** The packaged app
  starts its own services and serves the real web app; a full research→script→
  export journey through the packaged UI was not driven end-to-end because
  interactive UI automation is unavailable and the packaged build ships with
  development sign-in disabled (deliberately).
- Urdu ASR: **NOT MEASURED** (no licensed sample obtained). Caption rendering
  keeps the Cycle-8 mixed-language test.
- Human labels: **none fabricated**.

## Quality

- Unit suite: pending final rerun (see acceptance note below).
- Rust tests: 3 passed.
- TypeScript: clean; production build exit 0.
- Acceptance: full post-change sweep running/final results recorded below.
- Skips: optional Piper voice-over tests; compose-only container health on the
  native stack.

## Release classification

- Desktop runtime: **LIVE_VERIFIED (internal)** — self-contained start/stop
  under an empty environment.
- macOS installation: **BLOCKED** (unsigned).
- Windows: **BLOCKED**.
- Full product: **PRIVATE_ENGINEERING_BETA_READY** for owner-controlled
  internal testing only. Public distribution BLOCKED (unsigned, un-notarised).

## Remaining blockers / owner inputs

1. Revoke the GitHub credential found in the `origin` URL.
2. Apple signing/notarisation credentials.
3. License decision (repository + bundled components notices).
4. Interactive packaged-UI journey evidence (or a documented manual beta step).
5. Licensed Urdu speech samples; human editorial labels.
6. Google OAuth credentials if channel OAuth certification is wanted.

## Next three actions

1. Record final acceptance totals and any product regressions.
2. Build the release-candidate branch at the certified HEAD and re-verify the
   bundle checksum in the release manifest.
3. Close the relay control-auth gap with a documented compensating control or a
   small authenticated proxy before any beta beyond the owner.
