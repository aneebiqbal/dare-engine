# Research gateway: dependency decision record

Date: 2026-12-05. Status: accepted for the keyless research slice.
Code: `api/app/research_gateway.py`, `api/app/research_registry.py`,
`api/app/searxng.py`, `deploy/searxng/`, `docker-compose.searxng.yml`.

## Decision

Clipdesk keeps its own research engine and adds three things:

1. a typed research gateway with 15 operations;
2. a provider registry that routes free-first;
3. an optional private SearXNG, run as a separate, unmodified container.

No research framework is installed. Patterns from the projects below are
reimplemented inside the existing bounded and SSRF-pinned fetchers.

## Evidence

Every project below was read at HEAD on 2026-12-05 with `gh api` and its
issues with `gh search`. Each row cites only the issues that were opened.

| Project | License | Verdict | Deciding evidence |
| --- | --- | --- | --- |
| SearXNG | AGPL-3.0 | **Adopt** as a separate container, pinned by digest | Keyless JSON meta-search. Returns 403 for `format=json` unless `search.formats` includes json (`searx/webapp.py`). Suspends engines on 403/429/CAPTCHA. Upstream engines fail often (#6866, #6819, #6779). |
| trafilatura | Apache-2.0 | **Optional**, pinned extra (not installed yet) | 2.4.0 pulls about 12 packages; lxml and regex have cp314 wheels. Concurrent `extract()` segfaults (#840, #925): when adopted, run it in a separate process, never in threads. |
| feedparser | BSD-2-Clause | **Defer** | 6.0.14 needs one dependency. It recovers malformed XML and odd encodings and dates that ElementTree cannot. Add it only if logged ET parse failures prove material. It can still raise (#622). |
| pgvector | PostgreSQL | **Later** | Full-text search covers today's evidence index. Embeddings depend on the paired Mac being online. When adopted, use ≥0.8.7 (vacuum fixes #1083, #1068). |
| local-deep-research | MIT | **Pattern only** | 97 direct dependencies (playwright, crawl4ai, torch through sentence-transformers). Patterns taken: a process-level rate limit per instance, and dropping results that point back at the instance. Its limiter bugs: #5669, #8474. |
| local-deep-researcher | MIT | **Pattern only** | A clean loop: query, search, summarize, reflect `{knowledge_gap, follow_up_query}`, with a fixed loop count and a deterministic fallback. Small models fail the JSON step (#70, #47). |
| gpt-researcher | Apache-2.0 | **Pattern only** | Recursion that halves breadth at each level, the `learnings[{insight, sourceUrl}]` schema, and a stop when every branch fails. It pins 140 packages. Bug #1846: snippets were treated as fetched pages. |
| STORM | MIT | **Pattern only** (stale: last push 2025-09-30) | Pattern: perspective → question → query → answer grounded in snippets. It pins `dspy_ai==2.4.9` and calls SearXNG with no timeout. |
| crawl4ai | Apache-2.0 | **Reject** | Brings in playwright, patchright, stealth and a litellm fork. Open browser and page leaks (#2202, #2657, #1256). A headless browser also fetches outside our pinned fetcher. |
| YaCy | GPL-2.0+ | **Reject** | JVM heap and out-of-memory burden (#552, #844). If ever needed, it is reachable through SearXNG's `yacy` engine. |

Full notes (file paths read, footprints, loop pseudocode):
`docs/research-gateway-oss-evaluation.md`.

## What was built and why

- **Free-first routing.** Providers are tried in the order LOCAL → KEYLESS
  → FREE_QUOTA → OPTIONAL_PAID → AUTHORIZATION_REQUIRED.
  - An operation stops once it has `enough` items. Each operation also has a
    `max_providers` cap.
  - A paid provider is used only when `RESEARCH_GATEWAY_ALLOW_PAID=true`
    **and** the request sets `allow_paid`.
  - Every provider that was skipped is reported with its reason.
- **No model-invented requests.** Fetching operations only accept a URL
  that an earlier result in the same `ResearchSession` returned, or one the
  signed-in owner typed. Every fetch still goes through the pinned SSRF
  guard.
- **SearXNG is private by construction.** `SEARXNG_URL` must resolve to a
  loopback, private or tailnet address. A public instance is refused.
  - Behind it is a Caddy gateway that requires a bearer token and allows
    only `GET /search` and `GET /healthz`.
  - SearXNG publishes no port and is not on the API's network.
- **Approved engines only.** The default engines are wikipedia, wikidata,
  wikinews, arxiv, crossref, openalex, semantic scholar, pubmed, github,
  stackoverflow, superuser and askubuntu.
  - Engines that scrape commercial results pages are excluded, because
    their terms restrict automated querying.
  - `!bang` and `:lang` syntax is stripped from queries, so a query cannot
    route around the allowlist.
  - Hacker News can never be enabled (owner decision).
- **Per-engine circuit breakers** are fed from `unresponsive_engines`.
  - A CAPTCHA, a 403 or a 429 opens the breaker for one hour. Clipdesk
    never retries around a block.
  - Two plain failures in a row open it for 10 minutes.

## Measured on the live, pinned stack (2026-12-05)

These runs used the image `searxng/searxng:2026.12.4-e734a72f5` behind the
gateway, with every commercial provider disabled.

- **Gateway access rules:** a request with the token returned 200. Without a
  token, with a wrong token, on another path or with POST it returned 401.
- **Search:** 8 records in 3.4 s from 12 approved engines. A repeat was
  served from cache. Domain filtering and bang stripping both held.
- **Time ranges:** setting `time_range` made SearXNG return **0 results**
  (101 without it), because none of the approved engines supports it.
  - The window is therefore applied in Clipdesk, on each result's
    publication date. Results without a date are dropped and counted.
  - With a one-year window, `search_web` returned 8 results, all dated.
- **Relevance:** scholarly engines treat a question as a bag of words. For
  "Why do video exports stutter in DaVinci Resolve?" they returned
  speech-therapy papers.
  - Fix: a SearXNG result must contain most of the query's distinctive
    words, in its title or summary.
  - Follow-up queries are judged against the original question's words.
- **`research_question`, after the fix:**
  - "How predictable is tidal power for the electricity grid?" returned 8
    relevant items in 6.4 s. One page was read.
  - The DaVinci question honestly returned **0 items** instead of off-topic
    ones.

## Known limit

With only the approved API-backed engines, **consumer software and
how-to questions get thin keyless coverage.** No general web index is
included. Stack Exchange's keyless title search often returns nothing.

To widen coverage, either:

- add a Brave key (FREE_QUOTA);
- opt in to paid search for that request;
- or add general engines to `SEARXNG_ENGINES`, which makes the operator
  responsible for those upstreams' terms.

## Licensing notes (not legal advice; confirm with GRC)

SearXNG runs unmodified, from the upstream image, and is called over HTTP.
`settings.yml` is configuration, not a modification.

Do not:

- import or copy SearXNG code, including engine parsers or bot-detection
  regexes;
- patch `searx/` (that would trigger AGPL §13);
- distribute a SearXNG image to customers without its source obligations.

No code was copied from the evaluated projects.
