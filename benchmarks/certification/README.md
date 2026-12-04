# Journey certification (Phase 9)

Reproducible definitions and reports for **Journeys A–J** (see `docs/m2-status-report.md` §5 and `scripts/certify_journeys.py`).

| Letter | Focus |
| --- | --- |
| A | Existing channel research with demand + gaps |
| B | Different niche (Retro-style multi-idea run) |
| C | New planned channel (persona/strategy v1) |
| D | Bilingual planned channel |
| E | Deep research (`/ideas/{id}/deepen`) |
| F | Honest empty result (zero evidence / zero ideas) |
| G | Multi-tenant isolation |
| H | Browser creator workspace (Playwright) |
| I | Production / PDF export routes |
| J | Full creator OS gate (e2e + optional source/model probes) |

## Commands

```bash
# Hermetic listing + JSON report (never live-certified)
make certify-dry

# Or directly:
.venv/bin/python scripts/certify_journeys.py --dry-run

# Live (isolated API recommended; needs DEV_AUTH on the stack)
CLIPDESK_API_URL=http://127.0.0.1:18000 \
  .venv/bin/python scripts/certify_journeys.py --live --journeys G,I

# Worker-backed research journeys
CLIPDESK_API_URL=http://127.0.0.1:18000 \
  .venv/bin/python scripts/certify_journeys.py --live --allow-long-runs --journeys A,F
```

Reports are written under `benchmarks/certification/reports/` (`latest.json` mirrors the last run). Schema: `report.schema.json`.