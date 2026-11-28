# Claim validation evaluation

Dataset version 2; generated 2026-11-29.
Reproduce:

```sh
.venv/bin/python scripts/build_claim_eval_dataset.py
.venv/bin/python scripts/evaluate_claim_validator.py
```

Synthetic pairs: 190. Real pairs pending human review: 10 (excluded from accuracy).

| Metric | Value |
| --- | --- |
| Unsupported recall | 1.0 |
| Unsupported precision | 1.0 |
| False acceptance (unsupported judged supported/partial) | 0.0 |
| False rejection (supported judged unsupported) | 0.0 |
| Exact accuracy | 1.0 |

| Category | n | exact |
| --- | --- | --- |
| changed_entity | 10 | 1.00 |
| contradiction | 10 | 1.00 |
| forecast_as_fact | 10 | 1.00 |
| incorrect_date | 10 | 1.00 |
| irrelevant_citation | 10 | 1.00 |
| legitimate_paraphrase | 10 | 1.00 |
| misleading_comparison | 10 | 1.00 |
| multi_source_supported | 10 | 1.00 |
| negation_flip | 10 | 1.00 |
| numeric_mismatch | 10 | 1.00 |
| opinion | 10 | 1.00 |
| partial | 10 | 1.00 |
| practical_verification | 10 | 1.00 |
| scope_mismatch | 10 | 1.00 |
| stale_evidence_as_current | 10 | 1.00 |
| supported | 10 | 1.00 |
| unsupported_causality | 10 | 1.00 |
| unsupported_statistic | 10 | 1.00 |
| urdu_supported | 10 | 1.00 |

Labels are heuristics, not human judgments. Real pairs remain
`real_pending_human_review`, are excluded from accuracy, and are never
used to tune this report.
