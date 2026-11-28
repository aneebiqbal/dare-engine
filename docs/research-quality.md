# Research intelligence 2.0

## Problem found in the baseline

The Cycle 3 run turned 73 evidence records into 44 clusters but only seven
ideas, all broad ("AI and Society", "The Future of AI"), with editorial coverage
0.25 and near-identical hooks. Two causes:

1. The model saw 40 flat evidence records and no ranked subjects, so it wrote
   general knowledge and attached nearby citations.
2. Subjective dimensions were never rated, so the 100-point editorial score only
   reflected timeliness and provider count.

## Changes

- **Corroborated cluster ranking** (`intelligence.cluster_records`): each
  cluster gets deterministic `members`, `providers`, `age_days`,
  `authority_signals`, `corroboration`, `freshness`, `score`. Authority is a
  public domain signal (bbc, reuters, arxiv, .edu, .gov, github, ...), labelled
  as a heuristic. No search-volume or growth numbers are invented.
- **Better prompts, bounded context**: ideation receives the top 8 clusters and
  at most `RESEARCH_EVIDENCE_LIMIT` (14) evidence records; the prompt states a
  trending subject is not automatically a valuable video.
- **Advisory model ratings**: the model may rate the eight editorial dimensions
  with a rationale and evidence ids. These are stored as
  `advisory_ratings.source = "model_self_assessment"` and **do not** change the
  deterministic score; a model cannot raise its own score.
- **Deterministic opportunity signal**: `opportunity_signal` combines
  corroboration, freshness and authority for ranking.
- **Semantic dedupe**: near-duplicate angles are dropped on title+angle token
  overlap (>= 0.7); generic titles/hooks ("A Beginner's Guide", "Future of",
  "What we can expect", top-N lists) are rejected before scoring.
- **Personalisation**: creator expertise/interests/audience/language/region,
  production resources and avoid-topics are passed into ideation, claim
  planning and script writing.

## Evidence-plan-bound generation

Before a script is written, `claims.plan_evidence` extracts facts that cited
evidence directly supports, with `certainty` and verification notes. Each fact
is validated (numbers, dates, entities, negation, overlap). The script prompt
contains only those facts and `used_fact_ids`; the stored claims are exactly the
validated facts the script used, plus any concrete sentence the plan cannot
cover (detected deterministically). A claim is never attached after the fact.

## Claim validator 2.0

Deterministic checks, in precedence order: first-person experience, missing or
unknown citation, numeric mismatch, date mismatch, absent named entity, claim
negation vs source assertion, source negation (dispute), then textual overlap.
An optional local-model semantic pass can refine `PARTIALLY_SUPPORTED` verdicts
but **never overrides a deterministic failure**.

## Niche certification

Six niches are exercised in the Cycle 4 simulation (gaming, software
engineering, AI/technology, education, lifestyle/food, consumer technology) with
two contrasting creator profiles. Results and failures are in
`docs/cycle-4-final-report.md`; no niche result is claimed without a run id.

## Known limits

- GDELT is unavailable from this network; a run continues without it.
- No Google Trends / platform-internal demand data. We do not invent demand.
- Cluster and authority heuristics are deterministic and inspectable, not
  calibrated against a human-labelled corpus.
