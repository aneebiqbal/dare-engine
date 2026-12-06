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

## Round 4: scene scripts and the held-out split

* **Scenes are covered.** A scene script keeps `narrative[i].narration` = the
  spoken lines of scene `i` joined, so `claims.review_script` reviews every
  spoken line of every scene; claim rows keep `location: "beat:<i>"` (scene
  `i+1`), and `GET /ideas/{id}/script/scenes` groups them per scene for the
  creator. Unsupported claims stay listed and block approval; nothing is
  dropped. Lines that invent a result, reaction, interview or personal story
  are removed before review and listed in `script.honesty_fixes` (shown to the
  creator), the scene becoming `depends_on_real_result` with a placeholder.
* **Held-out evaluation.** `fixtures/claim_eval/real_labelled_v1_split.json`
  freezes a group split of the 129 real labelled sentences by idea (train 73 /
  eval 56). `python scripts/evaluate_claim_review.py --splits` prints both.
  The review rules were developed against all 129 before the split existed,
  so the eval numbers for `clipdesk-claim-review-1` are optimistic; future rule
  changes must be tuned on `train` only and reported on `eval`.
