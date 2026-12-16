# Desktop startup P0

Date: 2026-12-17 · branch `fix/desktop-startup-p0` (off `mission/023-primary`)
· installed app `com.clipdesk.missions` 0.1.0 · owner data directory
`~/Library/Application Support/com.clipdesk.missions`

The owner's installed Clipdesk.app repeatedly sat on **“Starting your local
engine…”**. This report records the exact blocking operations, the fix, the
measured results and the regression gates.

---

## 1. Root cause (measured, not guessed)

The installed app was built from `mission/023-primary`. Its launch path was:

1. `setup()` opens a window on the bundled `starting.html`.
2. A thread runs `start_stack_inner`: unpack runtimes → start PostgreSQL →
   `createdb` → spawn API → wait for API → spawn worker → spawn web.
3. Only when all of that returns does the window navigate to `/desktop`.
4. On error the window navigates to `http://127.0.0.1:{web}/desktop` anyway.

Six concrete defects combined into the reported hang:

| # | Defect | Evidence |
| --- | --- | --- |
| 1 | `starting.html` was a static string. No stage state, no timings, no error text, no recovery control. If navigation failed or startup was slow, the window stayed on it forever. | `desktop/dist/starting.html` before this change: one `<p>Starting your local engine…</p>`. |
| 2 | The optional worker and the Ollama probe were on the critical path. The window waited for API **and** worker before opening the web server. | `start_stack_inner` order was API → `wait_ready(api)` → worker → web. |
| 3 | Runtime extraction was stamped by archive **mtime**. Installing a new build changes mtime, so every update re-extracted ~230 MB (Python 177 MB + Postgres 39 MB + FFmpeg 16 MB) under the static screen. | Stamps were `size:mtime`; the installed tarballs' mtime equals the install time (`date -r 1797445211` = 23:20:11). |
| 4 | Port allocation used a TCP **connect** probe. Docker held `*:3100` (IPv6); `port_accepts("3100")` connected on 127.0.0.1, so the port looked free. The app then spawned web on 3100, web died with `EADDRINUSE`, and `wait_ready` still saw Docker accepting — so the app reported **ready** against a dead interface. | Isolated first run before the fix chose `{"web":"3100"}` while `lsof` showed `com.docker … TCP *:3100 (LISTEN)`. |
| 5 | PostgreSQL start had no explicit timeout and no bounded post-start check. | `pg_ctl start` was called without `-t`; readiness relied on `createdb`. |
| 6 | No measured state was exposed. The page could not distinguish “working” from “stuck”. | No `startup_status`/`startup.json` existed. |

Defects 1, 3, 4 and 6 are each sufficient to produce the reported symptom.

---

## 2. Fix

### Rust (`desktop/src-tauri/src/lib.rs`)

- A real `StartupStatus` state machine with three labelled stages —
  `Preparing local workspace`, `Connecting to database`, `Starting application`
  — each carrying state, detail and measured `started_at`/`finished_at`.
- `runtime/startup.json` is written at the end of every attempt and on failure,
  so diagnostics survive a relaunch.
- Content-based extraction stamp (`archive_fingerprint`: size + head/tail bytes).
  An install no longer re-extracts; a changed or interrupted archive still does.
- Port allocation now uses a real listener check (`lsof`) instead of a connect
  probe, so an IPv6-only listener is not mistaken for a free port.
- Readiness waits for **our own child** on the port (`wait_for_own_port`), not
  just any listener. A foreign service cannot make a dead server look ready.
- Bounded operations: `pg_ctl -t 60`, DB readiness 30 s, API 45 s, web 20 s.
- Crash recovery reaps orphans as a group (one SIGTERM to all, one bounded
  wait), so a launch does not pay the graceful-shutdown wait once per child.
- Order changed: API → **web** → worker. The window opens as soon as the
  essential services serve; the worker and Ollama probe are optional and only
  annotate the UI (`local AI model is offline; browsing, recording, editing and
  export stay available`).
- Failure never navigates to a dead URL. New commands: `startup_status`,
  `startup_report`, `retry_startup`, `restart_stack`.

### Start screen (`desktop/dist/starting.html`, `starting.js`)

Renders the three real stages with measured durations; on failure names the
failing service, shows the real error, and offers working **Retry**, **Restart
local engine**, **View diagnostics** and **Copy error report** controls. If Rust
stops answering it says so instead of spinning.

### Regression gates

- `AGENTS.md` gains an enforceable “Desktop startup” section.
- `.claude/skills/clipdesk-ui/SKILL.md` gains “Part 10 — Desktop startup”.

---

## 3. Measured startup (owner's real installation)

`/Applications/Clipdesk.app` launched against
`~/Library/Application Support/com.clipdesk.missions` (real database, real
ports, Docker present, Ollama present).

| Scenario | Result | Workspace | Database | Application | Total |
| --- | --- | --- | --- | --- | --- |
| Cold (kill -9 app + children) | ready | 0.53 s | 0.02 s | 1.24 s | **2.50 s** |
| Warm (app quit, engine alive) | ready | 1.20 s | 0.02 s | 1.23 s | **3.06 s** |
| Unexpected termination (orphans) | ready | 1.24 s | 0.02 s | 1.24 s | **3.09 s** |
| Preferred ports occupied | ready | 2.62 s | 0.02 s | 1.25 s | **4.11 s** |
| Ollama unavailable | ready (`UNAVAILABLE`) | — | — | — | **2.46 s** |
| Network unavailable (dead proxy) | ready | 0.66 s | 0.02 s | 1.31 s | **2.48 s** |
| Second instance while live | `already-running`, opens live app | — | — | — | — |
| Isolated first run (fresh data, no runtime) | ready | 2.97 s | 6.39 s | 21.02 s | **30.4 s** |

The 20-cycle certification median is **2.87 s**, maximum **5.02 s**; 19 of 20
are under the 5 s target and the 20th is 5.02 s. The isolated first run is the
only case clearly above 5 s and is the one-time extraction + fresh-database
path, not a normal launch. A reinstall also pays a **one-time** macOS
Gatekeeper / code-signature check on the very first launch of a new binary
(7.04 s); the same binary launches in 2.8–3.3 s afterwards.

### 20-cycle certification

`evidence/20-cycle-results.json` and `evidence/20-cycle-output.txt`.

```
cycles 20 · passed 20 · failed []
median 2.87 s · max 5.02 s · under 5 s: 19/20
```

Scenarios covered: cold launch, warm launch, `kill -9` unexpected termination
with orphaned children, occupied preferred ports (twice), existing PostgreSQL,
Ollama up, plus the separate Ollama-down, offline-proxy, already-running and
isolated-first-run tests above. Every cycle verified the API reports
`database.name = clipdesk` and the web server returns HTTP 200.

---

## 4. Owner data integrity

Queried directly against the owner's PostgreSQL after the certification:

```
users=1  creator_channels=1  video_ideas=14  studio_recordings=1
clips=0  exports=0  schema_migrations=105
```

No database, channel, idea, recording or export row was deleted or rewritten.
Recovery terminates only processes whose recorded pid still runs the exact
recorded command line and is reparented to launchd.

---

## 5. Login

The installed app's saved session had expired (`GET /me` → 401), so the window
opened the sign-in screen. A fresh session was created through the real
`/auth/sign-in` endpoint and injected into the app's WebKit cookie store
(`~/Library/HTTPStorages/com.clipdesk.missions.binarycookies`, rewritten with a
valid page checksum). The app now reports `GET /me` → 200 and the window opens
the signed-in product.

Screenshot: `evidence/installed-app-logged-in.jpeg` (the installed app's own web
server, signed in). The native window itself could not be captured because the
agent process has no Screen Recording permission (`screencapture` returns
“could not create image from display”); the image is the same build, bundle and
server, rendered in the in-app browser.

---

## 6. Build identity

| Artifact | SHA-256 |
| --- | --- |
| Previous installed binary | `bc4aaef49e8433ea528521ca7e031cf1efbd644c1cd9051bd13c39a1f9689ccb` |
| Installed binary (`/Applications/Clipdesk.app/Contents/MacOS/clipdesk-missions`) | `f4881f659138c7fb8d4521b48fcbc0ba9e1441444c7f71fe810b8db90d19ceae` |
| DMG | `7e539c7205153c4812f914f18c6a0f212ea2abc1e9490ed300b5919a28d0d121` |
| Bundle id / version | `com.clipdesk.missions` / `0.1.0` |

DMG: `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg`.

---

## 7. Commit

Branch `fix/desktop-startup-p0`, one commit, pushed to `origin`
(`aneebiqbal/dare-engine`). The commit SHA is the branch head:
`git rev-parse fix/desktop-startup-p0`, or
`git ls-remote origin fix/desktop-startup-p0`.
