# Independent research engine — decision ledger

Investigated 2026-12-07 against the mandate for a keyless, self-hosted research
engine. Sources were read from their repositories/documentation; starred
counts and README claims were not treated as evidence. Licences matter here:
AGPL code is not linked into Clipdesk, it runs as a separate service.

## Adopted

| Candidate | Why | Licence | Keyless |
|---|---|---|---|
| **searxng/searxng** (private instance) | The only maintained keyless metasearch API; merges and dedupes upstream results behind one JSON contract. Already wired in `api/app/searxng.py` with private-instance enforcement, approved-engine allowlist, circuit breakers and result caching. Deployed on the VPS 2026-12-07 behind an authenticated Caddy gateway, loopback-only, capped at 0.75 CPU / 512 MB. | AGPL-3.0 (separate service, not linked) | Yes |
| **adbar/trafilatura** | Best-benchmark HTML→text/metadata extraction; also does sitemap/feed discovery and URL dedup. Chosen as the extraction layer for retrieved pages. | Apache-2.0 | Yes |
| **kurtmckee/feedparser** | Correct RSS/Atom/JSON Feed parsing with ETag/Last-Modified conditional requests; needed for channel upload feeds and release atoms. | BSD-2-Clause | Yes |
| **pgvector/pgvector** *(conditional)* | Keeps vectors inside PostgreSQL alongside `tsvector` full-text and RRF fusion — no second database. Adopt only if the hosted Postgres offers the extension; until then the generated `tsvector` column in migration `0102` carries retrieval. | PostgreSQL | n/a |
| **Hacker News** (Algolia search API) | Broad, fresh technology/audience signal; keyless, CORS-enabled, ~10k requests/hour per IP, 1,000-hit ceiling per query. Re-enabled 2026-12-07 after the owner superseded the earlier veto. | YC public data | Yes |

## Reuse parts, do not adopt whole

- **bytedance/deer-flow** (MIT) — keyless DDG/SearXNG + Ollama support is real, but the sandbox/Redis/Postgres harness is far more than needed.
- **cedarsaam/agent-search** (MIT) — the only zero-key MCP-native search+RAG design; immature (7 stars, no releases), so lift ideas rather than depend on it.
- **assafelovic/gpt-researcher** (Apache-2.0) — mature retriever plug-ins and keyless backends, but defaults assume paid Tavily/OpenAI.
- **langchain-ai/local-deep-researcher** (MIT) — the cleanest zero-key iterate-search-summarise loop to imitate; thin extraction and maintenance.
- **LearningCircuit/local-deep-research** (MIT) — strong reference orchestrator, but it is a GPU-backed application, not a retrieval layer.

## Rejected

| Candidate | Reason |
|---|---|
| **scrapy/scrapy** | Framework tax for a few dozen feeds; trafilatura + httpx covers it in-process. |
| **yacy/yacy_search_server** | Running our own crawler+index is a different product; recall/ranking cannot justify it while SearXNG fronts the same engines. |
| **MarginaliaSearch** | Requires ≥16 GB RAM / multi-TB disks; useful only as a supplemental small-web source, which SearXNG already exposes as an engine. |
| **Common Crawl** | Archive/backfill source (dead links, historical snapshots), not a search API; building an index over it is petabyte-scale. Use the CDX index for specific URLs only. |
| **DDGS** | Fast zero-setup fallback, but it scrapes consumer endpoints in breach of upstream terms — legally grey, not a backbone. |
| **Reddit / X / TikTok / Instagram** | Keyless access is effectively gone (OAuth required, scraping prohibited and litigated). Excluded by design. |
| **yt-dlp** | Metadata-only enrichment is viable but YouTube's terms restrict automated access and releases break often; defer unless channel feeds prove insufficient. |

## Keyless sources already wired

`page_fetch`, `rss`, `gdelt`, `searxng`, `stackexchange`, `github_issues`,
`github_repos`, `github_releases`, `youtube_feeds` (registry in
`api/app/research_registry.py`). Hacker News re-enabled per owner decision.

## Verified limits recorded for operators

- Stack Exchange: ~300 requests/day/IP without a key, ≤30 req/s; honour `backoff`.
- GitHub unauthenticated: 60 requests/hour/IP core, 10 searches/min; code search needs auth.
- Wikipedia: compliant User-Agent mandatory; ~10 req/min unidentified, 200 with a bot UA.
- Hacker News Algolia: 10,000 requests/hour per IP, 1,000 hits max per query.
- YouTube channel RSS: latest 15 uploads only; no paging; intermittent outages.

## SearXNG engine benchmark (live instance, 2026-12-07)

Two technology queries ("forgotten internet protocols still running", "unusual AI
experiments at home"), one request per engine, measured on our own instance:

| Engine | Results | Time | Notes |
|---|---|---|---|
| arxiv | 10 / 10 | 0.69 s / 0.02 s | on-topic, zero duplicates |
| wikipedia | 0 / 0 | 0.78 s / 0.35 s | intermittent upstream block |
| stackoverflow, github | 0 / 0 | ~0.1 s | no match for these queries |
| wikidata | 0 / 0 | — | `access denied` (needs a real contact URL) |
| mojeek, marginalia, duckduckgo, brave, startpage, qwant, yahoo, yandex, google, bing | 0 / 0 | ~0.01–0.34 s | not answering from this host/IP |

**Decision: change nothing.** Every general-web engine returned zero, so enabling
them would add terms exposure with no measured coverage gain. arXiv stays;
Wikipedia/Stack Exchange/GitHub stay for queries they can answer. An operator may
extend `SEARXNG_ENGINES` deliberately and accept those upstreams' terms — the
module already strips bang syntax and circuit-breaks blocked engines.

## Extraction

Trafilatura 2.0.0 (Apache-2.0) and feedparser 6.0.11 (BSD-2-Clause) are now core
dependencies (`api/requirements.txt`). `api/app/knowledge.py` fetches the
top-ranked pages through the SSRF-pinned connector, extracts main text, hashes
it, and stores it in `evidence_items`; the full-text index then serves it to
later runs. Bounded by page size (2 MB), chars (40 k), pages per run (3) and the
sweep deadline; video hosts are skipped; a fresh copy is not refetched inside
its TTL. Runs report `extracted_pages`.

## Open items

- General-web discovery is the remaining coverage gap; the benchmark above shows
  why simply switching engines on is not the fix.
- Continuous discovery, crawl/extraction pipeline and UI surfacing are not yet
  built; see the mandate sections 4–8 and 11.
