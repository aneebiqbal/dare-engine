# Running Clipdesk Missions

## First time, once

1. Make a copy of the settings file:

   ```sh
   cp .env.example .env
   ```

   `.env` is gitignored. Keep your keys there.

2. Start the app (this builds and starts the database, API, worker, web and
   relay):

   ```sh
   make up
   ```

3. Download the local voice for voice-over (about 63 MB, once):

   ```sh
   make voice
   ```

4. Create the administrator account. It asks for an email and a password (the
   password is not shown as you type):

   ```sh
   make create-admin
   ```

## Every time

- Start: `make up`
- Open: **http://localhost:3100**
- Stop: `make down`
- Logs: `make logs`

The other ports, if you want them directly: API http://localhost:8000, worker
http://localhost:8001, relay control API http://localhost:19997.

## Go live with real AI

Edit `.env` and set these three (see `docs/SETUP_KEYS.md` for where to get each):

| Variable | Example |
| --- | --- |
| `LLM_PROVIDER` | `openai` |
| `LLM_BASE_URL` | `https://opencode.ai/zen/v1` or `https://api.x.ai/v1` |
| `LLM_API_KEY` | the key from the provider |
| `LLM_MODEL` | the model id from the provider |

Then restart: `make up`. To use a managed database instead of the local
container, also set `DATABASE_URL` and `DATABASE_URL_DIRECT`.

## Where AI work runs

`make up` ends by printing the resolved runtime, for example:

```
OK    execution mode: REMOTE_WORKER — development default (EXECUTION_MODE_DEFAULT)
OK    worker models — text: the device chooses; creative: the device chooses
OK    local worker (optional) — 0 online of 1 paired — AI work waits until …
OK    deployment id: development-1a2b3c4d — job contract v2; …
OK    database: local — local compose Postgres
```

Print it again at any time with `make status`. The web app reads the same facts
from `GET /system/status`.

- With no cloud provider fully configured (`LLM_PROVIDER=recorded`, or a
  missing key/model) a development stack selects **REMOTE_WORKER**: AI work is
  queued for a computer you paired under **Local workers** and resumes when the
  Clipdesk worker on that computer is running. You do not need to type
  `EXECUTION_MODE=…` in front of `make up`.
- `LLM_MODEL` is the cloud provider's model id. It is never sent to a paired
  computer. To pin local models set `WORKER_TEXT_MODEL` / `WORKER_CREATIVE_MODEL`
  in `.env` (Ollama tags); leave them empty and the computer picks from what it
  has installed.
- Production must set `EXECUTION_MODE` explicitly; the default is ignored there.

## One database per environment

| Environment | Database | How |
| --- | --- | --- |
| Development | local `db` container, database `clipdesk` | leave `DATABASE_URL` and `DATABASE_URL_DIRECT` empty in `.env` |
| Certification | local `db` container, database `clipdesk_cert` | `make up-cert` / `make down-cert` |
| Acceptance tests | throwaway `clipdesk_test` in a separate Compose project | `make accept` |
| Staging | its own managed database | its own `.env` on the staging host |
| Production | its own managed database | its own `.env` on the production host |

**Current state of this machine:** `.env` sets `DATABASE_URL` to a managed Neon
database, so `make up` runs *development* against that managed database, and
another, older deployment is attached to the same database and consumes the
same job queue (`docs/product-reset/competing-runtime.md`). Until that is
resolved, use `make up-cert` for any run whose results matter, and never point
two environments at one database. Research jobs are fenced (versioned job
kinds plus a `DEPLOYMENT_ID` namespace), but users, ideas, topics and the daily
scheduler of the other deployment are still shared data.

`make up-cert` creates `clipdesk_cert` if it does not exist, starts the same
stack against it with `EXECUTION_MODE=REMOTE_WORKER`, `DEPLOYMENT_ID=cert` and
the development sign-in enabled, and passes source keys through from `.env`
without printing them. It uses the same ports as `make up`, so run one or the
other. `make up` afterwards returns to whatever `.env` says.

## Check it is healthy

```sh
make doctor
```

A healthy local run prints `PASS` for every line except `LLM_API_KEY present`
and `LLM_MODEL set` (those need a real key). The last lines repeat the resolved
runtime shown by `make status`.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `make up` says a port is already in use | The stack uses 3100 / 8000 / 8001 / 19997 on purpose because 3000 / 900 / 9997 are taken on this machine. Stop the other service, or change the port in `docker-compose.yml`. |
| Docker Desktop will not start | Use Colima: `colima start --runtime docker`, then `docker context use colima`. If the Colima VM disk is owned by root: `sudo chown $(whoami):staff ~/Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw`. |
| A service is not starting | `docker compose logs <service>` (for example `docker compose logs api`), then `make doctor`. |
| The web page cannot reach the API | Make sure `.env` exists and `make up` finished. The web proxy uses `API_URL=http://api:8000`. |
| Forgot the admin password | An admin can issue a reset link from **Admin → Users → Reset link**. |
| Tests fail because `.venv` is missing | `make accept` recreates it automatically. |
