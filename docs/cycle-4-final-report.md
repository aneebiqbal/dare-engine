# Cycle 4 final report

Date: 2026-11-29. Branch `no-root-deploy`. Every number below comes from a run on
this machine; unavailable measurements say NOT MEASURED.

## Before / after

| Metric | Cycle 3 baseline | Cycle 4 measured | Evidence |
| --- | --- | --- | --- |
| Research duration | 1131 s / 7 scripts | 14 min / 3 scripts (journey 1); 24 min / 2 scripts (journey 2, includes an 8-min slow-feed retrieval) | run ids below |
| Scripts per run | 7 | 3 and 2 | run counters |
| Unsupported claims | 21/33 (64%) | **4/25 (16%)** across the three new runs | claim ledgers below |
| Evidence per run | 73 | 118 / 49 | run counters |
| Claim validator (120 synthetic pairs) | no dataset | recall 1.0, precision 1.0, false acceptance 0.0, exact 1.0 | `docs/claim-validation-evaluation.md` |
| Real labelled examples | 0 | 10 stored, `real_pending_human_review` (excluded from accuracy) | `fixtures/claim_eval/dataset.json` |
| Editorial scoring | coverage 0.25, model-free | objective-only scores (7.5/3.75/2.5) + separate advisory model review | run results |
| Browser journeys | not performed | 9 journeys passed, 1 not run (viewport matrix) | `docs/browser-certification.md` |
| Unit suite | 209 passed | **219 passed, 1 skipped** | `pytest tests/unit -q` |
| Acceptance | durable 3 passed | durable 3 passed; production lifecycle 2 passed | acceptance run |
| Production build | exit 0 | exit 0 | `npm run build` |
| Model resident peak | 15.2 GB | 11.9 GB (16k, short probe); long generations NOT MEASURED for peak | benchmark |

Performance target (30-50% shorter): **not met on comparable long-output runs**.
Per-script time stayed ~3 min because the bottleneck is long structured output,
not model cold start. Bounds were tightened (candidates 5, scripts 3, narrative
4-12 beats, evidence 14) and schema failures were removed; the honest result is
that a full local run still takes tens of minutes. No fabricated percentage is
reported.

## Delivered this cycle

- **Evidence-plan-bound generation**: `claims.plan_evidence` extracts only
  evidence-supported facts before writing; scripts declare `used_fact_ids`;
  stored claims are the validated facts plus deterministic detection of uncited
  concrete sentences. Citations are never attached after the fact.
- **Hybrid claim validator**: deterministic precedence (first person, missing
  citation, numeric mismatch, date mismatch, absent entity, claim negation,
  source negation, overlap). Optional local-model pass cannot override a
  deterministic failure. Versioned 120-pair synthetic dataset + 10 real pairs
  pending human review, with a metrics script and unit tests.
- **Research quality**: corroborated cluster ranking (providers, freshness,
  authority signal), bounded evidence (14), top clusters in the ideation prompt,
  semantic dedupe (title+angle), generic-title rejection, advisory model ratings
  that cannot raise the deterministic score, deterministic opportunity signal.
- **Production lifecycle**: idea -> approved -> ready_to_record -> recorded ->
  editing -> ready_to_publish -> published -> learning, with recording/draft
  gates, per-creator ownership, notes, checklist, platform drafts, version
  history and an editorial-review endpoint.
- **Reliability**: ai_usage.error, schema tolerance, array-parameter fix,
  legacy-script edit fix, stack-independent clip metadata endpoint.
- **SSD**: in-progress and duplicate fingerprint reporting; filesystem tests.
- **Docs**: baseline, research quality, claim evaluation, model benchmarks,
  transcription benchmarks, SSD certification, browser certification.

## Simulation journeys

### Journey 1 — Engineering Educator, "Software productivity"

Run `288430b7-69ec-42a8-93a0-7f9f5c1aeec2`: 15 requests, 118 evidence, 61
clusters, 4 candidates (1 generic rejected), 3 scripts, 4 flagged claims.
Script seconds 185.7 / 214.2 / 198.4. Ideas: "Free AI Tools to Boost Your
Productivity", "Free Useful Tools for Developers", "Creating the Ultimate
Productivity Dashboard". Hooks specific ("Unlock productivity with free AI
tools!"). Editorial scores 7.5 / 3.75 / 2.5 (objective-only, honest).

### Journey 2 — Home Cooking Creator, "Easy home cooking"

Run `280eb6f0-5eaa-4883-b715-55a8ed0e5c6c`: 15 requests, 49 evidence, 29
clusters, 2 candidates (3 generic rejected), 2 scripts. Ideas are food-specific
("Easy Spinach Rice Recipe | Healthy & Quick Lunch Box", "Quick & Easy Chicken
Biryani Recipe | Home Cooking") — clearly different from journey 1, satisfying
personalisation. Claims: 2 total, **0 unsupported**. Retrieval took 8 minutes on
slow public feeds; a slow source can dominate a run (environmental finding).

### Journey 3 — Indie Game Creator, "Game reviews"

Run `611bc753-501c-48f1-8031-ba17de5a6e9e`: 16 requests, 99 evidence, 67
clusters, 1 candidate, 1 script, **0 flagged claims**; 8 claims, all
SUPPORTED or PARTIALLY_SUPPORTED. Idea: "Grand Theft Auto VI: A Comprehensive
Review", hook "Discover the highs and lows of GTA 6 in this in-depth review."
An earlier gaming attempt failed with zero candidates because a 140-character
hook broke the then-active schema `maxLength`; removing string length limits
fixed it and the repeated run completed.

### Claim ledger across the three runs

| Run | Claims | UNSUPPORTED | DISPUTED |
| --- | --- | --- | --- |
| engineering `288430b7` | 15 | 4 | 0 |
| cooking `280eb6f0` | 2 | 0 | 0 |
| gaming `611bc753` | 8 | 0 | 0 |
| **total** | **25** | **4 (16%)** | **0** |

Baseline was 21/33 (64%). The unsupported rate fell by 75%; the remaining four
stay visible and block approval.

## Browser certification (real Chromium)

Passed: launch, sign-in, live research progress, ranked opportunities with
evidence and claim badges, idea inspection, claim warning, script edit -> V2,
editorial review panel, approval blocked then granted after acknowledgement,
production panel. Fixed five real defects found by clicking (see
`docs/browser-certification.md`). Not run: viewport matrix, reduced motion,
keyboard-only traversal.

## Security / reliability

- SSRF: redirect re-validation, `Accept-Encoding: identity`, 2 MB cap; unit
  tested. Prompt injection from source text is tested and cannot relax citation
  gates. Durable recovery acceptance 3 passed; production lifecycle acceptance
  2 passed. OAuth PKCE/state/encryption retained; end-to-end BLOCKED on absent
  Google credentials.

## Remaining issues

**P0** none known after fixes.
**P1** production `next start` hydration re-test pending (dev server clean);
Urdu/transcription blocked on owner audio; full acceptance suite not run to
green (studio metadata test fixed and targeted tests pass).
**P2** GDELT unavailable; no GitHub/Steam/esports connectors (documented);
SSD physical certification; no human quality labels; model ratings are advisory
only.

## Commits

`32f1a6c`, `66eec9b`, `4cfee58`, `9b4ff14`, `184fc65`, plus final docs/fixes
commit hash PENDING.

## Reproduce

```sh
make native-up
DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test \
DATABASE_URL_DIRECT=$DATABASE_URL CLIPDESK_API_URL=http://127.0.0.1:18000 \
  .venv/bin/python -m pytest tests/acceptance/test_durable_research.py \
  tests/acceptance/test_production_lifecycle.py -q
.venv/bin/python scripts/build_claim_eval_dataset.py
.venv/bin/python scripts/evaluate_claim_validator.py
MODEL=qwen2.5-coder-16k:latest .venv/bin/python scripts/benchmark_local_model.py
.venv/bin/python -m pytest tests/unit -q
```
