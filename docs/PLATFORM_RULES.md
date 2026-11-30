# Platform rules

Status: **specification.** The versioned rule store is not built yet; this
document defines the contract so the engine can be implemented without inventing
policy later. The only live platform data today is the preset registry in
`shared/platforms.py` (`youtube_shorts`, `instagram_reels`, `tiktok`).

## Rule record

```json
{
  "id": "yt_longform_audience_relevance",
  "platform": "youtube",
  "format": "long_form",
  "category": "audience_relevance",
  "statement": "…",
  "evidence_level": "A",
  "source_urls": ["https://support.google.com/youtube/answer/141805"],
  "verified_at": "2026-11-26",
  "review_due_at": "2027-05-26",
  "applicability_conditions": {},
  "default_weight": 1.0,
  "configurable_weight": 1.0,
  "enforcement_type": "EDITORIAL_GUIDELINE",
  "limitations": "…",
  "version": 1,
  "enabled": true
}
```

Evidence levels: **A** official platform documentation/policy · **B** peer-
reviewed research · **C** reproducible engineering evidence · **D** credible
creator experiment · **E** anecdotal hypothesis. D and E are never presented as
fact. Enforcement types: `POLICY_GATE`, `EDITORIAL_GUIDELINE`,
`RANKING_FEATURE`, `EXPERIMENTAL_HYPOTHESIS`.

## Initial categories (from the product mandate)

- YouTube long-form: audience relevance, search intent, browse/suggested intent,
  title+thumbnail alignment, opening relevance, narrative progression, viewer
  satisfaction, meaningful payoff, originality, creator credibility.
- YouTube Shorts: immediate comprehensibility, viewer choice to watch, viewing
  duration, percentage viewed, self-contained context, narrative progression,
  payoff, rewatch value, shareability, originality.
- TikTok / Instagram Reels: viewer relevance, watch behaviour, native
  presentation, emotional or practical value, sharing motivation, originality,
  recommendation eligibility.

Every category above starts as `EDITORIAL_GUIDELINE` at weight 1.0 unless the
cited source is policy, in which case it is a `POLICY_GATE`. A gate may never be
disabled by an ordinary preference toggle (privacy, copyright, platform
compliance are mandatory).

## Official sources to verify first

| ID | Source | URL | Class |
| --- | --- | --- | --- |
| yt-rec | How YouTube recommends videos | https://support.google.com/youtube/answer/141805 | A |
| yt-shorts | Shorts discovery | https://support.google.com/youtube/answer/11914225 | A |
| yt-data | YouTube Data API | https://developers.google.com/youtube/v3 | A |
| yt-quota | API quota costs | https://developers.google.com/youtube/data/determine_quota_cost | A |
| yt-policy | Developer policies | https://developers.google.com/youtube/terms/developer-policies | A |
| yt-derived | Derived metrics policy | https://developers.google.com/youtube/terms/derived-metrics-policy | A |
| yt-analytics | YouTube Analytics API | https://developers.google.com/youtube/analytics | A |
| yt-mono | Monetization policies | https://support.google.com/youtube/answer/1311392 | A |
| yt-synthetic | Synthetic content disclosure | https://support.google.com/youtube/answer/14328491 | A |
| tiktok | TikTok creator support | https://support.tiktok.com/ | A |
| meta | Meta for developers | https://developers.facebook.com/docs/ | A |

Each must be re-verified before `review_due_at`; a stale rule is surfaced in the
UI with its last-verified date.

## Compliance rules that are not optional

- Standard mode shows authorized native statistics and links to the original
  video. No prohibited derived performance scores.
- Approved derived analytics require a recorded approval and retention terms.
- AI-generated or synthetic content follows the platform disclosure rule.
- Original recordings are never uploaded or sent to external models without an
  explicit user action.

## UI requirements

The Platform Intelligence screen lists rules grouped by platform/format,
showing statement, evidence level, source links, verified and review-due dates,
weight and enforcement type. Each idea and clip reports the `rules_applied`
that contributed to its evaluation. Proposed edits create a new
`platform_rule_versions` row; they never mutate a published version silently.
