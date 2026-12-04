# Open-source video research stack — evidence dossier

Date: 2026-12-04. Sources: GitHub REST API (unauthenticated, verified where marked
**verified**), repository pages and third-party round-ups (snippet figures are
**snippet**, not API-verified). The GitHub API rate limit was hit mid-check, so
figures without **verified** should be re-confirmed before a build decision.

## The legitimate core: YouTube Data API v3

Free tier: **10,000 units/day**. Costs that matter:

| Call | Units | Gives |
| --- | --- | --- |
| `search.list` | 100 | video ids, titles, channel, publish time |
| `videos.list` | **1** | viewCount, likeCount, commentCount, duration, tags |
| `commentThreads.list` | **1** | top comments, like counts, authors, pinned |
| `channels.list` | **1** | subscribers, total views, video count |

So: search once (100), then **1 unit per video** for full statistics and **1 unit
per video** for its comments. ~1,000 videos' proofs ≈ 2,000 units. The quota is
enough for daily work if we **batch and cache** and never re-ask the same video
in a day. This is the authorized route; everything below is either a free
complement or a local model layer.

## GitHub projects worth implementing (10k+ stars or strategically key)

| Project | Stars | Licence | What it is | Use |
| --- | --- | --- | --- | --- |
| **yt-dlp/yt-dlp** | **212,863 verified** (pushed 2026-12-04) | Unlicense | 88 metadata fields per video via `--dump-json`: views, likes, comment count, upload date, tags, channel subs; no key | The reference schema for a video record; also the fallback when the API quota is gone. Open-source, no ToS bypass needed for metadata you could see in the UI |
| **praw-dev/praw** | **4,311 verified** (pushed 2026-12-01) | BSD-2-Clause | Official Reddit API wrapper | Audience problems + comment themes. Already partly in Clipdesk (`connectors.reddit_*`); PRAW adds oauth, streaming, pagination |
| **darkzOGx/youtube-automation-agent** | **5,500 verified** (pushed 2026-11-29) | MIT | Self-hosted agent: research → script → narration → visuals → review → publish; evidence desk with provenance; "missing data shows as unavailable, never zero" | Architecture reference for the exact loop Clipdesk already has; worth reading for its ROI/outcome framing |
| youtube-transcript-api | ~8.1k snippet | Apache-2.0 | Transcript pull in Python | Clipdesk already transcribes locally (MLX/whisper); this is a cheap complement |
| youtube-comment-downloader | ~1.2k snippet | MIT | Comment threads as JSON | Small, focused; the official `commentThreads` covers the same need at 1 unit |
| sentien-labs/youtube-niche | 3 **verified** (archived) | MIT | Niche engine on the Data API + LLM | Idea reference only; repo is archived |

Reddit without a key: **Arctic Shift** and **PullPush** publish public Reddit
archives (no API key). Legitimate for historical voice-of-customer research.

Quora: **no public content API**. The open-source Quora scrapers are stale
(last pushes 2020–2022) and Quora's DOM changes often. Recommendation: **skip
Quora**; the same audience signal is available from Reddit + YouTube comments +
Google's free "people also ask" via a search source.

## Local models: where the 1000× actually is

A small local model (8–14B via Ollama/MLX, or a Hugging Face download) does the
thinking, not the fetching:

- cluster a niche's top videos and find **outliers** (views per subscriber far
  above the channel's own average) — the single strongest "what to make" signal;
- extract **audience problems** from top comments (the idea seeds);
- score title/hook formulas and generate 3 title+thumbnail directions;
- draft the script and the publishing description;
- label every claim with its source and say **"unavailable"** instead of guessing.

This is unlimited, offline, no quota and no ToS exposure.

## Do not build

- Proxy rotation / IP evasion, spoofed clients, or scraping around YouTube or
  Reddit rate limits. It is a ToS violation, gets blocked, and breaks the
  "no fabricated research" guarantee.
- Quora scraping (stale tooling, obfuscated DOM, legal/ToS risk).

## Implementation order (legitimate, high value first)

1. `videos.list` + `commentThreads.list` connector (1 unit each, batched, cached,
   quota-ledgered) → real **proof**: views, likes, comment count, top comments.
2. A `video_metrics` store (migration) so proof persists with its original date.
3. A **"what to make today"** pipeline: niche search → batch stats → outlier
   ranking → local model → title + description + idea + script, each claim citing
   a real video's metrics.
4. A **comment-themes** pass: top comments → local model → audience problems.
5. A `skills/youtube-proof` skill + Pipeline Center entry.
6. GitHub polish: README, licence, topics, contributing.
