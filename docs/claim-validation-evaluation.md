# Claim validation evaluation

Dataset version 2; generated 2026-12-04.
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

## Authentic live-run queue (pending human review)

10 claims extracted from a real research run. The deterministic
statuses below are observations, **not accuracy labels**; no human has
certified them yet.

| id | claim | deterministic status | note |
| --- | --- | --- | --- |
| rq-001 | GitHub Copilot can help you write code faster and with fewer errors. | UNSUPPORTED | narration entity mention with no citation |
| rq-002 | Free AI tools can replace costly software and save you thousands. | SUPPORTED |  |
| rq-003 | A NAS device like the DXP4800 Pro can be used for development workflow | PARTIALLY_SUPPORTED | related but non-supporting: a personal workflow mention |
| rq-004 | There are 5,000+ free AI tools available in one place. | SUPPORTED |  |
| rq-005 | AI agents are used only in Chinese farms, factories and firms. | UNSUPPORTED | universal scope added by the writer |
| rq-006 | Corporate profits hit roughly 13.5% of GDP. | SUPPORTED |  |
| rq-007 | Sam Altman says AI cybersecurity is more urgent than productivity. | SUPPORTED |  |
| rq-008 | The Greek AI proposal for small businesses is worth 7.7 million euros. | UNSUPPORTED | numeric format ambiguity across languages |
| rq-009 | AI tools are becoming more expensive for developers. | PARTIALLY_SUPPORTED | negation of the source's point |
| rq-010 | This week a new AI agent product was released. | UNSUPPORTED | temporal claim resting on undated evidence |

Labels are heuristics, not human judgments. Real pairs remain
`real_pending_human_review`, are excluded from accuracy, and are never
used to tune this report.
