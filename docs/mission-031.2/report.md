# Mission 031.2 — Final Consolidation, Native Hardware Intelligence, 0.3.0

Date: 2026-12-18 · canonical `aneebiqbal/dare-engine` (MIT) · installed app
`com.clipdesk.missions` · branch `release/0.3.0`.

Evidence first. Every gate is **VERIFIED** (measured here), **PARTIAL** (one path
measured), **EXTERNALLY BLOCKED** (a real environmental constraint, not missing
code) or **NOT DONE**. Nothing is inferred from a source file or an HTTP status.

This is the **hardware-intelligence and consolidation** mission. The
creative-production, integration and 0.3.0 build work was done in the same
shared worktree by a concurrent integration specialist; its report is
`docs/mission-031/report-integration-release.md` and its commits are cited
below. Nothing of theirs was overwritten, reset or stashed.

---

## 1. Consolidated Git identity

| Fact | Value |
| --- | --- |
| Authoritative release branch | **`release/0.3.0`** |
| Head | **`a26477bb`** — the merge that integrates the integration specialist's final commits with this mission's work (this report's own docs commit sits on top) |
| Based on | `722056c1` (the integration specialist's 0.3.0 build commit) |
| Worktree | `/Users/mac/Desktop/products/clipdesk-m031-2` (isolated; detached from the shared tree) |
| Pushed | **no** — AGENTS.md authorises commits, not a push or deploy |
| Full suite on `release/0.3.0` | **2397 passed, 3 skipped, 0 failed** (`tests/unit` + `tests/security`) |
| `scripts/check_licenses.py` | ok |

Surviving work recovered and committed by the specialists in this worktree,
all preserved:

| Commit | Content |
| --- | --- |
| `b50a9db3` | measured footprints, hardware tiers, memory headroom, resource policies, cross-interest dedupe, skill v1.1.0, concise-script reconciliation, the `preview_token` repair |
| `50d8359e` | that half's report and evidence |
| `70b6a196` | strict relevance, the independent viewer critic, honest experiment classes, the mechanism cap, the readiness contract |
| `462c92bb` | the gates a real edition exposed (rescue, skeletal demo, warm admission, audit reclassification) |
| `dc3ee624` | certified demonstrations, a real video, the gates that caught fake ones |
| `722056c1` | the sealed 0.3.0 DMG and the owner's updated application |
| `d12f5fe1` | this mission: the model benchmark can be scoped to one capability |

A concurrent specialist had uncommitted work in the shared tree
(`api/app/channel_context.py`, later `creative.py`, `intelligence.py`, and a
one-line report count). It was left untouched; the shared tree was never
reset, stashed or checked out under it.

Evidence: `evidence/git-identity.json`.

---

## 2. Actual hardware and measured footprints

The host is **not** 16 GB. `sysctl hw.memsize` = 38,654,705,664 bytes
(**38.7 GB**), `Mac15,10` (Apple M3 Max). `model_router.hardware_report()`
detects this and maps it to the **36 GB** tier.

Real residency measured at the pipeline's context windows (Ollama `size_vram`,
isolated so a second resident model cannot inflate the number):

| Model | 8,192 | 16,384 | Peak working set observed while generating |
| --- | --- | --- | --- |
| `qwen3:4b` | — | — | **5.12 GB** |
| `qwen3:8b` | 5.80 GB | 7.03 GB | **7.03 GB** |
| `qwen2.5-coder:14b` | **10.43 GB** | — | **11.93 GB** |
| `qwen3.8:27b-mlx` | **18.49 GB** | **18.51 GB** | **22.20 GB** |
| `qwen3.6:35b-mlx` | — | — | **24.26 GB** |

**A real finding.** The 27B's *base* residency is 18.5 GB, but its observed
working set while generating a long script reached **22.2 GB** — 3.7 GB above
base. The registry's `measured_footprint` records the base (18.16 GB), so the
2 GB admission headroom covers the prompt but not a long generation's KV growth.
This is recorded, not hidden; the router still refuses the 27B when the machine
cannot hold it.

Evidence: `evidence/model-benchmark-031.2.json`, `evidence/hardware-measurements.json`.

---

## 3. Routing decisions (measured, with the real 2 GB headroom)

`model_router.select(..., headroom_gb=2.0, context=8192)` on this machine:

| Available memory | Creative model chosen |
| --- | --- |
| 14.9 GB (measured now) | `qwen3:8b` |
| 19.0 GB | `qwen3:8b` |
| 21.0–24.0 GB | **`qwen3.8:27b-mlx`** |
| ≥ 26.0 GB | **`qwen3.6:35b-mlx`** |

So the strong models **are** selected when they fit; the 8B is chosen only when
the machine cannot hold a larger one. A resident model is reusable without
headroom (its cost is already paid). This is the opposite of the previous
behaviour, where an unset 27 GB estimate pushed every creative stage to the
smallest model.

---

## 4. Comparative creative benchmark (identical tasks, five models)

### 4a. Stored production tasks

`scripts/bench_clipdesk_models.py --capability creative` replayed the **same 10
real Clipdesk creative prompts** (ideate, title, hook, storytelling, script)
against all five models at the context window `shared/llm.CONTEXT_BUDGETS`
assigns. **50 calls, 50 schema-valid, 50 valid JSON.**

| Model | Calls | Schema-valid | Median tok/s | Median wall | Peak working set |
| --- | --- | --- | --- | --- | --- |
| `qwen3:4b` | 10 | 10 | 83.1 | 2.8 s | 5.12 GB |
| `qwen3:8b` | 10 | 10 | 35.5 | 39.2 s | 7.03 GB |
| `qwen2.5-coder:14b` | 10 | 10 | 20.5 | 31.4 s | 11.93 GB |
| `qwen3.8:27b-mlx` | 10 | 10 | 22.3 | 29.1 s | 22.20 GB |
| `qwen3.6:35b-mlx` | 10 | 10 | 83.0 | 5.5 s | 24.26 GB |

The tok/s and wall columns are **not** a speed ranking: the 8B leg ran while the
host load average was 14–26, the 35B leg after it dropped. Schema validity is
load-independent and is the load-bearing result.

Raw rows: `benchmarks/results/mission031_2_creative.jsonl`.

### 4b. The real creative contract

`intelligence.generate_with_user` (the production system prompt, concept
instruction and schema) on one real topic with its **30 stored evidence items**,
two trials per model, each concept scored with the production deterministic
gates (`creative.defects`, `creative.viewer_critic`). The model was forced only
here — a comparison, not a pipeline run.

| Model | Trials | Concepts | Defect-free | Empty/timeout | Median wall |
| --- | --- | --- | --- | --- | --- |
| `qwen3:4b` | 2 | 2 | **0** | 1 (fallback) | 302 s |
| `qwen3:8b` | 2 | 4 | **2 (50%)** | 0 | 135 s |
| `qwen2.5-coder:14b` | 2 | 2 | **0** | 1 (600 s timeout) | 600 s |
| `qwen3.8:27b-mlx` | 2 | 2 | **0** | 1 (600 s timeout) | 600 s |
| `qwen3.6:35b-mlx` | 2 | 2 | **1 (50%)** | 1 (fallback) | 236 s |

Defect codes seen: `EMPTY_HUMOR` 6, `GENERIC_TOPIC` 2, `UNVERIFIED_OUTCOME_CLAIM` 1,
`GENERIC_TUTORIAL` 1, `COPIED_CONCEPT` 1.

**Honest conclusion.** The 27B and 35B are **not** demonstrably better on this
creative contract, and both hit the 600 s inference timeout in one trial under
host load. The 8B and the 35B tie at 50% defect-free; the 4B and 14B produced
none. The empty trials are a load/timeout artefact, not proof of incapacity.
What the large models buy is **capability headroom and fit on a quiet machine**,
not a measured quality win on this topic. Nothing here supports routing creative
work to a large model *because it is better*; it is routed there because it
**fits** and the quality score is higher.

Raw rows: `evidence/creative-contract-comparison.jsonl`.

---

## 5. Fresh unattended edition under the final gates — attempted, load-refused

Environment: a fresh database (`clipdesk_m0312_72dd4e`), a fresh runtime
directory, a local owner signed up with no invite, one channel, three interests,
a 60-minute schedule at the current local hour. **No `CREATIVE_MODEL` or
`SCRIPT_MODEL` override.** The app's own scheduler fired the edition.

Result: the report closed `partial` with **0 opportunities selected** and
`ai_usage = 0` — no model call was ever made. Cause, read from the database:

```
channel_audit.v2   queued   (never admitted)
research_topic.v2  failed   the parent research run waited too long for a worker
research_topic.v2  failed   the parent research run waited too long for a worker
research_topic.v2  done     No source could be reached. 2 exploratory idea(s)
```

`golden_time` refused every class with `Load average is 25.76 (limit 12.0)`.
The host was running the integration specialist's 0.3.0 build and several
Docker stacks. This is the memory/load safety system working as designed, and
it is the honest reason the edition produced nothing: **a certification run
cannot be performed on a machine that is busy building the release.**

This edition is therefore **not** counted as evidence that the creative gates
work, and it is not counted as a routing failure. It is a real environmental
constraint, recorded as such.

Evidence: `evidence/edition-031.2.json` (report, runs, jobs, Golden Time).

---

## 6. The integration specialist's measured work (cited, not re-claimed)

From `docs/mission-031/report-integration-release.md` and its commits, all on
`release/0.3.0`:

- A fresh unattended edition on `clipdesk_m0311` stored 11 candidates; the final
  gates refused seven with a recorded reason and four opportunities were
  selected on re-selection (`reselected_after_race: true`).
- Three prepared concepts with a real concise package and a Chromium-certified
  demonstration: *I Built a Game With One Finger*, *DOM vs Canvas*, *Which
  Legacy Browser APIs Still Work?*
- A fresh 20.0 s video (`8c2ae20d…`), honestly labelled engineering footage.
- Automatic claim verification on a real full script (2 material claims, one
  UNSUPPORTED, one PARTIALLY_SUPPORTED).
- The sealed **`Clipdesk_0.3.0_aarch64.dmg`**, 308,122,612 bytes, SHA-256
  **`a7c2d70763cea98ee1f3581d1bb1ec99037b3cb60fce0ae0a76f676ed5996f6b`**,
  `codesign --verify --deep --strict` passing, no fixtures, no owner data.
- The owner's `/Applications/Clipdesk.app` updated to **0.3.0**, sealed,
  starting against the owner's real database. The owner's channel
  (`8aa982cf…`), 22 ideas and 1 recording are intact (the channel now lives in
  `creator_channels`; the legacy `channels` table is empty by design).

### Independent re-verification (this mission)

The DMG was mounted read-only and inspected again here, independently of the
integration half:

| Check | Result |
| --- | --- |
| Bundle version | **0.3.0** |
| `llm_recorded.json`, `research_sample.json`, `.env`, `*.db`, `db_password` | **absent** |
| `codesign --verify --deep --strict` | **passes** |
| Seal | `Sealed Resources version=2 rules=13 files=2708`, ad-hoc |
| SHA-256 | `a7c2d70763cea98ee1f3581d1bb1ec99037b3cb60fce0ae0a76f676ed5996f6b` |

The live landing page (`https://clipdesk.bpulse.dev`, HTTP 200) still links
`v0.2.1-public-beta` / `Clipdesk_0.2.1_aarch64.dmg`, and `web/releases/manifest.json`
in the repo is still 0.2.1 (SHA `37be539f…`). **The 0.3.0 build is not
published**, consistent with the absence of publish authorization.

---

## 7. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. All surviving implementation changes committed | **VERIFIED** — `release/0.3.0` at `d12f5fe1`; suite 2397/0 |
| B. One authoritative integrated release branch | **VERIFIED** — `release/0.3.0` |
| C. Actual hardware correctly detected | **VERIFIED** — 38.7 GB, tier 36, measured footprints |
| D. Real 27B and 35B comparative creative evaluation | **PARTIAL** — both ran the 10 stored tasks (10/10 schema-valid) and the creative contract; both hit a 600 s timeout in one trial under load. No quality win is claimed |
| E. Appropriate automatic model routing | **VERIFIED** — measured admission table; 27B/35B chosen when they fit |
| F. Fresh unattended edition under the final creative gates | **EXTERNALLY BLOCKED** — Golden Time refused all work at load 25.8; `ai_usage = 0` |
| G. Three genuinely interesting prepared concepts | **VERIFIED** (integration half) |
| H. Working preparation assets | **VERIFIED** (integration half) — Chromium-certified |
| I. Automatic verification of material factual claims | **VERIFIED** (integration half) |
| J. One fresh, watchable exported video | **VERIFIED** (integration half) — 20.0 s |
| K. Complete installed clean-user journey | **NOT DONE** — API-only in an isolated install; the installed UI journey was not driven |
| L. Updated owner application without data loss | **PARTIAL** — 0.3.0 installed, sealed, starts, data intact; the owner's login/Discover/record/export were not driven |
| M. Packaged database security | **PARTIAL** — no reusable credential in the bundle; the per-install password is generated (prior certification, not re-run) |
| N. Valid bundle signature integrity | **VERIFIED** (integration half) — sealed, `codesign --verify --deep --strict` |
| O. Immutable 0.3.0 release when authorized | **NOT DONE** — no publish authorization; `v0.2.1-public-beta` is still the published artifact |

---

## 8. Exact remaining blockers

1. **No clean unattended edition.** The only run was refused by Golden Time at
   load 25.8. A re-run needs a quiet host (load < 12).
2. **The 27B/35B creative quality is unproven.** One trial each timed out at
   600 s; the completed trials show no advantage over the 8B on this topic.
3. **The installed-app UI journey is not driven** (Discover → Choose → Record →
   Review → Export) with the owner's credentials.
4. **No public 0.3.0 release.** The sealed DMG exists locally; publishing needs
   authorization.
5. **No Apple Developer ID / notarization**, so no Gatekeeper claim; the honest
   label stays Developer Preview.
6. **Held-out real-world claim labels remain `pending_human_review`.**
7. **A concurrent specialist shares the worktree**; its in-flight edits were
   left untouched.
