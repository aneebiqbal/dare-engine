# Clip evaluation

## Rubric (live)

The clip rubric lives in `skills/clip-scoring/rubric.md` (0–10 per dimension,
composite ×10). Dimensions: hook strength 0.25, emotional peak 0.20, payoff
delivery 0.20, standalone clarity 0.15, pace/energy 0.10, quotability 0.05,
length fit 0.05. Hard rejects: hook < 4 or payoff < 4, mid-thought/filler/greeting
openings, missing context. `worker/clip/pipeline.py` applies it with head-to-head
rerank.

A separate deterministic Editorial Opportunity Score exists for ideas
(`shared/editorial.py`); it is not a clip score.

## Human-labelled dataset (required, not built)

Target: clearly excellent, clearly weak, incomplete stories, loud-but-meaningless,
quiet-but-valuable, Urdu, English, mixed-language, educational, entertainment,
demonstration clips. Split into development / calibration / held-out
certification. Never tune on the certification split.

Metrics: precision@K, nDCG against graded labels, human pairwise agreement,
duplicate rate, boundary accuracy, false-positive rate, creator acceptance rate,
editing required after recommendation.

## Current evidence status

- The pipeline was measured on a publisher trailer and a synthetic stand-in; a
  real owner gameplay run produced 11 Shorts but **no human verdict on quality**.
- No held-out labelled set exists, so the rubric is uncalibrated.
- `fixtures/gameplay_4min.mp4` is an IGN-watermarked trailer and must never be
  presented as the owner's footage.

## Quality gates for release

1. A human labels the certification split.
2. Boundary timestamps validated against media duration.
3. Duplicate/redundant candidates removed by temporal overlap and similarity.
4. Export verified by probing the rendered file (duration, resolution, audio
   presence, A/V sync, seeking).
5. Scores shown with evidence confidence, never as a virality probability.
