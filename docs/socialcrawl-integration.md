# SocialCrawl intelligence integration

Status: **IMPLEMENTED (foundation)** · extends existing research retrieve path · no second pipeline.

Official docs used:

- https://www.socialcrawl.dev/llms.txt
- https://www.socialcrawl.dev/docs/quickstart.md
- https://www.socialcrawl.dev/docs/search/multi
- https://www.socialcrawl.dev/docs/credits.md
- https://www.socialcrawl.dev/docs/platforms

## What shipped

| Piece | Location |
| --- | --- |
| Vault key `socialcrawl` | `api/app/keys.py` → encrypted `integration_keys` / `SOCIALCRAWL_API_KEY` |
| Client + budgets + `/search/multi` | `api/app/socialcrawl.py` |
| Schema | `api/app/migrations/0067_socialcrawl.sql` |
| Planner + retrieve | `intelligence.source_plan` / `collect_evidence` |
| Admin panel | Setup → Integration keys → SocialCrawl control |
| Pipeline catalog note | `pipeline_catalog.py` RESEARCH entry |

## Behaviour

1. Connection test = `GET /v1/credits/balance` (0 credits).
2. Research uses `GET /v1/search/multi` with topic-routed platforms (never Hacker News).
3. `/v1/search/everywhere` (20 credits) is not the default; per-run budget (default 12) blocks it.
4. Native YouTube / Reddit / Brave remain optional fallbacks when SocialCrawl is off.
5. Idempotency via normalized query fingerprint; completed identical requests are reused.
6. Credits reserved against daily + per-run + live-test budgets; actual `credits_used` reconciled and stored.

## Owner setup

1. Create a key at https://www.socialcrawl.dev/dashboard/api (100 welcome credits).
2. Admin → Setup → save SocialCrawl key → **Test connection (0 cr)**.
3. Optionally **Test search (≤3 cr)** with youtube+reddit.
4. **Enable for research** only after budgets look right.
5. Do not enable auto-recharge without separate explicit authorization.

## Credit defaults (configurable)

| Limit | Default |
| --- | --- |
| Daily | 30 |
| Per research run | 12 |
| Live admin test | 3 |
| Connection test | 0 |

## Acceptance (local owner-neon)

| Check | Status |
| --- | --- |
| SocialCrawl in admin vault + control panel | yes |
| Schema `0067_socialcrawl.sql` applied | yes |
| Balance / connection via `GET /credits/balance` | ready (needs key) |
| `/search/multi` routing + HN excluded | yes |
| Daily / per-run / live-test budgets | yes (30 / 12 / 3) |
| Idempotency + provenance + credit counters | yes |
| Trend radar reuses same retrieve path | yes (automation stays opt-in off) |
| Live multi search / BP certification runs | blocked until owner saves `SOCIALCRAWL_API_KEY` in Admin → Setup |

Do not merge/push/deploy without authorization.
