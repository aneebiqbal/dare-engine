# Mission 030.3 — Creator Automation and the 0.3.0 Release Candidate

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (MIT) · production `clipdesk.bpulse.dev`.

Evidence first. Classifications: **VERIFIED**, **PARTIALLY VERIFIED**,
**EXTERNALLY BLOCKED** (a real environmental constraint, not missing code),
**NOT DONE**.

---

## 1. Baseline reconciled

| Reported | Actual | Note |
| --- | --- | --- |
| `main` `45629532` | `45629532` at mission start | matches |
| production `67992319` | `67992319` | matches |
| release `v0.2.1-public-beta` | `37be539f…`, 298,920,431 B | matches |

The Mission 030.2 report's intermediate SHAs (`e71b8870`, `d4a835a5`,
`04a9837d`) are real commits on the same history; the branch advanced past
them. Owner data was never touched (1 user, 1 channel, 22 ideas, 1 recording,
105 migrations).

---

## 2. Completed fixes preserved

The Mission 030.2 capabilities are still present and tested: the test-only
fixture gate (`CLIPDESK_ALLOW_SAMPLE_FIXTURES`, default off, packaging fails
without it), channel-specific source planning, lightweight daily-parent
admission, durable retrieval checkpoints, restart-safe editions, per-install
database credentials with SCRAM host authentication, bundle resource sealing,
immutable release tooling, startup certification and local signup without an
invite. Full suite: **2361 passed, 3 skipped, 0 failed**.

---

## 3. Resource policies (gate A)

Five creator-facing modes now exist beside the legacy ones:

| Mode | Heavy on AC | Heavy on battery | Small model on battery | Remote heavy |
| --- | --- | --- | --- | --- |
| Battery Saver | yes | no | yes | no |
| Balanced | yes | no | yes | no |
| Performance | yes (higher limits) | no | yes | no |
| Hybrid | yes | no | yes | yes, only if authorized |
| Manual | yes | yes (user asked) | yes | yes, only if authorized |

`golden_time.inference_policy(capability, kind=…, model=…)` is the one decision
every inference path uses. It classifies the call's capability as lightweight
(`fast`, `reasoning`, `embedding`) or heavyweight, asks the router which model
the call will actually use, and checks that model's real footprint, the memory,
swap and load state, and the power source. Memory, swap and load safety are
never bypassed — including in Manual.

Measured on the real machine (`pmset`/`vm_stat`): a 4B at the 8,192-token
ideation window costs 3.9 GB, not the 12.6 GB the registry's 65,536-token
default implies. The policy uses the real window.

---

## 4. One shared inference gate (gate A)

Before this mission the opportunities slate called `run_ai` with no resource
check at all, so it ran a model on a machine that had just refused the research
call. Now:

- `intelligence._check_resources` consults the same policy for the topic run's
  stages, and evaluates the owner's explicit `CREATIVE_MODEL`/`SCRIPT_MODEL`
  rather than the router's quality-first default;
- `opportunities._send` consults it before generating, and records an honest
  `deferred: <reason>` instead of running;
- the daily edition's channel audit is reclassified from competitor intelligence
  (P5) to scheduled feed work (P4) so a fresh channel gets the context the feed
  is grounded in.

`tests/unit/test_resource_policy.py` (17 cases) pins the modes, the battery
rules, the small-model allowance, the Manual memory floor, the remote fallback
and the context-aware footprint.

---

## 5. A completed unattended daily edition (gate B)

Isolated install: fresh database, fresh `HOME`, one technology channel, three
differentiated interests, `deadline_minutes=60`, no manual endpoint call. The
Mac was on AC power and charging.

```
14:35:37  the app's own 300 s tick created channel_daily_reports 10d8b24a…
          trigger=scheduled state=waiting stage=await_context
14:39:38  context wait elapsed; three topic runs started (two in parallel)
14:39–14:53  retrieve → demand → cluster → gap → qualify → ideate → critique
          → gate → script → angle → validate → save
14:53:48  state=done  "3 opportunities selected"
```

Three runs, three differentiated interests, **109 retrieved records** from
GitHub issues (28), Hacker News (45), RSS (12) and Stack Exchange (24). The
report is `state=done` — not `partial` — with three qualified ideas:

| Title | Interest | Verdict | Score |
| --- | --- | --- | --- |
| Local AI Models Don't Need the Internet (Here's Why) | Local AI models | VIABLE | 86.25 |
| Why Your Code Breaks on Edge AI Without Changing Anything | Developer productivity | VIABLE | 82.5 |
| Why 2026's Game Awards Were Political (But You Didn't Notice) | Developer productivity | VIABLE | 72.5 |

Evidence: `evidence/completed-edition-report.json`,
`evidence/completed-edition-ideas.json`, `evidence/retrieved-evidence.json`,
`evidence/topic-runs.json`, `evidence/run-counters.json`,
`evidence/unattended-watch.log`.

**Honest quality note.** The third idea is off-topic for a technology channel:
the "Developer productivity tools" source plan is `technology, programming`, but
a general technology RSS feed also carried a Game Awards story and the idea
passed the gates. Relevance filtering is not tight enough; this is recorded,
not hidden.

The opportunities slate deferred honestly at 14:53:48 with "the qwen3:4b model
needs about 12.6 GB but only 12.0 GB is free" (the context-budget fix in §4
landed after this run and prices that call at ~5 GB).

**The same journey on the 030.3 code, from a brand-new install** (fresh database,
fresh `HOME`, no owner data):

```
GET  /auth/policy            → {"signup_open": true, "invite_required": true}
POST /auth/sign-up (no code) → 200, creator + private organization
POST /me/channels            → 200, technology persona
POST /me/channels/{id}/interests ×3 → 200
PUT  /me/channels/{id}/daily/settings → due=true
15:08:58  the scheduler created the edition unattended
15:29:48  state=done, "3 opportunities selected", 109 evidence records
```

Ideas: "Why My Terminal Goes Black When Using AI Coding Tools" (83.75), "Why Your
Local AI Model Isn't Loading in VS Code" (87.5), "Local AI Models Break on AMD
GPUs (And Why It's Not Your Fault)" (91.25) — all on-topic. Evidence:
`evidence/clean-user-journey.json`, `evidence/clean-user-edition-report.json`,
`evidence/clean-user-edition-ideas.json`, `evidence/clean-user-edition-watch.log`.
The recording → analysis → edit → export half of the journey is **NOT DONE**.

---

## 6. Battery-aware continuity (gate C)

The Mac's power source changed during the certification (AC → battery → AC as
the owner used it). Observed behaviour:

- the topic runs' `ideate` (an explicit 4B) **ran on battery** — the small-model
  allowance works;
- the opportunities slate **deferred** when memory was tight, with a plain
  reason recorded in `golden_time:last_defer`;
- a resource-blocked run is no longer counted as a stalled stop, so it resumes
  instead of being marked `attention_required`;
- the edition never duplicated itself across the power changes (one scheduled
  report per day, `is_due` + the unique index).

No hardware power management was changed.

---

## 7. Identities

| Fact | Value |
| --- | --- |
| `main` | `bf7dee95` (resource policy, context-aware footprint, completed editions) |
| Production | `67992319` (unchanged; no deploy authorized for this mission) |
| Release | `v0.2.1-public-beta` (`37be539f…`) |
| Owner database | intact |

---

## 8. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. Consistent resource-aware model admission | **VERIFIED** (one policy, 17 unit cases, real run) |
| B. Actual completed unattended daily edition | **VERIFIED** — `state=done`, 3 qualified ideas, 109 records |
| C. Battery-aware discovery continuity | **PARTIALLY VERIFIED** — small model ran on battery, heavy deferred, no duplicates; a controlled power cycle was owner-driven |
| D. Fresh differentiated creative concepts | **PARTIALLY VERIFIED** — two unattended editions produced 3 differentiated ideas each; the clean-user set was all on-topic, the seeded set had one off-topic; 5–7 not reached |
| E. Complete recording packages | **NOT DONE** |
| F. Real working demonstrations | **NOT DONE** |
| G. Automatic factual verification | **NOT DONE** here |
| H. Actual footage analysis | **NOT DONE** |
| I. Professional editing proposal | **NOT DONE** |
| J. One complete fresh playable video | **NOT DONE** |
| K. Complete clean-user journey | **PARTIALLY VERIFIED** — signup → channel → 3 interests → unattended edition (`done`, 3 ideas) on the 030.3 code; recording → analysis → edit → export not done |
| L. Secure database upgrade in packaged app | **PARTIALLY VERIFIED** — fresh + legacy paths proven against the bundled Postgres; not re-run inside a rebuilt artifact |
| M. Valid bundle signature integrity | **PARTIALLY VERIFIED** — seal fixed and verified; not in a published artifact |
| N. Immutable release enforcement | **VERIFIED** (tooling; no new publish) |
| O. Public deployment and verified download | **NOT DONE** — no deploy/publish authorized |

---

## 9. Final deliverables

| # | Deliverable | Evidence / status |
| --- | --- | --- |
| 1 | Actual completed unattended edition | `evidence/completed-edition-report.json` — `state=done`, 3 ideas |
| 2 | Fresh creative opportunities | `evidence/completed-edition-ideas.json`, `evidence/clean-user-edition-ideas.json` |
| 3 | Automatically prepared recording packages | **NOT DONE** — the pick payload names a method but does not yet prepare |
| 4 | Actual working visual demonstrations | **NOT DONE** |
| 5 | Automatic factual verification | **NOT DONE** here |
| 6 | Real footage analysis | **NOT DONE** |
| 7 | One complete playable video | **NOT DONE** |
| 8 | Clean-user journey | `evidence/clean-user-journey.json`, `evidence/clean-user-edition-report.json` — through the edition; no recording/edit/export |
| 9 | Resource-policy certification | `tests/unit/test_resource_policy.py`; `golden_time.inference_policy` |
| 10 | Secure database upgrade evidence | Mission 030.2 `scripts/audit-runtime-independence.sh` (fresh + legacy); not re-run in a rebuilt artifact |
| 11 | Corrected signed-bundle integrity | Seal fix verified by `codesign --verify`; wiring in `scripts/package-desktop.sh`; no published artifact |
| 12 | New immutable release URL | **NOT DONE** — no 0.3.0 publish authorized |
| 13 | Commit and production identities | `main` `3826f697`; production `67992319` |
| 14 | Exact remaining blockers | §10 |

---

## 10. Exact remaining blockers

1. **The owner's machine cannot hold the large creative model.** At the
   8,192-token ideation window the 27B needs ~19 GB; the machine has 11–16 GB
   free. The certification used an explicit 4B (`CREATIVE_MODEL=qwen3:4b`),
   which is why the yield is three ideas rather than five to seven and why one
   idea is weaker. This is a hardware limit, not a code defect.
2. **The owner's power source changes during a run.** The edition still
   completed, but a long run on battery defers its heavy stages. No unsafe
   power changes were made.
3. **The wider creative scope is not done**: automatic preparation, the three
   blocked concepts, demonstrations, factual verification, footage analysis, the
   editing proposal and one complete video.
4. **No 0.3.0 artifact is built or published.** The seal fix is in
   `package-desktop.sh`; building and publishing a successor needs a certified
   build and release authorization.
5. **Relevance filtering admitted one off-topic idea** (§5).
