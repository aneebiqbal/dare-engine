# Super sprint 03 — deployment runbook

Target: a small Linux VPS (Oracle Cloud Always Free / 4 GB RAM, 2 vCPU) running
Docker Compose. Nothing here purchases infrastructure or deploys; the owner runs
it. `docs/deploy-web.md` remains the full cloud recipe.

## 1. What runs where

| Cloud VPS | Authorized local Mac |
| --- | --- |
| Next.js web, FastAPI, Postgres/Neon, job queue, control plane | Ollama, MLX Whisper, vision, FFmpeg, media, SSD |
| Research scheduling, permitted source retrieval, evidence store | Typed worker jobs (`TEXT_INFERENCE`, `TRANSCRIPTION`, `VIDEO_RENDER`, …) |

The cloud **never** runs the 27B/14B model. Local inference uses the authenticated
worker protocol (`api/app/worker_protocol.py`, `local/worker_client.py`).

## 2. Compose

`docker-compose.yml` already builds `api`, `web`, `worker`, `relay`, `db`. For
production set:

```yaml
# production overrides (examples)
services:
  api:
    environment:
      APP_ENV: production
      DATABASE_URL: ${DATABASE_URL}
      DATABASE_URL_DIRECT: ${DATABASE_URL_DIRECT}
      SESSION_SECRET: ${SESSION_SECRET}          # long random; never the default
      DEV_AUTH_ENABLED: "false"
      LLM_PROVIDER: recorded                     # cloud does no creative inference
      SCRIPT_COMPACT: "true"
      LLM_TIMEOUT: "420"
  web:
    environment:
      NEXT_PUBLIC_DEV_AUTH: "0"
  relay:
    environment:
      RELAY_CONTROL_TOKEN: ${RELAY_CONTROL_TOKEN}
```

- `assert_safe_for_production()` fails startup on a default `SESSION_SECRET` or
  `DEV_AUTH_ENABLED=true`.
- Resource limits: `api`/`web` `cpus: 1`, `mem_limit: 512m`; `worker`
  `cpus: 0.5`, `mem_limit: 512m`; `relay` `mem_limit: 256m`. The heavy models
  never run here.
- `restart: unless-stopped` is already set.

## 3. Reverse proxy and TLS

Caddy terminates TLS and proxies `/api/*` to `api:8000` and the rest to
`web:3000`. Terminate only ports 80/443. **Never** expose 8000, 8001, 8002
(relay control), 5432 or 11434 publicly.

```caddyfile
clipdesk.example {
  encode zstd gzip
  reverse_proxy /api/* api:8000
  reverse_proxy web:3000
}
```

## 4. Migrations, backup, rollback

```sh
docker compose run --rm api python -c "from app import db; db.migrate()"
docker compose exec api python -m app.doctor          # 14/14 PASS
make backup                                           # logical dump
```

Rollback: keep the previous image tag; `docker compose up -d --no-build` the
previous tag. Migrations are additive and reversible only by restoring a backup.

## 5. Local worker pairing

```sh
# cloud: create a pairing code
curl -X POST https://clipdesk.example/api/admin/worker-devices \
  -d '{"name":"Mac Studio","capabilities":["TEXT_INFERENCE","TRANSCRIPTION"]}'
# local Mac: redeem it and run jobs
python local/worker_client.py pair --api https://clipdesk.example \
  --device <id> --code <code> --fingerprint <fp>
python local/worker_client.py run --api https://clipdesk.example --token <token>
```

Devices and job states are visible at `/admin/local-workers`. Tokens expire in 30
days, rotate in one call, and are revoked from the same page.

## 6. Honest offline states

When the Mac is off, local jobs read `WAITING_FOR_WORKER` and stay queued. The
cloud UI (channels, strategy, evidence, approvals, assignments, dossiers) stays
usable. No AI result is invented while the device is offline.

## 7. Measured requirements (this host)

The VPS requirement was not measured here; this is the honest gap. Estimate for
a 4 GB / 2 vCPU box: idle ~700 MB (api+web+worker+relay+db), peak ~1.5 GB with a
small corpus, disk ~2 GB plus uploads. A real measurement on the target VPS is
required before declaring 4 GB sufficient.
