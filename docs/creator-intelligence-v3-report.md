# Creator Intelligence Engine V3 — report

Status: **PARTIAL, HONEST** · Branch `product-reset-sprint` · starting HEAD
`838ffe6`, final HEAD at report time `186d218` (two commits landed from
elsewhere during this session — `15b8602` Channel Intelligence Studio V2
foundation, `186d218` a production-build/`/channels` fix — neither made by
this work; noted so the diff below isn't misread as mine).

This implements the distilled build prompt (`docs/creator-intelligence-v3-build-prompt.md`)
against the real codebase. It is not the full 240-hour, eight-workstream
mandate — see §7 for what was deliberately left out and why, rather than
shipped half-tested.

Classification key, used per item below: `IMPLEMENTED` (code exists),
`UNIT_TESTED` (passes real unit tests, no live DB), `INTEGRATION_TESTED`
(ran against a real database), `LIVE_VERIFIED` (ran against the owner's
actual Neon + Ollama worker), `BLOCKED` (not done, with the reason).
**Nothing below is marked `LIVE_VERIFIED`** — that needs the owner's own
Mac and Neon connection, which this environment does not have.

---

## 1. Channel stability (carried over from the prior session, re-verified)

The dashboard's channel list was a one-time snapshot, only counter-patched
afterward, never revalidated — a channel deleted/disconnected/merged
elsewhere kept a stale card whose link 404'd. Fixed by wiring
`dashboard.invalidate(user_id)` into every `api/app/creators.py` write path
(it was documented as required, never called) and a 45s periodic full
resync in `web/components/dashboard.tsx`. `IMPLEMENTED` / `UNIT_TESTED`
(full unit suite, 62 dashboard tests).

## 2. Human control — pause, resume, retry, live instructions

| Control | What it does | Status |
| --- | --- | --- |
| Pause | Sets `research_runs.pause_requested`; the run finishes its current stage, then stops before the next one. Checked at all ~12 stage boundaries (`_check_control`), not just 2 of them as cancel previously was. | `IMPLEMENTED` / `UNIT_TESTED` |
| Resume | `intelligence.resume_topic_run` (pre-existing) already allowed resuming a `paused`/`failed`/`interrupted` run; now also clears `pause_requested`. Exposed owner-facing at `POST /me/research-runs/{id}/resume` (previously admin-only). | `IMPLEMENTED` / `UNIT_TESTED` |
| Cancel | Pre-existing, but fixed a real gap: it was only checked at 2 of ~12 stage boundaries, so a cancel mid-ideation silently had no effect until the script loop. Now checked at every boundary via the same `_check_control`. | `IMPLEMENTED` / `UNIT_TESTED` |
| Retry failed stage | Already worked via `resume_topic_run` (it was never blocked on `failed`/`interrupted` status) — this pass exposed it owner-facing; no new backend logic needed. | `IMPLEMENTED` / `UNIT_TESTED` |
| Add instruction | New `research_run_instructions` table; `POST /me/research-runs/{id}/instructions`; read at the next `ideate` checkpoint and folded into the ideation prompt as "a preference to apply going forward, not an override." | `IMPLEMENTED` / `UNIT_TESTED` |

UI: `LiveExecution` (`dashboard-sections.tsx`) now renders Pause/Resume
buttons next to the existing Cancel button, and an inline "Add instruction"
box, all driven by server-supplied `{method, path}` action descriptors —
the same pattern Cancel already used, extended rather than replaced. A
button only renders when the backend actually supports that action for the
run's current status (e.g. Resume only appears on a paused run).

**Known gap**: live instructions are read at the `ideate` checkpoint, not
every stage — a script-writing-stage instruction ("make this one shorter")
isn't wired yet. `BLOCKED` on a future pass; flagged in `intelligence.py`'s
docstrings so it isn't rediscovered as a mystery.

## 3. Skills — two new deterministic gates, two formalized

| Skill | New or formalized | Wired into the live pipeline? |
| --- | --- | --- |
| `curiosity-check` | New | Yes — filters `ideate`'s candidates before `critique`/`gate` |
| `freshness-check` | New | Yes — runs at the `gap` stage; its note feeds the `ideate` prompt |
| `candidate-qualification` | Formalized (the tournament already existed: `ideate`, `dedupe_concepts`, `explain_quality`, `qualification._distinctiveness`, `creative.diversity`) | N/A — documents existing wiring |
| `claim-validation` | Formalized (`scripts.validate_claims` + `claims.py`, already the real 5-state anti-hallucination gate) | N/A — documents existing wiring |

All four: `skills/<name>/SKILL.md`, `skills/README.md` index.
`IMPLEMENTED` / `UNIT_TESTED` (`tests/unit/test_agent_control.py`, 10 new
tests, plus the pre-existing suites covering candidate-qualification and
claim-validation untouched and still green).

**Correction made during testing**: the first version of `curiosity_gate`
had a too-permissive fallback (any 3 words of 4+ letters counted as
"specific"), which a test I wrote against it caught immediately
("you won't believe this editing trick" passed). Tightened to the same bar
the rest of ideation already enforces — a number or a question-shaped
detail.

**Not built**: a Settings/Pipeline-Center UI page listing skill
versions/last-run status with a "run a real test" button. `BLOCKED` —
scoped out to keep this pass's surface area testable; `skills/README.md`
says explicitly where to extend (`api/app/pipeline_catalog.py`), not to
build a second page.

## 4. Research connectors — Reddit and Brave Search are now real

| Provider | Before | After |
| --- | --- | --- |
| Reddit | Credential storage + "Test" button already existed in the admin key vault; no connector ever called it | Real `connectors.reddit_search()` (OAuth app-only grant, the same grant `keys.py`'s test already used), wired into `source_plan`/`collect_evidence` |
| Brave Search | Did not exist | New `connectors.brave_search()`; registered in `keys.py` (`INTEGRATIONS["brave"]`), `config.py` (`brave_api_key` env fallback), with a real `_test_brave` connection test |
| Quora | No official search API | `connectors.quora_discovery()` — Brave's index filtered to `site:quora.com`, every record relabelled `quora_indexed` so nothing downstream can mistake it for an official API |

Because `web/components/admin-keys.tsx` already renders every
`keys.INTEGRATIONS` entry generically (label, "where to get this" link,
masked value, Save/Test/Remove, status badge, grouped by category), **Brave
needed zero new frontend code** — it appears on `/admin/setup` the moment
it's registered in the backend.

`GET /research/sources` and the research coverage counters now report
Reddit/web-search/Quora honestly (`available` only when credentialed,
`unavailable` with the real reason otherwise) — never "searched" when only
an unrelated provider ran.

A real bug surfaced and fixed while building this: the credential-presence
check I first wrote added three extra, unbatched database round trips to
`source_plan()`'s hot path, which the existing performance-guarantee unit
tests (`test_slow_provider_cannot_block_the_whole_retrieval` and similar)
caught immediately — in this sandbox, each uncached round trip cost
seconds, not milliseconds. Fixed properly: batched into one query
(`keys.resolve_many`, reusing `_rows()`'s existing single-round-trip
pattern) and bounded with a hard 0.2s timeout plus a 20s cache, mirroring
the same "a slow source cannot block the pipeline" principle
`collect_evidence` already applies to providers — applied here before that
deadline clock even starts. `IMPLEMENTED` / `UNIT_TESTED` (18 new tests
across `test_reddit_brave_connectors.py` and the pipeline-timing suites,
all passing; full unit suite 555 passed / 2 skipped, zero regressions).

**Not built**: X/Twitter (deliberately — usage-based cost needs an explicit
spend cap the admin UI doesn't have yet) and Google Trends (no reliable
non-scraping API). Both remain honestly reported `unavailable` /
`not integrated`.

## 5. Model routing

Already implemented before this pass: `settings.script_model`,
`creative_model`, `angle_model`, `verify_model` are real, wired config
fields (`intelligence.py:1287`, `1825`; `claims.py:115,254`;
`scripts.py:488,751,791,826`) — not something this pass needed to build.
The only action here is a recommendation: set `creative_model` to the
larger/better-tested model for ideation specifically, leave `script_model`
and the default on the faster model, so the expensive model only ever
touches the handful of concepts that already survived the tournament in §3.
`BLOCKED` on the owner actually setting this env var and measuring it on
real hardware — not something verifiable from here.

## 6. Trend radar (leaner than the full mandate ask)

`api/app/trend_radar.py`: opt-in per channel, staged.

- **Stage A** (discovery): the same bounded `source_plan`/`collect_evidence`
  call a manual run uses (its own deadline/circuit-breaker), not a new fetch
  path.
- **Stage B** (qualify): at least `NEW_EVIDENCE_THRESHOLD` (3) genuinely new
  records — not already stored for that topic — before it counts as a
  signal.
- **Stage C/D**: the exact existing pipeline (`intelligence.start_topic_run`,
  the same path `POST /me/channels/{id}/research` already uses), bounded by
  a per-scan opportunity cap, never a second executor.
- One scheduler: added as one more gated call inside the existing
  `research.py` daemon thread, not a second cron system.
- New migration `0066_channel_automation.sql`; `GET`/`PUT
  /me/channels/{id}/automation`.

`IMPLEMENTED` / `UNIT_TESTED` (11 new tests, mocked DB).

**Deliberately leaner than §38/§39 of the original mandate**: no daily
request/inference ledger (only a per-scan opportunity cap), no quiet
hours, no per-provider/per-skill pause integration, no settings UI — the
module's own docstring says so explicitly. This touches the scheduler and
the single-worker lease, both flagged elsewhere in this repo's docs as
fragile; shipping a half-tested version of the full mandate's scope here,
untestable against a live database from this environment, would have been
worse than shipping a smaller, fully-tested slice. `BLOCKED` (by choice) on
the rest: daily budgets, quiet hours, settings UI.

## 7. Explicitly not attempted this pass, and why

- **X/Twitter integration** — real cost implications need an explicit
  spend-cap UI that doesn't exist; building the connector without it would
  violate the mandate's own "require explicit spending configuration" rule.
- **Google Trends** — no supported non-scraping API exists.
- **Skills registry Settings UI** — scoped to extending Pipeline Center
  later, not duplicating it now.
- **Dynamic onboarding cascade-invalidation** (changing an upstream
  category/niche doesn't currently reset downstream scenarios/persona) —
  identified during exploration, real and bounded, but not touched this
  pass given everything else already in flight.
- **Quality Evaluation Lab** (§48 of the original mandate: 100 concepts
  across 8 niches with human-blind review) — this would require real
  inference against the owner's models and real human judgment; neither is
  available from this environment, and fabricating either would violate the
  mandate's own "do not invent human ratings" rule.
- **Live research examples with real sources and real generated scripts**
  (§49) — same reason: this environment has no reachable Neon database and
  no Ollama worker to actually run the pipeline against.

## 8. Verification actually performed

- `python3 -m py_compile` on every edited backend file: clean.
- Full Python unit suite: **555 passed, 2 skipped, 0 failed** (baseline was
  527 passed before this session; the delta is new tests plus the fixed
  pre-existing P0 dashboard-cache tests from the prior pass).
- `tsc --noEmit` on the whole `web/` project: **0 errors** (two unrelated
  pre-existing errors present earlier in `web/lib/api.ts` and
  `web/components/channels.tsx`/`pipeline-center.tsx` were resolved by the
  commits that landed on this branch from elsewhere during this session,
  not by this work).
- No migration was run against a real database — `0065_agent_control.sql`
  and `0066_channel_automation.sql` are written and reviewed but
  `INTEGRATION_TESTED` at best, not confirmed against Neon.

## 9. Owner-dependent blockers, unchanged from the prior session

- GitHub token: still live, still unrevoked. Only the owner can do this.
- Neon credential rotation: still prepared, not executed
  (`docs/product-reset/neon-credential-rotation.md`), still owner-only.
- Running the two new migrations against the owner's actual Neon database,
  and a real end-to-end run on the owner's Mac with the local Ollama
  worker, to move any `UNIT_TESTED` item above to `LIVE_VERIFIED`.
