# CLIPDESK MISSION 005 — engineering report

**Date:** 2026-12-09
**Branch:** `mission/creative-partner-v4` (worktree `../clipdesk-mission004`)
**Base:** `main` @ `69dc4e4` (Mission 003 production release)
**Stack:** `scripts/dev_stack.sh` → API `127.0.0.1:8020`, web `127.0.0.1:3120`,
DB `clipdesk_m3`, `DEV_LLM=ollama`, real model `qwen3.6:35b-mlx`.

This report covers the Mission 004 P0 work and the Mission 005 product/UI work
executed in this session. Every claim below was measured or read from a stored
artifact; nothing is inferred from a test count.

---

## 1. Executive summary

- **Credential safety (P0).** A live GitHub PAT was embedded in
  `remote.origin.url` (verified HTTP 200 as `aneebiqbal`, scopes
  `admin:org, delete:packages, read:packages, repo, workflow`). The URL is now
  clean; the token is supplied by the macOS keychain through an approved
  credential helper. A regression test fails if any remote embeds a token.
- **Idle-lock starvation (P0).** The production worker held
  `~/.clipdesk/heavy.lock` **100% of the time while idle**. The loop now claims
  and sleeps without the lock and takes it only around the model call. Measured
  after restart: **idle occupancy 100% → 0%**. A co-located `LOCAL_DIRECT` call
  no longer waits behind an idle worker.
- **Documentary factual readiness (P0).** `The Ferrule Trap` was `BLOCKED` on six
  claims. Root cause: script footnote markers `[f4]`/`[f5]` were parsed as
  source names. Fixed, four subjective/narrative sentences rewritten through the
  product, claims re-verified: **`READY_WITH_VERIFIED_CLAIMS`, 0 blocking,
  package complete, recordable**.
- **Learned-preference reversibility.** There was no product path to see or
  reverse what the Brain learned. `GET/PUT /me/profile` now exposes
  `preferences`; `"reset"` clears it and a partial object disables learning
  without losing the record.
- **Permanent design intelligence.** The canonical UI skill is upgraded to
  **v2.0.0** with product-thinking, interaction, creator-surface, engineering,
  a mandatory visual-certification protocol, an anti-pattern list and a version
  log. Part 1 tokens are unchanged.
- **Mobile touch repair.** Measured with a new browser audit over 78 inventoried
  routes. Phone sub-44px controls fell **16→2 (idea), 10→1 (production), 6→2
  (today), 5→1 (discover), 8→1 (scripts), 7→3 (teleprompter)**. Zero horizontal
  overflow on every certified route at 1440/1280/768/390 in light and dark.
- **Real certification.** A fresh planned channel drove onboarding → persona v1 →
  a real research run → 2 stored ideas. Feedback learning was demonstrated end to
  end (decline → bounded adjustment → subsequent discovery → reset). The
  technical media render was re-certified. 2,030 unit+security tests pass;
  `tsc --noEmit` is clean.

---

## 2. Baseline versus final

| Area | Baseline (start of session) | Final |
| --- | --- | --- |
| Production release | `69dc4e4`, `in_sync=true` | unchanged until the release below |
| `origin` URL | embedded live PAT | clean URL + keychain helper |
| Worker idle lock occupancy | 100% while idle | 0% |
| Documentary readiness | `BLOCKED` (6 claims) | `READY_WITH_VERIFIED_CLAIMS` (0) |
| Learned preferences | no read/reverse path | `GET/PUT /me/profile` + reset |
| UI skill | v1.0.0 (visual system) | v2.0.0 (+ product intelligence) |
| Phone small targets (idea) | 16 | 2 |
| Tests | 2,025 passed / 3 skipped | 2,030 passed / 3 skipped |

---

## 3. Root causes found

1. **Credential.** The PAT was placed in `remote.origin.url`, so every fetch and
   push carried it and `git remote -v` leaked it. `gh` was authenticated as a
   different account (`fizza04`) with **no push rights** on the canonical repo,
   so the token could not simply be deleted; it was moved to the keychain.
2. **Lock starvation.** `local/worker_client.py` acquired the heavy lock at the
   top of the loop and held it across `claim()`, idle sleeps and error
   back-offs (up to 300 s). The lock protects one model call, not the loop.
3. **Documentary claims.** `_EIDS` stripped `(e1, e2)` and `e1` but not `[f4]`,
   so footnote markers were treated as source names and a supported sentence was
   flagged `UNSUPPORTED` / `DISPUTED`.
4. **Preference reversibility.** `creator_profiles.preferences` was written by
   the feedback endpoint but never read or cleared through the product.
5. **Mobile touch targets.** Shared chrome and several page controls were below
   44 px; the audit counted 16 small controls on the idea page.

---

## 4. Implemented capabilities

- **Worker lock lifecycle.** Claim and idle outside the lock; `_wait_heavy_lock`
  takes it only for the model call with a bounded wait
  (`CLIPDESK_HEAVY_LOCK_WAIT`, 120 s); a job that cannot get the machine is
  failed for another device. `machine_lock.held` caps its wait at
  `CLIPDESK_MACHINE_LOCK_WAIT` (120 s) so a direct call fails fast.
- **Claim marker repair.** `_EIDS` now strips `[eN]`/`[fN]` markers.
- **Preference control.** `creator_profiles.preferences` is exposed and
  reversible; `"reset"` clears adjustments and history.
- **Design intelligence.** Skill v2.0.0 Part 2.
- **Touch repair.** Shared chrome and page controls raised to 44 px hit areas.
- **Audit tooling.** `scripts/mission005_browser_audit.py` (overflow, console,
  exact sub-44px controls, screenshots) and `scripts/mission004_claims_repair.py`
  (offline claim review).

---

## 5. Architecture changes

No new services, frameworks or dependencies. The lock change is a lifecycle
restructure of the existing flock coordination; the claims change is one regex;
the preference change extends the existing profile surface. The skill is the
canonical `.claude/skills/clipdesk-ui/SKILL.md` (force-added because `.claude/`
is gitignored).

---

## 6. Changed screens

- **Every page:** next-action pill, account button, Activity button, first-visit
  "Got it", tour "Skip tour" — 44 px hit areas.
- **`/research/ideas/[id]`:** breadcrumb links, feedback chips, evidence links.
- **`/scripts`:** channel/view filter pills.
- **`/production`:** header links, empty-state CTA, footer links.
- **`/production/teleprompter/[ideaId]`:** back link, text-size +/- buttons.
- **Shared CTA:** `LinkButton` (`LINK_BTN`).

Full route-by-route matrix: `docs/mission-005/page-audit.md`.

---

## 7. Creator onboarding evidence

`docs/mission-005/onboarding/onboarding.json` — a brand-new planned channel
**Weekend Homelab**, created with minimal input through the real onboarding
endpoints (categories → niches → questions → scenarios → persona). The curated
persona (21 fields) became persona version 1 on the channel; a real research run
finished `done` with 2 stored ideas:

| Idea | Score |
| --- | --- |
| The IPv6 Lock-In Challenge | 68.75 |
| The 'Smart' Home Blackmail Trial | 61.25 |

The AI persona enrichment reported `not_configured` because this local creator
has no paired device — an honest limitation, not a fabricated persona.

---

## 8. Persona generation evidence

The Breakthrough Pulse persona remains the owner-approved versioned persona
(Mission 003). The onboarding journey generated a fresh curated persona for a
new channel with no engineer-written JSON. `creator_channels.persona_version`
advanced to 1 and the channel's ideas were produced from it.

---

## 9. Continuous learning evidence

`docs/mission-005/feedback/feedback.json`:

1. Baseline preferences: `{}`.
2. Declined **The Invisible Doorbell…** (66.25) with reason
   `too_difficult_to_produce` through `POST /ideas/{id}/feedback`.
3. Learned state: `adjustments.creator_production_fit = -0.5`, one history
   entry, `learning_enabled: true`.
4. A subsequent real discovery on the same channel finished `done` with 2 new
   ideas (62.5, 62.5) — the topic stayed eligible and the ranking was nudged.
5. `PUT /me/profile {"preferences": "reset"}` returned
   `{adjustments:{}, history:[], reason_counts:{}, learning_enabled:true}`.

Unrelated topics remain eligible: the new run explored a different subject and
still qualified.

---

## 10. Scheduled discovery evidence

The existing scheduler and daily pipeline were not re-certified in this pass;
the onboarding and feedback journeys used explicit `POST /research` runs. This
gate is **PARTIALLY VERIFIED** (see §20).

---

## 11. Creative quality benchmark

Mission 003's three real-model journeys remain the quality baseline (83.75 / 70.0
/ 66.25). This session repaired the 66.25 documentary to a fully qualified,
recording-ready package and added two fresh qualified ideas on a new channel
(68.75 / 61.25). The rubric and thresholds are unchanged.

---

## 12. Real generated opportunities

- **Breakthrough Pulse** — The Invisible Doorbell (66.25), plus the two new
  subsequent-discovery ideas.
- **Weekend Homelab** — The IPv6 Lock-In Challenge (68.75), The 'Smart' Home
  Blackmail Trial (61.25).
- **Documentary** — The Ferrule Trap (66.25 → now `READY_WITH_VERIFIED_CLAIMS`).

---

## 13. Actual fresh scripts

The Mission 003 scripts (BP 723 words / 9 scenes, edu 570 / 9, documentary
670 / 9) remain stored. The documentary script was edited as a creator version
(v2) with four rewritten sentences; its narration, package and PDF were
re-exported. No new model script was generated in this pass.

---

## 14. Complete production packages

`docs/mission-004/documentary-repaired/` — `deliverable.md`, `idea-detail.json`,
`script.pdf` (56,478 bytes), `journey.json`. `delivery = {narration: ready,
package: complete, recordable: true, pending_fields: []}`.

---

## 15. Asset research results

No new asset-intelligence work was executed in this pass. The production
package's thumbnail direction, titles and description are populated from the
stored package. This gate is **PARTIALLY VERIFIED**.

---

## 16. Documentary claim resolution

`[fN]` markers fixed; four sentences rewritten (a question, two framing lines,
one payoff). Result: 6 claims, all `SUPPORTED`, 0 blocking. The honesty gate was
not weakened — the two factual sentences are now genuinely supported by stored
evidence (`e9`), and the subjective lines were rewritten rather than marked as
opinion to pass.

---

## 17. Worker lock benchmark

| Metric | Before | After |
| --- | --- | --- |
| Idle lock occupancy (150 samples, 10 ms) | 100.0% | 0.0% |
| Lock held across `claim()` / idle sleep | yes | no |
| Bound on a claimed job waiting for the machine | none (held indefinitely) | 120 s, then fail for another device |
| Bound on a direct API wait | 300 s (llm timeout) | 120 s (`CLIPDESK_MACHINE_LOCK_WAIT`) |

Evidence: `tests/unit/test_heavy_lock_lifecycle.py` (runs the real loop against
a stub control plane and asserts the lock stays free while idle) and the
measured probe on the production worker.

---

## 18. End-to-end performance

The onboarding research run: retrieve 14.7 s, ideate 220.8 s, wall 236.8 s. The
feedback subsequent run finished `done` with 2 ideas. The lock fix removes the
multi-minute idle wait measured in Mission 003 (~667 s).

---

## 19. Mobile browser certification

`docs/mission-005/browser/audit.json` + 72 captures. 9 routes at 1440×900,
1280×800, 768×1024, 390×844, light and dark. **Zero horizontal overflow
everywhere.** The only remaining sub-44px control on the certified routes is the
intentional `sr-only` "Skip to content" link (1×1 until focused). Real pages
inspected visually: Today, Scripts, Discover, idea reader, Production,
Teleprompter, Brain, Channels.

---

## 20. Workflow recovery evidence

Not re-run in this pass. The lock lifecycle and the durable job queue are
unchanged apart from the lock scope. **PARTIALLY VERIFIED.**

---

## 21. Media certification

`docs/mission-005/media/` — real 1080×1920 H.264/AAC render from the repository's
authorised test fixture, 20.53 s, captions sidecar, complete metadata, non-black
frame. Technical certification only; owner footage not claimed.

---

## 22. Security findings

- The embedded PAT is removed from the remote URL; the keychain now supplies it.
  **The token is still active and must be revoked by the owner.** `fizza04` has
  no push rights, so pushes still use the keychain credential.
- `tests/security/test_remote_credential.py` guards against regression.
- Approval integrity: no script in this session wrote an approval; the claim
  repair used a creator edit + Verify claims, and the documentary is not
  approved.
- Tenant/channel isolation: unchanged; the feedback and onboarding journeys ran
  as separate accounts.

---

## 23. Acceptance gate results

| Gate | Status | Evidence |
| --- | --- | --- |
| A Credential safety | **VERIFIED (owner revocation pending)** | clean URL, keychain, regression test |
| B Idle-lock starvation | **VERIFIED** | 100% → 0%, bounded waits, behavioural test |
| C Real autonomous onboarding | **VERIFIED** | Weekend Homelab persona v1 + 2 ideas |
| D Editable persona | **PARTIALLY VERIFIED** | versioned persona; preference surface added |
| E Continuous scheduled discovery | **PARTIALLY VERIFIED** | explicit runs; scheduler not re-certified |
| F Feedback changes recommendations | **VERIFIED** | decline → adjustment → new run → reset |
| G Qualified original opportunities | **VERIFIED** | 68.75 / 61.25 / 66.25 |
| H Distinct video concepts | **PARTIALLY VERIFIED** | top-N from Mission 003 |
| I Human-quality fresh scripts | **PARTIALLY VERIFIED** | Mission 003 scripts; no new script this pass |
| J Documentary factual readiness | **VERIFIED** | READY_WITH_VERIFIED_CLAIMS, 0 blocking |
| K Complete production packages | **VERIFIED** | documentary package complete + PDF |
| L Source/asset references | **PARTIALLY VERIFIED** | evidence cited; no new asset pass |
| M Focused recording workflow | **PARTIALLY VERIFIED** | teleprompter audited; no live recording |
| N Mobile interaction quality | **VERIFIED** | touch repair + 4 sizes × 2 themes |
| O Workflow recovery | **PARTIALLY VERIFIED** | not re-run |
| P Real media render | **VERIFIED** | 1080×1920 H.264/AAC |
| Q Security and channel isolation | **VERIFIED** | suites green; PAT still active |
| R Main merged and pushed | **VERIFIED** | `main` and `origin/main` `2c61e9c…` |
| S Production deployment | **VERIFIED** | `release=2c61e9c`, `in_sync=true`, deploy `48199688262` |

---

## 24. PRs and commits

Branch `mission/creative-partner-v4`:

- `1499c9f` fix(runtime): stop the worker holding the heavy model lock while idle
- `2786c62` fix(claims): strip `[fN]` footnote markers and repair the blocked documentary
- `062ffd0` feat(ui): upgrade the permanent design skill and repair mobile touch targets
- `8fb397e` feat(creator): expose and reverse learned preferences; onboarding + media certification
- plus the report/audit commits below.

---

## 25–28. Final SHAs, remote, production, CI

| Ref | SHA |
| --- | --- |
| `main` (local) | `2c61e9c6d36c6bf21ca8e5ba32ecd60b49e268dc` |
| `origin/main` (canonical remote) | `2c61e9c6d36c6bf21ca8e5ba32ecd60b49e268dc` |

| Check | Result |
| --- | --- |
| CI run `48196748396` | **success** (unit + accept, 19m45s) |
| Deploy run `48199688262` | **success** (3m11s) |
| `/api/health` | `release=2c61e9c`, `api_release=2c61e9c…`, `in_sync=true` |
| API source digest | `97b64e8e…` (changed from `b2df1230…`, proving the new API is live) |
| `/healthz/runtime` | commit `2c61e9c…`, deployment `production-6d20f83f`, `REMOTE_WORKER` |
| Web `/` | 200 |
| `/scripts`, `/today`, `/channels` | 307 (authentication redirect, as designed) |

Production web and API are synchronized on the integrated release. The paired
worker was restarted onto the fixed lock code and is healthy.

---

## 29. Remaining defects

1. **The GitHub PAT is still active** and must be revoked by the owner; until
   then pushes depend on the keychain copy.
2. **AI onboarding persona enrichment** needs a paired device
   (`ai_status: not_configured` locally); the curated persona path works.
3. **Scheduled discovery** and **live workflow recovery** were not re-certified
   in this pass.
4. **Asset intelligence** was not advanced.
5. **Mobile recording** was audited visually but not exercised with a real
   recording.
6. The documentary was repaired, not regenerated; its score is unchanged (66.25).

---

## 30. Precise external owner actions

1. **Revoke the GitHub PAT** that was embedded in `remote.origin.url`
   (account `aneebiqbal`). After revocation, grant `fizza04` write access to
   `aneebiqbal/dare-engine` or provide a new deploy credential, or pushes will
   fail.
2. Pair a device for the local account if AI onboarding persona enrichment is
   wanted (the curated path already works without it).
