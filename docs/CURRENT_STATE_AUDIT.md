# Current state audit

Date: 2026-11-26. Branch: `main` (clean tree at `78b0419`).
Method: read the API, worker, web, contracts, migrations and docs; ran the unit
suite locally; inspected `.env` key presence. No Docker daemon on this machine,
so no acceptance/DB/browser run was executed this session.

## Baseline measurements (this machine)

| Measurement | Value | How |
| --- | --- | --- |
| Unit suite | **145 passed, 1 skipped** | `.venv/bin/python -m pytest tests/unit -q` (73 s) |
| Type check / lint | not configured | no `mypy`/`ruff`/`eslint` script in the Makefile |
| Production build | not run | needs Node build + Docker images |
| Acceptance suite | not run | `docker compose` unavailable here |
| ffmpeg | present (`/opt/homebrew/bin/ffmpeg`) | `command -v` |
| Ollama | present | `command -v` |
| Docker daemon | **not running** | `docker info` failed |
| Uncommitted owner work | none | `git status --short` empty |

The older `docs/audit.md` (2026-11-24) is superseded: it lists W1 (the research
brain cannot read its own YouTube key) as open, but `api/app/research.py`
already fetches sources whenever a source key exists, independent of
`LLM_PROVIDER`, and `tests/unit/test_research.py` covers it.

## What is genuinely working

- Accounts, sessions (hashed), CSRF, roles, invites, lockout, reset.
- Managed PostgreSQL with numbered migrations applied at startup (`api/app/db.py`).
- Research brain: YouTube + Reddit + gaming-news RSS → sourced mission cards;
  an idea without a cited source is dropped; sample-feed and AI-provider
  fallbacks are reported separately (`research_runs.source_fallback`,
  `ai_fallback`).
- Daily DB-gated scheduler (`daily_research`), timezone/hour configurable.
- Clip pipeline (`worker/clip/pipeline.py`): scan → regions → detect → signals →
  score → cut → render, with stage checkpoints, resume, one-project lane lease,
  one-model-at-a-time discipline, transcript-first rubric scoring and head-to-head
  rerank.
- Platform presets (`shared/platforms.py`) carried on project/run/clip.
- SSD import via host bridge, OBS live view, MLX Whisper bridge, model manager.
- Desktop Tauri shell builds a `.dmg`.
- Full web app (36 routes), light/dark, phone/desktop, work-kit component system.

## Ranked gaps against the product mandate

1. **No versioned platform-rule knowledge system.** `shared/platforms.py` is a
   static preset table; there are no `platform_rules` / rule versions, no
   evidence metadata, no per-idea `rules_applied`. → spec in
   `docs/PLATFORM_RULES.md`, engine still to build.
2. **No general creator/channel intelligence.** Research is scoped to games;
   there is no multi-niche trend discovery, creator profile, channel URL
   resolution or YouTube OAuth. `/me` returns `channels: []`.
3. **Trend qualification is absent.** Source counts are stored
   (`research_runs.source_counts`) but there are no comparable observations,
   lifecycle labels or momentum math. Added this cycle as
   `shared/editorial.py::classify_lifecycle`.
4. **Editorial Opportunity Score did not exist.** Now added
   (`shared/editorial.py::score_opportunity`) and attached to sourced mission
   cards; the UI does not display it yet.
5. **No durable job system beyond pipeline runs.** Pipeline jobs are real
   (`pipeline_runs`, lane lease); research runs are in-process threads
   (`start_research`) and do not survive an API restart.
6. **No continuous research pipeline** (dedup, clustering, counterarguments,
   fact checking) — only fetch → write → store.
7. **Distribution**: macOS `.dmg` builds unsigned; Windows installer documented
   only; landing page download slots unfilled.
8. **Human certification pending**: clip virality verdict, visual verdict,
   live AI credit, live research keys beyond YouTube.

## Mock data policy status

The only mock layer is `web/lib/mock.ts`, enabled solely by
`NEXT_PUBLIC_API_MOCK=1` for screenshots; `tests/unit/test_no_mock.py` fails if
app code imports it. No production route serves fabricated data. Non-AI
fallbacks exist (e.g. `/ai/clip-review` scores `60 if words else 30`) and are
labelled `fallback: true`; they are candidates for removal under the no-mock
policy and are tracked in `docs/HUMAN_BLOCKERS.md`.

## Evidence caveats

- Numbers above were measured here; anything quoted from `PROGRESS.md` or
  `README.md` is prior-session evidence, not re-measured this session.
- Live provider certification requires the owner credentials in
  `docs/HUMAN_BLOCKERS.md`.
