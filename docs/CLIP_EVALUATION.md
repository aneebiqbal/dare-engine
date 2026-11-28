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

## Cycle 6: real review queue

`fixtures/clip_eval/review_queue_v1.json` is exported from an actual pipeline run
(`scripts/export_clip_review_queue.py`) and every candidate starts **unlabelled**.
Verdicts are recorded by a human with `scripts/record_clip_review.py`
(`publish`, `publish_after_edit`, `do_not_publish`, plus flags such as
`missing_context`, `weak_opening`, `incorrect_boundaries`). No model writes a
label and no score is presented as a virality probability.

Candidate generation now uses five labelled detectors (semantic question/answer,
narrative setup/outcome, demonstration instruction/result, interaction
exchange/reaction) plus sentence windows, with deterministic boundary repair and
bounded expansion through neighbouring sentences. On an internal dense trailer
fixture this produced 10 candidates and 6 rendered clips; the detected-moment
labels are merged into surviving candidates so the selection rationale is
visible. Candidate quality itself remains unlabelled until the owner reviews the
queue.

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
