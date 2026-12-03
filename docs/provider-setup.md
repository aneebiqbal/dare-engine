# Research provider setup

What each research provider does in ClipDesk, which ones work in the local
deployment today, and how to set up the rest. Keys never go in this file,
in the repository, or in chat. Use **Admin → Integration keys** (stored
encrypted) or the environment variable listed for the provider.

## Verified on 2026-12-03 (local deployment, `clipdesk-api-1`)

Each configured provider got one minimal real call. Unconfigured providers
were not called. The check showed only whether each key exists, never its
value.

| Provider | Configured | Where the key comes from | Live check | Result |
|---|---|---|---|---|
| YouTube Data API | yes | env `YOUTUBE_API_KEY` | `videos.list` on one id (1 unit) | **works**: "YouTube Data API v3 accepted the key" (3.6 s). The app ledger showed 8,607 of 10,000 units used today; no quota block. |
| RSS (curated feeds) | yes (no key) | none | one BBC technology feed | **works**: 5 items (0.9 s). |
| GDELT news | yes (no key) | none | one DOC query, 14-day window | **rate limited**: GDELT answered its "one request every 5 seconds" notice on the first request. This IP shares the limit with the research worker. The connector cools down for 60 s and research uses other sources meanwhile. |
| GitHub issues (new) | yes (no key) | none | one issue search, run from the host (Docker Desktop stopped answering before the in-container call) | **works**: 3 issues (1.6 s). |
| RAWG game database | yes | env `RAWG_API_KEY` | `games?page_size=1` | **key rejected (HTTP 401)**. Research does not use RAWG. Replace the key or remove it. |
| SocialCrawl | **no usable key** (see below) | none | not called | blocked |
| Tavily | no | none | not called | not configured |
| Exa | no | none | not called | not configured |
| Firecrawl | no | none | not called | not configured |
| Brave Search (also Quora indexed discovery) | no | none | not called | not configured |
| Reddit | no (`REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` are set but empty) | none | not called | not configured |

Hacker News is turned off by owner decision. Nothing plans it, asks it or
falls back to it.

### SocialCrawl: enabled, but there is no key it can use

What the local deployment shows:

- `socialcrawl_settings.enabled = true` (daily budget 30 credits, per run 12).
  It was last changed on 2026-12-02 at 22:53 UTC.
- `integration_keys` has **no rows at all**. No SocialCrawl key is stored in
  this database, so none can be decrypted.
- `SOCIALCRAWL_API_KEY` is **empty** in the API and worker containers. The API
  container was recreated about an hour before the check.
- SocialCrawl worked earlier the same day. `socialcrawl_requests` shows
  successful research calls until 02:06 UTC (3 credits each), and the audit log
  shows a connection test at 00:30 UTC with a balance of 66 credits. The key
  that made those calls came from the environment, which no longer has it.

So SocialCrawl reads as "enabled" but every call would fail with `NO_KEY`.
`trending._socialcrawl_enabled()` and `connectors.discovery_route()` both
require a key, so they skip it correctly.

**Why a key copied from another deployment does not work:** stored keys are
encrypted with that deployment's `SESSION_SECRET` (`keys.py` →
`key_crypto.encrypt`). A row copied from another database, or a database
restored under a different `SESSION_SECRET`, cannot be decrypted. `resolve()`
then quietly falls back to the environment variable, and here that variable
is empty. Rotating `SESSION_SECRET` has the same effect on every stored key.

**To fix:**
1. Get the key from <https://www.socialcrawl.dev/dashboard/api> → API → create key.
2. Paste it into **Admin → Integration keys → "SocialCrawl (primary social + web research)"**
   on *this* deployment, so it is encrypted with this deployment's secret.
   Alternatively, set `SOCIALCRAWL_API_KEY` in the API and worker environment.
3. Press **Test**. It is a free balance check that costs 0 credits.
4. Leave **Enable for research** on.

## Setting up each unconfigured provider

Each provider below can be set up in either of two places. A key saved in
**Admin → Integration keys** takes priority over the environment variable.
Changes take effect without a restart. The provider-status cache refreshes
within 20 s.

### Tavily: recent web search
- **Get a key:** <https://app.tavily.com/home> → API Keys. The key starts with `tvly-`.
- **Settings field:** "Tavily (recent web search)". **Env:** `TAVILY_API_KEY`.
- **Cost:** free tier of 1,000 credits a month. A `basic` search costs 1 credit.
  ClipDesk never uses `advanced`.
- **ClipDesk uses it for:** recent web coverage of a research subject. It is
  the second step in the trending chain when YouTube cannot answer.
- **Budgets:** up to `TAVILY_PER_RUN` (default 2) calls per run and
  `TAVILY_DAILY_CREDITS` (default 30) per day for the deployment. Each user
  also has a daily share, `TAVILY_USER_DAILY_CREDITS` (default: one third of
  the daily cap, so 10). See "Budgets" below.
- **Blocker:** no key has been provided.

### Exa: semantic discovery
- **Get a key:** <https://dashboard.exa.ai/api-keys> → create key.
- **Settings field:** "Exa (semantic web discovery)". **Env:** `EXA_API_KEY`.
- **Cost:** pay per request, with free starter credit. Exa has no free usage
  endpoint, so ClipDesk counts requests in its own ledger.
- **ClipDesk uses it for:** overlooked and adjacent angles on a subject,
  within a 180-day window. Trending also falls back to it.
- **Budgets:** `EXA_PER_RUN` (2), `EXA_DAILY_REQUESTS` (20), and
  `EXA_USER_DAILY_REQUESTS` (default 7).
- **Blocker:** no key has been provided, and it needs a billing account
  once the starter credit is used up.

### Firecrawl: extraction of 1–2 top pages
- **Get a key:** <https://www.firecrawl.dev/app/api-keys>. The key starts with `fc-`.
- **Settings field:** "Firecrawl (selective page extraction)". **Env:** `FIRECRAWL_API_KEY`.
- **Cost:** free tier of 500 credits. One page costs 1 credit, markdown only.
- **ClipDesk uses it for:** reading the top authoritative pages a run already
  found, to improve their summaries. It never discovers sources on its own.
- **Budgets:** `FIRECRAWL_PER_RUN` (2), `FIRECRAWL_DAILY_CREDITS` (10), and
  `FIRECRAWL_USER_DAILY_CREDITS` (default 4).
- **Blocker:** no key has been provided.

### Brave Search: web search and Quora indexed discovery
- **Get a key:** <https://api-dashboard.search.brave.com> → subscribe to the
  free plan → API keys.
- **Settings field:** "Brave Search (web search + Quora indexed discovery)". **Env:** `BRAVE_API_KEY`.
- **Cost:** free tier of 2,000 queries a month, at 1 query per second.
- **ClipDesk uses it for:** general web results, and for audience questions
  on Quora. Those are found through Brave's index (`site:quora.com`) and
  labelled `quora_indexed`. Quora publishes no API, and ClipDesk never
  scrapes it. `demand.discover` asks it once per run.
- **Blocker:** no key has been provided.

### Reddit: audience discussion
- **Get credentials:** <https://www.reddit.com/prefs/apps> → "create another
  app" → type **script**. The client ID is under the app name. The secret is
  labelled "secret".
- **Settings fields:** "Reddit client ID" and "Reddit client secret".
  **Env:** `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET`. Both are present but
  empty in the local containers.
- **Cost:** free. ClipDesk uses app-only OAuth with read access, so it never
  needs a username or password.
- **ClipDesk uses it for:** audience questions and problems
  (`demand.discover`, one search per run) and as a research lane when
  SocialCrawl is off.
- **Blocker:** no app has been created. Reddit's API terms apply, including
  its commercial-use rules.

### SocialCrawl: multi-platform social search
See the section above for the setup steps.
- **Cost:** paid credits. A multi-platform page costs 1 credit per platform,
  and a balance check is free.
- **ClipDesk uses it for:** YouTube, Reddit, X and TikTok search in one
  call. It is the first fallback for trending while YouTube's quota is used
  up.

### GitHub issues: no setup
- No key is needed or read. The connector uses the public search API, which
  allows 10 searches a minute per IP. ClipDesk waits 6.5 s between requests,
  backs off until GitHub's reset time after a 403 or 429, and caches each
  query for an hour.
- **ClipDesk uses it for:** user problems in software and tool topics only
  (`connectors.is_software_topic`). Examples are DaVinci Resolve, OBS,
  self-hosting and AI agents. Issues are labelled social discussion and are
  never used as an authoritative source for a fact.

## Budgets: global caps and per-user shares

Every paid call is reserved before it is sent, then reconciled afterwards.

- **Global daily cap:** `provider_usage` holds one row per provider per day,
  shared by every account. The caps are `TAVILY_DAILY_CREDITS`,
  `EXA_DAILY_REQUESTS` and `FIRECRAWL_DAILY_CREDITS`.
- **Per-user daily share:** `provider_user_usage` holds one row per provider,
  user and day (migration `0075_provider_user_usage.sql`). The defaults are a
  third of the global cap. You can override them with
  `TAVILY_USER_DAILY_CREDITS`, `EXA_USER_DAILY_REQUESTS` or
  `FIRECRAWL_USER_DAILY_CREDITS`. A share of 0 means users may not spend on
  that provider.
- **Atomicity:** a single SQL statement increments both rows with
  `ON CONFLICT DO UPDATE`, inside one transaction. Postgres holds both row
  locks until the transaction commits, so concurrent reservations queue
  behind each other. If either total would go over its cap, the transaction
  rolls back and neither increment is kept. The refusal names the cap that
  was hit:
  - "tavily: your daily share of 10 credits is used up (10/10 today; it resets at midnight). Other sources continue."
  - "tavily: daily cap of 30 credits reached for all users (30/30 used today). Tavily is skipped until the cap resets; other sources continue."
  - "tavily: usage ledger unavailable (…); not spending". The reservation fails closed.
- **Reconciliation:** if the provider certainly did not bill the call (an
  HTTP error status, or the connection was never made), the reservation is
  given back on both rows. If the provider reports a different charge, both
  rows are adjusted to match. Adjustments use the day the reservation was
  made, so a call that runs past midnight is still reconciled correctly.
- **Plans:** when organization plans are in use
  (`user_limits.reserve_paid_credits`), they are checked after the pair is
  reserved. A plan refusal gives the pair reservation back.
- **Reuse:** an identical request within 30 minutes is served from storage
  with its original `retrieved_at`. It spends nothing.

**Trending (YouTube):** each uncached trending fetch costs up to 3 searches,
at 100 units each. Trending may use `TRENDING_DAILY_SEARCHES` (30) searches a
day across all users. Each user may use `TRENDING_USER_DAILY_SEARCHES`
(default 6) searches per Pacific quota day. Both limits are reserved
atomically in `provider_user_usage`, with user `*` holding the total for all
users. Searches that YouTube refused are given back. A cached answer is free
for everyone.
