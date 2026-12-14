<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/public/landing/brand/clipdesk-lockup-dark.png">
    <img src="web/public/landing/brand/clipdesk-lockup-light.png" alt="Clipdesk" width="360">
  </picture>
</p>

<h1 align="center">Never run out of great video ideas.</h1>

<p align="center">
  <b>Clipdesk is an open-source creative brain for your channel.</b><br>
  It researches what your audience wants, ranks private premises into one<br>
  selected video, writes a complete script and prepares it for production —<br>
  with the AI running on your own Mac instead of someone else's cloud.
</p>

<p align="center">
  <a href="#quick-start"><b>Quick start</b></a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#what-works-today">What works today</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="docs/">Docs</a>
</p>

<p align="center">
  <img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-151515?style=flat-square&labelColor=151515&color=D4FF45">
  <img alt="Local-first" src="https://img.shields.io/badge/AI-runs%20on%20your%20Mac-151515?style=flat-square&labelColor=151515&color=D4FF45">
  <img alt="Stack" src="https://img.shields.io/badge/stack-FastAPI%20·%20Next.js%20·%20PostgreSQL%20·%20Ollama-151515?style=flat-square&labelColor=151515&color=F5F2EA">
  <img alt="Status: early beta" src="https://img.shields.io/badge/status-early%20beta-151515?style=flat-square&labelColor=151515&color=FF725E">
</p>

<p align="center">
  <img src="web/public/landing/og/og-default.png" alt="Clipdesk: never run out of great video ideas" width="820">
</p>

---

## The problem

The hardest part of creating is knowing what to create. Forty tabs, three
half-ideas, zero scripts. Clipdesk does that work while you are busy making
things, and hands you one direction you actually want to film.

## How it works

```mermaid
flowchart LR
    A([Your channel<br>and a topic]) --> B[Research<br>videos first]
    B --> C[Understand<br>what audiences ask]
    C --> D[Rank 8–10 private<br>premises into one winner]
    D --> E[Write one<br>complete script]
    E --> F[Produce<br>plan · PDF · teleprompter]
    F --> G[Learn<br>from what you approve]
    G -.-> B
```

| | |
| --- | --- |
| **Research with proof** | Video-first research across public sources. Every idea cites real, dated evidence. Anything that cannot be measured is shown as *unavailable*, never guessed. |
| **One winner, not a flood** | Each mission develops 8–10 genuinely distinct private premises, ranks them against your channel's persona, and selects **one** winner. Only that winner becomes a creator-facing script; the rest stay private. Off-channel subjects are rejected before any expensive generation. |
| **Scripts you can record** | Scene by scene: what to say, what to show, what to do, where the humor or twist lands, and how to edit it. Factual claims are checked against the stored evidence. |
| **Production, not an essay** | A version-bound production PDF, a shot list and a teleprompter. |
| **Channels that learn** | A persona and strategy per channel, versioned and reversible. Your approvals, rejections and reasons steer the next round. |
| **Your machine** | A paired Mac runs open-weight models through Ollama or MLX. The server only orchestrates. |

<p align="center">
  <img src="web/public/landing/product/idea-script.webp" alt="A Clipdesk idea with its hook, narrative beats and shot list" width="49%">
  <img src="web/public/landing/product/teleprompter.webp" alt="The Clipdesk teleprompter showing a script ready to record" width="49%">
</p>
<p align="center"><sub>Real screens from the app, captured during certification runs.</sub></p>

<p align="center">
  <img src="docs/mission-010/after/today-desktop-light.png" alt="The Today desk: one honest next action, the live Brain state and the chosen video" width="32%">
  <img src="docs/mission-010/after/brain-desktop-light.png" alt="The Brain: what it is doing, what isn ready, what needs you" width="32%">
  <img src="docs/mission-010/after/channel-phone-dark.png" alt="A channel home on a phone: next action, best ideas, needs you" width="32%">
</p>
<p align="center"><sub>Current app screens, captured from the running product on the isolated certification database.</sub></p>

**Sample deliverable.** A real production dossier rendered from a stored
script: [`docs/screens/pdf/dossier-english-stored.pdf`](docs/screens/pdf/dossier-english-stored.pdf).
More captures live in [`docs/ui/screenshots/`](docs/ui/screenshots/).

## Quick start

You need Docker, and for local AI an Apple Silicon Mac with
[Ollama](https://ollama.com) and at least one model pulled.

```sh
git clone https://github.com/aneebiqbal/dare-engine.git
cd dare-engine
cp .env.example .env   # local defaults; .env is gitignored
make up                # database, API, worker, web, relay
make create-admin      # prompts for an email and password
```

Open <http://localhost:3100> and sign in. Stop everything with `make down`.

The published ports can be changed without editing the compose file, which is
useful when you run more than one checkout on one machine:

```sh
API_PORT=8050 RELAY_PORT=8051 WEB_PORT=3120 make up
```

> **One machine, one stack.** The compose project is named `clipdesk` and its
> database lives in the `clipdesk_pgdata` volume, so two checkouts that run
> `make up` on the same host share one database. For a second checkout, a test
> machine or a clean-room run, use the isolated target — it gets its own
> project and its own volume, and can never touch another install's data:
>
> ```sh
> make up-isolated      # project clipdesk-<directory>, volume …_pgdata
> make down-isolated
> ```
>
> `make clean` refuses to remove a database volume unless you set
> `DELETE_VOLUMES=1`, so a typo cannot delete a real creator's work. Ports are
> configurable with `API_PORT`, `RELAY_PORT` and `WEB_PORT`.

**No YouTube key?** You do not need one. Create the channel without pasting a
channel URL and Clipdesk records it as a *planned* channel, or choose the
manual-draft path in the channel wizard. Research then uses the keyless sources
(RSS, Hacker News, Stack Exchange, SearXNG) and says which sources it actually
read.

**Pair your computer** so it can run the models:

1. In the app, go to **Settings → Devices** and create a connect code (valid for 10 minutes).
2. Redeem it and start the worker:

   ```sh
   python3 local/worker_client.py connect --api http://localhost:8000 --code <code>
   python3 local/worker_client.py run --api http://localhost:8000 --loop
   ```

## Supported platforms

| Surface | Supported | Notes |
| --- | --- | --- |
| Server (API, web, worker, relay, PostgreSQL) | Linux or macOS host with Docker Engine + Compose v2 | The default `make up` runs everything in containers. A non-Docker path is documented in `docs/deploy-web.md`. |
| Browser app | Any current Chromium, Firefox or Safari | The UI is the same build the desktop app embeds. |
| Local AI worker | macOS with Ollama; Apple Silicon for MLX transcription and vision | Pair from **Settings → Devices**. The certified path is Apple Silicon. |
| Desktop app | macOS 13+, Apple Silicon (preview) | Unsigned and not notarised. An Intel macOS build exists with a documented limitation. |
| Windows | Not built | Capture is macOS `avfoundation`; see `docs/desktop-app.md`. |
| Cloud/hosted service | Not provided | Clipdesk is self-hosted; there is no hosted tier. |

Ollama also runs on Linux, but the Linux local-AI path is neither documented nor
certified here; do not rely on it.

## System requirements

**Server.** Docker Engine with the Compose v2 plugin, and enough RAM for
PostgreSQL plus the web, API and worker containers. The stack itself is small;
the model is not. You also need disk for the database volume and for
`STORAGE_LOCAL_DIR` (recordings are never stored in PostgreSQL).

**Local AI model.** Model memory is the real requirement. Measured footprints
on the certification machine (Apple Silicon M3 Max, 36 GB unified memory) are
recorded in `docs/model-registry-2026-12-05.md`:

| Model | Footprint | Use |
| --- | --- | --- |
| `qwen3:4b` | ~2.5 GB | fast, mechanical tasks |
| `qwen2.5-coder:14b` | ~9 GB | coding/balanced |
| `qwen3.8:27b-mlx` | ~18 GB | creative, reasoning, vision |
| `qwen3.6:35b-mlx` | ~23 GB | primary creative model |
| `qwen2.5vl:7b` | ~6 GB | vision |

Set `MODEL_AVAILABLE_GB` to the memory you can actually give a model (default
`36` in `.env.example`). A model that does not fit is not loaded; the router
reports the reason instead of silently substituting.

**Desktop.** macOS 13+ on Apple Silicon. The self-contained build bundles
Python, Node, PostgreSQL and FFmpeg and extracts them on first launch, so allow
several GB of disk in addition to the installer.

## Your first video

1. **Add a channel** — name it and describe who it is for. Clipdesk builds a
   persona and strategy from what you say, and never invents an audience you
   did not describe.
2. **Pick an interest** — a subject you want videos about. Research is bounded
   to it, and anything off-channel is rejected before a script is written.
3. **Research** — start a run on the channel. Clipdesk retrieves public,
   keyless sources (RSS, Hacker News, Stack Exchange, SearXNG) and cites what it
   used. No paid key is required.
4. **Read the one winner** — the mission ranks 8–10 private premises and writes
   a complete script for the winner. It appears in **Scripts**; the losers stay
   private.
5. **Approve and film** — open the script, clear the fact check, approve it, and
   the teleprompter, shooting guide and production PDF are ready.

Every experiment is labelled as proposed until you record it, so Clipdesk never
states a result that has not happened.

## First-run checklist

1. **Create a channel** on `/channels/new` and describe who it is for.
2. **Add one interest** — a subject you actually want videos about.
3. **Pair a computer** under **Settings → Devices** (see Quick start). Without a
   worker, Today, Brain and the channel home say so plainly and queue the work
   instead of pretending it ran.
4. **Run research** on the channel, or start the daily discovery.
5. **Open the winner** in Ideas, like or dislike the rest, and develop the one
   you want into a script.
6. **Open Director** (`/director/{idea}`) for the seven-stage production plan.
7. **Record** with the teleprompter; scene progress persists across a refresh.

## Troubleshooting

| Symptom | What it means | What to do |
| --- | --- | --- |
| "Computer not connected" / "No local worker paired" | No paired device is online, so device-bound jobs are queued | Pair a device in **Settings → Devices**; queued work resumes when it connects |
| Research stays "waiting" | The run is queued behind another job or a worker | Open **Brain → Needs attention** or the Activity panel and retry/resume |
| "Script failed" / "no valid script outline" | The model returned nothing the schema accepts | Open the idea and retry; the claim gates are never weakened to force a pass |
| A channel shows no ideas | No research has completed for it yet | Run research, or check the channel's interests |
| Two channels share a name | They are different channels | The handle under the name disambiguates them |

Every failed run keeps its partial work and offers a real retry, resume or
restart from the page that shows it. Nothing is silently deleted.

## What works today

Clipdesk is an early engineering beta. This table is the honest version.

| Capability | Status |
| --- | --- |
| Research across public sources, with cited evidence | ✅ Available |
| YouTube video discovery (metadata only, nothing is downloaded) | ✅ Available, needs your own free YouTube Data API key |
| Original idea invention with a critic | ✅ Available |
| Complete scripts, claim check, production PDF, teleprompter | ✅ Available |
| Channel personas, versions, multiple channels | ✅ Available |
| Learning from your feedback | ✅ Available. It does not read private analytics |
| Local models through Ollama and MLX | ✅ Available on Apple Silicon |
| Shorts: local transcription, moment detection, captions, 9:16 render | 🟠 Preview |
| Vertical reframing | 🟣 Experimental |
| macOS desktop app | 🟠 Preview, unsigned and not notarized |
| Windows, automatic publishing, thumbnail image generation | ⚪ Not built |

## Desktop app (macOS preview)

The desktop app is a Tauri shell around the same web app. It adds the two
things a browser cannot do: starting the local stack and recording the screen.
It talks to the same API and database as the browser.

**Status: preview.** The build is **unsigned and not notarised**; macOS will ask
you to confirm the first open. There is no public download yet — build it from
source.

```sh
scripts/package-desktop.sh   # downloads Node, Python, PostgreSQL and FFmpeg, then builds the DMG
```

The script prints the `.dmg` path, verifies it with `hdiutil verify`, and writes
`desktop/runtime-dist/runtime-manifest.json`. To build only the Tauri shell (no
bundled runtimes), use `make desktop`.

**Install.** Open the DMG and drag **Clipdesk** to Applications. The first
launch extracts the bundled runtimes into your application-data directory and
starts the local engine.

**Platform limits.** Apple Silicon, macOS 13+. `CLIPDESK_PACKAGE_ARCH=x86_64`
builds an Intel bundle, but `faster-whisper` has no Intel macOS wheel, so the
CPU transcription fallback is unavailable there and local Whisper relies on the
Apple Silicon MLX bridge. Screen capture uses macOS `avfoundation`. Windows is
not built. See `docs/desktop-app.md`.

**Measured, not promised.** A mission targets a complete, readable script in
3–5 minutes and a full production package in 5–8 minutes on an idle M3 Max.
Real numbers depend on the model, the research sources and whether other work
is sharing the Mac; the app reports its own queue, parked and inference time
for every run rather than a marketing figure. Clipdesk never predicts or
guarantees views, and it never invents CTR, retention or revenue.

**Known limitations.** One paired computer runs one heavy model call at a time,
so autonomous missions queue behind each other and behind anything you ask for.
Paid research providers are capped per day. A script whose evidence is thin is
labelled exploratory rather than presented as proven. Shorts rendering and the
macOS desktop app are previews.

## Research sources

Free first, and optional.

| Source | Key needed |
| --- | --- |
| StackExchange, GitHub, GDELT, RSS / Atom, self-hosted SearXNG | None |
| YouTube Data API | Your own free key |
| Reddit, Tavily, Exa, Firecrawl, Brave | Optional, your own keys |

Keys are added on the admin setup page, encrypted at rest and never shown in
full. Paid providers are capped per run and per day. Ranking, clustering,
audience analysis and writing all run on your local model.

## What leaves your machine

- **Leaves:** search queries, to the research sources you enable.
- **Stays:** model inference, recordings and transcripts.
- **Your choice:** Clipdesk is self-hosted, so the database lives on your
  computer. There is no hosted tier.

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

The job queue is a PostgreSQL table with leases, heartbeats and bounded
retries, so every run reaches an honest terminal state. Skills declare a
capability, and a model router picks a verified model that fits free memory.

Current context: [`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md) ·
Verification log: [`BUILD_STATE.md`](BUILD_STATE.md) ·
Launch page ledger: [`docs/landing/EXECUTION_LEDGER.md`](docs/landing/EXECUTION_LEDGER.md)

## Development

```sh
make venv        # creates .venv and installs the API requirements
make doctor      # environment and connection checks
make check       # mock-leak and licence gates
.venv/bin/python -m pytest tests/unit -q -p no:cacheprovider
cd web && npx tsc --noEmit -p .
```

Run the unit tests against a scratch database, not a shared one; see
[`BUILD_STATE.md`](BUILD_STATE.md) for the exact environment.

## Contributing

Issues and pull requests are welcome. The most useful feedback right now is on
the research-to-concept step: where the evidence is thin, and where the critic
is too strict or too lenient.

- **Design system.** Every UI change follows
  [`.claude/skills/clipdesk-ui/SKILL.md`](.claude/skills/clipdesk-ui/SKILL.md)
  (v6). Read it before touching `web/`; it is the enforceable design contract.
- **Workflow.** One worktree per agent, never commit in the shared checkout:
  [`docs/DEVELOPMENT_WORKFLOW.md`](docs/DEVELOPMENT_WORKFLOW.md).
- **Security.** Report vulnerabilities privately to the maintainer; do not open
  a public issue with exploit detail. Never commit credentials or screenshots
  of private creator data.
- [Report a bug or ask a question](https://github.com/aneebiqbal/dare-engine/issues/new)
- [Read the docs](docs/)
- [Brand assets](web/public/landing/brand/)

## Licence

[MIT](LICENSE) © 2026 Breakthrough Pulse. Use it, modify it and host it
yourself. Bundled desktop components keep their own licences
([`docs/licences.md`](docs/licences.md)), and the optional voice-over add-on is
GPL and off by default.

---

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/public/landing/brand/clipdesk-mark-on-dark.svg">
    <img src="web/public/landing/brand/clipdesk-mark.svg" alt="" width="28">
  </picture><br>
  <sub>Built by Breakthrough Pulse for people who actually create.</sub><br>
  <sub><b>Go make something worth watching.</b></sub>
</p>
