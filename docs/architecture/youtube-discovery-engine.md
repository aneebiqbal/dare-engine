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
used by the tests and available to a future Discover screen.

## Verification (2026-12-05)

| Check | Result |
| --- | --- |
| Unit tests | `tests/unit/test_video_discovery.py` 14 passed (families, dedupe, channel aggregation, format, quota-skip, failure isolation, enrichment, persistence, endpoint) |
| Full unit + security suite | **1596 passed, 3 skipped, 0 failed** (`pytest tests/unit tests/security`) |
| Migration | `0098` applies from an empty database; `\d discovered_videos` verified |
| Upsert | real Postgres: first insert 1 row, second insert updates the same row (1 row, new title) |
| Live YouTube | `discover("video editing", ["AI editing"])` → 5 families, 8 real videos, 8 channels, formats + view/duration statistics. No invented references. |
| Contract | `contracts/openapi.yaml` regenerated; served methods == contract methods (403/403); `tsc --noEmit` clean |

## Honest limits

* `youtube_search` orders by `viewCount` inside a 30-day window. For a broad
  topic the most-viewed uploads are often older, so some families return
  nothing. This is a known yield limit, not a fabrication: `counts` reports
  exactly what each family returned.
* `format` is `unknown` until `videos.list` enrichment runs; a `#shorts` tag is
  decisive, otherwise the duration decides.
* Discovery is metadata-only. No audio, no frames, no transcript, no download.
  See `docs/security/youtube-compliance.md`.
* The Discover **UI** is not built yet; the API and the reference store are.
