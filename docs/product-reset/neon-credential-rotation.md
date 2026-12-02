# Neon credential rotation plan (owner authorization required)

Status: **PREPARED — NOT EXECUTED**

Target database (verified 2026-12-02):

- Host: `ep-lingering-union-bejkdv8o-pooler.c-9.us-east-2.aws.neon.tech`
- Database: `neondb`
- Role: whatever is in local `.env` `DATABASE_URL` / `DATABASE_URL_DIRECT`
- Deployment id after recovery: `owner-neon`

## Why rotate

Obsolete or unknown executors that still hold the current Neon password can enqueue or claim jobs against the owner database. Competing claim SQL matches were **0** at investigation time, but password reuse remains a risk until rotated.

## Inventory before rotation

| Actor | Identity | Notes |
| --- | --- | --- |
| Intended local API | Docker `clipdesk-api-1` on `:8000` | Uses host `.env` → Neon; `EXECUTION_MODE=REMOTE_WORKER`, `DEPLOYMENT_ID=owner-neon` |
| Intended web | Docker `clipdesk-web-1` on `:3100` | Proxies to API |
| Media worker | Docker `clipdesk-worker-1` | Must share same DB as API |
| Host `worker_client` | PID varies; targets `http://127.0.0.1:8000` | Currently token under `m1-admin@example.com`, **not** `aneeb@bpulse.dev` |
| Cert Postgres | Compose `db` service | Isolated; must not be treated as owner DB |
| Test stack | `:18000` / `:13100` / `:15432` | Isolated acceptance only |
| External deploy | Unknown | If any Vercel/other host still uses Neon URL, document before rotate |

## Coordinated steps (execute only with explicit owner auth)

1. Confirm no external production deploy still needs the old password, or update it in the same window.
2. In Neon console: reset role password; copy new URL.
3. Update local `.env` `DATABASE_URL` and `DATABASE_URL_DIRECT`.
4. `docker compose up -d --force-recreate api worker` (and any other service reading DB URL).
5. Restart intended `worker_client` (or LaunchAgent after owner pairing).
6. Verify: `docker compose exec api python -m app.doctor status` shows managed Neon + REMOTE_WORKER + expected deployment id.
7. Verify obsolete processes cannot authenticate (connection failures are expected).
8. Do **not** rotate while a live owner research pipeline is mid-inference unless the owner accepts interruption.

## Out of scope without further auth

- Deleting Neon projects
- Dropping databases
- Force-killing Ollama / unrelated apps
- Merging or pushing this branch
