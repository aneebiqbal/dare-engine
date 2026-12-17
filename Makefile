VENV := .venv
PYTHON := $(VENV)/bin/python

# Tests run with the test-only development sign-in enabled. The default run
# (docker compose up) keeps DEV_AUTH_ENABLED off.
# Tests run on the recorded AI provider; set LLM_PROVIDER=openai in .env for a
# live local run.
# The acceptance suite makes more requests per minute than the production rate
# limit allows, so the test run raises the ceiling. Production keeps the
# defaults from .env.example.
# EXECUTION_MODE_DEFAULT=UNAVAILABLE keeps the recorded provider in charge for
# tests; the normal run defaults a keyless development stack to REMOTE_WORKER.
TEST_ENV := DEV_AUTH_ENABLED=true NEXT_PUBLIC_DEV_AUTH=1 LLM_PROVIDER=recorded \
	CLIPDESK_ALLOW_SAMPLE_FIXTURES=true \
	EXECUTION_MODE_DEFAULT=UNAVAILABLE \
	RATE_LIMIT_REQUESTS=100000 RATE_LIMIT_AUTH=100000

.PHONY: up down status up-cert down-cert logs accept test check web-accept screens budgets doctor create-admin voice cleanup contract types research setup-engine research-local ssd-bridge mlx-bridge flow backup desktop vision-model vision-run pipeline-demo certify-sources certify-model certify certify-dry native-up native-down native-accept worker-install worker-status worker-run maintenance maintenance-install venv up-isolated down-isolated

# The Python environment the dev stack and the tests expect. The repository
# symlinks .venv to the shared checkout on this machine; a fresh clone has its
# own. `scripts/dev_stack.sh` and `scripts/native_test_stack.sh` point here.
venv: $(VENV)/bin/python
	$(VENV)/bin/python -m pip install -q -r api/requirements.txt

# Local device worker (macOS LaunchAgent); see docs/worker-mac.md
WORKER_API ?= http://127.0.0.1:8000

# Starts whatever `.env` describes, then prints the resolved execution mode,
# deployment id and database kind (names only, never a value from a secret).
up:
	docker compose up -d --wait --build
	@$(MAKE) --no-print-directory status

down:
	docker compose down

# Isolated install: a distinct Compose project, so it gets its own database
# volume and can never read or write another install's data. Use this for a
# second checkout, a test machine or a clean-room run. `make up` keeps the
# shared `clipdesk` project for the primary install.
COMPOSE_PROJECT ?= clipdesk-$(shell basename "$(CURDIR)" | tr '[:upper:]' '[:lower:]')

up-isolated:
	COMPOSE_PROJECT_NAME=$(COMPOSE_PROJECT) docker compose -p $(COMPOSE_PROJECT) up -d --wait --build
	@docker compose -p $(COMPOSE_PROJECT) exec -T api python -m app.doctor status

down-isolated:
	docker compose -p $(COMPOSE_PROJECT) down

# Never deletes a database volume unless you explicitly ask. A shared volume
# holds a real creator's work; a typo must not remove it.
clean:
	@if [ "$(DELETE_VOLUMES)" != "1" ]; then \
	  echo "Refusing to clean: set DELETE_VOLUMES=1 to remove the database volume."; \
	  exit 2; \
	fi
	docker compose -p $(COMPOSE_PROJECT) down -v

# Resolved runtime contract of the running stack.
status:
	@docker compose exec -T api python -m app.doctor status

# Certification environment: same project, local database `clipdesk_cert`,
# EXECUTION_MODE=REMOTE_WORKER, DEPLOYMENT_ID=cert (docker-compose.cert.yml).
# The developer `.env` database is not used. `make up` returns to `.env`.
COMPOSE_CERT := docker compose -f docker-compose.yml -f docker-compose.cert.yml

up-cert:
	docker compose up -d --wait db
	@docker compose exec -T db sh -c 'psql -U "$$POSTGRES_USER" -d clipdesk_cert -c "SELECT 1" >/dev/null 2>&1 || createdb -U "$$POSTGRES_USER" clipdesk_cert'
	$(COMPOSE_CERT) up -d --wait --build
	@$(COMPOSE_CERT) exec -T api python -m app.doctor status

# Stops the stack; the `clipdesk_cert` database stays in the pgdata volume.
down-cert:
	$(COMPOSE_CERT) down

logs:
	docker compose logs --tail=100 -f

$(VENV)/bin/python:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q -r tests/requirements.txt

# Acceptance runs against an isolated Compose project and a throwaway database
# (docker-compose.test.yml). It never touches the developer .env / Neon.
COMPOSE_TEST := docker compose -p clipdesk-test -f docker-compose.yml -f docker-compose.test.yml
TEST_DB_URL := postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test
TEST_API_URL := http://localhost:18000


# One isolated acceptance session (own project, database, ports, identity).
# ACCEPT_NAME defaults to "rel"; override to run two sessions concurrently.
accept: $(VENV)/bin/python
	scripts/accept_isolated.sh "$${ACCEPT_NAME:-rel}"

test: $(VENV)/bin/python
	$(VENV)/bin/python -m pytest tests -v

# One private database per run: two suites can execute concurrently without
# truncating each other's rows.
test-isolated: $(VENV)/bin/python
	CLIPDESK_TEST_ISOLATE=1 DATABASE_URL=$(TEST_DB_URL) \
	DATABASE_URL_DIRECT=$(TEST_DB_URL) $(VENV)/bin/python -m pytest tests/unit tests/security -q

# Fail if the mock layer leaks into app code, or a GPL/AGPL dep is in the core.
check: $(VENV)/bin/python
	$(VENV)/bin/python -m pytest tests/unit/test_no_mock.py tests/unit/test_licence.py -v

# Print the licence audit on its own.
licence: $(VENV)/bin/python
	$(VENV)/bin/python tests/licence_check.py

# Independent execution watchdog. Dry run by default; pass WATCHDOG_ARGS=--apply.
watchdog: $(VENV)/bin/python
	$(VENV)/bin/python scripts/watchdog.py $(WATCHDOG_ARGS)

# Device storage maintenance (dry run unless MAINTENANCE_ARGS=--apply).
maintenance: $(VENV)/bin/python
	$(VENV)/bin/python scripts/runtime_maintenance.py $(MAINTENANCE_ARGS)

maintenance-install:
	bash scripts/install-maintenance-launchd.sh

# Web page flows and accessibility against the real backend.
web-accept: $(VENV)/bin/python
	$(TEST_ENV) $(COMPOSE_TEST) up -d --wait --build
	DATABASE_URL_DIRECT=$(TEST_DB_URL) CLIPDESK_API_URL=$(TEST_API_URL) $(TEST_ENV) $(PYTHON) -m pytest tests/acceptance/test_web_pages.py -v
	CLIPDESK_WEB_URL=http://localhost:13100 $(VENV)/bin/python tests/screenshots/a11y.py

screens: $(VENV)/bin/python
	NEXT_PUBLIC_API_MOCK=1 RATE_LIMIT_REQUESTS=100000 RATE_LIMIT_AUTH=100000 docker compose up -d --wait --build
	$(VENV)/bin/python tests/screenshots/capture.py
	$(VENV)/bin/python tests/screenshots/a11y.py
	NEXT_PUBLIC_API_MOCK=0 docker compose up -d --wait --build

# Web performance budgets on the five most-used pages.
budgets: $(VENV)/bin/python
	$(VENV)/bin/python tests/screenshots/budgets.py

# The end-to-end product journey, screenshots into docs/screens/flow/.
flow: $(VENV)/bin/python
	$(TEST_ENV) docker compose up -d --wait --build
	$(VENV)/bin/python tests/screenshots/flow.py

# Environment and connection checks. Prints PASS/FAIL, never a value.
doctor:
	docker compose exec -T api python -m app.doctor

# Create the first admin. Prompts for the password; never takes it as an argument.
create-admin:
	docker compose exec -T api python -m app.create_admin

# OPTIONAL voice-over add-on (GPL piper-tts). Installs into the running worker
# and downloads the voice model. Not part of the default build.
voice:
	docker compose exec -T worker sh -c "pip install -q -r /app/requirements-voice.txt && python -m worker_app.voice $(if $(VOICE),$(VOICE),en_US-amy-medium)"

# Delete recordings and previews past the retention window.
cleanup:
	docker compose exec -T api python -c "from app.retention import sweep; print(sweep())"

# Build the admin desktop app (Tauri). Artifact in desktop/src-tauri/target/.
desktop:
	cd desktop && npm install && npm run tauri build

# Pull the optional vision model (Qwen2.5-VL-7B, Apache-2.0).
vision-model:
	ollama pull $(if $(VISION_MODEL),$(VISION_MODEL),qwen2.5vl:7b)

# Run the sampled vision pass on one recording and print the suggestions.
vision-run:
	.venv/bin/python local/vision_run.py $(FILE) vision-out

# One real automatic-pipeline run; prints measured stage timings.
pipeline-demo:
	FILE=$(FILE) TOP_N=$(TOP_N) .venv/bin/python scripts/run_pipeline_demo.py

# Dump the database to backups/ (see docs/deploy-web.md for the schedule).
backup:
	@bash scripts/backup.sh

# Regenerate the OpenAPI contract from the implemented routes.
contract:
	docker compose exec -T api python -m app.export_contract
	docker compose cp api:/app/contracts/openapi.yaml contracts/openapi.yaml

# Regenerate the typed web client from the contract.
types:
	cd web && npx --yes openapi-typescript ../contracts/openapi.yaml -o lib/api-types.ts

# Run today's research for every enabled game that has not run yet.
research:
	docker compose exec -T api python -c "from app.research import daily_research; print(daily_research())"

# One-time local engine on this Mac: Ollama for the AI client, MLX Whisper for
# transcription. No cloud, no key, no credit.
ENGINE_MODEL ?= qwen3:8b
MLX_MODEL ?= mlx-community/whisper-large-v3-mlx
setup-engine:
	@command -v ollama >/dev/null 2>&1 || { echo "Install Ollama first: https://ollama.com/download"; exit 1; }
	ollama pull $(ENGINE_MODEL)
	python3 -m venv $(HOME)/.clipdesk-engine
	$(HOME)/.clipdesk-engine/bin/pip install -q --upgrade pip
	$(HOME)/.clipdesk-engine/bin/pip install -q mlx-whisper
	@echo "AI:  LLM_PROVIDER=openai LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama LLM_MODEL=$(ENGINE_MODEL)"
	@echo "ASR: MLX_WHISPER_URL=http://host.docker.internal:8798 MLX_WHISPER_MODEL=$(MLX_MODEL)"
	@echo "Then: make mlx-bridge and make ssd-bridge"

# Host MLX Whisper bridge (the worker container cannot reach Metal).
mlx-bridge:
	@test -x $(HOME)/.clipdesk-engine/bin/python || { echo "Run make setup-engine first"; exit 1; }
	$(HOME)/.clipdesk-engine/bin/python local/mlx_bridge.py

# Prove the research brain against the local model (no Docker needed).
research-local:
	.venv/bin/python local/research_local.py

# Live source certification: real HTTP, no Docker. Exits non-zero if a
# configured provider returns nothing. Prints measured records and reasons.
certify-sources:
	PYTHONPATH=api:shared .venv/bin/python -m app.certify

# Local inference certification: cold/warm latency, tokens/s, JSON validity.
certify-model:
	MODEL=$(if $(MODEL),$(MODEL),qwen2.5-coder:14b) .venv/bin/python scripts/benchmark_local_model.py

certify: certify-sources certify-model

# Journey A–J definitions and dry-run report (no network; not live certification).
certify-dry: $(VENV)/bin/python
	$(PYTHON) scripts/certify_journeys.py --dry-run

# Local Mac worker (LaunchAgent). Pair first — expired tokens exit 78 and do not restart.
worker-status:
	bash scripts/worker-status.sh

worker-install:
	bash scripts/install-worker-launchd.sh

worker-run: $(VENV)/bin/python
	$(VENV)/bin/python local/worker_client.py run --api $${CLIPDESK_API:-http://127.0.0.1:8000} --loop --interval 3

creative-regression: $(VENV)/bin/python
	DATABASE_URL=$${DATABASE_URL:-postgresql://mac@127.0.0.1:5432/clipdesk_unit} \
	DATABASE_URL_DIRECT=$${DATABASE_URL_DIRECT:-$${DATABASE_URL}} \
	$(VENV)/bin/python -m pytest tests/unit/test_creative_quality_regression.py -q

# Native acceptance path (no image build needed): throwaway Postgres + host API
# and worker. Used when Docker Hub is unreachable.
native-up:
	bash scripts/native_test_stack.sh

native-down:
	-pkill -f "uvicorn app.main:app.*--port 18000" || true
	-pkill -f "uvicorn worker_app.main:app.*--port 18001" || true
	docker compose -p clipdesk-test -f docker-compose.yml -f docker-compose.test.yml down --remove-orphans

native-accept: $(VENV)/bin/python
	bash scripts/native_test_stack.sh
	@if ! curl -sf -m 5 http://127.0.0.1:3203/signin >/dev/null; then \
	  echo "Production web is not running on :3203. Build and start it first:"; \
	  echo "  cd web && NEXT_PUBLIC_DEV_AUTH=1 npm run build \\"; \
	  echo "  PORT=3203 API_URL=http://127.0.0.1:18000 NEXT_PUBLIC_DEV_AUTH=1 npx next start -p 3203"; \
	  exit 1; \
	fi
	DATABASE_URL=$(TEST_DB_URL) DATABASE_URL_DIRECT=$(TEST_DB_URL) \
	STORAGE_LOCAL_DIR=/tmp/clipdesk-native/storage \
	CLIPDESK_NATIVE_STACK=1 \
	CLIPDESK_API_URL=$(TEST_API_URL) CLIPDESK_WEB_URL=http://127.0.0.1:3203 $(TEST_ENV) $(PYTHON) -m pytest tests/acceptance \
	--ignore=tests/acceptance/test_web_pages.py -v

# Host-side SSD bridge: lists /Volumes and copies a chosen video into the inbox.
ssd-bridge:
	@mkdir -p $(HOME)/.clipdesk/ssd-inbox
	.venv/bin/python local/ssd_bridge.py
