# Cycle 7 — Desktop distribution architecture decision

Date: 2026-11-29. Status: **decision record**, not a shipped installer.
Branch `no-root-deploy`. Nothing here changes the license or activates billing.

## Current state (measured)

- `desktop/` is a Tauri 2 shell (`productName` "Clipdesk Missions", bundle target
  `dmg`). It loads a URL (`CLIPDESK_APP_URL`, default `http://localhost:3100`) and
  shells out to `docker compose up`/`down` in `CLIPDESK_HOME`.
- `desktop/dist/` holds a placeholder `index.html`/`main.js`; the real frontend
  build is not wired into `frontendDist`.
- No `.dmg` artifact is present in the tree right now (the last built one was
  removed with `target/`); `docs/launch.md` records a previous unsigned 2.37 MB
  build with sha256 `a8aad18f…bde612cc`.
- The API, worker, Ollama bridge and MLX Whisper bridge are separate processes
  today, orchestrated by Compose for development and `scripts/native_live_stack.sh`
  for native runs.

## The conflict with the product mandate

Mandate §13 requires that the packaged desktop product:

- does **not** require Docker to operate;
- does **not** require Homebrew merely to open the app;
- starts and stops its own services predictably, with no orphaned workers and no
  killing of unrelated system processes.

The current shell violates the first two: it depends on Docker and on a repo
checkout. Shipping it as-is would be dishonest. The shell itself (window, deep
links, recorder IPC) is fine; only the runtime lifecycle is wrong.

## Options considered

| Option | Packaging | Data | Verdict |
| --- | --- | --- | --- |
| Keep Compose | Docker required | Postgres container + volumes | rejected: violates the mandate |
| Bundle Python + Postgres as sidecars | Embedded CPython wheel + `pg_ctl`/embedded Postgres, or Postgres replaced by SQLite | migrations must run on first launch | viable but heavy; evaluated below |
| Bundle Python + embedded Postgres | same | same | highest compatibility, highest install size/complexity |
| Bundle Python + SQLite | one file, zero services | needs a migration path from Postgres JSONB/array columns | simplest operationally; risky data migration |

## Recommendation

Two-stage, cloud-light and desktop-heavy:

1. **Stage 1 (macOS, this cycle): embedded CPython + existing FastAPI sidecar +
   embedded PostgreSQL.** Reuse `api/app/migrations/*.sql` unchanged so local and
   hosted schemas stay identical, and keep the existing SSD/storage layout for
   media. Ship the MLX Whisper bridge as an optional download (see §12 model
   manager) rather than inside the bundle; the bundle falls back to faster-whisper
   CPU and records it, which already exists.
2. **Stage 2 (Windows, blocked): platform adapters.** Replace the MLX ASR adapter
   with `whisper.cpp` and the Ollama path with Ollama/llama.cpp CPU or Vulkan.
   Shared code must stop assuming Metal/`mlx` (grep shows `asr=mlx/metal` is
   already recorded as a *result*, not assumed, so this is mostly new adapters).

Rejected: migrating to SQLite just to simplify packaging. The existing JSONB,
array and partial-index usage is load-bearing; a silent engine change risks data
durability, which the mandate ranks above installation convenience.

### Operational requirements for Stage 1

- First launch runs migrations against a per-user database under
  `~/Library/Application Support/<identifier>/`, never the repo.
- Startup order: embedded Postgres → API sidecar → worker → (optional) bridges →
  window points at the local port.
- Shutdown: window close sends a graceful stop to owned child PIDs only, tracked
  in a pidfile/socket; never a global process kill. Add a stale-pid check at boot.
- Signing/notarisation stays owner-controlled; an unsigned build must be labelled
  unsigned and must not be presented as a public release.

### Known limits

- Embedding Postgres increases bundle size and first-launch time; exact numbers
  are NOT MEASURED here because no build was produced this cycle.
- Windows certification remains **BLOCKED**: no Windows machine or runner was
  available, so no claim of Windows support is made.

## Owner inputs required

1. Apple Developer signing certificate + notarisation credentials.
2. Decision on whether an embedded Postgres is acceptable versus a documented
   external-Postgres setup for self-hosters.
3. A Windows machine/runner for any Windows certification claim.
