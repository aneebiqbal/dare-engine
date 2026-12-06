---
name: fact-check
description: Optional local-model second opinion on script claims; a deterministic UNSUPPORTED, DISPUTED or CREATOR_VERIFICATION_REQUIRED status is never changed by the model, and the skill enforces that.
---

# Fact-check skill

`fact-check` · v1.0.0 · one model call (optional).

| Field | Value |
| --- | --- |
| Code | `api/app/skills/builtin.py:fact_check` → `claims.verify_claims_batch` |
| Runs when | `settings.claim_llm_verification` is on, after `claim-validation` in the script stage |
| Input | `{"user", "claims": [...], "records": [...]}` |
| Output | `{"claims": [...]}` with `model_status` / `model_rationale` |
| Model | `verify_model`, else `script_model` (routing hint) — 1 call, pre-charged against the budget |
| Integrity rule | if the model output changes a locked deterministic status the skill raises `SkillOutputError` (recorded as `invalid_output`) instead of returning it |
| Improvement | never tuned automatically (`integrity_critical`) |
| Benchmark | none offline: it needs a model |
