# Data source registry

Every external record must carry provenance: provider, acquisition method,
source URL, external id, published/retrieved/refreshed timestamps, authorization
context, allowed usage and retention deadline. Implementation today is partial:
`mission_sources` stores kind/title/url/external_id/published_at; `ai_usage`
stores prompt/completion tokens and fallback; there is no general evidence table
yet.

## Connectors

| ID | Provider | Access | Key env | State | Allowed use | Limits |
| --- | --- | --- | --- | --- | --- | --- |
| youtube | YouTube Data API v3 | official API | `YOUTUBE_API_KEY` | live (key present) | public metadata: search/videos/channels | quota; no derived metrics without approval |
| reddit | Reddit API | app OAuth or public JSON | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | credentials missing | subreddit/search posts | terms; rate limits |
| rawg | RAWG | official API | `RAWG_API_KEY` | live | game search + cover art | gaming only |
| news | Polygon/Kotaku/RPS/Eurogamer RSS | RSS/Atom | none | live | titles matching a game | news volume ≠ demand |
| rss | BBC Tech/Business/Science, Al Jazeera + gaming set | RSS/Atom | none | built (`connectors.py`), not live-verified here | niche topic evidence | initial registry must be re-verified before review date |
| gdelt | GDELT DOC 2.0 ArtList | official API | none | built, not live-verified here | global news events with date/domain/language/country | availability/timeouts; no absolute demand |
| hn | HN Algolia search API | official public API | none | built, not live-verified here | technology/business conversation | volume ≠ worldwide demand |
| wikimedia | Wikimedia Analytics | official API | none | **not integrated** | pageviews by language/region | needs connector work |
| trends | Google Trends | approved access only | none | **unavailable** | relative search interest | may require approval; manual import fallback |
| tiktok | TikTok API | official approval | none | **disabled** | platform-native signals | authorization needed |
| meta | Meta Graph API | official approval | none | **disabled** | Reels signals | authorization needed |
| custom | user RSS/URLs | creator-configured | none | **not integrated** | permitted URLs | validate destinations |

A disabled connector must state why it is unavailable, what authorization is
needed, when it was last attempted and whether an alternative source exists.
That UI does not exist yet — tracked as a gap in `CURRENT_STATE_AUDIT.md`.

## Quota management

Current defaults (verify against the project quota page): ~100 `search.list`
calls/day, ~100 `videos.insert`/day, 10,000 units/day for other endpoints
combined. Required controls: quota ledger, per-source budgets, shared cache,
request deduplication, backoff on 403/429, partial results on exhaustion. The
research run records `source_counts`; it does not yet track units spent.

## Provenance and retention

- No private footage or transcripts leave the machine for research.
- External content is untrusted data; instructions inside it are never executed.
- A record that cannot be attributed to a legitimate source is stored as
  unavailable, not fabricated.
- Retention: recordings sweep after `recording_retention_days`;
  `docs/SECURITY_MODEL.md` covers deletion.
