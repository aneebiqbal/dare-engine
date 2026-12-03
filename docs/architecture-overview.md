# Architecture overview

This describes the system as it is on `feat/production-board-fast-research`,
written from the code. The older `docs/architecture.md` explains why the cloud
and the desktop are split. This page covers how the parts work today. The file
paths are the source of truth.

```
browser ──> Next.js web (web/) ──same-origin /api/* proxy──> FastAPI API (api/app/)
                                                              │  Postgres (jobs queue, all state)
                                                              │  research runner threads (in the API process)
                                                              │  connectors: YouTube, GDELT, Brave, Reddit, Tavily, Exa, Firecrawl …
                                                              ▼
                                        paired computer: local/worker_client.py  ──> Ollama / MLX model
                                        (bearer token; claims jobs, streams output, completes them)
```

## 1. API (`api/app/`)

- **Framework.** FastAPI app in `main.py`. Every router is mounted with the `csrf_protect` dependency (`users.py`), which uses double-submit cookie tokens. `/worker/*` (device bearer tokens) and `/hooks/*` (shared secret) are exempt.
- **Auth.**
  - `auth.py` handles email and password with Argon2id. Session tokens are stored as an HMAC keyed by `SESSION_SECRET`. Cookies are HttpOnly and SameSite=Lax.
  - Sign-up needs an invite by default (`INVITE_REQUIRED`).
  - `users.current_user`, `require_admin` and `require_role` are the guards. Admin-only routers declare `dependencies=[Depends(require_admin)]`.
- **Rate limits.** `ratelimit.py` keeps per-client-IP sliding windows: general, strict (`/auth/` and admin writes), poll (dashboard/`/me` GETs and idea status polls) and device (`/worker/jobs/`, `/worker/heartbeat`). `X-Forwarded-For` is believed only from a loopback or private peer.
- **Data.** Postgres through `db.py` (a psycopg pool with TCP keepalives; `db.read` retries a read once on a dropped connection). Migrations live in `migrations/NNNN_*.sql`.
- **Execution modes** (`execution.py`): `LOCAL_DIRECT`, `REMOTE_WORKER` (the default for a keyless dev stack), `AUTHORIZED_CLOUD_PROVIDER` and `UNAVAILABLE`.
  - A recorded or stub provider (`llm/recorded.py`, `llm/stub.py`) is a test stand-in and never valid in production.
  - `ai.run_ai` is the single entry point for model calls. It returns `(result, fallback)` and never fabricates output.

## 2. Web (`web/`)

- **Framework.** Next.js 15 (app router) with React 19.
- **API proxy.** `web/app/api/[...path]/route.ts` is a same-origin proxy, so the session cookie stays on the web origin. It forwards Cookie, Content-Type and X-CSRF-Token.
- **Main surfaces:**
  - `/` dashboard
  - `/research`, `/research/ideas/[id]` (idea detail and Script Studio)
  - `/production`, `/production/[projectId]`
  - `/channels`, `/channels/[id]`, `/channels/new`
  - `/settings`, `/settings/devices`
  - `/welcome` (onboarding)
- **Shell.** `components/shell.tsx` wraps signed-in pages in `ActivityProvider` (`components/activity-provider.tsx`) and the `ContextRail`.
  - Data comes from one `GET /dashboard`, then the cheap `GET /dashboard/activity` poll.
  - The poll runs about every 4 s while something is active, 30 s when idle, and not at all in a hidden tab.

## 3. Research queue

- **Runner.** `research_worker.py` is a durable runner that sits on the shared `jobs` table.
  - It claims with `FOR UPDATE SKIP LOCKED`, refreshes a lease heartbeat at every checkpoint, and returns a crashed lease to the queue.
  - It runs `RESEARCH_CONCURRENCY` threads (default 1) inside the API process.
- **Isolation fences** keep old and new runtimes apart on one database:
  - versioned kinds (`research_topic.v2`, `research_deepen.v2`)
  - `capability = 'API_RESEARCH'`, which no device advertises
  - a `deployment_id`/`contract` stamp on the payload
- **Runs.** A run is a `research_runs` row, started from a channel topic (`channel_research.py` → `intelligence.start_topic_run`).
  - Retrieval fans out across connectors with per-request and whole-sweep deadlines (`retrieval_request_timeout`, `retrieval_deadline`) and a circuit breaker per provider.
  - Ideas, scripts and claim validation follow.
  - Execution events go to `research_events` and are served at `GET /me/research-runs/{id}/events` (with an SSE variant at `/events/stream`).
- **Statuses:** `running`, `waiting` (parked for a computer), `paused`, `done`, `partially_completed`, `budget_exhausted`, `failed`, `cancelled`, `interrupted`. Recent work offers Resume, Retry, Continue or Restart (`dashboard.RESUME_LABEL`, `POST /me/research-runs/{id}/resume`).
- **Working tree.** Channel audits and a daily channel pipeline are moving onto this same queue (`channel_audit.v2`, `channel_daily.v2`).

## 4. Device worker protocol (`worker_protocol.py`, `local/worker_client.py`)

1. **Pairing.** `POST /me/worker-devices` returns a one-time, 192-bit connect code that is valid for 10 minutes. `worker_client.py connect --code …` redeems it at `POST /worker/connect`, with per-IP attempt limits, in exchange for a bearer token.
2. **Claim.** `POST /worker/jobs/claim` atomically leases one heavy job per physical machine (matched by fingerprint), with a 300 s lease.
   - A device claims only its owner's jobs, unless its owner marked it `shared` (`POST /me/worker-devices/{id}/share`). A shared device can also claim other accounts' jobs.
   - The self-service client executes only `TEXT_INFERENCE` and `CREATIVE_INFERENCE`.
3. **Run.** The device calls the local model (Ollama). While it generates, it posts progress and renews the lease (`/progress`, `/renew`). Every 1.5 s (`CLIPDESK_LIVE_POST_SECONDS`) it posts the text written so far to `POST /worker/jobs/{id}/stream`.
4. **Finish.** `POST /worker/jobs/{id}/complete` is idempotent and fenced by `attempt_id`. `/fail` re-queues the job with backoff, or makes it terminal once past its deadline or after 3 attempts.
5. **Keep-awake.** On macOS the client holds `caffeinate -i -s -w <pid>` for its own lifetime. Set `CLIPDESK_KEEP_AWAKE=0` to opt out.

**Cloud side** (`remote_inference.py`): in `REMOTE_WORKER` mode a model call enqueues a typed job and waits.

- If the wait budget runs out, it raises `RemotePending`. The research run then parks (`waiting`) and resumes the same job later, so no duplicate is created.
- `RunCancelled` and `RunBudgetSpent` end the wait early.
- Time spent queued behind other work is credited back to the run budget, capped.

## 5. Live output

- **Storage.** The device's partial text (last 6,000 characters) is written to `jobs.result.live` with a single autocommit `UPDATE` that also renews the lease.
- **Reading it.** The web reads it through `GET /me/jobs/{id}/live`, which is scoped to `jobs.user_id = caller`. `components/live-output.tsx` polls it every 1.5 s and renders the text as plain text in a `<pre>`.
- **When the job finishes,** the endpoint serves the final output and usage instead.

## 6. Cancel

- **Research runs:** `POST /me/research-runs/{id}/cancel` → `intelligence._stop_now`. It:
  1. sets `cancel_requested`
  2. fails the run's queued and running inference jobs
  3. fails its queued research jobs
  4. finalizes the run when no executor holds a live lease
- **Single jobs:** `POST /dashboard/jobs/{id}/cancel` cancels one of the caller's own inference jobs, whether queued or running.
- **How the device stops.** The job is no longer `running` under its attempt, so the next `/stream` post returns 409 and the device aborts generation. A waiting executor sees the failed job within one poll.

## 7. Budgets

| Budget | Where | Default |
|---|---|---|
| Run wall-clock (standard / quick / deep) | `config.run_budget_seconds`, `quick_run_budget_seconds`, `deep_run_budget_seconds` | 600 / 90 / 1500 s |
| Minimum time left to start a full script | `min_script_budget_seconds` | 150 s |
| Longest a run may stay parked for a computer | `research_wait_limit_seconds` | 900 s |
| Script Studio action, end to end | `script_studio.STUDIO_DEADLINE_SECONDS` | 180 s |
| Background "Write script" | `ideas.SCRIPT_DEADLINE_SECONDS` | 360 s |
| Channel audit | `channel_context.NON_MODEL_BUDGET_SECONDS` + `MODEL_BUDGET_SECONDS` (one model call) | 90 + 120 s |
| Paid web research, per run | `TAVILY_PER_RUN`, `EXA_PER_RUN`, `FIRECRAWL_PER_RUN` | 2 calls each |
| Paid web research, per day (whole deployment) | `TAVILY_DAILY_CREDITS`, `EXA_DAILY_REQUESTS`, `FIRECRAWL_DAILY_CREDITS`, ledgered in `provider_usage.units` | 30 / 20 / 10 |
| Active runs per channel | `channel_research.MAX_ACTIVE_RUNS` | 6 |

Paid calls reserve units atomically before the request (`web_research.reserve_daily`) and fail closed if the ledger cannot be reached. A reservation is released when the provider certainly did not bill the call.

## 8. Providers

- **Evidence connectors.** The registry is `connectors.SOURCE_REGISTRY`, and `GET /research/sources` reports each one's state. Sources:
  - YouTube Data API
  - GDELT
  - curated RSS
  - reference channels
  - Hacker News
  - Reddit
  - Brave web search
  - SocialCrawl
  - Tavily, Exa, Firecrawl (`web_research.py`)
  - X, Quora, Instagram, TikTok and Google Trends are listed with their honest availability.
- **Outbound fetch safety.** Every outbound fetch goes through the pinned, validated fetcher:
  - Public IPs only, and the resolved IP is reused for the connection.
  - TLS is still checked against the real hostname.
  - The response size is capped.
  - Credentials are stripped on a redirect to another host.
  - A status of 400 or above raises an error and is recorded per provider.
- **Keys.** They are managed in `keys.py` (admin only, encrypted at rest, masked in every response) and fall back to env vars. Paid-provider keys travel only in the `Authorization` header.
- **LLM.** `llm/openai_compat.py` for an authorized provider, or a paired device in `REMOTE_WORKER` mode. Per-stage model routing uses `script_model` and `creative_model`.

## 9. Channel context (`channel_context.py`)

- **What the audit reads,** within a hard budget:
  1. the channel's persona and strategy (the creator's answers)
  2. the public YouTube channel and its latest uploads (3 quota units)
  3. the channel's own research history
  4. at most one model call, which may only propose gaps, things to avoid and topics, labelled `model_inference`
- **Provenance.** Every field carries `creator_answer`, `youtube_public`, `research` or `model_inference`. Anything not available is listed under `unavailable`, never guessed.
- **Storage.** Saved as an append-only version (`creators._save_version` kind `context`, migration `0069`).
- **Routes:**
  - `GET /me/channels/{id}/context`
  - `POST …/context/refresh`
  - `PUT …/context` (creator edits become a new version)
- **Use in research.** `context_brief` feeds a bounded brief into research prompts.
- **Trending.** `trending.py` (`POST /me/channels/{id}/interests/trending`) ranks phrases that recur across recent high-view YouTube uploads, with GDELT news as the fallback. It makes no model call.

## 10. Production

- **Board.** `production.py` serves `GET /production/board`, one read with every approved idea, its linked project and live activity.
- **Placement.** `place()` is a pure function that puts each card in a lane (`script` → `fact_check` → `ready` → `editing` → `done`). It gives one next action (link or POST) and a list of blockers (overdue, failed script, open claims). A recorded video never moves back to an earlier lane.
- **Project-only cards.** Projects started without an idea (an imported recording) also appear.
- **Script Studio** (`script_studio.py`, `/ideas/{id}/studio/*`) offers improve-hook, rewrite-beat, verify-claims and apply-hook.
  - Each action runs in a background thread under a 180 s deadline, one action per idea at a time.
  - State is stored under `video_ideas.editorial.studio`, and every change is saved as a new script version.

## 11. Tests and checks

- `.venv/bin/python -m pytest tests/unit -q -p no:cacheprovider`: unit tests, no services needed.
- `make accept`: acceptance against an isolated Compose project and a throwaway DB.
- `make check`: mock-leak and licence gates. Run `.venv/bin/python tests/licence_check.py` to see the licence report on its own.
- `cd web && npx tsc --noEmit -p .`: type check the web app.
