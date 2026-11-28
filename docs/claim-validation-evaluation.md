# Claim validation evaluation

Dataset version 1; generated 2026-11-29.
Reproduce:

```sh
.venv/bin/python scripts/build_claim_eval_dataset.py
.venv/bin/python scripts/evaluate_claim_validator.py
```

Synthetic pairs: 120. Real pairs pending human review: 10 (excluded from accuracy).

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
| incorrect_date | 10 | 1.00 |
| irrelevant_citation | 10 | 1.00 |
| multi_source_supported | 10 | 1.00 |
| negation_flip | 10 | 1.00 |
| numeric_mismatch | 10 | 1.00 |
| opinion | 10 | 1.00 |
| partial | 10 | 1.00 |
| practical_verification | 10 | 1.00 |
| supported | 10 | 1.00 |
| unsupported_statistic | 10 | 1.00 |

Labels are heuristics, not human judgments. The 21 real Cycle 3 failures
remain `real_pending_human_review`; they are not used to tune this
report's accuracy.
