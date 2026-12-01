# Super sprint 04 — deployment runbook V2

This replaces `docs/super-sprint-03-deployment.md` as the operative runbook.
Every command here matches a repository script or a setting that exists in
`api/app/config.py` / `docker-compose.yml`. Nothing here was run against a real
VPS: the resource numbers are estimates and are labelled as such.

## 1. Execution modes (new)

The cloud no longer has a "recorded" fallback. `api/app/execution.py` resolves
one mode at startup and `docker-compose.yml` passes `EXECUTION_MODE` through:

| Mode | Meaning | When to use |
| --- | --- | --- |
| `LOCAL_DIRECT` | this process runs the model itself | standalone desktop build |
| `REMOTE_WORKER` | enqueue typed jobs for a paired local device | the normal cloud mode |
| `AUTHORIZED_CLOUD_PROVIDER` | a paid endpoint the owner authorized | optional; derived from `LLM_PROVIDER=openai` |
| `UNAVAILABLE` | no inference; every AI surface reports a fallback | explicit honest offline state |

`LLM_PROVIDER=recorded|stub` resolves to `UNAVAILABLE`. In production the
startup guard (`assert_production_safe`) refuses to boot on a recorded/stub
provider unless `EXECUTION_MODE` is set explicitly, and refuses to boot with no
configured mode at all. A remote job with no device online stays `queued` and
the research run parks at a checkpoint with status `waiting`; nothing is
fabricated.

## 2. Compose (cloud)

`docker compose` builds `api`, `web`, `worker`, `relay`, `db`. Production
overrides (put in `.env`, never in source):

```yaml
# .env (production)
APP_ENV=production
SESSION_SECRET=<long random>          # assert_safe_for_production refuses a default
DEV_AUTH_ENABLED=false
EXECUTION_MODE=REMOTE_WORKER
LLM_PROVIDER=recorded                 # ignored while EXECUTION_MODE is explicit
DATABASE_URL=<pooled Neon>
DATABASE_URL_DIRECT=<direct Neon>
WORKER_TOKEN_DAYS=30
REMOTE_WORKER_WAIT_SECONDS=600
REMOTE_WORKER_POLL_SECONDS=3
RELAY_CONTROL_TOKEN=<random>          # control API fails closed when empty
```

Resource limits (estimates, not measured — see §6): `api`/`web` `cpus: 1`,
`mem_limit: 512m`; `worker` `cpus: 0.5`, `mem_limit: 512m`; `relay`
`mem_limit: 256m`. The heavy models never run here.

## 3. Reverse proxy

Verified route prefixes in `api/app/main.py`: every API router is mounted at the
root (`/auth/*`, `/admin/*`, `/ai/*`, `/topics/*`, `/ideas/*`, `/projects/*`,
`/studio/*`, `/worker/*`, `/hooks/*`). The web app owns `/signin`, `/admin/*`
pages, `/create`, `/today`, etc. The proxy rule is therefore:

```caddyfile
clipdesk.example {
  encode zstd gzip
  reverse_proxy /api/* api:8000
  reverse_proxy web:3000
}
```

The API also serves non-`/api` paths (for example `/auth/csrf`, `/worker/pair`,
`/studio/ssd`, `/ideas/{id}/pdf`). If the front end calls them directly, the
proxy must send **all** of them to the API, not only `/api/*`. The shipped
Next.js client calls `NEXT_PUBLIC_API_URL`, so set that to the same origin and
proxy `/api/*` only if the client prefixes every call. **This mismatch is the
first thing to verify on a real domain**; the runbook's Caddy snippet assumes
the client prefixes `/api`.

Terminate only 80/443. Never expose 8000, 8001, 8002, 5432, 8798, 8799 or 11434.

## 4. Migrations, backup, rollback

```sh
docker compose run --rm api python -c "from app import db; db.migrate()"
docker compose exec api python -m app.doctor
make backup
```

Migrations are additive. `0052_job_attempt_fencing.sql` adds `attempt_id`,
`attempt`, `completed_attempt` and pairing lock columns; `0053_ssd_library_v2.sql`
adds recording source identity. Rollback is a backup restore, not a down-migration.

## 5. Local worker

```sh
# cloud: issue a pairing code (admin UI or)
curl -X POST https://clipdesk.example/admin/worker-devices \
  -d '{"name":"Mac Studio","capabilities":["TEXT_INFERENCE","CREATIVE_INFERENCE","TRANSCRIPTION","VIDEO_RENDER"]}'
# local Mac: the client detects which runtimes actually exist and advertises only
# those; it stores the token in the OS keychain.
python local/worker_client.py pair --api https://clipdesk.example \
  --device <id> --code <code> --fingerprint <fp>
python local/worker_client.py run --api https://clipdesk.example \
  --model qwen2.5-coder:14b --loop
```

Tokens expire after `WORKER_TOKEN_DAYS`, rotate in one call
(`worker_client.py rotate`), and are revoked from `/admin/local-workers`.
Pairing codes expire in 10 minutes and lock for 15 minutes after five failed
attempts. A claim carries a unique `attempt_id`; a stale worker that reconnects
after its lease expired is rejected with 409 and cannot overwrite a newer
result. Long inference renews the lease from a heartbeat thread.

## 6. Resource measurements

**Not measured on a real 4 GB / 2 vCPU VPS.** Estimate for such a box: idle
~700 MB (api+web+worker+relay+db), peak ~1.5 GB with a small corpus, disk ~2 GB
plus uploads. A real measurement on the target VPS is required before declaring
4 GB sufficient. Relay's own footprint must be added if it shares the box.

## 7. Honest offline states

With the Mac off, local jobs read `WAITING_FOR_WORKER` and research runs park at
`waiting`. Channels, strategy, evidence, approvals, assignments and dossiers stay
usable. No AI result is invented while the device is offline.

## 8. Secrets

Generate with `openssl rand -hex 32`. Never commit `.env`. The worker token lives
in the OS keychain (`security add-generic-password` on macOS), never in a shell
history or process argument; `CLIPDESK_WORKER_TOKEN` and `--token-file` are the
fallbacks for headless devices.
