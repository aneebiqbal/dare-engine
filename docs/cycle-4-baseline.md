# Cycle 4 baseline audit

Date: 2026-11-28. Branch `no-root-deploy`. Cycle 3 commits verified present:
`c54dfa1`, `efcbbd6`, `878f5b0`, `adf62e4`. Working tree clean at audit start.

## Environment actually running

| Service | State | Evidence |
| --- | --- | --- |
| Docker / Colima | running | `docker ps` shows test db/web + dev stack |
| Isolated test DB | `clipdesk_test` on 15432, migrations 0001-0032 | `schema_migrations` |
| API | native uvicorn 18000, migrated to 0033 | `GET /healthz` ok |
| Worker | native uvicorn 18001 | `GET /healthz` ok |
| Web | `next start` on 3201 proxied to 18000 | `GET /signin` 200 |
| Ollama | 5 models installed | `ollama list` |
| Production Neon | **never used by tests** | all runs use 15432 |

## Regression baseline

- Full unit suite: **209 passed, 1 skipped in 71 s** (`pytest tests/unit -q`).
- Cycle 3 durable acceptance: 3 passed. Games research acceptance: 2 passed.
- One known acceptance failure: `tests/acceptance/test_studio.py::test_generate_renders_a_real_clip_with_the_grammar`
  calls `docker compose exec api cat /data/storage/...`, which targets the dev
  Docker project, not the native/test stack. Environmental, not a product
  regression; needs a stack-independent fix.

## Routes and navigation

OpenAPI contract: **163 paths**. Primary nav: Create, Today, Remote, Clips, Go
Live, Results, Settings, Admin, Topics, Platforms, Home. `/create` is the
creator-intelligence surface; `/admin/topics` remains the topic admin.

## Live workflow baseline (Cycle 3 run, inspected this cycle)

Run `4b7862b1-10f5-4dfb-9306-cb91bd10afea`, topic "Artificial intelligence",
`qwen2.5-coder:14b`:

| Measurement | Value |
| --- | --- |
| Duration | 1131 s |
| Requests / evidence | 12 / 73 (YouTube 30, Hacker News 43; GDELT unavailable) |
| Clusters / candidates / scripts | 44 / 7 / 7 |
| Claims | 1 supported, 3 partial, 3 creator-verification, **21 unsupported** |
| Editorial scores | 12.5-13.75, all WEAK, coverage 0.25 |
| Hooks | generic ("AI's impact on education.") |

### Why 21 claims were unsupported (root cause)

The cited evidence was real, but the sentence was not in it: the model wrote
broad general-knowledge statements and attached an arbitrary nearby citation
(e.g. "AI enables personalized learning..." cited a story about a school
district rollout). This is **generation-side hallucination with citation
placement**, not a validator bug. The validator correctly refused every one.

A secondary finding: `claims` were generated *after* the narration, so citation
was decoration. Cycle 4 introduces a claim-planning stage before writing.

## Performance baseline and first Cycle 4 measurement

`scripts/benchmark_local_model.py` (cold/warm JSON, Ollama resident sampler):

| Model | Cold | Warm | tok/s | JSON | Peak resident |
| --- | --- | --- | --- | --- | --- |
| qwen2.5-coder:14b | 48.5 s | 59.4 s | 19.9/20.1 | yes | 15.2 GB |
| qwen2.5-coder-16k:latest | **9.9 s** | **3.5 s** | 28.0 | yes | 11.9 GB |
| qwen3.8:27b-mlx | 14.6 s | 4.7 s | 34.2/35.0 | **no** | 22.0 GB |

First Cycle 4 run (topic "Open source software", evidence limit 14, script limit
3, script model 16k): retrieval 15 requests / 68 evidence / 31 clusters; the
first ideation call took **382 s and 1750 completion tokens** because the new
ratings block made the 14b model over-produce. Fix: route ideation to the fast
model, cap candidates at 5 and rationale length at 120.

## Findings by priority

**P0**
1. Claim generation is not evidence-plan-bound; 21/33 claims unsupported.
2. Research wall time dominated by model latency; one bad ideation call cost
   6.4 minutes.
3. React hydration error #418 in the served web app (console error on every
   page load). Needs a root cause before UI certification is meaningful.

**P1**
4. 44 clusters -> 7 ideas: ranking uses almost no corroboration/authority signal;
   editorial coverage 0.25 because subjective dimensions were never rated.
5. Hooks and titles generic; no hook quality gate beyond length.
6. Production lifecycle is only `status=approved`; no persisted queue states,
   checklist, notes or platform drafts.
7. `/create` mixes opportunities from other topics while researching a selected
   topic.

**P2**
8. Source registry expanded in Cycle 3 but GDELT still unavailable; no GitHub /
   Steam / esports / product-launch connectors.
9. No multi-niche certification with contrasting creator profiles.
10. Studio acceptance test depends on the dev Docker project.

**P3**
11. Urdu/English transcription benchmark harness absent (owner fixtures absent).
12. SSD certification is filesystem-level only (no external drive).

## Database / job integrity audit

- `jobs`: 3 done, 0 running at audit time; no orphaned leases.
- `provider_usage` ledger counts requests and YouTube units; matches run
  counters (11-15 requests/day).
- `research_runs`: checkpoints and counters present; interrupted runs are
  marked honestly.
- No duplicate idea fingerprints; unique index holds.
