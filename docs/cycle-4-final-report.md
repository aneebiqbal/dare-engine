# Cycle 4 final report

Status: in progress. Numbers are filled from measured runs; anything not run is
marked NOT MEASURED or BLOCKED.

## Before / after

| Metric | Cycle 3 baseline | Cycle 4 | Evidence |
| --- | --- | --- | --- |
| Research duration | 1131 s (7 scripts) | PENDING | run ids below |
| Unsupported claims | 21/33 | PENDING | claim ledger |
| Claim validator (synthetic, 120 pairs) | no dataset | PENDING | `docs/claim-validation-evaluation.md` |
| Evidence per run | 73 | PENDING | run counters |
| Scripts per run | 7 | PENDING | run counters |
| Model resident peak | 15.2 GB | PENDING | benchmark |
| Browser journeys | not performed | PENDING | `docs/browser-certification.md` |
| Full unit suite | 209 passed | 217 passed, 1 skipped | `pytest tests/unit -q` |

## Delivered

- Evidence-plan-bound script generation; claims are validated plan facts plus a
  deterministic scan for uncited specifics.
- Hybrid claim validator with deterministic precedence; versioned evaluation
  dataset (120 synthetic + 10 real pending human review) and metrics script.
- Corroborated cluster ranking, authority signal, advisory model ratings,
  deterministic opportunity signal, semantic dedupe, generic-title rejection.
- Production lifecycle persistence (idea -> approved -> ready_to_record ->
  recorded -> editing -> ready_to_publish -> published -> learning) with gates
  and per-creator ownership.
- Editorial review endpoint (anchored dimension ratings with rationale).
- Task routing for ideation/plan/script/verify; bounded evidence and output.
- SSD in-progress + duplicate fingerprint reporting.
- Stack-independent clip metadata endpoint; studio acceptance test fixed.

## Simulation journeys

### Journey 1 — Engineering Educator, topic "Software productivity"

Run `PENDING` (see run log). Counters: 15 requests, 118 evidence records, 61
clusters, 4 candidates (1 generic rejected), 3 scripts, 4 flagged claims.
Duration ~14 min. Idea titles: "Free AI Tools to Boost Your Productivity",
"Free Useful Tools for Developers", "Creating the Ultimate Productivity
Dashboard". Hooks are specific ("Unlock productivity with free AI tools!").
Claim ledger: SUPPORTED / PARTIALLY_SUPPORTED / CREATOR_VERIFICATION_REQUIRED /
UNSUPPORTED all present; unsupported examples are narration references to tools
absent from the cited evidence, which the gate blocks from approval.

### Journeys 2 and 3 — PENDING

Home cooking creator ("Easy home cooking") and indie game creator ("Indie game
reviews") were still running at the time of writing; their measured results
will be appended. A Culinary run already showed one environmental problem:
retrieval took 8 minutes because several public feeds were slow; the connector
timeout remains 10 s per request and a slow source can dominate a run.

## Security / reliability

- SSRF redirect re-validation, identity encoding, byte caps (unit tested).
- Prompt-injection test with injected source text.
- Durable job recovery acceptance (3 passed in Cycle 3; re-run PENDING).
- Production lifecycle acceptance (PENDING).
- OAuth state/PKCE architecture retained; no credentials, so end-to-end remains
  BLOCKED.

## Remaining P0 / P1 / P2

P0: none known after fixes? PENDING.
P1: production-build hydration error; Urdu benchmark blocked; browser viewport
matrix incomplete.
P2: GDELT unavailable; no GitHub/Steam/esports connectors; SSD physical cert.

## Commits

- `32f1a6c` evidence-plan scripts, claim eval, production lifecycle, routing
- `66eec9b` schema tolerance, array params, ai error logging, ssd fingerprint
- `4cfee58` editorial review endpoint, tighter script bounds
- PENDING further commits.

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
```
