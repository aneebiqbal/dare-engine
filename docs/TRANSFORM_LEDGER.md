# Clipdesk 3.0 — Script-first transform ledger

Integration owner: this working tree (`~/Desktop/products/clipdesk`).
Started: 2026-12-07. Coordinate with parallel worktrees; do not overwrite their
uncommitted files. Prefer landing changes on `main` through reviewed commits.

## Phase status

| Phase | Status | Notes |
| --- | --- | --- |
| 1 Audit | done | See keep/consolidate/remove below. Production inventory measured. |
| 2 Creative path | done | 10 private premises → 1 visible script; private concepts stay in `creative_candidates`. |
| 3 Channel persona | done | Creative preference fields on persona; audit stays background/bounded. |
| 4 Creative quality | done | Tournament prompt requires distinct mechanisms; rejects generic packaging. |
| 5 Human narration | done | SYSTEM + NARRATION_SYSTEM rewritten for spoken human voice. |
| 6 Performance | done (architecture) | One script/mission; compact 10-premise tournament; auto exploratory flood off. Live wall times still device-bound — not fabricated. |
| 7 Scripts workspace | done | Channel selector, archive view, priority actions, full-width library. |
| 8 Creator priority | done | `/prioritize`, `/resume-script`, `/pause-script` + Scripts UI controls. |
| 9 Recover inventory | done | Restored 8 curated archived ready BP scripts → 10 active ready. Archive view for the rest. |
| 10 Simplify + certify | done (code) | Nav Create → Studio → Advanced; Activity collapsed by default. Live browser cert of the new Scripts UI awaits deploy of this tree. Production data recovery already verified on the live DB. |

## Stabilization log

### 2026-12-08 — green main restored after the snapshot merge

- The merged working-tree snapshot (`6b67552`) left eight research/perf tests
  red: they still asserted batch behaviour (three-to-six developed concepts,
  two scripts per run) while the script-first contract pins
  `TARGET_CANDIDATES = 1`, `DEVELOPED_CEILING = 2`, `MAX_SCRIPTS_PER_RUN = 1`.
- Repaired by the integration owner in `c0ca69e` / `c57ae6f` (no assertions
  deleted; the real invariants — one pass when something qualifies, one funded
  script, save-before-write, progressive states, reported failures — are kept).
- Verified on a clean `origin/main` checkout: `tests/unit tests/security`
  **2002 passed, 3 skipped**; `tsc --noEmit` clean; production web build
  succeeds.
- Measurement caveat: the local Docker test database stops when the Mac sleeps.
  Two apparent regressions (a treatment test, a 13-minute stall) were only
  connection-refused from that. Start `docker compose -p clipdesk-test
  -f docker-compose.yml -f docker-compose.test.yml up -d db` before certifying,
  and never read a pool timeout as a code failure.

## Production inventory (2026-12-07, live DB)

| Channel | Active ideas | Archived | Ready scripts | Generating |
| --- | --- | --- | --- | --- |
| Breakthrough Pulse | 45 | 28 | 3 | 0 |
| Clipdesk | 4 | 0 | 0 | 2 |
| hasnifx | (present) | | | |
| Buzzing FX / Scout | not present as named channels | | | |

Root cause confirmed: the pipeline stocks concepts as creator-visible ideas and
only occasionally finishes a script. Most BP titles are near-duplicate AI / game
experiments without narration.

## Stage map (channel → script)

| Stage | Module | Consumes | Produces | Model calls | Used? | Decision |
| --- | --- | --- | --- | --- | --- | --- |
| Channel attach | `creators.add_channel` | name/ref/persona | `creator_channels` row | 0 | yes | **Keep** |
| Onboarding audit | `channel_context.start_audit` | channel + YT public | versioned context | ≤1 | yes, but blocks UX | **Simplify** — never block usability; lightweight first |
| Personas | `channel_personas` | creator edits | versioned persona/strategy | 0 | yes | **Keep** + editable preferences surface |
| Topic / daily | `channel_research`, `daily_pipeline` | channel interests | `topics` + research jobs | 0 enqueue | yes | **Keep** durable queue |
| Retrieval | `intelligence.collect_evidence`, connectors | topic | evidence records | 0 (HTTP) | yes | **Keep**; no per-concept re-research |
| Knowledge extract | `knowledge.py` | top pages | `evidence_items` | 0 | yes | **Keep** |
| Premise tournament | `run_premise_tournament` | evidence | 6–10 compact premises in `creative_candidates` | 1 | partial (was off for standard) | **Consolidate** — always for creative missions; compact only |
| Full ideation | `generate_with_user` / `ideate` | evidence + steer | 4 developed concepts | 1–2 | yes but over-delivers | **Simplify** — develop 1 winner (+ optional refine) |
| Critique | `creative.critique` | shortlist | defects | 0–1 (off by default) | optional | **Keep** off by default |
| Gate + save | `run_topic` gate | qualified | many `video_ideas` | 0 | floods library | **Simplify** — only winner is creator-facing |
| Candidate recovery | `candidate_recovery.recover` | stored candidates | exploratory ideas | 0 | floods desk | **Simplify** — auto off; manual/admin only |
| Auto develop | `candidate_recovery.auto_develop` | best concept | one script job | via script writer | yes | **Keep** (one flagship) |
| Script write | `scripts.generate_full_script` / `ideas.execute_script_job` | idea + evidence | narration (+ deferred package) | 1–4 | yes | **Keep**; narration visible before package |
| Package fill | `script_package.v2` | saved script | titles/thumb/PDF fields | 0–1 | yes | **Keep** deferred |
| Story treatment | `storytelling` | script | filming notes | 1 | secondary | **Keep** after narration |
| Golden Time | `golden_time` | device load | admission | 0 | yes | **Keep** |
| Priority | jobs / interests | creator | schedule order | 0 | incomplete for scripts | **Add** unified creator priority |

## Keep / consolidate / simplify / remove

**Keep:** durable jobs, RLS/ownership, Golden Time, creative_candidates store,
deterministic creative gates, deferred packaging, live script session, Scripts
workspace shell, model registry creative routing, SearXNG evidence path.

**Consolidate:** one creative mission path (standard/autonomous) → 10 private
premises → rank → 1 developed winner → 1 script. Complete/deep remain wider for
power users.

**Simplify:** nav (primary Today → Scripts → Production → Shorts); Activity
collapsed by default; stop auto exploratory idea delivery; channel usable before
deep audit.

**Remove (after dependency check):** nothing wholesale this sprint. Do not delete
ideation, critique, or recovery modules — retarget them. Ideas/Research/Lab stay
as advanced routes, not primary nav.

## Decisions locked this sprint

1. A creative mission completes when one channel-specific script is readable.
2. Internal concepts live in `creative_candidates`; they are not Ideas inventory.
3. Creator-facing scripts archive only by explicit user action (or inspectable rule).
4. User-requested script work outranks autonomous discovery.
5. No second creative engine; extend `intelligence` + `scripts` + Scripts UI.
