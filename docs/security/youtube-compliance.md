# YouTube compliance

Clipdesk researches **public** YouTube metadata. This page records the boundary
the code enforces; it is an engineering control list, not legal advice.

## Permitted

| Data | How it is obtained | Where it is stored |
| --- | --- | --- |
| Video id, canonical URL, title, description, thumbnail URL, publish time | `search.list` (YouTube Data API v3, 100 units/call) | `evidence_items`, `discovered_videos` |
| Channel id / title | `search.list` snippet | `discovered_videos` |
| Duration, view / like / comment counts | `videos.list` (1 unit/call, ≤50 ids) | `discovered_videos` |
| Question-shaped top-level comments | `commentThreads.list` (1 unit/call), text only, no author data | demand signals |
| Channel uploads / statistics for a channel the creator connected | `channels.list` + `playlistItems.list` | `channel_context` |

Every row carries provider, method, retrieval time and the query family that
found it. Quota is ledgered in `provider_usage`; a spent daily quota opens a
block until midnight Pacific and the provider is skipped, not retried.

## Not permitted (and not implemented)

* Private analytics: CTR, impressions, watch time, retention, traffic sources,
  audience demographics, revenue. These are not requested anywhere; derived
  analytics that would imply them stay `null` (`competitor_intel`, outliers).
* Downloading or storing third-party audiovisual content. No `yt-dlp`, no
  involuntary transcript, no frame extraction from reference videos.
* Circumventing quotas, CAPTCHAs, access controls or authorization, or using a
  second API project to multiply quota.
* Scraping Studio or unofficial endpoints that imply owner analytics.
* Invidious / third-party mirrors as a production dependency (rejected in the
  opportunity landscape dossier).

## Controls in code

* `api/app/connectors.py` — `youtube_block`, `youtube_skip_reason`,
  `record_youtube_units`, per-engine circuits; a 403 quota response is remembered
  for the Pacific day.
* `api/app/research_registry.py` — YouTube is `FREE_QUOTA`; the gateway refuses a
  request that would exceed the run's own budget.
* `api/app/video_discovery.py` — bounded query count, dedupe by video id, honest
  `skipped` reason when no key or a spent quota; never imitates a result.
* `api/app/channel_context.py` — channel analytics are read only for a channel
  the creator connected; public fields only.

## Creator responsibilities

A creator may only research channels they own or have permission to analyse.
Comment text is treated as untrusted data: it is never executed, never fed to a
shell, and never used to build a profile of an individual commenter. Reference
thumbnails are used for composition study only and are never shipped as final
assets.
