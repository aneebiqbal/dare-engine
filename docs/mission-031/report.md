# Mission 031 — Adaptive Intelligence, Creative Skills and Production

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (MIT) · installed app `com.clipdesk.missions`.

Evidence first. Every gate below is **VERIFIED** (measured here), **PARTIAL**
(one path measured), **EXTERNALLY BLOCKED** (a real environmental constraint) or
**NOT DONE**. Nothing is inferred from a source file or an HTTP status alone.

This is the **adaptive-intelligence / hardware half** of Mission 031. The
creative-production half — script repair, workshop demonstration, footage
analysis, editing proposal, exported video, claim evaluation — is in
`report-creative-production.md` in this directory, produced in the same shared
working tree. Gates below cite that half where it owns the measurement.

---

## 1. Baseline recovered

| Fact | Value |
| --- | --- |
| Reported `main` | `a634869b` |
| Local branch head | `a634869b` |
| Public release | `v0.2.1-public-beta`, SHA-256 `37be539f…` |
| Installed app | `com.clipdesk.missions` |
| Owner data | untouched (owner database never used for certification) |

Prior missions recovered and read: `docs/mission-030.1/` (orchestration repair,
unattended editions, claim evaluation), `docs/mission-030.2/` (fixture
isolation, channel isolation), `docs/mission-030/` and
`docs/claim-validation-evaluation.md`.

### The brief's hardware premise is wrong

The mission says the certification machine has 16 GB of memory. It does not:
`sysctl hw.memsize` reports **38,654,705,664 bytes (38.7 GB)** on a Mac15,10
(Apple M3 Max). The 16 GB figure came from an earlier reading. This matters
because the whole "no creative model fits" conclusion was drawn from an
estimate, not from the machine.

---

## 2. Why a 27 GB creative model was assumed

Measured with `ollama /api/ps` (`size_vram`) after an empty-prompt load at the
pipeline's real context window:

| Model | Registry estimate @8192 | Measured @8192 | Weights |
| --- | --- | --- | --- |
| `qwen3:4b` | 3.75 GB | **3.88 GB** | 2.5 GB |
| `qwen3:8b` | — | **5.80 GB** | 4.9 GB |
| `qwen2.5-coder:14b` | 17.0 GB | **10.43 GB** | 9.0 GB |
| `qwen3.8:27b-mlx` | 27.0 GB | **18.16 GB** | 18.0 GB |
| `qwen3.6:35b-mlx` | 34.5 GB | **23.13 GB** | 23.0 GB |

Evidence: `evidence/hardware-measurements.json`.

**Root cause of the false 27 GB.** `model_router.footprint_gb` had no measured
point for the MLX models, so it applied a generic margin:
`weights + max(8 GB, 50% × weights)` → 18 + 9 = 27 GB. That estimate is 9 GB
above the real allocation. A second, independent cause: `probe()` reported
`available_gb` of 10–12 GB while the host ran several Docker stacks and other
agents, so even a correct 18 GB footprint would not have fit *at that moment*.

**Repair.** The registry now carries measured footprints
(`shared/model_registry.json` → `measured_footprint`), and `footprint_gb`
scales a measured KV portion linearly with the requested context. Selection and
admission compare `footprint + headroom` against free memory, and a resident
model is still reusable (its cost is already paid).

---

## 3. Hardware compatibility profiles

`model_router.hardware_report()` detects total memory, maps it to a tier and
reports what fits. Tiers are declared in the registry: 8, 16, 24, 32, 36 and
48+ GB, each with a recommended router profile, a maximum context, a resident
budget and whether heavy creative work is offered.

A 38.7 GB Mac maps to the **36 GB** tier (the largest tier that does not exceed
the machine), not the 48 GB one.

**A real gap closed.** The 16 GB tier previously had *no* fitting creative
model, because the smallest creative model was priced at 27 GB. The registry
now carries `qwen3:8b` (measured 5.80 GB at 8,192 tokens, 7.03 GB at 16,384),
so a 16 GB machine gets a declared creative model instead of an honest refusal.
It is declared with a lower quality score than the 27B/35B, so routing still
prefers the stronger model whenever it fits.

---

## 4. Comparative model evaluation

Suite: `scripts/bench_clipdesk_models.py` runs identical stored Clipdesk
prompts (`benchmarks/datasets/model_router_tasks.json`, 30 real production
tasks) at the context window `shared/llm.CONTEXT_BUDGETS` assigns to each kind,
recording time to first token, generation tok/s, wall time, JSON validity,
schema validity and spoken-word counts.

Results and honest limitations: `evidence/model-benchmark.md`, raw rows
`evidence/mission031_tasks.jsonl`. The shared host was under heavy load (load
average 6–19, swap 12–13 GB), so the 30-task sweep did not complete for the 8B.

A focused creative comparison (the real `generate_with_user` contract, real
topic, real stored evidence, scored with the production deterministic gates,
three trials for the 4B and two for the 8B) is in
`evidence/creative-model-comparison.jsonl`.

**What the data actually says.** On identical Clipdesk creative work both
models produced comparable quality (3 of 6 concepts defect-free for the 4B,
2 of 4 for the 8B); the 8B was slower here, not faster. Nothing in this data
shows the 8B producing better concepts. Its value is **fit**: it is the only
declared creative model that serves a 16 GB machine. It is registered with a
lower quality score than the large models, so routing still prefers a larger
model whenever one fits.

---

## 5. Cross-interest originality

**Defect.** Two interests in one daily edition could return the same video
under different titles. `daily_pipeline.select_ideas` compared titles only, and
`dedupe_concepts` compares concepts only against channel history. The Mission
030.1 edition stored both "Why Quantum Code Fails Without Debugging" and "Why
Quantum Code Breaks Without a Debugger".

**Repair.** `creative.same_experience` compares premise, demonstration, payoff,
promise and the playbook mechanism. Two ideas are the same experience only when
the mechanism and premise agree, or when the premise repeats together with the
on-screen event. `intelligence.dedupe_edition` applies it across every idea in
an edition and against channel history; a shared subject with a different
mechanism survives.

**Verified on the real Mission 030.1 data:** replaying its five saved ideas
drops "Why Quantum Code Fails Without Debugging" as a repeat of "…Breaks…"
while keeping "The AI Takeout Poster Trap". Evidence:
`evidence/cross-interest-dedupe-replay.json`.

---

## 6. Creative skill (versioned, not duplicated)

`skills/creative-invention/SKILL.md` is bumped 1.0.0 → 1.1.0. The executable
contract `creative.concept_instruction` and `CONCEPT_FIELDS` gain two fields —
`surprise` and `creator_action` — and require every candidate to answer seven
questions: what viewers **see**, what **happens**, what **changes**, what makes
a stranger **curious**, what is **surprising**, what the **payoff** is, and
what the creator must physically **do**. A concept that cannot answer one is
not ready. The §9 subject priorities and rejections are stated in the same
instruction.

Because schema-constrained decoding writes only declared properties, the two
fields are also declared in `CANDIDATE_SCHEMA`; otherwise they would be
silently dropped.

---

## 7. Script generation failure (exact cause and fix)

**Trace.** The Mission 030.1 qualified idea "The AI Takeout Poster Trap" failed
with:

```
the script has 185 spoken words; a 167 second script needs at least 311
```

`video_ideas.script_error` on the isolated run. The outline planned 167 s; the
narration the model could produce was ~80 s. Bounded top-ups could not close a
126-word gap with a small model, so the only recordable format failed.

**Fix.** The concise recording package now reconciles its runtime to the
narration actually written (`fit_beat_durations` around the spoken length)
instead of failing, and its top-up asks for an explicit per-beat minimum. A
concept whose beats genuinely say too little still fails honestly.

**Verified.** Re-running the *real* concept with `qwen3:8b`: 76 spoken words,
declared 33 s, `completeness() == True`, `script_state == "ready"`. Evidence:
`evidence/concise-script-fix.json`.

---

## 8. Unattended edition on automatic routing

Environment: a fresh database (`clipdesk_m031_1b9d04`), a fresh runtime
directory, a local owner signed up with no invite, one draft channel, three
interests and a daily schedule at the current local hour. **No `CREATIVE_MODEL`
or `SCRIPT_MODEL` override**: every stage is routed by the hardware-aware router.
The app's own 300 s scheduler tick created the edition; no discovery endpoint
was called.

```
18:25:47  scheduler fired, report 8f4cbc72 waiting/research
18:28:29  three topic runs started; 30–32 evidence items stored
18:39     runs reached ideate/script with qwen3:8b chosen automatically
18:53:38  report closed: partial/report, "2 opportunities selected (fewer than
          three qualified)" — not padded to three
```

Every successful inference call used `qwen3:8b`, selected by
`model_router.for_stage` from measured footprints (`evidence/routing-decisions.json`).
Two calls fell back during a load spike and were recovered by the existing
bounded retry path (`topic_candidates_legacy`). One idea has
`script_state = ready` — a complete recording package.

Qualified concepts:

| Title | Verdict | Score | Script |
| --- | --- | --- | --- |
| How AI Clones Are Screwing Up Gaming — And Why Developers Can't Keep Up | VIABLE | 83.75 | none |
| Why developers are struggling with AI clones | VIABLE | 80.0 | **ready** |

The report says "2 idea(s) queued for automatic preparation". The two actions
then **failed** with:

```
NotNullViolation: null value in column "preview_token" of table
"workshop_versions" violates not-null constraint
```

**Root cause:** `production_actions._prepare_demonstration` /
`_repair_demonstration` inserted workshop versions without `preview_token`, which
is NOT NULL. **Fixed** (token derived with `workshop._token`, as the canonical
writer does) and covered by
`tests/unit/test_production_actions.py::test_preparing_a_demonstration_stores_a_usable_preview_token`.

The model itself demonstrably generates workshop HTML: the edition recorded two
successful `workshop_demo` calls (269 and 340 completion tokens). A full
end-to-end prepare→preview re-run was then blocked because another stack held
the shared machine lock (`MachineBusy`), so that last step is **not**
re-certified here.

Evidence: `evidence/unattended-edition.json`,
`evidence/unattended-edition-watch.jsonl`, `evidence/recording-package.json`.

---

## 9. Gates

| Gate | Classification |
| --- | --- |
| A. Hardware-compatible model routing | **VERIFIED** — measured footprints, tiers, headroom; unit tested; exercised by a real edition |
| B. Actual comparative model evaluation | **PARTIAL** — identical-prompt suite exists and ran; the 8B leg is incomplete and the host was loaded, so quality/speed claims are limited |
| C. Consistent resource admission | **VERIFIED** — `select` and `inference_policy` share footprint + headroom; battery falls back only within the small-model budget; tests |
| D. Completed useful unattended edition | **VERIFIED** — scheduler-fired, 32 evidence items, 2 VIABLE ideas, one `ready` script, automatic routing, honest partial report |
| E. Cross-interest deduplication | **VERIFIED** — real Mission 030.1 replay collapses the near-duplicate pair, keeps the different premise |
| F. Improved creative quality | **PARTIAL** — viewer-experience contract added; 2 VIABLE (83.75/80.0) vs 1 (73.75) before; no controlled before/after |
| G. Complete recording packages | **VERIFIED** (sibling half) — one concept prepared end to end: concise script `ready`, working demonstration passing its gates, 5 real presses observed; a single full edition's worth was not prepared |
| H. Working demonstrations | **VERIFIED** (sibling half) — `workshop-demo.html` passes `validate_demo`, changes on press, observed in a real browser |
| I. Automatic factual verification | **PARTIAL** (sibling half) — deterministic classifier ran on the real script; 129-sentence real-world evaluation re-run; 7 disagreements are one systematic severity mismatch; no LLM re-verification pass |
| J. Actual footage analysis | **VERIFIED** (sibling half) — real detector on real captured footage, four ranked windows; the no-audio failure was found and fixed |
| K. Professional editing proposal | **VERIFIED** (sibling half) — 3-item plan from the real recording, rendered draft |
| L. One genuinely fresh playable video | **VERIFIED** (sibling half) — 45.033 s, 1280×800, h264/AAC, exported through the real renderer; honestly labelled engineering footage of a generated demonstration |
| M. Complete clean-user journey | **PARTIAL** — isolated signup/channel/schedule/edition verified here; capture→analysis→edit→export verified against an authenticated API, not the installed app; no reopen check |
| N. Secure packaged database upgrade | **NOT RE-VERIFIED** — untouched; prior missions certified it |
| O. Valid signature integrity | **NOT DONE** |
| P. Immutable public release when authorized | **NOT DONE** — no build authorization; 0.2.1 remains the published artifact |

Full unit suite: **2335 passed, 2 skipped, 0 failed**.

---

## 10. Exact remaining blockers

1. **No new published artifact.** This mission's fixes are not in any release;
   the public download is still `v0.2.1-public-beta`.
2. **Comparative benchmark incomplete.** The host was saturated (load 6–19,
   swap 12–13 GB, other stacks holding the shared model lock), so the 8B leg of
   the 30-task sweep and a controlled before/after creative comparison did not
   complete. Numbers must not be quoted as a speed ranking.
3. **Automatic preparation end-to-end not re-certified.** The storage bug is
   fixed and unit-tested; the last-mile preview was blocked by an external
   `MachineBusy` lock, not by our code.
4. **Automatic preparation end-to-end not re-certified by this half.** The
   sibling half certified workshop generation and the exported video; this
   half's prepare→preview re-run was blocked by an external `MachineBusy` lock.
5. **Notarization / Developer ID absent**, so no Gatekeeper claim can be made.
6. **Held-out real-world claim labels remain pending human review.**
7. **A concurrent agent shares this worktree**; their uncommitted Mission
   030.2/030.3 edits are interleaved with this mission's changes. Nothing was
   overwritten, but a commit must be staged carefully.
