# Clipdesk

**The local-first creator operating system.** Connect your Mac, describe an
objective, and Clipdesk coordinates research, creative invention, scriptwriting,
production and learning — with the inference running on your own Apple Silicon,
not in someone else's cloud.

Research is evidence-first: every idea cites real, dated sources, and anything
that cannot be measured is shown as **unavailable**, never guessed.

![stack](https://img.shields.io/badge/stack-FastAPI%20%C2%B7%20Next.js%20%C2%B7%20PostgreSQL%20%C2%B7%20Ollama-2b2b2b)
![license](https://img.shields.io/badge/license-MIT-087F75)
![tests](https://img.shields.io/badge/unit-1335%20passed-3658A8)

## What it does

- **Research with proof** — YouTube Data API (views, likes, comment counts, top
  comments), Reddit, StackExchange, GitHub, GDELT, RSS/Atom, SearXNG and
  Trafilatura, all budgeted and cached. See
  [`docs/research/open-source-video-research-stack-2026-12-04.md`](docs/research/open-source-video-research-stack-2026-12-04.md).
- **"What to make today"** — a daily prompt that rebuilds the research model on
  real data and ranks by actual video performance:
  [`docs/research/REBUILD_PROMPT.md`](docs/research/REBUILD_PROMPT.md).
- **Creative invention** — a deterministic critic plus local models produce
  4–5 differentiated, filmable concepts with mechanism, humor, twist and payoff.
- **Full scripts** — scene-based narration with WHAT TO SAY / WHAT TO SHOW /
  WHAT TO DO / HUMOR OR TWIST / EDITING DIRECTION, plus version-bound PDFs.
- **Mission control** — a durable job queue with leases, heartbeats, bounded
  retries and honest terminal states; an Execution Center streams every parent
  run and child model call.
- **Local compute** — a paired Mac runs the models (Ollama / MLX), reports live
  hardware telemetry and keeps itself awake only while working.
- **Channels that learn** — per-channel persona, strategy, topics and creative
  memory; feedback signals steer future ideas.

## Quick start

```sh
cp .env.example .env   # local defaults; .env is gitignored
make up                # database, API, worker, web
make create-admin      # prompts for email and password
```

Open http://localhost:3100 and sign in. Stop with `make down`.

Model calls route to a paired computer by default
(`EXECUTION_MODE_DEFAULT=REMOTE_WORKER`). Pair the machine you are on (needs
[Ollama](https://ollama.com) with at least one model pulled):

1. **Settings → Devices** → create a connect code (valid 10 minutes).
2. Redeem it and start the loop:

   ```sh
   python3 local/worker_client.py connect --api http://localhost:8000 --code <code>
   python3 local/worker_client.py run --api http://localhost:8000 --loop
   ```

## Research sources

Free-first and optional. With no keys, the keyless sources (GDELT, RSS,
StackExchange, GitHub) answer. Add YouTube, Reddit, Tavily, Exa, Firecrawl or
Brave on the admin setup page; keys are encrypted at rest and never shown in
full. Paid providers are capped per run and per day and ledgered.

The intelligence that ranks, clusters, extracts audience problems and writes the
script runs **locally** — unlimited, offline and quota-free.

## Architecture

```
web/       Next.js + TypeScript + Tailwind app
api/       FastAPI service, research queue and creative pipeline
worker/    clip rendering worker (FFmpeg)
local/     paired-computer client (pairing, heartbeat, telemetry, keep-awake)
desktop/   Tauri app bundling Python, Node, PostgreSQL and FFmpeg
shared/    one OpenAI-compatible LLM client and crypto helpers
skills/    executable skill manifests (SKILL.md + registry.json)
contracts/ openapi.yaml and JSON schemas
docs/      architecture, decisions, research, context
```

Current context: [`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md).
Verification log: [`BUILD_STATE.md`](BUILD_STATE.md).

## Tests

```sh
make doctor      # environment and connection checks
make check       # mock-leak + licence gates
.venv/bin/python -m pytest tests/unit -q -p no:cacheprovider
cd web && npx tsc --noEmit -p .
```

## Licence

MIT — see [`LICENSE`](LICENSE). Some bundled desktop components carry their own
licences; see [`docs/licences.md`](docs/licences.md). Voice-over is an optional
GPL add-on, off by default.

## Status

Private engineering beta. Public distribution is blocked (unsigned macOS app).
Numbers here were measured on the owner's machine; nothing is fabricated.
