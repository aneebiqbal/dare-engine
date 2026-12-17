import os

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


LOCAL_DB_HOSTS = ("db", "localhost", "127.0.0.1", "::1", "host.docker.internal")
LOCAL_LLM_HOSTS = ("localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama")


def is_local_base_url(url: str) -> bool:
    """True when a base URL points at this machine (Ollama and similar)."""
    from urllib.parse import urlparse

    try:
        host = (urlparse(url or "").hostname or "").lower()
    except ValueError:
        return False
    return host in LOCAL_LLM_HOSTS


class Settings(BaseSettings):
    # The dotenv source is controllable so a deployment can run a profile that
    # deliberately does not read the default file (`CLIPDESK_ENV_FILE`). Without
    # this, Pydantic silently restores every credential in `api/app/.env` no
    # matter how the process environment was scrubbed.
    model_config = SettingsConfigDict(
        env_file=os.environ.get("CLIPDESK_ENV_FILE", ".env"), extra="ignore")

    # --- Database --------------------------------------------------------
    # Pooled connection for the API; direct connection for migrations and the
    # job worker. On Neon the pooled host has `-pooler` in it; on Aiven the
    # service URI is direct and a pooler host is optional.
    database_url: str = ""
    database_url_direct: str = ""
    # No reusable development credential ships in a distributed build. Docker
    # (docker-compose.yml) and the desktop app both set DATABASE_URL explicitly;
    # a bare process must set it too. See db.py for the failure message.

    # --- Sessions / cookies ---------------------------------------------
    session_secret: str = "change-me"
    cookie_secure: bool = False
    session_cookie: str = "clipdesk_session"
    csrf_cookie: str = "clipdesk_csrf"

    # --- Rate limiting ------------------------------------------------------
    # Per-IP sliding window. `/auth/` and `/admin/` get the smaller budget.
    rate_limit_requests: int = 60
    # Proxies whose X-Forwarded-For is believed (comma-separated CIDRs).
    # Loopback by default; list the web container's network explicitly.
    trusted_proxies: str = "127.0.0.1/32,::1/128"
    # Per-user daily allowances (admins exempt; 0 = unlimited).
    user_daily_research_requests: int = 40
    user_daily_script_writes: int = 30
    user_daily_studio_actions: int = 60
    user_daily_channel_audits: int = 12
    rate_limit_window: int = 60
    rate_limit_auth: int = 10
    # Separate, larger budget for frequent read-only dashboard/inspector polls.
    # Keyed per signed-in session (D13: ~4 creators behind one office/NAT IP
    # exhausted a per-IP budget), with a per-IP ceiling that bounds a client
    # minting fake session cookies, and per IP for unauthenticated polls.
    rate_limit_poll: int = 300
    rate_limit_poll_ip: int = 1500

    app_env: str = "development"
    web_origin: str = "http://localhost:3100"
    # Public URL creators' Macs use for worker connect/heartbeat. Hosted
    # Clipdesk must set this (e.g. https://clipdesk.bpulse.dev/api) so Devices
    # never emits localhost. Empty = derive from the request or localhost.
    worker_api_url: str = ""

    # --- Sign-up --------------------------------------------------------
    # Hosted policy: an administrator issues invite codes.
    invite_required: bool = True
    # How this binary was distributed. The Tauri app sets `desktop`; the cloud
    # sets nothing (hosted). Only a desktop install may open local signup, and
    # only for its first account — the machine's owner. Hosted policy is
    # unchanged: production never opens signup without an administrator.
    distribution: str = Field(
        default="hosted",
        validation_alias=AliasChoices("CLIPDESK_DISTRIBUTION", "DISTRIBUTION"))
    # Public launch list on the landing page (LAUNCH_SIGNUP_ENABLED). Off = 503.
    launch_signup_enabled: bool = True

    # --- Development sign-in (tests only) -------------------------------
    dev_auth_enabled: bool = False

    # --- Storage ---------------------------------------------------------
    storage_driver: str = "local"          # local | s3
    storage_local_dir: str = "/data/storage"
    s3_endpoint: str = "http://storage:9090"
    s3_bucket: str = "clipdesk"
    s3_access_key: str = "clipdesk"
    s3_secret_key: str = "clipdesk-dev-secret"
    s3_region: str = "us-east-1"

    # --- AI --------------------------------------------------------------
    # One OpenAI-compatible chat-completions client. Change these three values
    # to move between OpenCode Zen, xAI Grok, or any compatible provider.
    # The packaged app must never load a development fixture when no model is
    # configured: a public user without a local model gets an honest
    # "no provider configured" refusal, not a missing-file error from a path
    # that only exists in a container. Development stacks set LLM_PROVIDER
    # explicitly (docker-compose defaults it to recorded).
    llm_provider: str = "stub"                # openai | recorded | stub
    llm_base_url: str = "https://opencode.ai/zen/v1"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_recorded_response: str = "/app/app/llm_recorded.json"
    # Optional LongCat endpoint (https://api.longcat.chat). Local-first stays the
    # default; LongCat is used only when it is enabled AND a key is stored, and
    # only for stages that opt into the fallback. The key is never logged.
    longcat_base_url: str = "https://api.longcat.chat/openai/v1"
    longcat_model: str = "LongCat-2.5"
    longcat_enabled: bool = False
    # Context window for a local Ollama model. Ollama's OpenAI-compatible
    # endpoint ignores `num_ctx` and always allocates the model's full window
    # (qwen3:4b: 65,536 -> 12.56 GB resident); the native endpoint honours it
    # (8,192 -> 3.88 GB). Clipdesk's calls are 3-12k tokens, so the window is a
    # memory decision, not a capability one.
    ollama_num_ctx: int = 16384
    # Use Ollama's native /api/chat when the provider is a local endpoint.
    ollama_native: bool = True
    # Explicit inference execution mode (see app.execution). Empty = derive
    # from the provider. REMOTE_WORKER routes inference to a paired local device.
    execution_mode: str = ""
    # Used only when EXECUTION_MODE is empty, no authorized cloud provider is
    # fully configured and APP_ENV is not production. `docker-compose.yml` sets
    # it to REMOTE_WORKER so a plain `make up` selects the local-worker mode;
    # the code default stays empty so tests and bare processes are unchanged.
    # Production ignores it: production must state EXECUTION_MODE explicitly.
    execution_mode_default: str = ""
    # Model names for jobs sent to a paired local device. Empty = the device
    # chooses from its own installed models. These are local model names
    # (for example an Ollama tag); LLM_MODEL is the cloud provider's model id
    # and is never sent to a device unless LLM_BASE_URL is itself local.
    worker_text_model: str = ""
    worker_creative_model: str = ""
    # Adaptive routing (api/app/model_router.py). `automatic` uses the strongest
    # registered model that fits `model_available_gb`, else the balanced choice.
    model_profile: str = "automatic"
    model_available_gb: float = 36.0
    # Comma-separated Ollama tags the device already has resident; the router
    # prefers them so a batch does not pay a reload.
    worker_resident_models: str = ""
    # Queue namespace. Jobs are stamped with it and the research runner claims
    # only its own. Empty = derived from APP_ENV and a hash of the database
    # host and name (never from a credential). Two deployments that share one
    # database AND one APP_ENV must set distinct values explicitly.
    deployment_id: str = ""
    remote_worker_wait_seconds: int = 600
    # How often a waiting model call checks its job. One autocommit read per
    # poll (~0.3 s against the managed database); at 3 s a finished answer sat
    # unread for 1.5 s on average, on every call of the run's critical path.
    remote_worker_poll_seconds: float = 1.0
    # Device credential lifetime. Short enough to limit exposure, long enough
    # that a machine does not re-pair daily; the client stores it in the OS
    # keychain rather than in a shell history or process argument.
    worker_token_days: int = 30
    # Long structured research generations can take minutes on a local model;
    # 60 s silently failed them. Still bounded.
    llm_timeout: int = 300

    # --- Voice-over ------------------------------------------------------
    # Piper is MIT (rhasspy/piper). The voice model is downloaded separately.
    tts_command: str = "piper"
    tts_voice: str = "en_US-amy-medium"
    tts_model_dir: str = "/data/voices"

    # --- Uploads ---------------------------------------------------------
    upload_tmp_dir: str = "/tmp/clipdesk-uploads"
    # Static, isolated previews of prepared invention demos (Mission 014). The
    # files are served with a strict CSP and generated code never runs here.
    invention_sandbox_dir: str = "/tmp/clipdesk-inventions"
    # Days to keep a raw recording after its clips were made.
    recording_retention_days: int = 7

    # --- SSD import -------------------------------------------------------
    # A host bridge (local/ssd_bridge.py) sees /Volumes; the container cannot.
    ssd_bridge_url: str = "http://host.docker.internal:8799"
    ssd_bridge_token: str = ""
    ssd_inbox_dir: str = "/ssd-inbox"
    ssd_mount_dir: str = "/Volumes"

    # --- OBS live view ----------------------------------------------------
    # OBS WebSocket 5.x. In the container the host is host.docker.internal.
    obs_ws_url: str = "ws://host.docker.internal:4455"
    obs_ws_password: str = ""
    obs_snapshot_width: int = 640

    # --- Local engine bridge -----------------------------------------------
    # Host-side bridge (local/mlx_bridge.py) for MLX transcription and the
    # Ollama model manager. Empty = no local engine.
    model_bridge_url: str = "http://host.docker.internal:8798"
    mlx_whisper_url: str = ""
    mlx_whisper_model: str = "mlx-community/whisper-large-v3-mlx"
    vision_model: str = "qwen2.5vl:7b"

    # --- Research brain ---------------------------------------------------
    # All optional: with no keys the brain runs on the recorded sample feed and
    # marks its output as a fallback. Never a secret in a log or response.
    # Strict keyless mode: `keys.resolve` returns nothing for every integration,
    # so a credential cannot be inherited from the process environment or
    # silently restored from a dotenv file. Off by default.
    keyless_mode: bool = False
    rawg_api_key: str = ""
    youtube_api_key: str = ""
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_username: str = ""
    reddit_password: str = ""
    reddit_user_agent: str = "clipdesk-research/0.1"
    brave_api_key: str = ""
    socialcrawl_api_key: str = ""
    # Paid web research providers (env TAVILY_API_KEY, EXA_API_KEY,
    # FIRECRAWL_API_KEY). Budgets are sized to stay inside each provider's
    # free tier: a per-run cap on calls and a per-day cap on billed units,
    # ledgered in provider_usage.units. A cap of 0 turns the provider off.
    tavily_api_key: str = ""
    exa_api_key: str = ""
    firecrawl_api_key: str = ""
    tavily_per_run: int = 2
    exa_per_run: int = 2
    firecrawl_per_run: int = 2
    tavily_daily_credits: int = 30
    exa_daily_requests: int = 20
    firecrawl_daily_credits: int = 10
    # Optional private SearXNG (api/app/searxng.py, deploy/searxng/). Empty URL
    # = off; keyless lanes still run. The URL must resolve to a private
    # address: public instances are refused. SEARXNG_TOKEN is the internal
    # gateway's bearer token (environment only). SEARXNG_ENGINES overrides the
    # approved engine list (comma-separated); empty = searxng.DEFAULT_ENGINES.
    searxng_url: str = ""
    searxng_token: str = ""
    searxng_engines: str = ""
    searxng_timeout: float = 8.0
    searxng_cache_seconds: int = 900
    # The research gateway (api/app/research_gateway.py) never calls a paid
    # provider unless the request opts in AND this is true. Default off.
    research_gateway_allow_paid: bool = False
    # Development fixtures (``llm_recorded.json``, ``research_sample.json`` and
    # the saved games list) are test-only. A distributed build never sets this,
    # so a public install cannot replay a canned AI reply or present a synthetic
    # source list as live research. Development stacks and the test suite set it
    # explicitly; see scripts/dev_stack.sh and the Makefile TEST_ENV.
    allow_sample_fixtures: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "CLIPDESK_ALLOW_SAMPLE_FIXTURES", "ALLOW_SAMPLE_FIXTURES"))
    research_enabled: bool = True
    research_hour: int = 5
    research_timezone: str = "UTC"
    # Bounded context: more evidence does not reliably mean better ideas, and
    # every extra record costs latency and memory.
    research_evidence_limit: int = 14
    script_limit: int = 5
    # Editorial score (0–100) a qualified concept must clear before the Brain
    # auto-writes its script. Brief default 85; drop only with human calibration.
    development_score_threshold: int = 85
    # Once this many ready scripts sit unreviewed, stop enqueueing new research.
    unreviewed_script_slate: int = 3
    # Retrieval is bounded twice: one request may not hang forever, and the whole
    # source sweep may not hold the brief hostage. Sources that miss the second
    # bound are reported as failures while the healthy ones are kept.
    retrieval_request_timeout: int = 10
    retrieval_deadline: int = 25
    retrieval_workers: int = 6
    # Hard per-mode active-execution ceilings. They cover model loading,
    # retrieval, generation, validation and persistence, and are never extended
    # by a retry. Parked time waiting for a worker is counted separately.
    # shortcut: deep is a single ceiling, not per-request 5/10/15 selection;
    # upgrade when the run API accepts an explicit budget.
    # Measured 2026-12-03 on the owner's Mac (qwen3.8:27b-mlx ideas, qwen2.5-coder
    # 14B scripts, device kept awake): first qualified idea at ~3.4 min, first
    # complete script (943 words) at 8.5 min end to end. At 300 s every run ended
    # with 0 ideas and 0 scripts, so the 5-minute target is reported as missed
    # (see docs/research-engine-2026-12-03.md) instead of being enforced into
    # empty runs. Daily default is 900 s (15 min) so five-to-six scripts can finish
    # under healthy conditions; continue_scripts still covers overruns. Time
    # queued behind other work is credited back (capped).
    run_budget_seconds: int = 900
    # Quick mode: one bounded retrieval sweep plus ONE develop call. Measured
    # 2026-12-05: the ideate stage alone took 134-172 s on the local model and
    # retrieval 3-22 s, so 90 s could never fit a single idea — 9 of 13 topics in
    # a real batch died as `budget_exhausted` at the ideate checkpoint having
    # stored no ideas. 240 s is the measured floor.
    # One develop call averaged 253 s (289 s worst) across 29 real calls on
    # 2026-12-05; 240 s stopped every quick run inside that call.
    quick_run_budget_seconds: int = 420
    deep_run_budget_seconds: int = 1500
    # How far past a run's budget an ideation call that is already generating
    # may run, so its reply is stored instead of discarded.
    ideation_grace_seconds: int = 240
    # Model for Quick ideas. Empty = the creative model. A small model is
    # enough here: qwen3:4b wrote 3 valid cited ideas in 6.1 s (2026-12-05).
    quick_model: str = ""
    # Do not start a full script unless this much of the run budget remains: a
    # script that cannot finish is marked incomplete, not started and abandoned.
    # Outline + two narration parts measured ~2-2.5 min on the 14B model.
    min_script_budget_seconds: int = 150
    # Nothing waits forever: a run parked for a computer longer than this (from
    # its creation) is stopped with its partial results and a Resume action.
    research_wait_limit_seconds: int = 900
    # --- Execution scheduling (api/app/scheduler.py, docs/execution-scheduling-2026-12-03.md)
    # API-side research slots per deployment (retrieval, metadata, validation:
    # LIGHTWEIGHT work). Device model calls do not hold these slots while the
    # device is absent or busy: the run parks and frees its slot. Env
    # RESEARCH_CONCURRENCY still overrides (bounded 1..8).
    research_concurrency: int = 4
    # Channel audits get their own pool so a burst of new channels cannot
    # queue ahead of research (D1: 150 audits ahead of one run).
    audit_concurrency: int = 1
    # A run whose model call no device has picked up for this long parks at
    # its checkpoint (releasing its slot) when no device is online or another
    # run is waiting for a slot. 0 disables early parking.
    research_park_after_seconds: float = 15.0
    # Backpressure: an account may not stack more than this many queued/running
    # inference jobs. Beyond it a new call parks the run instead of adding to an
    # already-impossible queue.
    max_pending_inference_per_user: int = 20

    # After this many consecutive failures a provider is skipped for the rest of
    # the sweep instead of repeating an identical request into a rate limiter.
    retrieval_circuit_threshold: int = 2
    # Empty = use the configured default model for that stage. `creative_model`
    # is separate because creative concept generation measured materially better
    # on a larger model than on the coding-specialist default (see
    # docs/m3-m4-super-sprint-report.md); it is a routing choice, not a quality
    # claim.
    script_model: str = ""
    creative_model: str = ""
    # Angles are a diversity pass on an already-specific concept; the fast model
    # is enough and keeps the brief moving. Empty = the configured default.
    angle_model: str = ""
    # The deterministic creative critic always runs. This optional model pass
    # adds a second opinion but costs another large-model call; off by default.
    creative_critique: bool = False
    # Mirrors intelligence.TARGET_CANDIDATES (1 winner). The schema cap lives
    # there: raising this field does not widen one reply. A second concept is
    # only the bounded improvement pass (intelligence.developed_limit).
    ideation_candidates: int = 1
    # Competing angles from the model after the scripts (~25 s per concept on
    # the 14B, measured 2026-12-03). Off: research runs attach deterministic
    # angles; generate_angles stays available for an explicit request.
    research_model_angles: bool = False
    verify_model: str = ""
    claim_llm_verification: bool = False
    script_compact: bool = False
    warm_model: bool = False
    # Ask the paired device to load the ideation model while retrieval runs
    # (it paid 6.9-10 s of model load in front of the first idea, measured
    # 2026-12-03). One tiny job per run; off = load on first use.
    prewarm_models: bool = True
    # Where a script's validated facts come from. "verbatim_first": sentences
    # quoted verbatim from the cited official/authoritative/news evidence,
    # validated like any fact; the model extraction call (~44 s on the 14B)
    # runs only when the evidence yields too few. "model": always the call.
    script_plan_mode: str = "verbatim_first"
    # One heavyweight call writes the outline and every beat's narration together
    # (3-4 calls -> 1). A reply that is short or malformed falls back to the
    # chunked path, so this can save calls, never completeness.
    script_single_pass: bool = True
    # Outline and narration share one system prompt and one leading context
    # block so the device's prompt cache could serve the narration calls.
    # Off: measured 2026-12-03 on the 14B it saved no prompt time (4.56 s vs
    # 4.78 s; the longer prompt cost what the cache saved) and the same beats
    # came back with 525 spoken words instead of 795
    # (docs/model-benchmark-2026-12-03.md). Kept for a re-test.
    script_shared_prefix: bool = False

    # --- Creator channel OAuth -------------------------------------------
    # Read-only YouTube connection. Without these the connect endpoint reports
    # an honest "not configured" state; it never fakes authorization.
    youtube_oauth_client_id: str = ""
    youtube_oauth_client_secret: str = ""
    youtube_oauth_redirect_uri: str = ""

    # --- Relay -----------------------------------------------------------
    # Optional shared secret for relay hooks; the stream key is always checked.
    relay_hook_secret: str = ""
    # MediaMTX control API. Containers use the service name; the native host
    # stack overrides it to the published port.
    relay_control_url: str = "http://relay:9997"
    # The RTMP ingest endpoint handed to creators. Compose maps the host port
    # from RELAY_RTMP_PORT; it must match what the relay actually publishes, or
    # ffmpeg cannot reach it (measured locally: a second relay could not bind
    # 1935 because the production relay already held it).
    relay_rtmp_host: str = "localhost"
    relay_rtmp_port: int = 1935
    # Per-installation credential sent to the control API. Empty = control is
    # disabled (fail closed) rather than open on loopback alone.
    relay_control_token: str = ""
    # Where the relay writes recorded stream segments. Containers use the
    # in-container path; the native host stack points at the bind-mounted copy.
    relay_recordings_dir: str = "/recordings"

    @property
    def direct_url(self) -> str:
        return self.database_url_direct or self.database_url

    @property
    def database_host(self) -> str:
        from urllib.parse import urlparse

        try:
            return (urlparse(self.direct_url).hostname or "").lower()
        except ValueError:
            return ""

    @property
    def database_name(self) -> str:
        from urllib.parse import urlparse

        try:
            return (urlparse(self.direct_url).path or "").lstrip("/")
        except ValueError:
            return ""

    @property
    def database_kind(self) -> str:
        """`local` for the compose/loopback Postgres, otherwise `managed`."""
        return "local" if self.database_host in LOCAL_DB_HOSTS else "managed"

    @property
    def resolved_deployment_id(self) -> str:
        explicit = (self.deployment_id or "").strip()
        if explicit:
            return explicit[:64]
        import hashlib

        # Host and database name only: user, password and query string (which
        # can carry tokens) never enter the hash.
        raw = f"{self.database_host}/{self.database_name}".encode()
        digest = hashlib.sha256(raw).hexdigest()[:8]
        return f"{(self.app_env or 'development').lower()}-{digest}"

    @property
    def local_onboarding_open(self) -> bool:
        """Whether this install may create its own first account locally.

        Only the Tauri desktop app (which sets CLIPDESK_DISTRIBUTION=desktop) may
        open signup, and the route additionally requires the installation to have
        no users yet. Hosted Clipdesk never opens signup here: an administrator
        still decides that, by turning off `invite_required`.
        """
        return (self.distribution or "hosted").strip().lower() == "desktop"

    @property
    def llm_is_local(self) -> bool:
        """True when LLM_BASE_URL points at this machine (Ollama and similar)."""
        return is_local_base_url(self.llm_base_url)

    @property
    def cookies_secure(self) -> bool:
        return self.cookie_secure or self.app_env == "production"

    @property
    def ai_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)

    @property
    def namespace_is_safe(self) -> bool:
        """A non-production runtime must never join a production job namespace.

        Measured 2026-12-06: the repository `.env` carried
        ``DEPLOYMENT_ID=production-6d20f83f`` with ``APP_ENV=development``, so
        every process reading it — including a stale worktree's API — resolved
        the same id and claimed another stack's jobs. The id is the namespace,
        so the check is on the id, not on the database.
        """
        explicit = (self.deployment_id or "").strip()
        return not (explicit.startswith(PRODUCTION_NAMESPACE_PREFIX)
                    and self.app_env != "production")

    def assert_namespace_safe(self) -> None:
        """Refuse to start, or to own jobs, in a foreign production namespace."""
        if self.namespace_is_safe:
            return
        raise RuntimeError(
            f"DEPLOYMENT_ID={self.deployment_id.strip()!r} is a production job "
            f"namespace but APP_ENV={self.app_env!r} is not production: this "
            "runtime would claim and execute another deployment's research "
            "jobs. Remove the id from local configuration (scripts/dev_stack.sh "
            "sets a per-stack id) or set APP_ENV=production."
        )

    def assert_safe_for_production(self) -> None:
        """Fail fast on configuration that would silently weaken production."""
        if self.app_env != "production":
            return
        insecure = {"", "change-me", "dev", "secret", "clipdesk"}
        if self.session_secret.lower() in insecure:
            raise RuntimeError(
                "SESSION_SECRET is unset or still the development default; "
                "set a long random value before running in production"
            )
        if self.dev_auth_enabled:
            raise RuntimeError("DEV_AUTH_ENABLED must never be set in production")


# A deployment id with this prefix names a production queue. Kept next to the
# settings it guards so the rule is visible where the id is resolved.
PRODUCTION_NAMESPACE_PREFIX = "production-"

settings = Settings()
