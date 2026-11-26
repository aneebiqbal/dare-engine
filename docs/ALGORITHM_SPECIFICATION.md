# Algorithm specification

Version: `ccie-editorial-1` (see `shared/editorial.py`). This is Clipdesk's own
evidence-grounded editorial model. It is **not** YouTube's recommendation
algorithm, and no undocumented weight is claimed.

## Layers

| Layer | Question | Where | State |
| --- | --- | --- | --- |
| 1 Opportunity discovery | what is currently relevant? | `api/app/research.py` | built for games; general connectors absent |
| 2 Audience & creator fit | should *this* creator cover it? | creator profile (absent) | not built |
| 3 Editorial potential | can it become an original video? | `score_opportunity` | built this cycle |
| 4 Execution quality | is the plan credible? | script/card fields | partial (card schema) |
| 5 Continuous learning | did the choice work? | `metrics`, `results` | manual metrics only |

## Editorial Opportunity Score (layer 3)

Deterministic weighted sum over eight dimensions, each rated 0–4 by an editor or
a model critic. **The application computes the total.**

| Dimension | Weight |
| --- | --- |
| audience_relevance | 20 |
| verified_current_demand | 15 |
| originality_differentiation | 15 |
| hook_packaging_potential | 15 |
| viewer_value_payoff | 15 |
| creator_production_fit | 10 |
| timeliness | 5 |
| evidence_quality | 5 |

Rating anchors (all dimensions): 0 missing/invalid/severely unsuitable ·
1 weak · 2 adequate · 3 strong · 4 exceptional and supported.

Hard rejection gates: `fabricated_claim`, `misleading_title`,
`missing_audience_value`, `unproduceable_promise`,
`unacceptable_originality_risk`, `unsupported_source_assertion`,
`incompatible_creator_preferences`, `policy_conflict`. A triggered gate sets
`verdict=REJECTED` regardless of the numeric total.

Coverage is the evidenced weight share; uncertainty is its complement. Missing
evidence lowers coverage and can hold a candidate below `PROMISING`; it is
never replaced by an assumption.

Verdicts (hypotheses to calibrate): `PROMISING` ≥70 with coverage ≥0.8 ·
`VIABLE` ≥50 · else `WEAK`.

## Trend lifecycle (layer 1)

`classify_lifecycle(points)` consumes `(observed_at, value)` pairs.
`value=None` is an explicit missing observation (counted, never zero).
Fewer than two comparable points → `INSUFFICIENT_EVIDENCE`. Thresholds are
recorded constants and hypotheses: cooling ≤ −15% relative, emerging ≥ +20%,
accelerating ≥ +50% with a second-half slope > first half ×1.2, evergreen ≥28
days within ±10%, established ≥14 days within ±10%. No velocity is computed
from non-comparable observations.

## Evidence extraction

`extract_features(card, sources)` fills only what sources prove (timeliness from
the newest `published_at`; evidence quality from source count and kind
diversity). Subjective dimensions stay 0/unevidenced until rated.

## Versioning and retraining

Any change to weights, anchors, gates or thresholds changes
`ALGORITHM_VERSION`. Scores carry the version, so old scores remain
interpretable. No model fine-tuning is performed; learning is limited to
explicit feedback (`docs/CLIP_EVALUATION.md`).

## API contract

- `GET /editorial/spec` — rubric, weights, gates, lifecycles.
- `POST /editorial/score` — `{ratings, evidence, gates}` → score record.
- `POST /editorial/lifecycle` — `{points, now}` → lifecycle record.

## Known limitations

- Verdict bands are uncalibrated; no human-labelled calibration set yet.
- Lifecycle thresholds are heuristics, not measured.
- The score is a decision aid, not a virality prediction. No probability of
  views is ever displayed.
