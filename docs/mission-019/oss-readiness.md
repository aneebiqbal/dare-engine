# Clipdesk — open-source product readiness audit (mission 019)

Read-only audit. Nothing was built, run or committed. Every command and path cited
below was checked against the working tree; the check is recorded in the appendix.

- **Tree:** worktree branch `mission/018-2-wt` (`origin` = `https://github.com/aneebiqbal/dare-engine.git`).
- **Files read in full or in relevant part:** `README.md`, `LICENSE`, `LICENSE_ALLOWLIST`,
  `AGENTS.md`, `CLAUDE.md`, `BUILD_STATE.md`, `PROGRESS.md`, `PROJECT_CONTEXT.md`,
  `RUN.md`, `Makefile`, `docker-compose.yml`, `docker-compose.cert.yml`,
  `docker-compose.dev.yml`, `docker-compose.searxng.yml`,
  `scripts/package-desktop.sh`, `scripts/dev_stack.sh`, `desktop/src-tauri/tauri.conf.json`,
  `desktop/README.md`, `docs/mission-018/mission-018.6.md`, `.env.example`,
  `docs/SETUP_KEYS.md`, `docs/worker-mac.md`, `docs/desktop-app.md`,
  `docs/deploy-web.md`, `docs/architecture.md`, `docs/architecture-overview.md`,
  `docs/DEVELOPMENT_WORKFLOW.md`, `docs/RELEASE_CHECKLIST.md`,
  `docs/SECURITY_MODEL.md`, `docs/licences.md`,
  `docs/repository-readiness.md`, `.github/workflows/*.yml`.

---

## 1. Executive summary

The product is deep and the repository is unusually honest about its state
(`BUILD_STATE.md`, the “What works today” table, the known-limitations paragraph). The public
surface is still an **engineering README**, not an open-source onboarding
surface. The gaps are not features; they are the facts a stranger needs
before deciding to run it:

1. **Supported platforms** are never stated. The README implies macOS and
   Docker but never says what is actually supported.
2. **System requirements** (CPU / RAM / disk / network / runtime
   versions) are absent.
3. **Self-hosting** is only a dev `make up`; there is no production
   hardening, invite, backup or TLS guidance for the Docker path.
4. **Local AI** documents the paired-worker path only; `LOCAL_DIRECT`
   and the MLX transcription/vision bridge are undocumented.
5. **Desktop app** has no README section; `desktop/README.md` and
   `docs/desktop-app.md` use a retired product name and an artifact that
   no longer matches the tree. No download is published.
6. **Licence wording conflicts** with the manifest and the allowlist
   (`psycopg` LGPL-3.0 is not allowlisted; the voice-over add-on is
   called GPL in one place and MIT in another).
7. **`make venv` is broken**: it installs a root `requirements.txt`
   that does not exist in the repository.
8. **Repository meta is missing**: no `SECURITY.md`, `CONTRIBUTING.md`,
   issue/PR templates, changelog or published release assets, although
   `docs/RELEASE_CHECKLIST.md` itself lists them as distribution requirements.

---

## 2. Factual gap analysis

Legend: **present** = a new user can act on it; **partial** = exists but
incomplete/contradictory; **missing** = not in the repository.

| # | Area | What the README says now | What a new external user actually needs | State | Evidence |
| --- | --- | --- | --- | --- | --- |
| 1 | What the product is | Positioning, problem, mermaid flow, six capability cards, “What works today” | Mostly adequate; needs a short “what it is not” and the fact that the core loop needs a paired Mac | present | `README.md` lines 8–70, 181–210 |
| 2 | Supported platforms | Only implies macOS (local AI, desktop row) and Docker | An explicit table: server OS, browser, desktop, local AI worker, capture | **missing** | `README.md` never states host OS support; `docs/desktop-app.md` says macOS Apple Silicon |
| 3 | System requirements | “You need Docker, and for local AI an Apple Silicon Mac with Ollama” | CPU, RAM, disk, network, minimum macOS, Docker/Compose versions, model sizing | **missing** | no requirements section; `docs/model-registry-2026-12-05.md` has model sizes only |
| 4 | Install/run the desktop app | One table row: “macOS desktop app · Preview, unsigned and not notarized” | Build commands, real artifact path, macOS minimum, install steps, what the app does, Windows status | **missing** | `desktop/README.md`, `docs/desktop-app.md`, `scripts/package-desktop.sh` |
| 5 | Self-hosted backend | Quick start is `cp .env.example .env && make up`; port overrides; isolation | Production `.env` hardening, invite flow, secrets, backups, health, TLS boundary, updates, DB-per-environment | **partial** | `README.md` 83–118; `RUN.md`; `docs/deploy-web.md`; `docker-compose.yml` |
| 6 | Local AI setup | Ollama + one model; pair with `local/worker_client.py` | MLX transcription/vision bridge, `LOCAL_DIRECT`, model memory sizing, worker install/token expiry | **partial** | `README.md` 83–134; `.env.example`; `docs/worker-mac.md`; `Makefile` |
| 7 | Architecture overview | Directory tree + two paragraphs | Ports, execution modes, request flow, links to the two real architecture docs | **partial** | `README.md` 233–253; `docs/architecture.md`; `docs/architecture-overview.md` |
| 8 | Contributing | Short section: issues/PRs welcome, design skill, workflow, security note | A real contributor guide, bootstrap command, test matrix, security contact, licence gate | **partial** | `README.md` 267–283; no `CONTRIBUTING.md`; `docs/DEVELOPMENT_WORKFLOW.md` is agent-workflow specific |
| 9 | Licence | MIT + `docs/licences.md`; desktop components keep their licences; voice add-on GPL | A manifest that agrees with the allowlist and with itself; SBOM; freshness | **partial / conflicted** | `LICENSE`, `LICENSE_ALLOWLIST`, `docs/licences.md`, `docs/SETUP_KEYS.md` |
| 10 | Troubleshooting | 5-row table | Docker/Colima, ports, invite, worker token expiry, model-too-large, `LOCAL_DIRECT`, backup/restore, source outages | **partial** | `README.md` 168–179; `RUN.md`; `docs/worker-mac.md` |
| 11 | Known limitations | One paragraph + capability table | Windows, unsigned macOS, one-device concurrency, no OAuth, keyless cold-start, GDELT, Urdu ASR, doc drift | **partial** | `README.md` 181–210; `BUILD_STATE.md`; `docs/cycle-9-release-manifest.json` |
| 12 | Repository meta | — | `SECURITY.md`, `CONTRIBUTING.md`, issue/PR templates, changelog, releases/downloads | **missing** | `ls .github` shows only `workflows/`; `docs/RELEASE_CHECKLIST.md` “Distribution” gate |

### 2.1 What the product is — present, minor additions useful

The README does the rare thing well: it states the promise, shows real
screens, and separates “available / preview / experimental / not built”. What it
lacks is a plain statement of the **shape of the system** (a browser app +
an optional Mac that does the heavy work) and of the **non-goals** (it does not
publish, does not provide cloud AI, does not fabricate analytics). Both are implied but never
said, and both are needed to prevent a self-hoster from expecting a hosted service.

### 2.2 Supported platforms — missing

The repository supports more than the README admits, and less than the desktop docs
claim:

- The **Docker stack** (`api`, `worker`, `web`, `relay`, `db`) is
  platform-neutral; `docs/deploy-web.md` additionally documents a **PM2/Node on a
  Linux VPS** path with managed Postgres.
- The **browser app** is any modern browser; the repo’s own acceptance uses
  Playwright Chromium on Ubuntu runners (`.github/workflows/ci.yml`).
- The **macOS desktop app** is a real, packaged Tauri app, but unsigned and
  Apple-Silicon-first; Intel is buildable with a documented limitation.
- The **local AI worker** is macOS-first: `local/worker_client.py` supports
  macOS keychain and Linux `secret-tool`, but the MLX bridge used for
  transcription/vision is Apple Silicon only, and every certified measurement is on
  Apple Silicon. Ollama itself is cross-platform, so text inference on Linux is
  *possible* but **not documented or certified** and must not be advertised.
- **Windows** is explicitly not built (`README.md`, `docs/desktop-app.md`).

### 2.3 System requirements — missing

There is no requirements section anywhere in the public docs. The only measured
hardware statement is `docs/model-registry-2026-12-05.md`: Apple
Silicon M3 Max, 36 GB unified memory, 185 GB free disk, with model
footprints of 2.5 GB (`qwen3:4b`) to 23 GB (`qwen3.6:35b-mlx`).
Runtime versions also disagree across paths and must be reconciled before publishing one
number:

| Path | Runtime | Evidence |
| --- | --- | --- |
| API / worker containers | Python 3.12, `node:22-alpine` web | `api/Dockerfile`, `worker/Dockerfile`, `web/Dockerfile` |
| PM2 deploy path | Python 3.12, Node 20 LTS | `docs/deploy-web.md` |
| CI | Python 3.14 | `.github/workflows/ci.yml` |
| Bundled desktop runtime | Python 3.14.6, Node 24.15.0, PostgreSQL 17.12, FFmpeg 9.1 | `desktop/runtime-dist/runtime-manifest.json` |

### 2.4 Desktop app — missing, and the existing docs are stale

`README.md` has one table row and one architecture line. `desktop/README.md`
and `docs/desktop-app.md` both tell the user to expect
`Clipdesk Missions_0.1.0_aarch64.dmg`, but the Tauri config’s
`productName` is `Clipdesk`, and the recorded artifacts are
`Clipdesk_0.1.0_aarch64.dmg` (`docs/cycle-9-release-manifest.json`;
`docs/mission-018/mission-018.6.md`). `docs/desktop-app.md` also
calls the released build “~2.4 MB”, which is the app bundle, not the
self-contained DMG (315.6 MB in mission-018.6; 335,962,494 bytes in
the cycle-9 manifest). `desktop/README.md`’s `npm install && npm run tauri build`
produces the Tauri app only; the self-contained runtime bundle is
`scripts/package-desktop.sh`. Finally, no artifact is published:
`web/public/downloads/` contains only `.gitkeep`, and
`NEXT_PUBLIC_DOWNLOAD_MAC` / `NEXT_PUBLIC_DOWNLOAD_WINDOWS` are unset in
`.env.example`.

### 2.5 Self-hosted backend — partial

The README’s quick start is the Docker dev stack. What is missing for
a real self-hoster:

- **Secrets.** `docker-compose.yml` ships a dev `SESSION_SECRET`
  (`dev-session-secret-change-me`) and empty `RELAY_HOOK_SECRET` /
  `RELAY_CONTROL_TOKEN`. `.env.example` itself says an empty
  `RELAY_HOOK_SECRET` “fails closed” in production. No README text tells
  the user to set them.
- **Invite gating.** `INVITE_REQUIRED` defaults to `true`
  (`docker-compose.yml`), and sign-up needs an invite
  (`web/app/signup/page.tsx`, `POST /admin/invites`). A new user
  who runs `make create-admin` and then tries to add a second account is stuck unless
  told about **Admin → Invites**.
- **Production env.** `APP_ENV=production` is required for secure cookies and to make
  `EXECUTION_MODE` mandatory; `docker-compose.yml` only defaults
  `APP_ENV=development`.
- **Backups / restore.** `make backup` exists
  (`scripts/backup.sh`, encrypted optional) and `scripts/restore_drill.sh`
  exists, but the README never mentions either.
- **TLS / reverse proxy.** No application Caddyfile is committed
  (only `deploy/searxng/Caddyfile` for the research gateway). The
  operator must terminate TLS; the README should say so rather than imply the
  stack is internet-ready.
- **Database topology.** `RUN.md` documents “one database per environment”
  and `make up-cert`; the README does not.
- **Docker production guide.** `docs/deploy-web.md` is PM2-only and says
  “No Docker is required”; there is no hardened Docker production guide.

What *is* present and correct: the default stack keeps Postgres off the host
(no published port), storage is a local volume, `make up-isolated` gives a
second checkout its own project and volume, and `make clean` refuses to delete a
volume without `DELETE_VOLUMES=1`.

### 2.6 Local AI — partial

The README documents the **paired-worker** path (`REMOTE_WORKER`) and says
“Ollama and at least one model pulled”. Missing:

- **MLX transcription/vision.** `local/worker_client.py` expects a model
  bridge at `MODEL_BRIDGE_URL` (default `http://127.0.0.1:8798`) and
  uses MLX Whisper for transcription; `make setup-engine` and `make mlx-bridge`
  are the real setup and are absent from the README.
- **`LOCAL_DIRECT`.** A keyless stack can run the API’s model calls against
  host Ollama directly; `.env.example` and `api/app/execution.py`
  define the mode, but no user-facing page explains it or the
  `host.docker.internal` requirement.
- **Model sizing / memory.** `.env.example` has
  `MODEL_AVAILABLE_GB=36`; the README never says a 23 GB model
  needs a machine that can hold it.
- **Worker lifecycle.** `make worker-install` (LaunchAgent),
  `make worker-status`, and the exit-78 token-expiry behaviour
  (`docs/worker-mac.md`) are undocumented in the README.

### 2.7 Architecture — partial

The README’s tree is accurate as far as it goes, and two real docs
exist: `docs/architecture.md` (the cloud/desktop split, with a mermaid
diagram and the API contract) and `docs/architecture-overview.md` (components,
queue, device protocol, budgets, providers). Neither is linked from the README.
`docs/architecture-overview.md` also opens by saying it describes a feature
branch (`feat/production-board-fast-research`), which is not a document a stranger
should rely on. The README never states the **ports**, the **execution modes**, or
where state lives (Postgres `jobs` queue, local SSD for media).

### 2.8 Contributing — partial

The README’s section is friendly but thin, and there is no `CONTRIBUTING.md`.
`docs/DEVELOPMENT_WORKFLOW.md` is explicitly about concurrent *agent* sessions
(worktrees, port isolation, commit hooks, an integration owner), not about an external
first-time contributor. There is no issue or PR template (`.github/` contains only
`workflows/`), and the README’s “report vulnerabilities privately to the
maintainer” gives no channel. The design-skill and licence gates it
does mention are real and verified (`.claude/skills/clipdesk-ui/SKILL.md`,
`scripts/check_licenses.py`).

### 2.9 Licence — present but conflicted

`LICENSE` is MIT and `LICENSE_ALLOWLIST` exists. Three concrete
conflicts:

1. `docs/licences.md` lists `psycopg[binary]` 3.2.3 and
   `psycopg-pool` 3.2.3 as **LGPL-3.0**, but
   `LICENSE_ALLOWLIST` contains `LGPL-2.1-or-later` and **not**
   `LGPL-3.0`. `scripts/check_licenses.py` checks the provenance
   manifest and SPDX headers, not `requirements.txt`, so the gate passes while the
   manifest and allowlist disagree.
2. `docs/licences.md` says the FFmpeg build “may include `libx264` (GPL)” and is
   “flagged for legal review before commercial launch”; `README.md` says only
   “the optional voice-over add-on is GPL”.
3. The voice-over licence is stated three ways: `README.md` “GPL”,
   `docs/SETUP_KEYS.md` “`piper-tts` is GPL-3.0-or-later”,
   `docs/licences.md` “Piper voice models … MIT”. Only the voice
   *repository front matter* is MIT; the `piper-tts` package and the
   individual voice cards differ. The README’s single word “GPL” is too blunt and
   the licences page is too reassuring.

`docs/cycle-9-SBOM.md` and `scripts/generate-sbom.py` exist, but the
README links neither.

### 2.10 Troubleshooting — partial

The README table covers device pairing, queued research, script-schema failure,
empty channels and duplicate names. Missing and verifiable: Docker/Colima
startup (`RUN.md`), port conflicts (`RUN.md`), the invite gate,
worker token expiry (exit 78, `docs/worker-mac.md`), a model that does
not fit free memory, `LOCAL_DIRECT` with no model configured
(`api/app/system_status.py` returns `ready: false` with the action),
backup/restore, and the honest source outages (GDELT is repeatedly
unavailable; `docs/LIVE_CERTIFICATION.md`).

### 2.11 Known limitations — partial

The README’s paragraph is honest. It should be extended with the limitations the
repository itself records but the README omits: Windows not built; macOS build
unsigned/un-notarised; one paired computer runs one heavy call at a time; no
Google OAuth credentials; no permitted keyless topic→video route for a cold start
(`BUILD_STATE.md`); paid research providers capped per day; Urdu ASR not measured;
Shorts and vertical reframing are preview/experimental; and `docs/context/*`
describes an older product and is historical.

---

## 3. Verified documentation defects (fix before publishing)

1. **`make venv` is broken.** `Makefile` line 23 runs
   `$(VENV)/bin/python -m pip install -r requirements.txt`, but no root
   `requirements.txt` exists (`git ls-files` shows only `api/`,
   `tests/`, `worker/requirements*.txt`). On a fresh clone the target fails.
   The bootstrap target `$(VENV)/bin/python` does install
   `tests/requirements.txt`, which is why `make accept` works.
2. **Desktop docs use a retired product name and wrong artifact.**
   `desktop/README.md` and `docs/desktop-app.md` say
   `Clipdesk Missions_0.1.0_aarch64.dmg`; the real product name is
   `Clipdesk` (`desktop/src-tauri/tauri.conf.json`) and the recorded
   artifact is `Clipdesk_0.1.0_aarch64.dmg`.
3. **`docs/desktop-app.md` size is wrong.** “~2.4 MB” is the app
   bundle; the self-contained DMG is 315.6 MB / 335,962,494 bytes.
4. **README’s `make up` comment is incomplete.** It says “database, API,
   worker, web”; `docker-compose.yml` also starts `relay` (RTMP 1935,
   RTSP 8554, control API loopback 19997).
5. **README Development assumes `.venv` exists.** It gives
   `.venv/bin/python -m pytest …` with no bootstrap step, and the only
   documented-ish bootstrap (`make venv`) is broken.
6. **Licence manifest/allowlist mismatch** (`psycopg` LGPL-3.0, above).
7. **Voice-over licence wording conflict** (above).
8. **`relay` image is not pinned.** `relay/Dockerfile` uses
   `bluenviron/mediamtx:latest`, unlike the digest-pinned SearXNG images.
   A public project should pin or record the digest.
9. **Runtime version drift** (Python 3.12 containers / 3.14 CI / 3.14.6
   desktop; Node 22 container / 20 LTS PM2) — pick and document one
   supported matrix.
10. **README “hosted beta”** (`README.md` “What leaves your machine”) has no
    corresponding service doc, status page, or data-processing terms. Either document it or
    remove the reference.

---

## 4. Draft text for the missing sections

All commands and paths below were verified to exist. Text in `[square
brackets]` is a placeholder the editor must fill (no invented value).

### 4.1 Supported platforms

```markdown
## Supported platforms

| Surface | Supported | Notes |
| --- | --- | --- |
| Server (API, web, worker, relay, PostgreSQL) | Linux or macOS host with Docker Engine + Compose v2 | The default `make up` runs everything in containers. A non-Docker PM2/Node path is documented in `docs/deploy-web.md`. |
| Browser app | Any current Chromium/Firefox/Safari | The UI is the same build the desktop app embeds. |
| Local AI worker | macOS with Ollama; Apple Silicon for MLX transcription and vision | Pair from **Settings → Devices**. The certified path is Apple Silicon. |
| Desktop app | macOS 13+, Apple Silicon (preview) | Unsigned and not notarised. Intel macOS can be built with a documented limitation. |
| Windows | Not built | Capture is macOS `avfoundation`; see `docs/desktop-app.md`. |
| Cloud/hosted service | Not provided | Clipdesk is self-hosted; there is no hosted tier. |

Ollama itself also runs on Linux, but the Linux local-AI path is neither
documented nor certified here; do not rely on it.
```

### 4.2 System requirements

```markdown
## System requirements

**Server.** Docker Engine with the Compose v2 plugin, and enough RAM for
PostgreSQL plus the web/API/worker containers. The stack itself is small;
the model is not. A self-hoster also needs disk for the database
volume and for `STORAGE_LOCAL_DIR` (recordings are never stored in
Postgres).

**Local AI model.** Model memory is the real requirement. Measured footprints
on the certification machine (Apple Silicon M3 Max, 36 GB unified memory)
are recorded in `docs/model-registry-2026-12-05.md`:

| Model | Footprint | Use |
| --- | --- | --- |
| `qwen3:4b` | ~2.5 GB | fast, mechanical tasks |
| `qwen2.5-coder:14b` | ~9 GB | coding/balanced |
| `qwen3.8:27b-mlx` | ~18 GB | creative, reasoning, vision |
| `qwen3.6:35b-mlx` | ~23 GB | primary creative model |
| `qwen2.5vl:7b` | ~6 GB | vision |

Set `MODEL_AVAILABLE_GB` to the memory you can actually give a model
(default `36` in `.env.example`). A model that does not fit is not loaded;
the router reports the reason instead of silently substituting.

**Network.** The first `make up` pulls `postgres:16-alpine` and builds
`api/`, `worker/`, `web/` and `relay/` images; the host needs registry
access. Pulling a model (`ollama pull …`) is a separate, large download.

**Desktop.** macOS 13+ on Apple Silicon. The self-contained build bundles
Python, Node, PostgreSQL and FFmpeg and extracts them on first launch, so
allow several GB of disk in addition to the ~316 MB installer.
```

### 4.3 Self-hosting the backend

```markdown
## Self-hosting the backend

The Docker stack is the supported self-hosted install. It starts PostgreSQL,
the FastAPI service, the media worker, the Next.js web app and the
streaming relay.

```sh
cp .env.example .env      # .env is gitignored
make up                 # build and start; first run pulls/base-builds images
make create-admin        # prompts for the admin email and password
make doctor             # PASS/FAIL for every connection
```

Open <http://localhost:3100>. Default ports: web `3100`, API `8000`,
worker `8001`, RTMP `1935`, RTSP `8554`; the relay control API is
loopback-only on `19997`. Override the first three with `API_PORT`,
`RELAY_PORT`, `WEB_PORT` (and `RELAY_CONTROL_PORT` for the control port).

### Before exposing it to anyone

1. **Set secrets.** Generate with `openssl rand -hex 32`:
   `SESSION_SECRET`, `RELAY_HOOK_SECRET`, and (if you enable SearXNG)
   `SEARXNG_SECRET` / `SEARXNG_TOKEN`. The compose default
   `SESSION_SECRET` is a development value and must be replaced.
2. **Set `APP_ENV=production`.** This makes cookies Secure and stops the
   development execution-mode default from applying. Production must also set
   `EXECUTION_MODE` explicitly (`LOCAL_DIRECT`, `REMOTE_WORKER`,
   `AUTHORIZED_CLOUD_PROVIDER` or `UNAVAILABLE`).
3. **Sign-up is invite-gated.** `INVITE_REQUIRED` defaults to `true`.
   After `make create-admin`, sign in and create codes under **Admin → Invites**;
   creators register at `/signup?code=…`.
4. **Terminate TLS in front of the stack.** Clipdesk does not serve TLS.
   Put a reverse proxy on `WEB_ORIGIN` and set `COOKIE_SECURE=true`.
5. **Storage.** `STORAGE_DRIVER=local` (default) writes under
   `STORAGE_LOCAL_DIR`; set `STORAGE_DRIVER=s3` and the `S3_*` values for
   S3-compatible object storage. Recordings stay on local disk.
6. **Back up.** `make backup` writes a timestamped, gzipped, optionally
   encrypted dump to `backups/` (`scripts/backup.sh`). Practice a restore with
   `scripts/restore_drill.sh` on a scratch database.
7. **One database per environment.** Never point a development and a production
   stack at one database. Use `make up-isolated` for a second checkout, and
   `make up-cert` for a certification run against `clipdesk_cert`.

Health: `GET /healthz`, `GET /healthz/ready`, `GET /healthz/version`,
`GET /healthz/runtime`; `make status` prints the resolved execution mode and
deployment id. Logs: `make logs` or `docker compose logs <service>`.

Keyless research works out of the box. Optional private SearXNG:

```sh
SEARXNG_SECRET=$(openssl rand -hex 32) SEARXNG_TOKEN=$(openssl rand -hex 32) \
  docker compose -f docker-compose.yml -f docker-compose.searxng.yml up -d
```

Then set `SEARXNG_URL` and `SEARXNG_TOKEN` in `.env`.
```

### 4.4 Local AI setup

```markdown
## Running the models locally

The server orchestrates; the model runs on your machine. There are two supported
topologies.

### A. Paired Mac (default for a keyless stack)

With no cloud provider configured, `make up` selects `REMOTE_WORKER`: model
calls are queued until a paired computer runs them.

1. In the app, open **Settings → Devices** and create a connect code
   (one-time, valid about 10 minutes).
2. Redeem it and start the worker:

   ```sh
   python3 local/worker_client.py connect --api http://localhost:8000 --code <code>
   python3 local/worker_client.py run --api http://localhost:8000 --loop
   ```

   `python3 local/worker_client.py runtime` prints what this computer can do
   (Ollama inventory, MLX bridge, FFmpeg, memory).
3. To start it automatically on login (macOS LaunchAgent):

   ```sh
   make worker-install
   make worker-status
   ```

   `make worker-run` runs the same client in the foreground.

Without a worker, the app says so and queues work; it does not pretend a
run happened. If the stored token expires or is revoked, the client exits `78`
and tells you to re-pair.

**Models.** Install Ollama, then pull a model:

```sh
ollama pull qwen3:8b      # or any tag you prefer
```

The admin **Models & devices** screen can pull a missing model with visible
progress. Leave `WORKER_TEXT_MODEL` / `WORKER_CREATIVE_MODEL` empty and the
computer chooses from what is installed, or set them to pin a tag.

**Transcription and vision.** Speech-to-text and the sampled vision pass use
MLX through a host bridge (Apple Silicon):

```sh
make setup-engine    # one time: Ollama model + mlx-whisper in ~/.clipdesk-engine
make mlx-bridge    # host bridge used by the worker
```

### B. Direct to host Ollama (`LOCAL_DIRECT`)

Run the API’s model calls straight against Ollama on the host, with no
paired worker:

```sh
# .env
EXECUTION_MODE=LOCAL_DIRECT
LLM_PROVIDER=openai
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen3:8b
```

Then `make up`. Inside the container `localhost` is the container itself, so
use `host.docker.internal` (the same convention `OLLAMA_URL` already
uses). `make doctor` should pass the LLM checks. Media jobs still run in the
worker container and still need the MLX bridge for transcription/vision.

### Model memory

A model must fit the memory you report. `.env.example` sets
`MODEL_AVAILABLE_GB=36`; the router will not load a model that does not
fit. See **System requirements** for measured footprints.
```

### 4.5 Desktop app (macOS preview)

```markdown
## Desktop app (macOS preview)

The desktop app is a Tauri shell around the same web app. It adds the
two things a browser cannot do: starting the local stack and recording
the screen. It talks to the same API and database as the browser.

**Status: preview.** The build is **unsigned and not notarised**; macOS
will ask you to confirm the first open. There is no public download
yet — build it from source.

**Build the self-contained app** (macOS host; downloads Node, Python,
PostgreSQL and FFmpeg, then builds the DMG):

```sh
scripts/package-desktop.sh
```

The script prints the `.dmg` path, verifies it with `hdiutil verify`, and
writes `desktop/runtime-dist/runtime-manifest.json`. To build only the Tauri
shell (no bundled runtimes), use `make desktop` or, in `desktop/`,
`npm install && npm run tauri build`.

**Install.** Open the DMG and drag **Clipdesk** to Applications. The first
launch extracts the bundled runtimes into your application-data directory and
starts the local engine.

**Platform limits.** Apple Silicon, macOS 13+. `CLIPDESK_PACKAGE_ARCH=x86_64`
builds an Intel bundle, but `faster-whisper` has no Intel macOS wheel, so
CPU transcription fallback is unavailable there and local Whisper relies on the Apple
Silicon MLX bridge. Screen capture uses macOS `avfoundation`. Windows is not
built. See `docs/desktop-app.md`.
```

### 4.6 Architecture (augment the README section)

```markdown
## Architecture

```
web/        Next.js + TypeScript + Tailwind app, and the launch page at /landing
api/        FastAPI service, research queue and creative pipeline
worker/     clip rendering worker (FFmpeg)
local/      paired-computer client (pairing, heartbeat, telemetry, keep-awake)
desktop/    Tauri app bundling Python, Node, PostgreSQL and FFmpeg
shared/     one OpenAI-compatible LLM client and crypto helpers
skills/     executable skill manifests (SKILL.md + registry.json)
contracts/  openapi.yaml and JSON schemas
docs/       architecture, decisions, research, context
```

The browser talks to a same-origin `/api/*` proxy
(`web/app/api/[...path]/route.ts`), so the session cookie never leaves the
web origin. The API persists everything in PostgreSQL; the job queue is a
`jobs` table with leases, heartbeats and bounded retries, so runs reach an
honest terminal state. Model calls go through one OpenAI-compatible client
(`shared/llm.py`). Inference runs in one of four modes
(`api/app/execution.py`): `LOCAL_DIRECT` (this process), `REMOTE_WORKER`
(a paired computer; the keyless dev default), `AUTHORIZED_CLOUD_PROVIDER`,
`UNAVAILABLE`.

| Port | Service | Default |
| --- | --- | --- |
| 3100 | web | `WEB_PORT` |
| 8000 | API | `API_PORT` |
| 8001 | worker | `RELAY_PORT` |
| 1935 / 8554 | relay RTMP / RTSP | `RELAY_RTMP_PORT` / `RELAY_RTSP_PORT` |
| 19997 | relay control (loopback only) | `RELAY_CONTROL_PORT` |

Media never enters PostgreSQL: recordings and clips stay on local storage
(`STORAGE_LOCAL_DIR` or S3), and only metadata is written back.

Deeper: [`docs/architecture.md`](docs/architecture.md) (why cloud and
desktop are split) and [`docs/architecture-overview.md`](docs/architecture-overview.md)
(components, device protocol, budgets, providers).
```

### 4.7 Contributing

```markdown
## Contributing

Issues and pull requests are welcome. The most useful feedback is on the
research-to-concept step: where the evidence is thin, and where the
critic is too strict or too lenient.

**Set up.** Docker for the stack; Node.js for `web/`; Python for the API,
worker and tests. The test bootstrap creates `.venv` for you:

```sh
python3 -m venv .venv
.venv/bin/pip install -r tests/requirements.txt
```

(Do not use `make venv` yet: its `requirements.txt` path is broken on a clean
checkout.)

**Checks before you push:**

```sh
make doctor                         # stack health, if it is running
make check                        # mock-leak and licence gates
make licence                      # dependency licence audit
make test-isolated               # unit + security on a private database
cd web && npx tsc --noEmit
cd web && npm run build
```

`make accept` runs the acceptance suite against an isolated Compose project
and a throwaway database; it recreates `.venv` automatically.

**UI changes.** Every interface change follows
[`.claude/skills/clipdesk-ui/SKILL.md`](.claude/skills/clipdesk-ui/SKILL.md)
(v6). Read it before touching `web/`.

**Licence.** Clipdesk is MIT. Never import AGPL/GPL/SSPL/EPL/CDDL
source; the allowlist is `LICENSE_ALLOWLIST` and
`python scripts/check_licenses.py` is a CI gate.

**Security.** Report vulnerabilities privately to the maintainer
([contact address — TODO]); do not open a public issue with exploit
detail. Never commit credentials or screenshots of private creator data.

**Workflow.** One worktree per agent, never commit in the shared
checkout: [`docs/DEVELOPMENT_WORKFLOW.md`](docs/DEVELOPMENT_WORKFLOW.md).
Do not commit, push or deploy unless the task authorises it.
```

### 4.8 Security

```markdown
## Security

Scope: the self-hosted stack and the paired local worker. Clipdesk is
local-first: the server orchestrates, and model inference, recordings and
transcripts stay on the operator’s machine unless a cloud provider is
explicitly configured.

- Sessions are hashed with a keyed secret; cookies are HttpOnly and
  SameSite=Lax; sign-up is invite-gated by default.
- API keys are encrypted at rest and never returned in full.
- Research connectors validate URLs against SSRF (private/loopback ranges are
  refused) and enforce response size caps.
- Uploads are chunked and type-checked; media probing rejects
  unsupported or oversized inputs.
- The local API binds loopback; the relay control API is loopback-only.

Report vulnerabilities privately to the maintainer
([contact address — TODO]); do not open a public issue with exploit
detail. The full threat model is in
[`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md).
```

### 4.9 Troubleshooting additions

```markdown
| Symptom | What it means | What to do |
| --- | --- | --- |
| `make up` says a port is already in use | 3100 / 8000 / 8001 / 19997 is taken | Stop the other service, or set `API_PORT` / `RELAY_PORT` / `WEB_PORT` / `RELAY_CONTROL_PORT` |
| Docker Desktop will not start | daemon is down | Use Colima: `colima start --runtime docker`, then `docker context use colima` |
| A service will not start | build or runtime failure | `docker compose logs <service>`, then `make doctor` |
| Cannot sign up | `INVITE_REQUIRED=true` | An admin creates a code at **Admin → Invites**; register at `/signup?code=…` |
| Worker exits immediately with code 78 | stored token expired or was revoked | Re-pair in **Settings → Devices** (`docs/worker-mac.md`) |
| Model not loaded / router reports no fit | model exceeds `MODEL_AVAILABLE_GB` | Pull a smaller model or raise the memory budget |
| `LOCAL_DIRECT` reports not ready | `LLM_BASE_URL` / `LLM_MODEL` missing or wrong host | Use `http://host.docker.internal:11434/v1` from inside the container; run `make doctor` |
| Research returns no videos on a brand-new topic | no permitted keyless topic→video route | Add a YouTube Data API key, or a reference channel; the app reports the limitation instead of inventing results |
| GDELT unavailable | provider rate-limit / network | The run records the source as unavailable; other lanes continue |
| Need last-resort recovery | orphaned jobs / stale leases | `GET/POST /admin/reconcile` (dry-run by default) |
```

### 4.10 Known limitations

```markdown
## Known limitations

- **One heavy model call at a time.** A paired computer runs one heavy
  model call at a time, so autonomous missions queue behind each other
  and behind interactive work.
- **Local AI is Apple Silicon.** MLX transcription/vision is Apple Silicon
  only; Ollama text inference is cross-platform but only the Apple
  Silicon path is certified.
- **Desktop is a preview.** The macOS app is unsigned and not notarised;
  Windows is not built; screen capture is macOS-only.
- **No Google OAuth.** YouTube channel OAuth is unproven; channel creation
  works keylessly as a *planned* channel.
- **No keyless cold-start video discovery.** A brand-new topic with no
  reference channel has no permitted keyless route to videos; the app says
  so rather than inventing results.
- **Paid research is capped** per run and per day; keyless sources are
  free but some (GDELT) are frequently unavailable.
- **Shorts and vertical reframing** are preview/experimental.
- **Urdu ASR is not measured**; do not claim transcription quality for
  Urdu.
- **No fabricated analytics.** CTR, retention and revenue stay empty unless a
  provider returns them.
```

---

## 5. Claims the repository cannot currently support

Do **not** put these in the README, a landing page, a release note or a
repository description until the underlying work lands. Each is either contradicted by
the tree or explicitly recorded as not done.

1. **Windows support of any kind.** `README.md` says “Windows … ⚪ Not
   built”; `docs/desktop-app.md` gives configuration-only build notes; there is no
   Windows runner and no installer artifact.
2. **A signed or notarised macOS app.** `docs/cycle-9-release-manifest.json`
   records `signed: false`, `notarised: false`,
   `distributionStatus: INTERNAL_ENGINEERING_ONLY`; `docs/mission-018/mission-018.6.md`
   says “Unsigned / ad-hoc. No signing credentials and no notarization.”
3. **A publicly downloadable release.** `web/public/downloads/` contains only
   `.gitkeep`; `NEXT_PUBLIC_DOWNLOAD_MAC` / `NEXT_PUBLIC_DOWNLOAD_WINDOWS`
   are unset; `docs/desktop-app.md` says `/landing` shows an honest
   placeholder until they are filled.
4. **“One command, works anywhere.”** `make up` needs a Docker
   host with registry access to pull `postgres:16-alpine` and build four
   images; local AI needs Apple Silicon; there is no published minimum
   hardware. `PROGRESS.md` records environments where “Docker builds
   cannot pull base images here.”
5. **Linux local AI / MLX.** The MLX bridge is Apple Silicon only;
   `docs/model-registry-2026-12-05.md` certifies an M3 Max. Ollama on Linux is
   possible but undocumented and uncertified.
6. **Urdu ASR quality.** Recorded as NOT MEASURED in
   `docs/cycle-9-release-manifest.json` and `PROGRESS.md`.
7. **A fully permissive, GPL-free dependency tree.** `psycopg` is
   LGPL-3.0 in `docs/licences.md` but not in
   `LICENSE_ALLOWLIST`; FFmpeg may bundle GPL `libx264`; the
   voice-over add-on’s licence is stated inconsistently. The licence gate
   does not scan `requirements.txt`, so it will not catch this.
8. **“The licence gate audits all dependencies.”** `docs/licences.md` says
   transitive dependencies are not individually audited; `scripts/check_licenses.py`
   checks the provenance manifest, SPDX headers and advisory `cargo about`.
9. **YouTube channel OAuth.** `PROJECT_CONTEXT.md`: “No Google OAuth
   credentials, so YouTube channel OAuth is unproven.”
10. **A hosted/cloud tier.** `README.md` mentions a “hosted beta”, but
    there is no service doc, status page, or data-processing terms;
    `PROJECT_CONTEXT.md` calls the VPS the production deployment, not a
    product tier.
11. **A hardened Docker production deployment.** No production Docker guide
    exists; `docs/deploy-web.md` is PM2-only; `relay/Dockerfile`
    even uses an unpinned `:latest` image.
12. **“Docs are current.”** `docs/context/*` describes an older product;
    `docs/architecture-overview.md` describes a feature branch; `PROJECT_CONTEXT.md`
    was last updated 2026-12-04 while `BUILD_STATE.md` is newer. `BUILD_STATE.md`
    itself says it is the single current truth.
13. **Guaranteed speed.** The 3–5 minute script / 5–8 minute
    package figures are measured on an idle M3 Max and are already
    qualified in `README.md`; `BUILD_STATE.md` records runs that
    passed 900 s under contention. Never present them as an SLA.
14. **Keyless cold-start video discovery.** `BUILD_STATE.md` is conclusive that
    no permitted keyless topic→video route exists without a seed; the
    app reports the limitation.
15. **Automatic publishing and thumbnail image generation.** `README.md`
    lists both as “⚪ Not built”.

---

## 6. Suggested order of work

1. Fix `make venv` (point `requirements.txt` at the real
   files, or change the target to `tests/requirements.txt`), and add the
   missing bootstrap line to the README Development section.
2. Add **Supported platforms** and **System requirements** to the README;
   reconcile the Python/Node version matrix first.
3. Add **Self-hosting** (secrets, invite, backup, TLS boundary,
   DB-per-environment) and a real **Security** contact.
4. Add **Local AI** (both topologies, MLX bridge, model memory).
5. Fix `desktop/README.md` / `docs/desktop-app.md` names and artifact;
   decide whether to publish a release or change the status to “no download yet”.
6. Reconcile the licence manifest/allowlist and the voice-over wording; document
   what `check_licenses.py` does and does not cover.
7. Add `CONTRIBUTING.md`, `SECURITY.md`, issue/PR templates and a
   changelog; `docs/RELEASE_CHECKLIST.md` already requires them.

---

## 7. Appendix — verification log

Commands and paths below were checked to exist in the working tree on
2026-12-14. Nothing was executed beyond read-only `ls`, `find`,
`grep`, `sed -n`, `git ls-files`, `git remote -v` and `make -n`.

**Top-level files:** `README.md`, `LICENSE`, `LICENSE_ALLOWLIST`,
`AGENTS.md`, `CLAUDE.md`, `BUILD_STATE.md`, `PROGRESS.md`,
`PROJECT_CONTEXT.md`, `RUN.md`, `Makefile`, `docker-compose.yml`,
`docker-compose.cert.yml`, `docker-compose.dev.yml`,
`docker-compose.searxng.yml`, `docker-compose.test.yml`, `.env.example`,
`.gitignore`, `pytest.ini`, `requirements.txt` (absent at root).

**Scripts:** `scripts/package-desktop.sh`, `scripts/dev_stack.sh`,
`scripts/check_licenses.py`, `scripts/backup.sh`, `scripts/restore_drill.sh`,
`scripts/install-worker-launchd.sh`, `scripts/worker-status.sh`,
`scripts/generate-sbom.py`, `tests/licence_check.py`.

**Desktop:** `desktop/README.md`, `desktop/package.json`,
`desktop/src-tauri/tauri.conf.json`, `desktop/runtime-dist/runtime-manifest.json`,
`desktop/runtime-dist/{app,web-standalone,runtime,runtime-*.tar.gz}`,
`docs/desktop-app.md`, `docs/cycle-9-release-manifest.json`,
`docs/mission-018/mission-018.6.md`,
`docs/mission-018/provenance/{upstream-sources.json,NOTICE.md,LICENSES/}`.

**Local AI:** `local/worker_client.py` (argparse actions `connect`, `pair`,
`heartbeat`, `run`, `rotate`, `capabilities`, `runtime`, `telemetry`;
`--api`, `--code`, `--loop`), `local/mlx_bridge.py`,
`Makefile` targets `setup-engine`, `mlx-bridge`, `worker-install`,
`worker-status`, `worker-run`, `vision-model`, `vision-run`.

**Makefile targets cited:** `up`, `down`, `status`, `up-isolated`,
`down-isolated`, `clean`, `logs`, `doctor`, `create-admin`,
`check`, `licence`, `test-isolated`, `accept`, `web-accept`,
`backup`, `contract`, `types`, `desktop`, `voice`, `up-cert`,
`down-cert`, `venv` (broken; see §3).

**API / web paths cited:** `api/app/main.py` (`/healthz`,
`/healthz/ready`, `/healthz/version`, `/healthz/runtime`),
`api/app/system_status.py` (`/system/status`), `api/app/execution.py`,
`api/app/config.py`, `api/app/ai.py`, `api/app/migrations/` (102 files),
`web/app/api/[...path]/route.ts`, `web/app/admin/invites/page.tsx`,
`web/app/signup/page.tsx`, `web/app/settings/devices/`,
`web/app/director/[ideaId]/`, `web/app/production/teleprompter/[ideaId]/`,
`web/app/scripts/page.tsx`, `web/app/channels/new/page.tsx`.

**Not run:** no builds, no `make up`, no tests, no Docker, no
`scripts/package-desktop.sh`. Commands are reported as they appear in the Makefile
or scripts, not as executed and verified end to end.
