# Start here

Clipdesk is a creator's second brain: it researches what your audience wants,
ranks private premises into one selected video, writes a complete script and
prepares it for production — with the AI running on your own Mac.

The canonical quick start is the [`README`](../README.md#quick-start). This page
is the same path as screens, plus the first-user journey.

## The fastest path: all-in-one on one Mac

```sh
cp .env.example .env      # local defaults; .env is gitignored
make up                   # database, API, worker, web, relay
make doctor               # environment and connection checks
make create-admin         # creates the first administrator (prompts)
```

Open <http://localhost:3100> and sign in. The first run builds the images; later
starts are seconds.

`make doctor` prints one line per check. With the documented `.env.example` the
only expected failures are `LLM_API_KEY present` and `LLM_MODEL set` — those are
the live-AI settings, and everything else works keyless. `RUN.md` lists every
check and what each one proves.

> Two checkouts on one host share the `clipdesk` compose project and its
> database volume. Give each its own with
> `COMPOSE_PROJECT_NAME=clipdesk-mine make up`, or use the fully isolated
> non-Docker dev stack: `scripts/dev_stack.sh up`.

## The first-user journey

1. **Create a channel** — `/channels/new`. Name it and describe who it is for.
   Clipdesk builds a persona and strategy from what you say. No YouTube key is
   needed: create it as a *planned* channel (or a manual draft) and research runs
   on the keyless sources.
2. **Add one interest** — a subject you actually want videos about. Research is
   bounded to it; anything off-channel is rejected before a script is written.
3. **Pair a computer** — **Settings → Devices** → create a connect code, then:

   ```sh
   python3 local/worker_client.py connect --api http://localhost:8000 --code <code>
   python3 local/worker_client.py run --api http://localhost:8000 --loop
   ```

   Without a worker, Today, Brain and the channel home say so plainly and queue
   the work instead of pretending it ran.
4. **Run research** — the channel home or `/research`. Clipdesk retrieves public,
   keyless sources (RSS, Hacker News, Stack Exchange, SearXNG) and cites what it
   used. Watch the real stages in the right-hand inspector.
5. **Read the one winner** — the mission ranks 8–10 private premises and writes a
   complete script for the winner. It appears in **Scripts**; the losers stay
   private.
6. **Clear the fact check and approve** — the claim gates are never weakened to
   force a pass. Claims that cannot be supported stay visible.
7. **Open Director** — `/director/{idea}` for the seven-stage production plan:
   Understand → Prepare → Shots → Record → Review → Edit → Publish.
8. **Record** — the teleprompter (`/production/teleprompter/{idea}`) leads with
   the narration; scene progress persists across a refresh.

## The Brain

**Today** (`/`) answers what to do next, what the Brain is doing and what needs
you. **My Brain** (`/brain`) shows the same live state in detail, plus memory and
the eight capabilities. The Brain is honest about its state: working, scheduled,
waiting, recovering, failed, ready for review, completed — and offline.

## Models

Admin → **Models & devices** is the single source of truth for the local engine:
the installed models, what fits free memory, download progress, and the paired
computers with their assignment and last heartbeat.

```sh
make setup-engine       # Ollama + MLX Whisper
make mlx-bridge         # host bridge for Metal transcription and the vision model
```

One-click **Install** pulls a missing model with visible progress. The memory
readout proves one model loads at a time: each pass unloads the previous model.

## Operations

Admin → **Overview** is the command center: what is running, what stopped and can
be restarted, repeated failure causes, device fleet, source health and provider
usage. **Brain operations** (`/admin/brain`) is the operational detail: the live
session, the mission wall grouped by root cause, the device table and the
autonomous-control mode.

## Deploy the cloud website

`docs/deploy-web.md` is the exact process: managed Postgres, TLS with Caddy,
`docker compose up api web`, health check, rate limiting, error reporting and
`make backup`.

## What is real right now

- Research runs on real public sources and cites them; with no keys it uses the
  keyless lanes and says which sources answered.
- Idea invention, ranking and script writing run on your local model. With no
  paired computer the work queues and the UI says so.
- Shorts transcription, moment detection, captions and the 9:16 render are a
  preview; the macOS desktop app is a preview and unsigned.
- See the README's **What works today** table for the honest status of every
  capability.
