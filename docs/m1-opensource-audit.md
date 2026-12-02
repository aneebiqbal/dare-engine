# Open-source candidate audit (M1)

Verified via GitHub API / raw files on 2026-12-01 for the candidates in the
master plan §5.5. No repositories were cloned and no code was adopted. This is
a factual audit, not a legal opinion.

| # | Candidate | License (SPDX) | Pin | Decision | Tests | Footprint |
|---|---|---|---|---|---|---|
| 1 | LearningCircuit/local-deep-research | MIT | v2.0.5 / `19bfb481` | Reference-only | Extensive | High (full web app + DB + LLM) |
| 2 | assafelovic/gpt-researcher | Apache-2.0 | v3.8.0 / `38bfe681` | Reference-only | Extensive | High (provider/API costs) |
| 3 | stanford-oval/storm | MIT | v1.1.0 / `fb951af7` | Reference-only | None found | High (LLM calls) |
| 4 | adbar/trafilatura | Apache-2.0 | v2.4.0 / `f2345ea7` | Adopt (benchmark) | Extensive | Low |
| 5 | searxng/searxng | AGPL-3.0 | rolling / `ac80ddb0` | Adopt as optional connector | Yes | Moderate (Redis + server) |
| 6 | pgvector / pgvector-python | PostgreSQL / MIT | v0.8.7 / v0.5.1 | Adopt (benchmark) | Yes | Low–moderate |
| 7 | huggingface/sentence-transformers | Apache-2.0 | v6.3.0 / `8ef5af97` | Reference/Benchmark | Yes | Model-dependent |
| 8 | theograe/open-outlier | MIT | no tag / `84e4e1fd` | Reference-only | Some | Moderate-high |
| 9 | MikiDevStudio/YT-niche-finder | MIT | no tag / `930fcb42` | Reference-only | Extensive | Moderate |
| 10 | spiritpaper/outlier-lab | MIT | v0.12.2 / `1a63fdee` | Reference-only | Minimal | Moderate |

## Notes

1. **local-deep-research** — MIT (`/LICENSE`). `src/local_deep_research/` is a
   5,402-file full-stack app (FastAPI, SQLCipher, Docker) with research
   strategies, search-engine adapters and egress/privacy modes. Reference for
   engine routing and bounded research; adopting it would duplicate Clipdesk's
   own queue and stages.
2. **gpt-researcher** — Apache-2.0. `multi_agents/agents/researcher.py` is the
   useful seam: it forwards `parent_query`/`existing_headers` into the
   researcher and separates `conduct_research()` from `write_report()`. Reference
   for planning and subtopic continuity; do not inherit provider defaults.
3. **storm** — MIT. `knowledge_storm/` (`storm_wiki/`, `interface.py`, `lm.py`,
   `rm.py`). Reference for coverage planning and structured outlines. No tests
   found; LLM-call heavy.
4. **trafilatura** — Apache-2.0 (`pyproject.toml`). Single `extract()` entry
   point; 1,092 test/corpus files. Best candidate to benchmark as the
   permitted-page text/metadata extractor.
5. **searxng** — AGPL-3.0 (`/LICENSE`). `searx/engines/` + `searx/enginelib/`.
   Optional HTTP connector only; AGPL obligations attach to distribution or
   modification. Needs Redis + a web server.
6. **pgvector** — GitHub API reports `NOASSERTION`; the raw `/LICENSE` is the
   PostgreSQL License. `pgvector-python` is MIT. `examples/hybrid_search/rrf.py`
   is directly reusable (two CTEs + RRF `1/(k+rank)`, `k=60`). Benchmark in the
   existing Postgres against FTS before adopting.
7. **sentence-transformers** — Apache-2.0, `NOTICE.txt` present. `SentenceTransformer`,
   `CrossEncoder`, `util`; 201 test paths. Benchmark one small multilingual
   embedding and one reranker; model weights are licensed separately.
8. **open-outlier** — MIT. TypeScript monorepo. `packages/core/src/scoring.ts`
   and `similarity.ts` hold derived metrics; §5.4 YouTube derived-data policy
   applies. Reference for workflow shape only.
9. **YT-niche-finder** — MIT. `infrastructure/youtube/rss.py` is a no-key Atom
   novelty detector that spends Data API quota only on unseen videos — matches
   the §5.4 no-key-first policy. Reference for collector patterns; do not copy
   metrics.
10. **outlier-lab** — MIT. Browser extension + Go companion that downloads
    yt-dlp with SHA-256 verification. Reference only; browser interception and
    download logic is explicitly not to be copied.

## Could not verify

- pgvector SPDX via the GitHub API (non-standard "Other"); license text is the
  PostgreSQL License — confirm with counsel before distribution.
- outlier-lab JS test coverage (rate-limited tree fetch).
- Model-weight licenses for sentence-transformers checkpoints.

**Adoption decision for M1:** none. The existing pipeline, queue and connectors
suffice for the vertical slice; trafilatura and pgvector are the first candidates
to benchmark in M2 if extraction or retrieval quality justifies it.
