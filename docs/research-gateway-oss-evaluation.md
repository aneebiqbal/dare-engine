# Clipdesk research-gateway OSS evaluation (evidence for dependency decision record)

Date: 2026-12-05. Method: source read via `gh api repos/.../contents/...` and recursive trees at HEAD,
issue lookups via `gh search issues` / `gh api repos/.../issues/N`, dependency data from each
project's pyproject/requirements plus PyPI JSON. Every file path and issue number below was retrieved
in this session. Licenses are from the caller's metadata, not re-verified, except for the extra repos at the end.
Not legal advice (see section E).

Verdict summary

| # | Project | Verdict | One-line reason |
|---|---------|---------|-----------------|
| 1 | LearningCircuit/local-deep-research | PATTERN ONLY | 97 top-level deps incl. playwright, crawl4ai, sentence-transformers, faiss. Its SearXNG client and rate limiter are worth studying |
| 2 | langchain-ai/local-deep-researcher | PATTERN ONLY | Best minimal reflect loop (~300 LOC). LangGraph/LangChain stack not needed |
| 3 | assafelovic/gpt-researcher | PATTERN ONLY | Breadth/depth recursion with learnings and follow-ups is the best "deep" pattern. 140 pinned deps |
| 4 | stanford-oval/storm | PATTERN ONLY | Persona question-asking is unique. Last push 2025-09-30, pins dspy_ai==2.4.9, no SearXNG timeout |
| 5 | searxng/searxng | ADOPT as separate unmodified container (not a Python dep) | Keyless meta-search over HTTP JSON. AGPL stays on its side of the process boundary |
| 6 | adbar/trafilatura | OPTIONAL dependency (pinned extra) | 6 direct deps, about 12 transitive, all pure or with cp314 wheels. Thread-safety caveat |
| 7 | unclecode/crawl4ai | REJECT | playwright + patchright + stealth + litellm fork. Open browser/page leak issues |
| 8 | kurtmckee/feedparser | OPTIONAL dependency (defer until bozo rate is measured) | 1 transitive dep. Fixes encoding, malformed-XML and date cases that ET can't handle. Parse bytes only |
| 9 | pgvector/pgvector | LATER (design for it now) | Postgres FTS covers a small evidence index. Needs an embedding pipeline that depends on the Mac |
| 10 | yacy/yacy_search_server | REJECT (reachable through SearXNG's `yacy` engine if ever wanted) | Java P2P crawler/indexer with heap/OOM operational burden |

---

## 1. LearningCircuit/local-deep-research (MIT). PATTERN ONLY

- **Architecture:** pluggable "strategies" over a search-engine registry. `FocusedIterationStrategy` runs N iterations × K
  generated questions, executes them in parallel, keeps every result, and lets the LLM synthesise. Defaults
  are `max_iterations=8` and `questions_per_iteration=5`. It caps previous searches shown to the LLM (10),
  knowledge summary items (10), snippet length (200) and prompt knowledge (1500 chars).
  Files opened: `src/local_deep_research/advanced_search_system/strategies/focused_iteration_strategy.py`,
  `.../strategies/source_based_strategy.py`, `src/local_deep_research/web_search_engines/engines/search_engine_searxng.py`.
- **SearXNG client** (`search_engine_searxng.py`, 909 lines):
  - Params: `q, categories, language, format, pageno=1, safesearch, count` plus optional `engines` and `time_range`.
  - Defaults to `result_format="html"` and scrapes the HTML with BeautifulSoup, because many instances don't enable JSON.
  - Sends a browser User-Agent and does a cookie-priming GET first (timeouts: 5s availability, 10s cookie, 15s search).
  - In JSON mode it logs `unresponsive_engines` and filters result URLs that point back at the instance (`/stats`, `/preferences`).
  - SSRF-validates the instance URL, with an explicit allowlist needed for private/loopback addresses.
- **Rate limiter** (`engines/_searxng_rate_limiter.py`): a process-wide per-instance-URL lock and last-request timestamp.
  Engines are constructed per tool call, so a per-instance throttle didn't work. It went through several bug
  fixes, so the design is subtle.
- **Local models:** provider implementations include `ollama.py`, `llamacpp.py`, `lmstudio.py` and custom OpenAI endpoints.
- **Footprint:** 97 entries in `[project].dependencies` (py >=3.12,<3.15), including playwright, patchright,
  crawl4ai, sentence-transformers (pulls torch), faiss-cpu, unstructured, weasyprint, sqlcipher3, optuna,
  datasets/pyarrow, and an embedded FastAPI/socketio app.
- **Issues:**
  - #5669 (closed): "SearXNG rate limiter: _url_locks and _url_last_request can diverge, orphaning timestamps". Follow-ups #5748 and #6528 cover eviction and hot-path lock problems.
  - #8474 (open): "SearXNG disabled warning and search-engine construction logs repeat on every agent search step". The engine was constructed 339 times in one run (about 6,400 log lines).
  - #4737 (open): "specify search providers for Searxng calls". This is an engine-allowlist need, which Clipdesk already enforces.
- **Verdict: PATTERN ONLY.** Reuse two ideas:
  - Rate-limit per instance at module or process level, not per client object.
  - Drop results whose URL points at the SearXNG host.

  Skip the HTML-scraping fallback. We control the instance, so enable JSON.

## 2. langchain-ai/local-deep-researcher (MIT). PATTERN ONLY

- **Architecture:** a 5-node LangGraph loop: `generate_query` (JSON mode) → `web_research` → `summarize_sources`
  (running summary, extended each round) → `reflect_on_summary` (JSON `{knowledge_gap, follow_up_query}`) →
  `route_research` (loop while `research_loop_count <= max_web_research_loops`) → `finalize_summary` (dedupe source lines).
  - If query JSON fails to parse, it falls back to the raw text with think tokens stripped.
  - If reflection fails, it falls back to `"Tell me more about {topic}"`.
  - Files opened: `src/ollama_deep_researcher/graph.py`, `prompts.py`, `utils.py`.
- **SearXNG:**
  - `utils.searxng_search` uses LangChain's `SearxSearchWrapper(searx_host=SEARXNG_URL)` with `max_results=3`.
  - Incomplete results are skipped with a print.
  - The optional full-page fetch is `httpx` with a 10s timeout, then `markdownify`. It has no SSRF guard and no size cap.
  - There's no engine-failure handling at all.
- **Local models:** Ollama (`ChatOllama(format="json")`) and LM Studio (`lmstudio.py`), with a `strip_thinking_tokens` option.
- **Footprint:** 11 deps: langgraph, langchain-community, langchain-ollama, langchain-openai (listed twice), openai,
  tavily-python, duckduckgo-search, httpx, markdownify, python-dotenv. Last push 2026-10-15.
- **Issues:**
  - #70 (open): "Failure to produce JSON reflection output for small (DeepSeek-R1-1.5b) models".
  - #47 (open): "Langchain_ollama structured output failed for multiple new models on Ollama".
  - #41 (open): "reflect_on_summary: TypeError('<=' not supported between instances of 'int' and 'str')". A config type bug in the loop guard.
- **Verdict: PATTERN ONLY.** This is the skeleton to copy for (a): fixed loop budget, running summary, gap-to-query reflection and a deterministic fallback query.

## 3. assafelovic/gpt-researcher (Apache-2.0). PATTERN ONLY

- **Architecture** (`gpt_researcher/skills/deep_research.py`):
  - `run()` first generates a research plan of follow-up questions and auto-answers them. It then calls a recursive
    `deep_research(query, breadth, depth, learnings, citations, visited_urls)`.
  - Each level generates `breadth` SERP queries (`{query, researchGoal}`), runs them under `asyncio.Semaphore(concurrency_limit)`
    (default breadth=4, depth=2, concurrency=2), and extracts `{"learnings":[{insight, sourceUrl}], "followUpQuestions":[...]}` per branch.
  - It then recurses with `new_breadth = max(2, breadth // 2)` and `next_query = researchGoal + followUpQuestions`.
  - Guards: stop if zero queries are generated, stop if every branch at a level fails (comment cites #1579), and trim context to a word limit.
  - JSON is repaired with `json-repair`/`json5`.
  - Also opened: `gpt_researcher/retrievers/searx/searx.py`.
- **SearXNG** (`retrievers/searx/searx.py`):
  - `GET {SEARX_URL}/search` with only `q` and `format=json`, `Accept: application/json` and `timeout=20`.
  - `query_domains` becomes `(site:a OR site:b) query`.
  - Snippets are capped to 100 chars on purpose so the pipeline still scrapes the real page (see #1846/#1892).
  - Any RequestException is re-raised as a generic Exception. There's no engine-level handling.
- **Local models:** `ollama`, `langchain-ollama`, `litellm`.
- **Footprint:** `requirements.txt` has 48 entries. `pyproject.toml` `[project].dependencies` pins 140 packages (a lock-style list:
  langchain*, langgraph-cli, litellm, unstructured, weasyprint, nltk, tokenizers, huggingface-hub, feedparser...).
  playwright/selenium/scrapy appear only in an optional extra.
- **Issues:**
  - #1846 (closed): "Snippet retrievers (searx): search snippets >100 chars are treated as prefetched full content, so pages are never scraped". Reports shipped with zero verifiable citations.
  - #1764 (open): "Research is getting stucked every other time while giving no meaningful logs". Seen with local SearXNG + Ollama.
  - #1271 (closed): "Never Ending Generation Loop with Ollama and Searxng".
- **Verdict: PATTERN ONLY.** Copy four things:
  - The breadth-halving recursion.
  - The `learnings[] + followUpQuestions[] + sourceUrl` extraction schema.
  - The "stop descent if no branch succeeded" guard.
  - Keeping a snippet and fetched page text as distinct states, so a snippet is never treated as the page.

  Apache-2.0 requires keeping the NOTICE/attribution if any code is copied verbatim.

## 4. stanford-oval/storm (MIT; last push 2025-09-30). PATTERN ONLY

- **Architecture:**
  - `persona_generator.py`: `FindRelatedTopic` lists related Wikipedia URLs and fetches each page's title and TOC.
    `GenPersona` then produces N editor personas, each a perspective with a focus description.
  - `knowledge_curation.py`: `ConvSimulator` runs, per persona and in parallel through a ThreadPoolExecutor, up to `max_turn` turns of:
    - `WikiWriter` asks one question given the persona and conversation (only the last 4 turns are shown in full; earlier answers are elided; 2,500-word cap).
    - `TopicExpert` turns the question into ≤ `max_search_queries` queries (`QuestionToQuery`), retrieves with `exclude_urls`,
      and answers only from top-1 snippets (1,000-word cap). With no results it says "Sorry, I cannot find information...".
    - The writer ends with "Thank you so much for your help!".
  - Files opened: `knowledge_storm/storm_wiki/modules/knowledge_curation.py`, `.../persona_generator.py`, `knowledge_storm/rm.py`.
- **SearXNG** (`rm.py` class `SearXNG`):
  - `requests.get(url, headers=Bearer?, params={"q", "format": "json"})` with no timeout.
  - All exceptions are caught and logged per query. Results are mapped to `{description, snippets, title, url}`.
- **Local models:** `lm.py` has `OllamaClient(dspy.OllamaLocal)`, `VLLMClient`, `TGIClient` and `LitellmModel`. There's an
  `examples/storm_examples/run_storm_wiki_ollama_with_searxng.py`.
- **Footprint:** `requirements.txt` has 12 entries: dspy_ai==2.4.9 (old pin), sentence-transformers, qdrant-client,
  langchain-qdrant/huggingface, trafilatura, litellm, wikipedia, diskcache. That brings torch through sentence-transformers.
- **Issues:**
  - #340 (open): "Segmentation Fault in trafilatura When Processing Empty/Invalid HTML Content (403 Responses)".
  - #324 (open): "ImportError: lxml.html.clean module is now a separate project lxml_html_clean".
  - #217 (open): "Want to run fully locally using OLLAMA and SEARXNG".
- **Verdict: PATTERN ONLY.** The project is stale (no push in 14 months) and the dependencies are old. The perspective → question → query → grounded-answer
  turn is worth reimplementing, with three changes:
  - Generate personas from the topic alone, not from Wikipedia TOCs.
  - Add timeouts.
  - Cap turns.

## 5. searxng/searxng (AGPL-3.0). ADOPT as a separate, unmodified container

- **Architecture:** a Flask app that fans a query out to per-engine processors and merges and ranks results. Engines are suspended
  on errors. Files opened: `searx/settings.yml`, `searx/webapp.py`, `searx/webutils.py`, `searx/search/__init__.py`,
  `searx/limiter.py`, `searx/limiter.toml`, `searx/botdetection/http_accept.py`, `http_user_agent.py`,
  `http_accept_encoding.py`, `http_accept_language.py`, `container/settings.template.yml`.
- **JSON API facts from source:**
  - `webapp.search()` returns **HTTP 403** when `format` isn't in `search.formats` (lines ~654-655), and the default
    `settings.yml` has `formats: [html]` only.
  - The JSON body (`webutils.get_json_response`) is
    `{query, results, answers, corrections, infoboxes, suggestions, unresponsive_engines}`. There's no total count.
  - Timeouts: `outgoing.request_timeout: 3.0` is the per-engine default. The effective timeout is `max(engine timeouts)`,
    clipped by `max_request_timeout` (commented out by default) and by the request's `timeout_limit` param (`search/__init__.py`).
  - Upstream engines now go through `curl_cffi` (`requirements.txt`: `curl_cffi==0.17.0`).
  - Engine suspension (`search.suspended_times`): AccessDenied (402/403) 180s, TooManyRequests (429) 180s, CAPTCHA 3600s,
    Cloudflare CAPTCHA 15 days, Cloudflare AccessDenied 1 day, reCAPTCHA 7 days.
- **Limiter risk specific to Clipdesk:**
  - `server.limiter: false` is the default. If someone enables it, `limiter.py` applies botdetection filters to `/search`
    that all return **429**: `http_accept` needs `text/html` in Accept, `http_accept_encoding` needs gzip or deflate,
    `http_accept_language` needs a non-empty Accept-Language, and `http_user_agent` rejects a regex that includes `Python` and `python-requests`.
  - Clipdesk's `api/app/searxng.py` currently sends `Accept: application/json` and `Accept-Encoding: identity`, and no Accept-Language. **It would be 429'd by the limiter.**
  - *Resolved 2026-12-05:* `searxng.py` now always sends Accept-Language, and `deploy/searxng/settings.yml` keeps `limiter: false` (the limiter would still reject `Accept-Encoding: identity`).
  - Keep `limiter: false` on the private instance, or put the gateway's address in `botdetection.ip_lists.pass_ip`.
  - Read-only observation; I changed nothing in Clipdesk.
- **Issues:**
  - #6866 (closed): "Most of the common search engines fail to answer". Brave suspended for too many requests; Google and Qwant access denied, on 2026.10.17.
  - #6819 (closed): "Brave Too many requests" after a single request.
  - #6779 (open): "DuckDuckGo responds with Captcha every time when using Default language [all]". Pass an explicit `language`.
- **Verdict:** ADOPT, running the upstream image as a service rather than as a Python dependency. Pin the image digest.
  - Mount `settings.yml` with `use_default_settings: true`, `formats: [html, json]` and a small engine allowlist that favours API-style engines (wikipedia, arxiv, github, mojeek...). *Clipdesk's decision: mojeek and other HTML-scraped engines are excluded by default; see the decision record.*
  - Set `SEARXNG_SECRET` from the environment; the template ships a placeholder.
  - Treat `unresponsive_engines` as per-engine breaker input. Clipdesk already does this.
  - Always send `language`. Use `timeout_limit` to bound fan-out.

## 6. adbar/trafilatura (Apache-2.0). OPTIONAL dependency, as a pinned extra

- **Architecture:** `trafilatura/core.py` `extract(filecontent, url=None, fast, favor_precision|recall, include_comments,
  output_format, include_tables, include_links, deduplicate, with_metadata, max_tree_size, url_blacklist, config)`.
  - It runs `_prepare_tree` → `trafilatura_sequence` (main extractor, then comparison with the internal readability/jusText fallbacks)
    → `_recall_retry`.
  - The fallbacks are vendored: `trafilatura/readability_lxml.py`, `trafilatura/justext_lite.py`. Also present: `main_extractor.py`, `htmlprocessing.py`.
  - `extract()` itself doesn't fetch. `downloads.py`/`fetch_url` uses urllib3; don't use it, because it would bypass Clipdesk's pinned fetcher.
- **Footprint, verified from pyproject and PyPI:**
  - trafilatura 2.4.0 (2026-11-23), py >=3.10.
  - Direct deps: `certifi, charset_normalizer>=3.5.3, courlan>=1.5.0, htmldate>=1.11.0, lxml>=6.1.3, urllib3>=2.8,<3`.
  - Transitive: courlan → urllib3; htmldate → dateparser, python-dateutil, lxml, charset_normalizer, urllib3;
    dateparser 1.5.1 → python-dateutil, pytz, regex, tzlocal; python-dateutil 4.0.0 → tzdata. Total ≈ 12-13 packages.
  - Native wheels needed: `lxml` 6.2.1 and `regex` 2026.12.2. Both publish cp314 wheels, including macOS arm64 (checked on PyPI).
  - `[all]` adds pycurl, faust-cchardet, py3langid and brotli. Don't use it.
- **Issues:**
  - #840 (closed): "Intermittent SEGV during concurrent extract() calls" (ThreadPoolExecutor, 50-100 docs).
  - #925 (closed): "SIGSEGV occurs during concurrent extract() calls in 2.2.0". It recurred after the #856 fix. A faulthandler dump showed two threads inside `_prepare_tree` and `tree_cleaning`. The maintainer couldn't reproduce and noted "this may not be the end of it".
  - STORM #340 is a related segfault on empty or invalid HTML from 403 pages.
- **Verdict: OPTIONAL extra**, e.g. `clipdesk[extract]` with `trafilatura==2.4.0` and hash-locked transitive deps.
  Mitigations:
  - Never call trafilatura from multiple threads in one process. Use a single-worker lock, or better a `ProcessPoolExecutor(max_workers=1-2)`, so a segfault kills a worker and not the API.
  - Only pass bytes our fetcher already capped.
  - Skip non-2xx and empty bodies.
  - Set `max_tree_size`.
  - Keep the stdlib strip-markup fallback that `api/app/connectors.py::_optional_trafilatura` already has.

## 7. unclecode/crawl4ai (Apache-2.0). REJECT

- **Architecture:** an async Playwright crawler (`crawl4ai/async_webcrawler.py`, `async_crawler_strategy.py`, `browser_manager.py`).
  - Markdown generation, BM25 and LLM extraction strategies, an adaptive crawler, an anti-bot detector, and an `egress_policy.py`.
  - Also ships a Docker server.
- **Search backends:** none relevant. It's a fetcher/renderer, not a search client.
- **Local models:** LLM extraction goes through `unclecode-litellm==1.81.13`, a vendored litellm fork.
- **Footprint:** 34 direct deps (crawl4ai 0.9.6), including playwright, patchright, playwright-stealth, fake-useragent,
  the litellm fork, shapely/alphashape, nltk, numpy, pillow and aiosqlite. Extras `torch`/`transformer`/`cosine` add torch and
  sentence-transformers. It also needs a Chromium download.
- **Issues:**
  - #2202 (open): "Browser pages and renderer processes accumulate for weeks on non-streaming /crawl (Docker 0.9.2)".
  - #2657 (open): "The page of a crawl that finishes alone is never closed, and its scripts keep running at full speed".
  - #1256 (open): "Memory Leak on Repeated /md Requests via Docker (MacOS)".
  - #1326 (closed): "BrowserContext.new_page: Target page, context or browser has been closed" under load.
- **Verdict: REJECT.** It contradicts the SSRF-pinned stdlib fetcher (a browser fetches subresources outside our pinning)
  and the operational profile. If JS-rendered pages ever matter, isolate a headless browser as a separate sandboxed service.

## 8. kurtmckee/feedparser (BSD-2-Clause). OPTIONAL dependency; defer until measured

- **Architecture:** `feedparser/api.py` `parse(url_file_stream_or_string, response_headers=None,
  resolve_relative_uris=None, sanitize_html=None)`.
  - It tries the strict SAX parser (`parsers/strict.py`). If the XML is malformed it sets `bozo` and retries with the
    sgmllib-based `parsers/loose.py`.
  - Encoding detection is in `feedparser/encodings.py`:
    - RFC 3023: HTTP Content-Type charset vs XML declaration vs BOM.
    - Fallback order includes windows-1252.
  - Also opened: `feedparser/http.py`.
- **What stdlib ET misses** (from the file list: `datetimes/{asctime,greek,hungarian,korean,perforce}.py`,
  `namespaces/{itunes,mediarss,dc,georss,psc,cc,admin}.py`, `sanitizer.py`, `urls.py`, `parsers/json.py`):
  1. Not-well-formed feeds: unescaped `&`, bad entities, HTML in titles. `ET.fromstring` raises and you get zero items, while the loose parser recovers.
  2. Mislabelled encodings: a header that disagrees with the declaration, cp1252 bytes declared as UTF-8.
  3. Non-RFC-822 dates: localized month names, asctime, W3CDTF variants. Normalized to `*_parsed`.
  4. RSS 0.9x/1.0 RDF/Atom 0.3/Atom 1.0 normalized into one entry model, including `media:`, `itunes:`, `dc:`.
  5. `xml:base`/relative link resolution.
  6. HTML sanitizing of content.

  ET with modern expat already mitigates entity-expansion bombs, so feedparser isn't a security upgrade.
- **Footprint:** release 6.0.14 (PyPI, 2026-07-30) requires only `feedparser-sgmllib>=2,<3` (2.1.0, PSF-2.0).
  - Main-branch `pyproject.toml` adds `requests>=2.20.0`, and `http.py` on main imports requests. That isn't released yet; watch for it.
  - Always pass **bytes plus `response_headers`** from Clipdesk's fetcher. Never pass a URL, because feedparser's own HTTP bypasses SSRF pinning.
- **Issues:**
  - #622 (open): "Three uncaught exceptions in parse() on malformed feeds (contract violation)". ValueError and UnicodeDecodeError escape `parse()` on hostile bytes, so wrap it in try/except.
  - #142 (open): "Parsing 'The Verge' results in SAXParseException". Some real feeds still fail.
  - #529 (closed): "Deprecated sgmllib3k dependency". Now replaced by feedparser-sgmllib.
- **Verdict: OPTIONAL.** Cheap (1 transitive dep), but only worth it if production shows ET failures.
  Log ET parse failures and missing dates per feed for 2 weeks. If more than a few percent of configured feeds fail, add `feedparser==6.0.14` as a pinned extra, used as the fallback parser when ET raises.

## 9. pgvector/pgvector (PostgreSQL License). LATER

- **Architecture:** a C extension (`src/hnsw*.c`, `src/ivf*.c`) adding `vector` (≤2,000 dims indexed), `halfvec` (≤4,000) and `bit`.
  - HNSW and IVFFlat indexes.
  - Since 0.8.0, iterative index scans (`hnsw.iterative_scan = strict_order|relaxed_order`) fix filtered queries that return too few rows. With the default `ef_search=40` and a 10%-selective filter, only about 4 rows come back.
  - README covers hybrid search with Postgres full-text search.
  - Latest tag v0.8.7. Issue #1042 is "0.9.0 Plan" (open).
  - File opened: `README.md`.
- **Footprint:** no Python dep is required; vectors can be passed as text literals. `pgvector-python` (MIT) is optional.
  Needs the extension in the DB image (`pgvector/pgvector:pgNN` image, Homebrew, or APT).
- **Issues:**
  - #1083 (closed): "High memory usage during HNSW VACUUM". 772 MiB RSS on a 100k-row index with `maintenance_work_mem=64MB`.
  - #1068 (closed): "Iterative HNSW scan during vacuum fails with `ERROR: cannot load deleted element`". Fixed upstream in commit 2f7507eb.
  - #1032 (closed): the planner rejects HNSW for `ORDER BY ... LIMIT k` with an `= ANY(...)` filter because the cost is overestimated.
- **Verdict: LATER.** Today use Postgres FTS (`tsvector` + GIN, optionally `pg_trgm`) for the evidence index, plus content-hash
  and URL-canonical dedupe. Embeddings depend on the paired Mac (Ollama/MLX), which can be offline, so vectors would need a backfill queue and nullable columns anyway.
  Prepare now so adoption later is a migration, not a redesign:
  - A separate `evidence_chunk` table with `content_sha256`, `embedding_model` and `embedded_at` columns.

  Adopt when the corpus passes roughly tens of thousands of chunks or semantic near-duplicate detection is needed. When adopted, use `halfvec` for local models (768-1024 dims) and enable iterative scans for tenant/project filters.

## 10. yacy/yacy_search_server (GPL-2.0-or-later). REJECT

- **Architecture:** a Java P2P search engine with its own crawler, embedded Solr and an RWI index (`build.xml`, `ivy.xml`).
  - The search API is `source/net/yacy/htroot/yacysearch.java` (`htroot/yacysearch.json` template). Params: `query`/`search`,
    `maximumRecords`/`count`/`rows`, `startRecord`/`offset`, `contentdom`, `resource=local|global`, `verify`, `nav`.
  - Active: last push 2026-12-02.
- **Integration:** SearXNG already ships `searx/engines/yacy.py`. If a private local index is ever wanted, plug it in through SearXNG rather than integrating directly.
- **Issues:**
  - #552 (open): "Running out of Heap space even with JVM memory set to 24GB".
  - #844 (open): "Native-thread exhaustion and closed Solr IndexWriter observed when attempting to delete all index entries".
  - #654 (open): "Crawler reliability issues".
  - #451 (open): "Crawler generic timeout is ignored".
- **Verdict: REJECT** for now. A JVM, a multi-GB heap and a crawler to operate, for marginal recall gain over SearXNG's engines. GPL code must not be copied into Clipdesk.

---

## A. Best iterative research loop to reimplement (~200 lines, no framework)

A synthesis of local-deep-researcher (loop skeleton and fallbacks), gpt-researcher (learnings schema, breadth halving, failure
guards), STORM (perspectives) and LDR (caps on what goes into prompts). Put it all behind the existing gateway, breakers and fetcher.

```
research(topic, budget):                       # budget: rounds<=3, queries<=12, wall<=N s, tokens
  ledger = EvidenceLedger()                    # keyed by canonical URL + content sha256; tracks snippet vs fetched
  perspectives = llm_json(PERSONAS, topic, n=3) or ["general"]           # STORM GenPersona, no Wikipedia fetch
  frontier = [q for p in perspectives for q in llm_json(QUERIES, topic, p, k=2)]  # {query, goal, perspective}
  if not frontier: frontier = [{"query": topic, "goal": "overview"}]     # LDR-researcher fallback
  for round in range(budget.rounds):
      breadth = max(2, budget.breadth >> round)                          # gpt-researcher halving
      batch = dedupe_against(ledger.queries_seen, frontier)[:breadth]
      results = gather_bounded(search_gateway, batch, concurrency=2)     # SearXNG+connectors, breakers apply
      if all(r.failed for r in results): break                           # gpt-researcher #1579 guard
      new = ledger.add(results)                                          # snippets only
      fetch_top(new, k=3)                                                # pinned fetcher -> trafilatura worker (optional)
      if not new: break                                                  # no novel URLs -> stop
      notes = llm_json(LEARNINGS, topic, ledger.compact(cap=1500 chars))  # {learnings:[{insight, source_url}],
                                                                         #  gaps:[...], follow_up:[{query, goal}], done:bool}
      ledger.add_learnings(notes.learnings, require_source_in_ledger=True)  # drop uncited/hallucinated URLs
      if notes.done or budget.exhausted(): break
      frontier = notes.follow_up or [{"query": f"{topic} {g}"} for g in notes.gaps]
  return synthesize(topic, ledger.learnings, cite_only=ledger.fetched_or_snippet_urls)
```

Rules taken from the sources:
- JSON mode with a schema, then a regex/`json` repair, then a deterministic fallback query. Small local models fail JSON (local-deep-researcher #70, #47).
- Strip `<think>` blocks.
- Show the LLM only the last N queries and a capped knowledge digest (LDR caps of 10 queries, 200-char snippets, 1,500 chars).
- Keep snippet and fetched page text as distinct states (gpt-researcher #1846).
- The grounded-answer prompt must allow "cannot find" (STORM `AnswerQuestion`).
- Hard stops: round or query budget reached, wall-clock limit, no novel URLs, all branches failed, or the LLM says done.
  Every loop in these repos that lacked hard stops produced "stuck/never-ending" reports (gpt-researcher #1271, #1764).

## B. trafilatura as a pinned optional extra

Yes. Use `trafilatura==2.4.0`. Its transitive set is certifi, charset-normalizer, courlan, htmldate, dateparser, python-dateutil,
tzdata, pytz, regex, tzlocal, lxml and urllib3. Only lxml and regex are compiled, and both have cp314 wheels.
- Install with hashes.
- Call only `trafilatura.extract(bytes_or_str, url=..., max_tree_size=..., favor_precision=True)` on content our fetcher already capped.
- Run it in a separate worker process with a per-document timeout, because of the concurrency segfaults (#840, #925).
- Keep the current behaviour when it isn't installed.

## C. feedparser vs stdlib ElementTree

ET is fine for well-formed RSS 2.0 and Atom 1.0. feedparser adds recovery from malformed XML (loose parser), RFC 3023 encoding
reconciliation with the cp1252 fallback, broad date parsing, normalization across namespaces and versions, relative-URL
resolution and HTML sanitizing. Cost is 1 small dependency. The catches: it can still raise (#622), and HTTP must stay ours. Recommendation: measure ET failures first, then add it as an
optional fallback parser if they're material.

## D. pgvector now vs later

Later. FTS plus dedupe covers the current local evidence index. pgvector needs the extension in the Postgres image and an
embedding pipeline that depends on the Mac being available. It also brings known HNSW vacuum and iterative-scan edge cases (#1083, #1068, both closed, so keep ≥0.8.7).
Design the schema now so adding it later is only a migration.

## E. AGPL implications of SearXNG as a separate, unmodified container (not legal advice; confirm with counsel or GRC)

- AGPL-3.0 §13's extra duty is to offer Corresponding Source to users who interact with a **modified** version over a
  network. Running the unmodified upstream image triggers no source-offer duty beyond what the upstream already publishes.
- Clipdesk calling SearXNG's HTTP/JSON API from its own process is normally treated as communication between separate programs,
  not a combined work. Clipdesk's code doesn't become AGPL. Keep it that way:
  - Don't import SearXNG Python modules.
  - Don't copy engine or parser code, or the botdetection regexes, into Clipdesk.
  - Don't build a Clipdesk image that contains SearXNG code.
- Configuration via a mounted `settings.yml` is configuration, not modification. Patching `searx/` (custom engines, templates, plugins)
  would make it a modified version. Then §13 applies to anyone who interacts with it over the network. Exposure is low because only the gateway does, but
  avoid it, or publish the patch set.
- If Clipdesk ever **distributes** SearXNG to customers (bundled image or tarball, not just a compose file that pulls upstream),
  AGPL/GPL distribution terms apply to that component: license text plus source availability. The same reasoning applies to YaCy (GPL-2.0+).
- Operationally:
  - Pin the upstream image by digest.
  - Keep the upstream LICENSE in the deploy notes.
  - Keep `brand` links pointing upstream.

## Additional maintained repos worth knowing (metadata verified via `gh api`)

- **buriy/python-readability** (`readability-lxml` 0.9, Apache-2.0, pushed 2026-08-27). A lighter fallback extractor (lxml, chardet,
  cssselect). trafilatura vendors a copy, so it's only useful if trafilatura is rejected.
- **chatnoir-eu/chatnoir-resiliparse** (`resiliparse` 2.1.0, Apache-2.0, pushed 2026-11-27). A very fast C++-backed HTML-to-text
  and main-content extractor whose only required dep is `fastwarc`. Worth benchmarking against trafilatura if extraction CPU matters.
- **pgvector/pgvector-python** (MIT, pushed 2026-11-05). The adapter to use if and when pgvector is adopted.
- Not recommended: **deedy5/ddgs** (MIT, used by gpt-researcher). It scrapes search engines directly, which is the CAPTCHA/429
  problem SearXNG already centralizes.
