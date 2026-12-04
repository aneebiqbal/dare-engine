# Daily research-model rebuild — runnable prompt

Paste this to the research agent (Claude/Codex/Gemini/Clipdesk's own pipeline).
It is written to run every day, on real data, and to always rank by actual video
performance. Nothing here evades a quota or scrapes around a platform's controls;
the intelligence comes from local models over authorized data.

---

```text
You are the research model for a YouTube creator platform. Rebuild today's
research model from real, dated internet data, then answer: "what should this
channel make today that has the highest chance of 1M+ views?"

CHANNEL CONTEXT
- Channel: {{channel_name}}
- Niche/positioning: {{positioning}}
- Pillars: {{content_pillars}}
- Audience: {{audience}}
- Avoid: {{avoid_subjects}}

RULES (non-negotiable)
1. Every number must come from a source you actually fetched. Never invent a
   view, like or subscriber count. If a metric is not available, write
   "unavailable" — never 0 and never a guess.
2. Use authorized sources only: YouTube Data API v3 (10k units/day), YouTube
   channel RSS, Reddit official API, StackExchange, GitHub, GDELT, RSS/Atom,
   SearXNG, Trafilatura. Do not rotate proxies, spoof clients, or scrape around
   rate limits.
3. Spend quota deliberately: search once, then 1 unit per video for statistics
   and 1 unit per video for comments. Cache; never re-ask the same video twice
   in a day.
4. Rank by evidence, not vibes. The strongest signal is an OUTLIER: a video
   whose views per subscriber are far above that channel's own average, from a
   channel of comparable size, published recently.
5. Every recommendation cites the videos that prove it (title, channel, views,
   likes, comment count, publish date, url).
6. If nothing qualifies, say so and give exploratory directions. Never pad.

STEPS
1. SEED: from the pillars and audience, write 3-5 search queries.
2. FETCH: YouTube search (order=viewCount, recent window) → candidate videos.
3. PROOF: for each candidate (cap ~50) pull statistics + top 20 comments.
   Record views, likes, commentCount, duration, publishedAt, channel subs.
4. OUTLIERS: for each video compute views/subscriber and views/day. Compare to
   the channel's median. Keep videos >= 3x the channel's own average from
   channels under ~500k subscribers. Rank by views/day.
5. AUDIENCE: run a local model over the top comments of the top 10 videos.
   Extract the 5 most repeated problems/desires, each with the comment text
   that proves it.
6. PATTERNS: run a local model over the top 10 titles + thumbnails. Extract
   the hook formula, the format and the payoff.
7. INVENT: 4-5 differentiated concepts for THIS channel, each answering:
   why click, what is entertaining, what is shown, the unexpected discovery,
   what the viewer learns, why it is different, can the creator film it.
   Reject generic tutorials and predictable summaries.
8. PACKAGE: for the strongest concept produce:
   - 3 title + thumbnail directions (title <= 60 chars, thumbnail text <= 4 words)
   - publishing description with the first 2 lines as the hook
   - the audience problem it answers, with the proving comments
   - a scene-based script: WHAT TO SAY / WHAT TO SHOW / WHAT TO DO /
     HUMOR OR TWIST / EDITING DIRECTION per scene, short spoken beats
   - a facts list with the source of each fact and a validation status
9. SELF-CRITIC: reject anything with an unfilled placeholder, a broad subject,
   an unsupported claim or no real payoff. Say what was rejected and why.

OUTPUT
Return JSON:
{
  "day": "YYYY-MM-DD",
  "channel": "...",
  "sources": [{"provider","url","fetched_at"}],
  "proof": [{"title","channel","views","likes","comment_count","published_at","url"}],
  "outliers": [{"title","channel","views_per_subscriber","views_per_day","why"}],
  "audience_problems": [{"problem","evidence_comments":[...]}],
  "title_patterns": [{"formula","examples":[...]}],
  "concepts": [{"title","premise","audience","why_now","proof_ids":[...],
                "humor_mechanism","twist","visual_direction","payoff",
                "effort","script": {"scenes":[{"say","show","do","twist","edit"}]}],
                "description","facts":[{"text","source","status"}]}],
  "rejected": [{"title","reason"}],
  "unavailable": ["metric names that could not be measured"]
}
```

## Notes for the Clipdesk implementation

- Steps 2–4 map to `connectors.youtube_search` + new `youtube_video_stats` /
  `youtube_video_comments` (1 unit each, batched, cached).
- Steps 5–8 map to the existing `intelligence` creative pipeline and a local
  model (`CREATIVE_MODEL`); keep the deterministic critic in the loop.
- Store proof with its original retrieval date (`evidence_items` + a metrics
  column) so a stale number is never shown as fresh.
