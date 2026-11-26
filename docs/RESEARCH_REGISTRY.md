# Research registry

Evidence classes: **A** official platform documentation/policy · **B** peer-
reviewed research · **C** reproducible engineering evidence · **D** credible
creator experiment · **E** anecdotal hypothesis. D/E are hypotheses only.
Last verified dates are this session's check unless marked prior.

## Platform behaviour

| ID | Title | Author | URL | Class | Relevant finding | Limitation | Engineering decision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| yt-rec | How YouTube recommends videos | Google | https://support.google.com/youtube/answer/141805 | A | Recommendations use watch history, search history and engagement signals | Consumer-facing summary, not the algorithm | Layer 2 fit uses declared creator/audience context, not inferred history |
| yt-shorts | How Shorts are discovered | Google | https://support.google.com/youtube/answer/11914225 | A | Shorts have a separate feed; viewer choice and viewing behaviour matter | High-level | Shorts rubric emphasises immediate comprehensibility and payoff |
| yt-data | YouTube Data API v3 | Google | https://developers.google.com/youtube/v3 | A | Public metadata via search/videos/channels/playlistItems | Quota-bound; no private data | Connector reads permitted public metadata only |
| yt-quota | Determine quota cost | Google | https://developers.google.com/youtube/data/determine_quota_cost | A | search.list costs ~100 units; daily default 10,000 | Project quota may differ | Quota ledger + dedup + cache required |
| yt-policy | Developer policies | Google | https://developers.google.com/youtube/terms/developer-policies | A | No circumvention; no unauthorized scraping | Legal text | Browser scraping is never a fallback |
| yt-derived | Derived metrics policy | Google | https://developers.google.com/youtube/terms/derived-metrics-policy | A | Additional derived metrics need approval | Scope of approval unclear | Derived scoring disabled by default |
| yt-mono | Monetization policies | Google | https://support.google.com/youtube/answer/1311392 | A | Rebroadcasting/commentary rules affect clipping | Policy detail changes | Commentary/originality step retained |
| yt-synthetic | Synthetic content disclosure | Google | https://support.google.com/youtube/answer/14328491 | A | Altered/synthetic content may need disclosure | Platform-specific | Disclosure checklist required in export |
| yt-dnn | Deep Neural Networks for YouTube Recommendations | Covington, Adams, Sargin | https://dl.acm.org/doi/10.1145/2959190.2959195 | B | Two-stage candidate generation + ranking; watch-time bias matters | 2016 paper; not current | Candidate overgeneration then deterministic rerank |
| viral | What Makes Online Content Viral? | Berger & Milkman | https://journals.ama.org/doi/10.1509/jmr.10.0353 | B | Emotion and practical value drive sharing | Correlation, not causation | Sharing value is one dimension, not a guarantee |

## Demand and trends

| ID | Title | Author | URL | Class | Note |
| --- | --- | --- | --- | --- | --- |
| trends | Google Trends | Google | https://trends.google.com/ | A | Relative search interest; no absolute counts | Access/API approval may be required; manual import fallback |
| gdelt | GDELT Project | GDELT | https://www.gdeltproject.org/ | A | Global news event database | News volume ≠ audience demand |
| wikimedia | Wikimedia Analytics API | Wikimedia | https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/ | A | Pageview/readership data | Regional/language signal only |
| hn | Hacker News API | GitHub | https://github.com/HackerNews/API | A | Community conversation volume | Volume ≠ proven demand |
| reddit | Reddit API | Reddit | https://www.reddit.com/dev/api/ | A | Subreddit/search JSON | Requires app credentials; honour terms |
| qvhighlights | QVHighlights | arXiv | https://arxiv.org/abs/2103.14669 | B | Moment retrieval in untrimmed video | Academic baseline |
| momentdetr | Moment-DETR | arXiv | https://arxiv.org/abs/2107.09609 | B | Joint moment retrieval and highlight detection | Academic baseline |

## Freshness policy

Platform documentation is re-checked before each rule's `review_due_at` and
after any announced API change. An update produces a proposed rule version with
a diff, supporting evidence and validation result; a model never rewrites a
published policy silently. Research findings older than 24 months are marked
stale in the registry until re-verified.

## Resulting decisions

1. No undocumented algorithm weights are claimed anywhere in the product.
2. Derived metrics are off unless an approval is recorded
   (`docs/PLATFORM_RULES.md`).
3. Research connectors use official APIs; inaccessible sources report
   "unavailable", never scraped around restrictions.
4. Virality language is banned from UI copy; the Editorial Opportunity Score is
   presented as a decision aid.
