<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/public/landing/brand/clipdesk-lockup-dark.png">
    <img src="web/public/landing/brand/clipdesk-lockup-light.png" alt="Clipdesk" width="360">
  </picture>
</p>

<h1 align="center">Never run out of great video ideas.</h1>

<p align="center">
  <b>Clipdesk is an open-source creative brain for your channel.</b><br>
  It researches videos, invents original ideas and writes complete scripts,<br>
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
    C --> D[Invent<br>4–6 original concepts]
    D --> E[Write<br>a complete script]
    E --> F[Produce<br>plan · PDF · teleprompter]
    F --> G[Learn<br>from what you approve]
    G -.-> B
```

| | |
| --- | --- |
| **Research with proof** | Video-first research across public sources. Every idea cites real, dated evidence. Anything that cannot be measured is shown as *unavailable*, never guessed. |
| **Ideas worth filming** | Four to six differentiated concepts per run, each with a mechanism, a twist and a payoff. A deterministic critic rejects generic angles before a model can keep them. |
| **Scripts you can record** | Scene by scene: what to say, what to show, what to do, where the humor or twist lands, and how to edit it. Factual claims are checked against the stored evidence. |
| **Production, not an essay** | A version-bound production PDF, a shot list and a teleprompter. |
| **Channels that learn** | A persona and strategy per channel, versioned and reversible. Your approvals, rejections and reasons steer the next round. |
| **Your machine** | A paired Mac runs open-weight models through Ollama or MLX. The server only orchestrates. |

<p align="center">
  <img src="web/public/landing/product/idea-script.webp" alt="A Clipdesk idea with its hook, narrative beats and shot list" width="49%">
  <img src="web/public/landing/product/teleprompter.webp" alt="The Clipdesk teleprompter showing a script ready to record" width="49%">
</p>
<p align="center"><sub>Real screens from the app, captured during certification runs.</sub></p>

## Quick start

You need Docker, and for local AI an Apple Silicon Mac with
[Ollama](https://ollama.com) and at least one model pulled.

```sh
git clone https://github.com/aneebiqbal/dare-engine.git
cd dare-engine
cp .env.example .env   # local defaults; .env is gitignored
make up                # database, API, worker, web
make create-admin      # prompts for an email and password
```

Open <http://localhost:3100> and sign in. Stop everything with `make down`.

**Pair your computer** so it can run the models:

1. In the app, go to **Settings → Devices** and create a connect code (valid for 10 minutes).
2. Redeem it and start the worker:

   ```sh
   python3 local/worker_client.py connect --api http://localhost:8000 --code <code>
   python3 local/worker_client.py run --api http://localhost:8000 --loop
   ```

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

**Measured, not promised.** On an M3 Max with a 27B model: about 3.4 minutes to
a first idea and about 8.5 minutes to a complete script. Smaller models are
faster and less capable. Clipdesk never predicts or guarantees views, and it
never invents CTR, retention or revenue.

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
- **Your choice:** self-host and the database lives on your computer. On the
  hosted beta, plans and scripts are stored on its server.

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
