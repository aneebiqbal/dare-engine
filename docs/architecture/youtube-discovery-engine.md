# YouTube-first discovery engine

Status: implemented and verified 2026-12-05. The research object is a **video**,
not an article (mandate §1/§6). This document records what was built, the
evidence, and the honest limits.

## Why

Before this change the pipeline treated YouTube as one optional lane among many:

* the YouTube lane asked `_queries(topic)` — the topic name and its keywords,
  i.e. the same phrase up to four times;
* `youtube` was **not** in `_SUFFICIENCY_KEEP`, so a sufficient article pack
  silently skipped video discovery entirely;
* a video reference kept only `evidence_items` columns (title, url, video id,
  description, date). Channel identity, duration, public statistics, format and
  the query that found it had nowhere to live.

## What changed

| Piece | File | Behaviour |
| --- | --- | --- |
| Query families | `api/app/video_discovery.py` | A topic expands into the subject, up to two keywords, then challenge / transformation / comparison / frustration / experiment / workflow / misconception / tools / questions. Bounded by `MAX_VIDEO_QUERIES = 5` (one `search.list` costs 100 units of the 10,000/day default quota). |
| Video-first sufficiency | `api/app/intelligence.py` (`_SUFFICIENCY_KEEP`) | `youtube` is never the lane skipped when articles already look sufficient. |
| Video share in the idea prompt | `api/app/intelligence.py` (`IDEATION_VIDEO_ITEMS`) | the model reads up to 3 video references out of 10 evidence items (was 1), so it sees what already exists instead of cloning it. |
| Channel + thumbnail | `api/app/connectors.py` (`youtube_search`) | `search.list` already returns `channelTitle`, `channelId` and a thumbnail; they are now kept on the record. |
| Public statistics | `api/app/connectors.py` (`youtube_video_details`) | One `videos.list` call (1 unit, up to 50 ids) adds duration, view/like/comment counts. Private analytics are never requested. |
| Reference store | `api/app/migrations/0098_discovered_videos.sql`, `video_discovery.store_discovered` | One row per `(topic, video)` with channel, thumbnail, duration, public statistics, `format` (long/shorts/unknown), the query `families` that found it, provider/method and retrieval time. Upserted, so a re-run updates in place. |
| Pipeline persistence | `api/app/intelligence.py` (`_persist_discovered`) | After evidence is stored, a live video lane is enriched and upserted. Reused evidence and fixtures are never enriched, so unit tests make no network call. |
| Discovery API | `api/app/channel_research.py` (`GET /me/channels/{channel_id}/discovery`) | The channel's discovered videos and the aggregated channel landscape. Owner-scoped. |

`video_discovery.discover()` is also a standalone, dependency-light entry point
used by the tests and by the pipeline's single YouTube lane.

## Yield and quota: the v2 corrections (mandate §3/§4)

The first version exposed two problems that the live run made concrete: eight
references from five query families, and `order=viewCount` inside a 30-day
window that hid the established videos a creator actually needs.

| Piece | File | Behaviour |
| --- | --- | --- |
| Search strategies | `video_discovery.STRATEGIES` | Every query carries an objective: `evergreen` (`viewCount`, no date window — established references), `recent` (`date`, 21 days — current demand) or `relevance` (`relevance`, no window — closest match). The subject and the creator's own keywords lead as evergreen; the angle families alternate relevance / recent. |
| Adaptive allocation | `video_discovery.allocate`, `discover` | The plan is a candidate pool, not a fixed list. After each query the remaining budget is re-ordered toward the strategy that has actually produced relevant evidence, so a family that returns nothing no longer consumes its slot and stops. |
| Per-query metrics | `discover` → `counts["per_query"]` | Each query reports `returned`, `unique`, `duplicates`, `relevant`, `matched_terms`, `information_gain`, `units` and `latency_ms`, plus the strategy and window used. A run is judged by relevant evidence per unit, not by call count. |
| Quota planner | `video_discovery.search_budget`, `connectors.youtube_units_today` | `search.list` is ledgered at 100 units. A run may spend only `10,000 - used - RESERVED_SEARCH_UNITS`, where the reserve (2,000) is held back for interactive creator requests. An unreadable ledger means "no proven capacity", never a free day. |
| Research brief | `video_discovery.build_brief`, `store_brief`; migration `0099` | Every run writes a structured summary of one topic: video landscape, channel landscape, existing formats, repeated premises, underexplored questions, audience problems, creative opportunities and evidence limitations. Every section is derived from retrieved evidence and says so. |
| Reference provenance | migration `0099` | `discovered_videos` also stores the `strategy` that found each video and the topic terms it matched — the honest relevance signal, not a guessed score. |

`youtube_search` now ledger its 100 units on a successful response (an empty
answer is still spent capacity), and a family that raises reports through
`connectors.note_provider_failure` so the run's status sink and the cross-run
circuit see what a direct connector call would have reported.

### Discover workspace and reference detail (mandate §6/§7)

`web/app/discover` and `web/components/discover.tsx` are the workspace: filter
by text, format, query family and topic; sort by recency, matched terms, views
or duration; save a reference into a real reference channel; add a reference
channel; compare up to four references side by side; read the channel landscape
and the per-topic research brief. Every action is backed by an existing endpoint
— there are no decorative buttons. `web/app/discover/[videoId]` is the
reference detail: public metadata, the query family and strategy that found it,
related references, and an explicit "what this is not" panel that states no
scene, hook or transcript was analysed.

## Verification (2026-12-05)

| Check | Result |
| --- | --- |
| Unit tests | `tests/unit/test_video_discovery.py` 24 passed (families, strategies, adaptive allocation, quota reserve, per-query metrics, dedupe, channels, format, failure isolation, enrichment, brief, persistence, endpoint) |
| Full unit + security suite | **1609 passed, 3 skipped, 0 failed** (`pytest tests/unit tests/security`) |
| Migrations | `0098` and `0099` apply from an empty database; `\d discovered_videos` / `\d research_briefs` verified |
| Upsert | real Postgres: first insert 1 row, second insert updates the same row (1 row, new title) |
| Live pipeline | a real `POST /me/channels/{id}/research` run stored 37 evidence records, **19 YouTube references / 19 channels**, and the research brief, then stopped at `ideate` (no paired model). |
| Live planner metrics | 5 queries, 500 units, 19 unique, 16 relevant; `per_query` shows which family produced what. |
| Browser | `scripts/shoot_discover.py` — Discover (1440×900), a reference detail, and the 1920/1280/1024/390 matrix; **0 console errors**; `benchmarks/screenshots/discover-2026-12-05/` |
| Contract | `contracts/openapi.yaml` regenerated (358 paths); `web/lib/api-types.ts` regenerated; `tsc --noEmit` clean |
| Rate limiting | a later live call answered HTTP 429 from YouTube; discovery reported zero yield and no invented references. |

## Honest limits

* `format` is `unknown` until `videos.list` enrichment runs; a `#shorts` tag is
  decisive, otherwise the duration decides, and the duration heuristic is
  labelled as one — it is never reported as a platform-declared format.
* Discovery is metadata-only. No audio, no frames, no transcript, no download.
  See `docs/security/youtube-compliance.md`.
* The relevance signal is word overlap between the topic and a reference's own
  title/description. It is not a model judgement of quality or of fit.
* The quota ceiling is the *documented* 10,000 units/day. A project's real
  allocation can differ; the endpoint says so.
* The research brief's "creative opportunities" are observations about coverage
  (a crowded word, an angle that returned nothing), not evaluated ideas.
* Live end-to-end certification still needs a healthy paired worker: the local
  run reaches the retrieve checkpoint and then stops at `ideate` with no model.
