# Mission 030.1 — Autonomous Intelligence Closure

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (MIT) · installed app `com.clipdesk.missions`.

This mission fixes the autonomous research pipeline so a scheduled edition can
actually finish, separates retrieval from expensive inference, and reports the
real-world claim evidence honestly. It does not add a second architecture: the
existing durable queue, Golden Time gate, staged research run and daily parent
are reused.

---

## 1. Root cause of the stalled edition (P0)

**Symptom.** The scheduler fired and created the edition, but the report sat at
`waiting / await_context` until its deadline and qualified 0 ideas
(`docs/mission-030/evidence/unattended-edition-report.json`).

**Trace.** The isolated run reproduced it exactly. The scheduler's tick starts a
scheduled edition with the **lightweight** admission class
(`research.py: admitted_light("channel_daily.v2")`), but the research worker
admitted the job it had just claimed with the **heavy** class
(`research_worker.run_once` → `golden_time.admit(kind, payload)`). On a loaded
machine (`Load average is 18.51 (limit 12.0)`) the parent was therefore put back
every 60 s and never advanced past `await_context`; `enforce_deadlines` wrote a
partial report at the grace period.

**Repair.** `research_worker.LIGHTWEIGHT_KINDS = (KIND_DAILY, KIND_TOPIC)`; the
worker now admits those kinds with `lightweight=True`, matching the producer.
The parent is database-only; a topic run defers only its expensive stages (see
§2). `resource_blockers` keeps the operator-mode reading for background
admission; a new `resource_limit_blockers` is the machine reading a running
stage uses, so a creator's own admitted work is never parked by interactive
mode.

**Second defect, found by the repaired run.** With the parent able to run, it
parked while its own topic runs worked and hit the device park cap: 24 parks at
the 20 s fallback delay is 8 minutes, so a 15-minute edition was marked `failed`
before its own deadline. The parent's wait is bound by its report deadline and
`enforce_deadlines` wakes it there, so `KIND_DAILY` now parks under
`DAILY_PARK_LIMIT = 200` (the 60-minute maximum). An audit keeps the device cap.

**Third defect, found when power returned.** A run parked because the machine
could not carry a model call was resumed by the recovery sweeper while the
deferral was still in force, made no progress, and was marked
`attention_required` after two stalls — a battery deferral became a permanent
stop. `auto_resume_device_stops` now leaves every run alone while
`resource_limit_blockers()` is non-empty, and a run whose last park reason is
`resources` does not accrue a progress stall. The run resumes from its
checkpoint when the machine can take the call.

**Fourth defect.** A topic run's resource parks counted against the device park
cap, so 24 parks at the 20 s fallback (8 minutes) failed a run that was merely
waiting for the machine. A resource-deferred run is executable when resources
return, so its `resources` parks now use `RESOURCE_PARK_LIMIT` (200); a device
wait keeps the device cap.

Regression tests: `tests/unit/test_golden_time.py`,
`tests/unit/test_daily_pipeline.py`, `tests/unit/test_intelligence_research.py`,
`tests/unit/test_auto_resume.py`.

---

## 2. Retrieval survives inference deferral

A topic run is checkpointed (`plan, retrieve, demand, cluster, gap, qualify,
ideate, angle, gate, script, validate`). Retrieval and context preparation are
cheap; `ideate` and `script` are the expensive model calls.

`intelligence._check_resources(stage, job_id)` raises `RemotePending` before
`ideate` and before the script loop when `golden_time.resource_limit_blockers()`
is non-empty. The run's existing park handler stores `status = waiting`,
`park_reason = resources` and its checkpoints, and the worker re-queues it. The
evidence already stored is reused on resume (`restore_pack`), so nothing is
retrieved twice.

Measured in the isolated unattended run (evidence:
`evidence/unattended-state.json`): a run completed `plan, retrieve, demand,
cluster, gap, qualify`, stored 27 evidence items from keyless lanes
(`rss` 7, `hackernews` 14, `stackexchange` 8) and parked at `ideate` with
`park_reason = resources`. A second run stored 2 items. The evidence survives.

The ideation model pre-warm is gated too, so a loaded machine does not load a
27B model before the stage gate.

---

## 3. Unattended edition (scheduler-fired, isolated)

Environment: a fresh database, a fresh runtime directory, a local owner signed
up with no invite, one draft channel, three interests and a daily schedule at
the current local hour. No discovery endpoint was called; the app's own 300 s
scheduler tick created the edition.

Two complete unattended runs are on record:

**Battery run** (`evidence/unattended-battery-watch.log`,
`evidence/unattended-state.json`). The scheduler fired at 12:59:06 and again at
13:04:17 and 13:22. The parent advanced past `await_context` to `research` (the
P0 fix). Topic runs completed `plan, retrieve, demand, cluster, gap, qualify`,
stored 27 evidence items from keyless lanes (`rss` 7, `hackernews` 14,
`stackexchange` 8) and parked at `ideate` with `park_reason = resources`. The
machine was on battery for the whole run, so the heavy stages deferred under the
standing resource policy. This run also exposed the four defects in §1.

**AC run** (`evidence/unattended-completed-watch.log`,
`evidence/unattended-edition-report.json`,
`evidence/unattended-edition-result.json`). The scheduler fired at 15:37:39 with
no manual call. The parent ran the context audit, audited three interests,
started three topic runs and waited for them. The runs retrieved 32 evidence
items, ran `ideate` and `gate`, and the edition closed at 15:49 with:

```
state=partial  stage=report  "1 opportunity selected (fewer than three qualified)"
1 idea(s) qualified out of 5 saved by this pipeline's runs; not padded to three
runs: 6268f97a done (1 idea), 5746c83b done (2 ideas),
      5808b04c partially_completed (2 deterministic exploratory ideas)
```

The one qualified idea is real and evidence-backed:
**"The AI Takeout Poster Trap: Why Your Brand Feels Generic"** — verdict VIABLE,
editorial score 73.75, 1 evidence item, interest "Interesting developer tools
and new software". Its script did not complete (`script_state=failed`); the other
four are `WEAK` with no evidence.

Duplicate prevention: `is_due` is `(False, "today's pipeline already ran")` after
the edition, and only one report exists for the channel that day.

**Honest quality note.** The machine has 16 GB of memory. The smallest model the
router's `creative` capability accepts has an estimated 27 GB footprint, so the
only model that fits is the resident 4B, which produced one VIABLE idea and four
weak ones. This is a real hardware limit, not a padded quota. Two of the weak
ideas ("Why Quantum Code Fails Without Debugging" / "…Breaks Without a
Debugger") are near-duplicates that the selector did not merge across interests;
the report is honest about the count but the cross-interest dedupe is weaker than
it should be.

The battery safety limit was never overridden. The AC run used the 4B model
because it is the only one that fits the memory, which is a configuration choice,
not a bypass.

---

## 4. Fresh creative concepts / recording packages / demonstrations

One fresh, evidence-backed concept was produced by the unattended AC edition:
"The AI Takeout Poster Trap: Why Your Brand Feels Generic" (VIABLE, 73.75). Four
further ideas were saved but are `WEAK` with no evidence and are not qualified.
No recording package, demonstration or video was produced: the qualified idea's
script did not complete, and no concept reached the preparation stage. Nothing
is claimed as ready to record.

---

## 5. Claim verification (real-world, separate from synthetic)

- Synthetic mechanics: `scripts/evaluate_claim_validator.py` (190 pairs) — a
  mechanics check, not real-world evidence.
- Real-world hand-labelled: 129 real sentences from stored scripts, each labelled
  by hand with a reason (`fixtures/claim_eval/real_labelled_v1.json`). The
  reviewer scores **94.6% exact, 6 false positives, 1 false negative**
  (`scripts/evaluate_real_world_claims.py`). The old pipeline scored 42.6% exact
  and listed 51 non-claims as claims.
- Held-out real-world collection: `fixtures/claim_eval/real_world_v1.json`, 24
  claims built from sources fetched for this mission (PostgreSQL 18 release
  notes, the Python 3.14.0 release page, FFmpeg's licence page) across technical
  product claims, current releases, statistics, comparisons, temporal statements,
  predictions, opinions, partial support, conflicting sources, unsupported
  extrapolation and Urdu/English numbers. Every label is
  `pending_human_review` and excluded from accuracy; development and held-out
  slices are separated. The deterministic status is triage only.

No heuristic status is reported as human-certified ground truth.

---

## 6. Database security

`scripts/audit-runtime-independence.sh desktop/runtime-dist/runtime`
(`evidence/runtime-independence-audit.txt`):

```
fresh install: TCP requires the per-install credential: ok
upgrade: trust database tightened, data preserved: ok
```

A fresh install generates a per-install credential (0600, `/dev/urandom`),
`initdb --auth-host=scram-sha-256 --pwfile`, and every TCP connection requires
it; the local socket stays trust. A legacy trust database is upgraded in place
(`ALTER ROLE` + `pg_hba` `scram-sha-256` + reload) with data preserved.

---

## 7. Production and release identities

Unchanged from Mission 030: release `v0.2.1-public-beta`, artifact
`Clipdesk_0.2.1_aarch64.dmg`, 298,920,431 bytes, SHA-256
`37be539f78dced4b38f3a362acd4d166b1f07db2f420db7a253126b5b31e6d13`. This
mission's orchestration fix is not in that artifact; a new build is required
before it ships.

---

## 8. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. Exact await_context blocker resolved | **VERIFIED** (root cause + repair + regression tests + real run advancing past await_context) |
| B. Retrieval survives inference deferral | **VERIFIED** (27 evidence items stored, checkpoints through `qualify`, `park_reason=resources`) |
| C. Actual unattended edition completes | **PARTIAL** — the scheduler fired unattended and the edition closed with a qualified idea; 1 qualified, not the 5-7 the brief asks for, and the script did not complete |
| D. Fresh qualified creative concepts | **PARTIAL** — one VIABLE, evidence-backed concept; four weak ones; the 16 GB machine cannot hold the smallest creative model the router accepts |
| E. Complete recording packages | **NOT MET** |
| F. Working demonstrations | **NOT MET** |
| G. Actual automatic claim verification | **PARTIAL** — deterministic review on real stored claims and on the new held-out collection |
| H. Honest real-world claim evaluation | **VERIFIED** — 129 hand-labelled real sentences, 94.6% exact, reported separately from synthetic |
| I. Automatic footage analysis | **NOT MET** (no footage; recording is TCC-blocked) |
| J. Professional editing proposal | **NOT MET** |
| K. One complete exported video | **NOT MET** |
| L. Clean-user journey | **PARTIAL** — local signup + channel + scheduler firing + a qualified idea in an isolated install; no recording/export |
| M. Secure local database configuration | **VERIFIED** (fresh + upgrade paths) |
| N. Startup reliability preserved | **VERIFIED** (Mission 030 certification; no startup change here) |
| O. Public download and production verified | **VERIFIED** (unchanged 0.2.1; the fix is not yet published) |

---

## 9. Exact remaining blockers

1. **The orchestration fix is not in a published artifact.** A new immutable
   build is required before it ships.
2. **The 16 GB machine cannot hold the creative model.** The router's smallest
   `creative` model has an estimated 27 GB footprint, so the AC run used the
   resident 4B and produced one VIABLE idea. A 5-7 concept edition needs a
   machine that can hold a real creative model (or a smaller creative model in
   the router's chain).
3. **The qualified idea's script did not complete** (`script_state=failed`), so
   there is no complete recording package, demonstration or video.
4. **Cross-interest dedupe is weak**: two near-duplicate "Quantum Code" ideas
   were both saved.
5. **Recording is TCC-blocked** for this process, so no real footage, no
   post-recording analysis, no edit proposal and no exported video.
6. **No Apple Developer ID / notary credentials**, so the artifact stays a
   Developer Preview.
7. **The real-world held-out labels are pending human review**; no human
   certified them in this session.
8. **The production landing serves 0.2.1**, which does not contain this mission's
   orchestration fixes.
