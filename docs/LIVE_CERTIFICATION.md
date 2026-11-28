# Live certification

Measured on this machine, 2026-11-28. Reproduce with:

```sh
make certify-sources   # real HTTP connectors, no Docker
make certify-model     # local Ollama inference
make native-up          # native stack on the isolated clipdesk_test DB
```

## Cycle 3 — durable run end to end (local model)

Run `4b7862b1-10f5-4dfb-9306-cb91bd10afea`, topic "Artificial intelligence",
`qwen2.5-coder:14b` through the shared OpenAI-compatible client.

| Measurement | Value |
| --- | --- |
| Wall time | 1131 s |
| Permitted requests | 12 (YouTube 3, Hacker News 3, GDELT 3, RSS 3) |
| Evidence stored | 73 (YouTube 30, Hacker News 43; GDELT unavailable) |
| Clusters / candidates / scripts | 44 / 7 / 7 |
| Claim ledger | 1 SUPPORTED, 3 PARTIALLY_SUPPORTED, 3 CREATOR_VERIFICATION_REQUIRED, 21 UNSUPPORTED |

The 21 unsupported claims stayed visible and block approval; none was silently
dropped. A second, recorded-provider run verified checkpointed resume: after a
simulated crash, retrieval was reused and the request budget did not grow.

Local inference (`scripts/benchmark_local_model.py`, Ollama resident sampler):
`qwen2.5-coder:14b` cold 48.5 s, warm 59.4 s, 19.9 / 20.1 tok/s, JSON valid,
peak resident 15.2 GB while the live run competed for the GPU.

## Research sources (live)

Command: `PYTHONPATH=api:shared .venv/bin/python -m app.certify`
Exit code 1 — because one configured provider returned nothing. That is the
intended gate: an unavailable source fails certification rather than being
silently replaced.

| Provider | Records | Status | Seconds | Notes |
| --- | --- | --- | --- | --- |
| hackernews | 5 | ok | 0.69 | `search_by_date` + `numericFilters=created_at_i>…`; samples dated 2026-11-27 |
| rss (BBC Technology) | 3 | ok | 0.73 | Atom/RSS parsed; sample dated 2026-11-26 |
| youtube | 5 | ok | 1.20 | key accepted; correct `videoId`, `publishedAt`; window applied |
| gdelt | 0 | **unavailable** | 10.24 | rate-limit text, then TLS handshake timeout |

### GDELT detail

GDELT DOC 2.0 enforces at most one request per five seconds and answers a
plain-text warning when exceeded; later attempts from this network ended in
`_ssl.c:1064 handshake timed out`. The connector now waits `GDELT_MIN_INTERVAL`
(5.5 s) between calls and records `LAST_STATUS["gdelt"] = {ok: false, …}` instead
of inventing articles. This source remains **not live-certified** until a
successful response is captured.

### Defects found by live testing (fixed)

- Hacker News default relevance search returned months-old stories; fixed with
  `search_by_date` plus a `created_at_i` numeric filter and a defensive cutoff.
- GDELT had no throttling and treated a plain-text rate-limit page as empty;
  fixed with polite spacing and explicit unavailable status.

## Local inference (live)

Installed models (no download performed): `qwen2.5vl:7b`, `qwen3.8:27b-mlx`,
`kimi-k2.6:cloud`, `qwen2.5-coder-16k:latest`, `qwen2.5-coder:14b`.
Certified text model: `qwen2.5-coder:14b` (the only general text model present).

| Path | Cold | Warm | Tokens/s | JSON valid |
| --- | --- | --- | --- | --- |
| `/api/generate` with `format:"json"` | 9.1 s | 3.1 s | 28.4 | yes |
| Shared client (`response_format: json_object`) + schema | 14.5 s | 13.8 s | — | yes |

Finding: without JSON mode the same model produced invalid JSON; with
`response_format` it is schema-valid on both passes. Peak memory: **NOT
MEASURED**. Urdu reasoning/script quality: **NOT MEASURED** (needs Urdu fixtures).
Qwen3.5-9B / Qwen3-8B quantized are **not installed**; no large model was
downloaded during certification.

## Environment

- Docker: Colima context exists; daemon was stopped. Started during this cycle
  (`colima start --cpu 4 --memory 8`) — status after start not re-verified before
  this report. Native paths (`make certify-sources`, `make certify-model`) need no
  Docker and are the supported certification route here.
- ffmpeg 7.1.1 / ffprobe present. Python 3.14.6, Node v24.15.0.
- Ollama server started locally (`ollama serve`), API on 127.0.0.1:11434.

## Acceptance runs (measured)

Environment notes: Colima was started this cycle (`colima start`), so Docker
works. However the container **build** could not be completed here: Docker Hub
base images (`python:3.12-slim`, `node:22-alpine`) are not cached in the VM and
registry pulls time out (`failed to solve: DeadlineExceeded`). Host ports
8000/8010/5433 are occupied by an SSH tunnel and another Python service, so test
ports were moved to 18000/18001/13100/15432. Acceptance therefore ran through
the native stack (`make native-up` / `make native-accept`): throwaway Postgres in
Docker, API and worker on the host, web via `next start`.

| Run | Result | Notes |
| --- | --- | --- |
| Isolated Compose attempt (stale code/port collision) | 33 passed, 2 skipped, 36 failed, 23 errors | diagnosed: wrong server on 8010 |
| Native full suite, first complete pass | **52 passed, 2 skipped, 36 failed, 23 errors** (1 h 51 m) | recorded-provider path broken; media needs MLX |
| Targeted after fixes: games research + missions + captions | **11 passed** (12.7 s research) | citations validated against stored sources |
| Targeted: redesign/community/deletion/ship | 13 passed, 6 failed | remaining need web/playwright or storage |
| Targeted: sprint2 UI + m2 missions | **13 passed, 3 failed** (28 m 41 s) | `test_loading_skeleton[phone|desktop]`, `test_playwright_accepts_one_mission` |

Remaining failing tests at last run are named above; they are timing/flow or
storage-path cases, not the research/intelligence path. The full suite has not
been brought to green in this cycle.

## Not certified

Google OAuth, native analytics, posting, Reddit (no app credentials), TikTok /
Meta (approval-dependent), Google Trends (access), any DB-backed endpoint,
acceptance/browser suites, packaged desktop app.
