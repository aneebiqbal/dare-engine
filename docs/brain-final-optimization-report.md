# Brain final optimization — measured report

Date: 2026-12-05. Scope: mandate §1–§8. This file records only what was
executed and observed on this machine; anything not run is marked as such.

## Environment at start

| Fact | Value |
| --- | --- |
| Ollama models installed | `qwen3.6:35b-mlx`, `qwen3:4b`, `qwen2.5vl:7b`, `qwen3.8:27b-mlx`, `kimi-k2.6:cloud`, `qwen2.5-coder-16k:latest`, `qwen2.5-coder:14b` |
| Registry | `shared/model_registry.json`, 4 profiles, 10 models |
| Main dev API | `127.0.0.1:8012`, `EXECUTION_MODE=LOCAL_DIRECT`, routing profile `automatic`, measured free 5.8 GB, resident `qwen3:4b` |
| Golden Time | mode `balanced`; blockers: 5.8 GB free < 6.0 GB needed, swap 32 GB > 24 GB limit |
| Concurrent work | another agent was editing `api/app/creative.py`, `api/app/qualification.py`, `tests/unit/test_creative_quality.py`, `BUILD_STATE.md` while this pass ran |

The machine is under real memory pressure, so every live generation below used
the resident `qwen3:4b`; no second large model was loaded.

## §3 Model usage — router decisions (deterministic, no inference)

`api/app/model_router.select_for_kind` with `available_gb=36`:

| profile | creative / script / research | reasoning | fast |
| --- | --- | --- | --- |
| fast | `qwen3.8:27b-mlx` | `qwen3.8:27b-mlx` | `qwen3:4b` |
| balanced | `qwen3.8:27b-mlx` | `qwen3.8:27b-mlx` | `qwen3.8:27b-mlx` |
| quality | `qwen3.6:35b-mlx` | `qwen3.6:35b-mlx` | `qwen3.6:35b-mlx` |
| automatic | `qwen3.6:35b-mlx` | `qwen3.6:35b-mlx` | `qwen3.6:35b-mlx` |

With the real constraint (`available_gb=3.9`, resident `qwen3:4b`) every
profile selects `qwen3:4b`, so the router refuses to load a model the machine
cannot hold. Explicit stage models still win, as intended.

Not changed: the registry and router were already adaptive. No hardcoded model
was found in the pipeline; the only hardcode is the offline certification
script's default, which is a transport choice and is overridable with
`--model`.

## §4 Research reliability — defects found and fixed

1. **`scripts/certify_research_offline.py` could not reach ideation.**
   `intelligence.generate_with_user` now passes `max_tokens=` and `think=`
   to `run_ai`; the harness's `ollama_run_ai` accepted neither and raised
   `TypeError: ollama_run_ai() got an unexpected keyword argument
   'max_tokens'` after retrieval had already succeeded. Fixed by accepting
   `max_tokens`/`think` (mapped to Ollama `num_predict`/`think`) and `**kwargs`
   so a future pipeline option cannot break the harness again. Root cause fixed
   once in the harness, not per call site.

2. **Paid providers were attempted during a run meant to be credential-free.**
   `certify_research_offline.py` reads `.env`, which contains live
   `TAVILY_API_KEY`/`EXA_API_KEY`/`FIRECRAWL_API_KEY`. The rerun clears those
   (and `SOCIALCRAWL_API_KEY`, `BRAVE_API_KEY`, `YOUTUBE_API_KEY`) and sets
   `RESEARCH_GATEWAY_ALLOW_PAID=false`, so the certification is genuinely
   credential-free rather than merely configured off.

3. **Offline mode blocked for 300 seconds per database write.** With the pool
   unreachable, `persist_creative`'s writes each waited on a psycopg-pool
   reconnect ("reconnection attempt in 'pool-1' failed after 300.0 sec"), so
   the run that had already generated twice never reached its report. The
   harness now stubs the three DB entry points (`session`, `read`,
   `write_one`) when it installs its substitutes; offline mode has no DB by
   design, so no call can stall on one.

4. **Evidence is persisted progressively.** The first (pre-fix) run still
   wrote `/tmp/cert-evidence-211019.json` (real live retrieval: 7 records,
   5 authoritative / 2 news, 2 demand signals, 7 clusters) before failing at
   ideation. The rerun reused that cache instead of spending retrieval again —
   evidence reuse, as required.

Live retrieval outcome (credential-free rerun uses the same cached records):

| Source | Requested | Kept | Notes |
| --- | --- | --- | --- |
| rss | 19 | 7 | 15 ok, 4 timeout (guardian) |
| youtube | 1 | 0 | key cleared in the credential-free rerun |
| github_issues | 1 | 0 | keyless, rate limited |
| gdelt | 1 | 0 | TLS handshake timeout |
| stackexchange | 1 | 0 | HTTP 400 rate limit |
| tavily / exa | 1 / 1 | 0 | no credentials in the credential-free run |

Failures are recorded, not hidden; no source was silently replaced.

## §1 Creative quality — old generations fail the standard

A blind ballot was prepared from two real stored slates on the same topic
(`benchmarks/opportunity_eval/m1_vs_m2.json`), with variant labels removed for
the reviewer:

- `docs/benchmarks/blind/python-m1-vs-m2/live.json`
- `docs/benchmarks/blind/python-m1-vs-m2/fallback.json`
- `docs/benchmarks/blind/python-m1-vs-m2/ballot.json` (mapping)
- `docs/benchmarks/blind/python-m1-vs-m2/ballot-review.json` (no labels)

Deterministic heuristic scores (labelled heuristics, **not** human judgements —
no votes were fabricated):

| slate | idea | curiosity | reach | defects |
| --- | --- | --- | --- | --- |
| live | Real-World Python Projects for Beginners | 0/4 | 2/4 | GENERIC_TOPIC, WEAK_VIEWER_PROMISE, NO_DEMONSTRABLE_PAYOFF, NO_DIFFERENTIATION |
| live | Python Interview Preparation: Essential Questions and Tips | 0/4 | 0/4 | WEAK_VIEWER_PROMISE, NO_DEMONSTRABLE_PAYOFF, NO_DIFFERENTIATION |
| fallback | Real-World Python Project: Building a Simple Web Application | 1/4 | 1/4 | + CLICKBAIT_MISMATCH |
| fallback | Python Interview Questions and Tips for Beginners | 0/4 | 0/4 | GENERIC_TOPIC, WEAK_VIEWER_PROMISE, NO_DEMONSTRABLE_PAYOFF, NO_DIFFERENTIATION |

This is direct evidence for §2: the earlier generations are generic tutorials
with no demonstrable payoff. A human tally is still required before any claim
of improvement; the ballot is ready.

## §4 Credential-free certification — result

`certify_research_offline.py --mode standard --model qwen3:4b`, cached live
evidence, every commercial key cleared, `RESEARCH_GATEWAY_ALLOW_PAID=false`.

| Measurement | Result |
| --- | --- |
| Generation calls | 3 rounds × ~35–39 s (was 413.6 s before the thinking/context fix) |
| Completion tokens | 990 / 1,114 / 1,115 per round (was 10,289) |
| Candidates generated | 12 |
| Qualified with complete scripts | **0** (exit 1, below the three required) |
| Rejections | 8 generic, 4 gate; all remaining candidates were `near_duplicate` and failed `empty_humor` / `EVIDENCE_MISMATCH` |

Honest reading: the pipeline ran faster and schema-valid, but this interest was
certified against the harness's fixed finance persona and cached economics RSS,
so the evidence did not support the AI-probe premise and the gate correctly
refused. The gates were not weakened to manufacture a pass. Two real defects
were found on the way (the `max_tokens`/`think` TypeError and the 300-second DB
reconnect stall), both fixed at the root.

## §4 Creative generation — measured inefficiency

The retry loop spent three rounds because each retry re-proposed the same title
(`Why does your AI probe change when you ask a different question?`) and the
prompt grew with rejected titles. With thinking off, each round is now ~35 s
instead of ~414 s, so the same recovery costs ~2 minutes instead of ~21. Further
reduction (stronger de-duplication steering, one diverse sample instead of
repeated retries) belongs to the creative-quality owner and is not changed here.

## §4 13-topic research batch — executed

`POST /me/channels/43a04524…/research/batch {"all": true, "mode": "quick"}` on
the local `LOCAL_DIRECT` API. **13/13 topics queued as independent durable runs;
all 13 reached a terminal state** (none stalled):

| Outcome | Count | Evidence stored | Briefs |
| --- | --- | --- | --- |
| `partially_completed` | 9 | 1–28 records each | 4 |
| `failed` (no evidence came back) | 4 | 0 | 0 |

Total active execution 316 s; per-run wall 5.3–78.1 s; queues serialized behind a
single Ollama slot (`queued_seconds` up to 61 s).

**Every failure has its real reason recorded**, not a generic error: GDELT TLS
handshake timeout, Stack Exchange HTTP 429, YouTube HTTP 429, Tavily key
rejected (401), Exa daily budget exhausted, Guardian RSS timeouts, GitHub
issues no answer. No source was silently replaced.

**Empty-idea investigation (P1).** All 13 runs stored evidence but saved 0
ideas. `ai_usage` shows why: every `topic_candidates` call returned
`fallback=t` with `LLM unreachable: [Errno 61] Connection refused`, while
`counters.stage_seconds.ideate = 0.02`. Inference was unavailable/contended
during the batch, not the creative gates. A direct probe afterwards showed a
live generation holding the single Ollama slot (~22–35 tok/s); a small request
queued behind it and hit the 60 s client timeout. The batch therefore proves
the durable queue, per-topic persistence and honest failure reporting, but its
idea counts are **not** a creative-quality result and are not presented as one.
Re-running the affected topics must wait for the shared inference slot; quality
gates were not weakened to raise completion. Artifacts:
`docs/benchmarks/13-topic-batch/start.json`, `…/report.json`.

**Retry (same day).** Re-running the best-evidenced topic (`more: true`, quick)
reached `ideate` with 28 stored records and then sat there until its execution
budget was spent (`budget_exhausted`, active 175.5 s, 0 ideas). The single
Ollama slot was held by another generation, so an admitted run can still stall
past its own budget. That is a scheduling gap (admission does not check whether
the inference slot is free), recorded rather than papered over.

## §3 Inference — measured diagnosis (P0)

| Setting | VRAM allocated | Output tokens | Wall | TTFT |
| --- | --- | --- | --- | --- |
| `qwen3:4b`, default 65,536 ctx, thinking on (old harness) | **12.56 GB** | 10,289 | **413.6 s** | — |
| `qwen3:4b`, `num_ctx=16384`, thinking off + schema format | **5.06 GB** | 990–1,115 | **35.1–39.2 s** | 1.7–5.8 s |

Two causes, both confirmed on this machine:

1. **Thinking was left on.** `certify_research_offline.py` ignored the pipeline's
   `think=False`; Ollama's own default is `think=true`, so every call paid for
   hidden reasoning tokens. A compact identical workload measured 600 tokens /
   14.1 s with thinking on vs **159 tokens / 3.7 s** with thinking off and the
   schema as a structured `format` (`done_reason=stop`, not `length`).
2. **The full 65k context was allocated for ~3k-token prompts.** At
   `num_ctx=16384` the resident footprint drops from 12.56 GB to **5.06 GB**
   (7.5 GB freed) with the same throughput (~30–46 tok/s).

The harness now mirrors `local/worker_client.py`'s measured defaults
(`CLIPDESK_OLLAMA_THINK=false`, `CLIPDESK_OLLAMA_NUM_CTX`,
`CLIPDESK_OLLAMA_KEEP_ALIVE`) on the native `/api/chat` route, which also
reports `prompt_eval_duration`/`eval_duration`/`load_duration`, so time to
first token is measured rather than guessed.

No other Clipdesk-owned model was resident, so there was nothing inactive to
unload; no unrelated process was touched and swap was never force-cleared.

## §8 Verification baseline

| Gate | Result |
| --- | --- |
| Brain/research subset (`test_intelligence`, `test_model_router`, `test_research_batch_queue`, `test_creative_quality`, `test_creative_blind_eval`, `test_channel_research`) | **119 passed** |
| `tests/unit` collection | **1,674 tests collected** |
| Full `tests/` collection after the collision repair | **1,852 tests collected, 0 errors** (was 1,798 collected with 4 import collisions) |

An earlier single failure (`test_the_hook_counts_as_the_question_not_only_the_premise`)
was a transient read of a file the concurrent agent was writing; their commit
`2fbc71f` contains the fix and the suite is green on re-run.

## §6 Keyless video-first research — solved, credential-free

**First run (the reported blocker).** `scripts/dev_keyless.py` with every
research/commercial key empty against the isolated `clipdesk_keyless`
database: planned `gdelt`/`github_issues`/`stackexchange`, **10 real records**,
0 videos. Artifact `docs/benchmarks/keyless-run-2026-12-05.json`.

**Root cause.** Not a missing connector: the keyless lane already exists
(`reference_channels` → `references._resolve` accepts a `UC…` id with no API →
`connectors.reference_feed_url` → `_persist_discovered`). That channel had
**zero reference channels** and an unresolved `@handle`, so the lane had nothing
to read.

**Fix and certification.** Four public `UC…` channels were added as reference
channels through the existing table (`certify_keyless_videos.py` resolves them
keylessly). The dedicated harness then planned
`gdelt, rss, references, github_issues, stackexchange`, stored **21 evidence
records**, wrote a brief, and discovered **11 real uploads** for the "AI editing"
topic — strict keyless mode on, `credentials resolving: none`. Artifact
`docs/benchmarks/keyless-video-run-2026-12-05.json`.

Fallback order used: reference upload feeds → reused recent evidence →
SearXNG approved engines (scholarly/code; no video) → paid providers only with a
key. No CAPTCHA, quota or terms bypass; no Invidious/Piped/yt-dlp.

## §7 UI

No UI change in this pass. The approved design system and landing page were
left untouched.
