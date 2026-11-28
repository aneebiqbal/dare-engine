# Build state

Updated 2026-11-28 (cycle 3). Evidence over claims: every line below was run on
this machine this cycle.

## Verified now

| Gate | Result | Command |
| --- | --- | --- |
| Targeted unit suite | 66 passed | `pytest tests/unit/test_{scripts,security_hardening,intelligence,editorial,research,platform_rules}.py` |
| Durable research acceptance | 3 passed | `pytest tests/acceptance/test_durable_research.py` |
| Games research acceptance | 2 passed | `pytest tests/acceptance/test_games_research.py` |
| TypeScript | clean | `cd web && npx tsc --noEmit` |
| Production build | exit 0 | `cd web && npm run build` |
| Live local research | 7/7 scripts | run `4b7862b1-…` against `qwen2.5-coder:14b` |
| Local inference | JSON valid, ~20 tok/s | `MODEL=qwen2.5-coder:14b .venv/bin/python scripts/benchmark_local_model.py` |
| OpenAPI / web types | 163 paths, regenerated | `app.export_contract` + `openapi-typescript` |

## Implemented this cycle

- Durable, resumable research runs on the existing Postgres `jobs` queue
  (checkpoints, leases, heartbeats, retries, cancellation, partial ideas).
- Persistent `video_ideas` + immutable `video_idea_versions`; complete script
  generation; deterministic claim-level validation and approval gates.
- Creator profiles, public channel reference, read-only YouTube OAuth + PKCE
  with encrypted tokens and honest not-configured states.
- `/create` creator workspace and `/ideas` inspection/editing/approval UI.
- Daily topic scheduling (per-profile timezone/hour, catch-up while the machine
  was on; one shared brief per topic per day).
- SSRF redirect/decompression hardening and generic-angle rejection.

## Not verified / human blockers

- GDELT live certification (network rate-limits then TLS-times-out).
- YouTube OAuth end-to-end (no Google OAuth client credentials).
- Human quality labels for ideas/scripts/clips.
- Urdu/English transcription benchmarks (needs owner audio fixtures).
- SSD ingestion beyond the existing unit suite.
- Full acceptance suite (one studio test expects the dev Docker storage path).
- Peak memory is a sampled Ollama resident size, not a process peak.

## Reproduce

```sh
make native-up
DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test \
DATABASE_URL_DIRECT=$DATABASE_URL CLIPDESK_API_URL=http://127.0.0.1:18000 \
  .venv/bin/python -m pytest tests/acceptance/test_durable_research.py -q
make certify-sources   # real connectors, no Docker
make certify-model     # local Ollama inference
```
