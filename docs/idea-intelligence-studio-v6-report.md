# Idea Intelligence & Script Studio V6 — actual session report

Date: 2026-12-03 · Starting HEAD `f8f7487` (`main`) · Final HEAD `d350ffb`.
Not pushed or deployed in this pass (see §7).

This is a bounded pass against an 80-hour mandate. The P0 (the broken idea and
its root cause) was investigated against the **real owner database** and fixed.
The larger product surface (Script Studio, rebuild panel, five PDFs, journeys)
is **not** complete. Everything below is classified; nothing is invented.

---

## 1. P0 root cause — "AI Ethics: The Guardian's View on Superintelligence"

Found in the owner Neon database (read-only investigation):

| Field | Value |
| --- | --- |
| idea id | `9e1bd920-cd45-4292-9b2f-c42814701425` |
| status / version | `candidate`, `current_version 0`, `approved_version NULL` |
| script | `NULL`, `script_state = failed` |
| script_error | `the run's 300s execution budget was exhausted at the 'script:0' checkpoint` |
| run | `b0bf1a97-3483-48c4-b890-5efd2de4fbdc` |
| channel / topic | `9d926e14…` / `3b6d49f6…` ("tech") |
| evidence | 12 records (Guardian + BBC RSS); YouTube returned 0 evidence |

### What actually happened (from the run's persisted counters)

| Fact | Value |
| --- | --- |
| run status | `budget_exhausted` at `script:0` |
| queued time | **719 s** waiting for a worker/slot |
| active execution | **743 s** against a **300 s** budget |
| ideate | 88.95 s |
| angle | 70.14 s |
| **script:0** | **580.85 s** |
| longest single inference job | **339 s** (narration) |
| concepts qualified | 3; scripts written | 1 |

The run did **not** fail to dispatch a script. It dispatched script generation
for the first concept, and that one stage ran 580 s — the parent deadline was
never propagated into the remote inference call (`remote_worker_wait_seconds`
defaults to 600). When the script finally finished, the budget check before the
*next* script raised `budget_exhausted`, and concepts 1 and 2 (Nvidia, AI
Ethics) were marked `failed` with that reason. So the idea is truthful in the
database; the defect is that **one unbounded inference call consumed the entire
budget**, and the UI presented the unfinished idea as a recommendation.

### Contributing defect
The first concept's script also contained an **invented mock interview**
("Google Spokesperson: … / Parent: …"). The deterministic claim validator
correctly flagged those as `CREATOR_VERIFICATION_REQUIRED`, but the idea still
shipped as `script_state = ready` with a complete-looking script.

## 2. Fixes shipped this pass

| Fix | Classification |
| --- | --- |
| Propagate the run's wall-clock deadline into every remote inference call (`ai.set_research_deadline` → `run_ai` clamps `wait_seconds`; no dispatch when the budget is spent) | IMPLEMENTED / UNIT_TESTED |
| Do not start a script unless ≥ `min_script_budget_seconds` (150 s) remains — a script that cannot finish is never started | IMPLEMENTED / UNIT_TESTED |
| Skip the expensive competing-angles stage when the remaining budget is needed for the first complete script | IMPLEMENTED / UNIT_TESTED |
| `BudgetExhausted` carries a truthful reason (e.g. "only 131s of the 300s budget remained") | IMPLEMENTED / UNIT_TESTED |
| "Approve as claim-free" now requires a script that passes the completeness bar | IMPLEMENTED / UNIT_TESTED |

Regression tests: `test_agent_control.py` (script-budget guard, inference
deadline clamp, no-dispatch-when-spent), `test_claim_resolution.py`
(claim-free requires a complete script). Full unit suite: see §8.

## 3. What this does and does not fix

It stops the silent overshoot: a run can no longer spend 743 s on a 300 s budget
and it will not start a script it cannot finish. It does **not** make the local
14B model fast enough to write a 580 s script inside 300 s. On the measured
run, the narration call alone was 339 s. Hitting "first complete script in
300 s" requires a faster model or a more compact generation strategy, measured
on the owner's Mac — reported honestly as **BLOCKED / UNFINISHED**, not papered
over by raising the deadline.

## 4. Not done (mandate §44 checklist is largely unmet)

The completeness contract (§5), the atomic `COMPLETE_DRAFT` gate (§7), the
one-idea-first pipeline (§8), the creative feasibility gate (§11), the rebuild
panel (§19), the premium idea-detail information architecture (§20–§23), the
research/creative/production/publishing tabs (§25–§28), the platform-compliance
inspector (§29), the five PDF types (§31), the dashboard separation (§35), and
all browser journeys (§38–§42) are **UNFINISHED**. The existing `IdeaDialog`
(create.tsx) remains the idea surface; no second engine was created.

## 5. Security / integrity notes

- Read-only investigation only; no owner rows were modified.
- No new credentials; no provider calls beyond the documented 0-credit
  SocialCrawl balance check.
- The exposed SocialCrawl and GitHub tokens from earlier in this session
  remain exposed in the transcript and should be rotated.

## 6. Owner-dependent blockers

A faster creative model (or acceptance of a longer first-script budget),
real owner media, and human creative judgement are required to finish §4.

## 7. Verification performed

| Gate | Result |
| --- | --- |
| `pytest tests/unit` | **594 passed, 2 skipped** |
| Owner-DB investigation | read-only; run `b0bf1a97` counters, 3 ideas, 10 inference jobs |
| New regression tests | script-budget guard, inference deadline clamp, no-dispatch-when-spent, claim-free script requirement |

## 8. Deploy status

Not deployed in this pass. The production VPS is at `5f39ede`; deploying
`d350ffb` requires the same authorized pull/build/reload used earlier, and the
working tree still carries another session's uncommitted edits. Nothing was
pushed.
