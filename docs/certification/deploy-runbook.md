# Deployment + rollback runbook (safe, not executed)

Date: 2026-12-04. Prepared by the certification audit. **Nothing here was run
against a remote host.** No deployment was performed, no remote was pushed to,
and no credential was rotated.

## 1. Intended target (from existing config/docs)

| Question | Finding |
| --- | --- |
| Operative runbook | `docs/super-sprint-04-deployment.md` (it says it replaces `docs/super-sprint-03-deployment.md`). |
| Deployment shape | Docker Compose on one small Linux VPS: `api`, `web`, `worker`, `relay`, `db`. Heavy models never run on the VPS. |
| Alternate recipe | `docs/deploy-web.md` — PM2, "light half" only (`web` + `api`), managed Postgres, no worker/relay. |
| VPS size in docs | sprint-03 names Oracle Cloud Always Free / 4 GB / 2 vCPU as the example; sprint-04 says resource numbers are **estimates, not measured**. |
| Real host in repo | **None.** `docker-compose.yml`, `docs/*`, `Makefile`, `ecosystem.config.cjs`, `.git/config` contain no real IP or domain. |
| Real host on this machine | `~/.ssh/config` defines `anyplace-server` → `157.245.91.152` (`root`, port 22). It is **not referenced anywhere in the repo/docs** and `157.245.91.152` is **absent from `~/.ssh/known_hosts`** (never connected). Treat it as an unverified candidate only; the owner must confirm it is the intended production VPS. |
| Database | `.env` sets `DEPLOYMENT_ID=owner-neon`; the local stack uses container Postgres. Production expects Neon (pooled + direct). |
| Domain | No domain is configured. `clipdesk.example` / `clipdesk.example.com` in docs are placeholders. TLS is documented, never deployed (`docs/launch.md`). |

**Conclusion:** the intended target is "a small Linux VPS running Docker Compose"
with a Neon database and a domain the owner supplies. There is no confirmed
production host/domain in configuration; the only real host configured anywhere
is the `anyplace-server` SSH alias, which is unverified.

## 2. Paths and entry points

- Compose: `docker compose up -d --wait --build` (`make up`), `make status`
  (`docker compose exec -T api python -m app.doctor status`).
- PM2: `ecosystem.config.cjs` runs `clipdesk-api` (`.venv/bin/python -m uvicorn
  --app-dir api app.main:app`, `127.0.0.1:8000`) and `clipdesk-web`
  (`web/.next/standalone/server.js`, `127.0.0.1:3100`).
- Migrations: `api/app/db.py::migrate()` (forward-only, additive, recorded in
  `schema_migrations`).
- Backup: `make backup` → `scripts/backup.sh` (gzip + sha256, optional age/gpg).
- Restore drill (isolated test DB only): `scripts/restore_drill.sh`.
- Health: API `/healthz` (process) and `/healthz/ready` (DB check); web
  `/api/health` proxies `/healthz/ready`; web `/healthz`; worker `/healthz`.

## 3. Preflight (run before any rollout)

```sh
# 1. Remote URL is clean and no secret is in git.
git remote -v                     # no '@' between '://' and the host
git status --short                # .env absent; only intended files changed
git check-ignore .env             # .env
git ls-files | grep -E '\.(pem|key)$' || echo "no key files tracked"

# 2. Local gates pass.
.venv/bin/python -m pytest tests/unit -q -p no:cacheprovider
cd web && npx tsc --noEmit -p . && npm run build

# 3. Container images build from a clean tree (no host-only paths).
docker compose -p clipdesk build api web

# 4. Secrets are present and non-default; print names only.
grep -E '^[A-Za-z_][A-Za-z0-9_]*=' .env | sed -E 's/=.*/=<set>/'

# 5. Confirm the target host and domain with the owner (see §1).
```

Do not start if `APP_ENV` is not `production`, `DEV_AUTH_ENABLED` is not `false`,
or `SESSION_SECRET` is still the default (`assert_safe_for_production` refuses
to boot otherwise).

## 4. Build

Compose path:

```sh
docker compose -p clipdesk build api web
```

PM2 path:

```sh
scripts/setup-pm2.sh          # .venv + shared-module shims in .pm2/py
scripts/build-web-standalone.sh
```

`NEXT_PUBLIC_*` values are baked into the web build, so set them before
building. `api/Dockerfile` copies `shared/llm.py` to `/app/llm_shared.py`; the
untracked host symlink is not needed and is not tracked (`git ls-files` shows no
`llm_shared`).

## 5. Database migrate (forward-only)

```sh
# Compose (direct URL; pooled PgBouncer breaks DDL)
docker compose run --rm api python -c "from app import db; db.migrate()"
docker compose exec -T api python -m app.doctor      # post-migrate checks

# PM2 / bare metal
DATABASE_URL_DIRECT=<direct-url> .venv/bin/python -c "from app import db; db.migrate()"
```

Migrations are additive. There is no down-migration; rollback is a backup
restore (§7).

## 6. Roll out

Compose (rolling, zero-downtime for the web tier; DB is not recreated):

```sh
docker compose up -d --wait --build api web
docker compose up -d --wait --build worker relay
make status
```

PM2 (zero-downtime reload):

```sh
git pull
.venv/bin/pip install -r api/requirements.txt   # if requirements changed
scripts/build-web-standalone.sh                # if web changed
pm2 reload ecosystem.config.cjs
pm2 status
```

Only ports 80/443 are public (Caddy terminates TLS). Never expose 8000, 8001,
8002, 5432, 8798, 8799 or 11434.

Caddy (Compose path; note the runbook's own warning that the client calls
non-`/api` paths such as `/auth/*` and `/ideas/{id}/pdf` directly):

```caddyfile
clipdesk.example {
  encode zstd gzip
  reverse_proxy /api/* api:8000
  reverse_proxy web:3000
}
```

If `NEXT_PUBLIC_API_URL` is the same origin and the client does not prefix every
call with `/api`, proxy **all** non-page paths to the API instead. Verify this
first on the real domain (`docs/super-sprint-04-deployment.md` §3).

## 7. Health checks (post-rollout)

```sh
curl -fsS http://127.0.0.1:8000/healthz          # {"status":"ok"}
curl -fsS http://127.0.0.1:8000/healthz/ready    # {"status":"ready"} (DB)
curl -fsS http://127.0.0.1:3100/api/health       # web -> API readiness
pm2 status                                       # both apps online (PM2 path)
docker compose ps                                # all services healthy
```

Then sign in, open a channel, and start one research run; confirm it reaches a
checkpoint and the worker (if paired) claims the job.

## 8. Rollback

**Application rollback (no data change):**

```sh
git checkout <previous-commit>
.venv/bin/pip install -r api/requirements.txt   # if requirements changed
scripts/build-web-standalone.sh                 # PM2 path
pm2 reload ecosystem.config.cjs                 # PM2 path
# or
docker compose up -d --wait --build api web     # Compose path
```

**Database rollback (only if a migration must be undone):** restore the most
recent backup into the direct URL. Take a fresh backup first.

```sh
make backup                                     # fresh pre-restore backup
gunzip -c backups/clipdesk-<ts>.sql.gz | psql "$DATABASE_URL_DIRECT"
# encrypted backup: age -d -i "$AGE_IDENTITY" backups/clipdesk-<ts>.sql.gz.age | gunzip -c | psql ...
```

`psql` restore is destructive: it replaces the current schema/data. Never run it
against the pooled URL. Prove the drill in an isolated test container with
`scripts/restore_drill.sh` before relying on it.

**Rollback triggers:** health check fails after two reloads, migration leaves
`schema_migrations` inconsistent, or a run's error rate spikes.

## 9. Secrets to set on the server (names only — never values)

Core:

- `APP_ENV` (`production`), `WEB_ORIGIN`, `COOKIE_SECURE`, `INVITE_REQUIRED`
- `SESSION_SECRET` — `openssl rand -hex 32`
- `DATABASE_URL` (pooled), `DATABASE_URL_DIRECT` (direct)
- `DEPLOYMENT_ID` (queue namespace when two deployments share a DB)
- `TRUSTED_PROXIES` (reverse-proxy CIDR; loopback always allowed)
- `EXECUTION_MODE` (`REMOTE_WORKER`), `WORKER_TOKEN_DAYS`,
  `REMOTE_WORKER_WAIT_SECONDS`, `REMOTE_WORKER_POLL_SECONDS`
- `DEV_AUTH_ENABLED` (`false`), `NEXT_PUBLIC_DEV_AUTH` (`0`)

Storage:

- `STORAGE_DRIVER` (`local` | `s3`), `STORAGE_LOCAL_DIR`
- `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION`

AI / research providers:

- `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT`,
  `CREATIVE_MODEL`, `WORKER_TEXT_MODEL`, `WORKER_CREATIVE_MODEL`
- `GEMINI_API_KEY`, `VISION_MODEL`
- `RAWG_API_KEY`, `YOUTUBE_API_KEY`, `TAVILY_API_KEY`, `EXA_API_KEY`,
  `FIRECRAWL_API_KEY`, `SOCIALCRAWL_API_KEY`
- `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USERNAME`,
  `REDDIT_PASSWORD`, `REDDIT_USER_AGENT`

Optional integrations:

- `RELAY_CONTROL_TOKEN` (control API fails closed when empty), `RELAY_HOOK_SECRET`
- `OBS_WS_URL`, `OBS_WS_PASSWORD`
- `MODEL_BRIDGE_URL`, `MLX_WHISPER_URL`, `SSD_BRIDGE_URL`, `TTS_COMMAND`,
  `TTS_VOICE`, `TTS_MODEL_DIR`

Rate limits: `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW`, `RATE_LIMIT_AUTH`.

Secrets never belong in git. `.env` is gitignored and untracked. Stored
integration keys in the DB are encrypted with `SESSION_SECRET`; rotating that
secret makes them unreadable (see `docs/certification/credential-rotation.md`).

## 10. Required owner actions before go-live

1. Confirm the VPS and domain (§1). The only configured host is the unverified
   `anyplace-server` alias.
2. Rotate the GitHub token that was embedded in the old remote URL
   (`docs/certification/credential-rotation.md`). The URL is clean now; the
   exposed token is not revoked by that change.
3. Supply Neon credentials and the provider keys in §9.
4. Measure the real VPS resources; 4 GB is an estimate, not a measurement.
5. Run one restore drill (`scripts/restore_drill.sh`) before the first real
   deploy.
