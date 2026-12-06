---
name: claim-validation
description: Claim-level review of the current script: every factual sentence is checked against stored evidence; questions, opinions and planned tests are not claims; figures no source states are UNSUPPORTED.
---

# Claim-validation skill

`claim-validation` · v3 (`CLAIM_VALIDATOR_VERSION = "clipdesk-claim-validator-3"`)
· deterministic, with an optional non-overriding model second opinion.

**This formalizes the existing anti-hallucination gate, it does not replace
it.** Nothing here treats the model's own words as evidence: every factual
claim must cite a stored evidence id, and the citation is checked against
the retrieved text, not trusted because it exists.

| Field | Value |
| --- | --- |
| Code | `api/app/scripts.py:validate_claims(claims, records)` (the deterministic validator); `api/app/claims.py:plan_evidence()`, `script_claims()`, `verify_claims_batch()` (orchestration) |
| Input | `claims: list[dict]` (`{text, source_ids}`), `records: list[dict]` (labelled evidence) |
| Output | each claim annotated with `status`, `reason`, `evidence_overlap`, `source_authority`, `validator`, `validated_at` |
| Status vocabulary | `SUPPORTED`, `PARTIALLY_SUPPORTED`, `DISPUTED`, `UNSUPPORTED`, `CREATOR_VERIFICATION_REQUIRED` — exactly the five states the mandate asks for |
| Model requirement | none for the deterministic pass; `settings.verify_model or settings.script_model` for the optional second opinion |
| Hard rule | `claims.py:235` — "**a deterministic failure is never overridden by the model.**" The optional LLM pass only fills in `PARTIALLY_SUPPORTED`/unknown cases; it cannot upgrade an `UNSUPPORTED`/`DISPUTED` claim to `SUPPORTED`. |
| Invoked from | `intelligence.py` (`write_script` → `claim_plan.plan_evidence`/`script_claims`/`verify_claims_batch`), `ideas.py` (re-validation on script edit/regenerate) |
| Approval gate | an idea with an unresolved `UNSUPPORTED`/`DISPUTED` claim is blocked from approval (`qualification.py`, `dashboard.py` filter on these statuses) |
| Fixtures | `tests/unit/test_claim_eval.py`, `tests/unit/test_claim_resolution.py`, `tests/unit/test_no_fabricated_scores.py` (existing) |

Deterministic checks inside `validate_claims`, in order: empty text →
`UNSUPPORTED`; first-person assertion → `CREATOR_VERIFICATION_REQUIRED`; no
cited id → `UNSUPPORTED`; a number/year/entity in the claim absent from the
citation → `UNSUPPORTED`; negation vs. assertion between claim and source →
`DISPUTED`; otherwise a token-overlap ratio decides `SUPPORTED` (≥0.5) /
`PARTIALLY_SUPPORTED` (>0) / `UNSUPPORTED` (0). A video/social-only citation
can downgrade `SUPPORTED` → `PARTIALLY_SUPPORTED` when a better source class
was available.

Not yet built: a Settings page listing this skill's version/last-run status
next to the new `curiosity-check`/`freshness-check` entries — the Pipeline
Center catalog (`api/app/pipeline_catalog.py`) is the right place to extend,
not a new page.

## Executable skill (round 4)

This skill is registered in `app.skills` and executes through
`app.skills.run("claim-validation", inputs, ctx)` — input/output JSON-schema validation,
declared budget and tools, and one `skill_executions` row per call (version,
outcome, duration, model, usage). Manifest: [`skill.json`](skill.json)
(implementation pointer `app.skills.builtin:claim_validation`). Benchmark: `../../fixtures/claim_eval/real_labelled_v1.json` (train/eval split).
Statistics: `GET /skills` and the Pipeline Center.
