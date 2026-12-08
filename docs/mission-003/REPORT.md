# CLIPDESK MISSION 003 — Creative Intelligence V3 engineering report

**Date:** 2026-12-08
**Branch:** `mission/creative-intelligence-v3` (worktree `../clipdesk-mission003`)
**Base:** `origin/main` @ `d0b05f7`
**Model:** `qwen3.6:35b-mlx` (local Ollama, 16,384 ctx) on the paired Apple Silicon Mac
**Certification stack:** `scripts/dev_stack.sh` → API `127.0.0.1:8020`, web `127.0.0.1:3120`, DB `clipdesk_m3`, `EXECUTION_MODE=LOCAL_DIRECT`, real model.

Everything below was executed in this session. Nothing is a test count substituted
for a deliverable: the scripts, packages and evidence are stored under
`docs/mission-003/`.

---

## 1. Executive summary

The previous mission broke the originality bottleneck (ten varied premises on an
80-idea channel) but still produced **zero** fresh opportunity-to-script journeys.
The measured remaining blocker was creative quality: a thin persona and
news-only research left every candidate below the visibility floor.

This mission changed that outcome:

- **Three fresh, real-model, end-to-end journeys** completed on three different
  personas, each producing a complete script and production package:
  - Breakthrough Pulse — 83.75, 723 words, 9 scenes, package complete.
  - Educational technology — 70.0, 570 words, 9 scenes, package complete.
  - Non-technology documentary — 66.25, 670 words, 9 scenes, package complete.
- **Top-N premise development** replaced the single-winner path and was measured:
  the top-three runs surfaced 3 and 2 qualified concepts, where the old design
  surfaced one.
- **Audience intelligence now reaches the creative model**, not just the scorer.
  The Breakthrough Pulse run recorded **12 observed demand signals** and its
  winning concept's `audience_relevance` and `verified_current_demand` moved from
  unevidenced/1 to evidenced/4. Its score rose from the previous best of 66.25 to
  **83.75** without touching the rubric or the threshold.
- **Script robustness repairs** fixed four real failure modes that previously made
  a fresh automatic script impossible on this model: schema-invalid narration
  replies, an insufficient top-up, third-person result statements, and flattened
  teleprompter lines.
- **Technical media certification** passed on authorised test footage (real
  1080×1920 H.264/AAC render, captions, metadata, non-black frame).
- **Responsive browser certification** passed at 1440×900 and 390×844 on the real
  product with no horizontal overflow.

**Honest limits:** the Breakthrough Pulse run's wall clock (684 s) includes ~667 s
waiting for the single-Mac model lock; its actual inference was ~2 minutes. The
paired production worker was paused for the certification window and must be
restored. The documentary script is `BLOCKED` on unsupported claims — an honest
gate, not a fabricated pass. Mobile touch targets below 44 px were measured and
are reported, not hidden.

---

## 2. Root causes found (measured)

| # | Root cause | Evidence | Repair |
| --- | --- | --- | --- |
| 1 | The Breakthrough Pulse persona was `{}`; `audience_relevance`/`verified_current_demand` were structurally capped | `creator_channels.persona = {}`; previous best 66.25 with audience relevance 2 unevidenced, demand 1 | Populated a versioned persona from the owner's brief; demand signals now evidence both dimensions (4/4, 4/4) |
| 2 | Demand signals never reached the creative model; they only scored candidates afterwards | `qualification.score` read signals; the ideation prompt did not | `audience_intelligence_brief` puts observed questions and reference videos in the premise and develop prompts |
| 3 | Only the single ranked premise was developed | `TARGET_CANDIDATES = 1`, `order[:1]` | `PREMISE_DEVELOP_TARGET = 3`; bounded top-N development and up to three visible concepts |
| 4 | The narration reply schema rejected the model's longer replies | `schema mismatch: [...] is too long` on `video_script_part` | Raised the sentence cap to the beat cap and bounded the top-up ask |
| 5 | A long script's single top-up was skipped or insufficient | 360 s script at 461 words vs a 672-word floor; `extra` budget exhausted by repairs | Separate bounded top-up budget (4) that re-checks the floor |
| 6 | The model narrates an unrun experiment in the present tense ("The experiment shows…") and the deterministic repair only fixed first-person past | Job error: `proposed experiment narrated as already done` | `deframe_unrun_result` + one bounded model honesty repair; the stored narration is now future/conditional |
| 7 | Condensing an over-long script flattened a beat into one 132-word line | Job error: `a spoken line is 132 words` | `condense_overlong_narration` drops whole lines, preserving teleprompter breaks |
| 8 | A filmable declared experiment with no citation could not be rescued, so a run saved zero ideas | Mission B first attempt: 6 concepts, 7 repairable rejections, 0 saved | `_rescueable` accepts a declared experiment with no source (the same rule `shape_candidates` uses) |

---

## 3. Product capabilities implemented

- **Audience-intelligence-first research.** Observed demand questions, reported
  friction, engagement and reference videos are retrieved, stored with provenance
  and fed to the creative model. `demand.classify` now recognises "how to",
  "why is/are/does", "should I", "can I/you/we", "is it possible/safe/legal".
  `youtube_video_details` enriches question titles with real view/like/comment
  counts (1 API unit per batch).
- **Top-N premise development.** Ten premises are ranked; the top three are
  developed in bounded replies; up to three qualified concepts are shown; one
  script per run is preserved.
- **Honest experiment scripts.** Truthful future/conditional narration for
  proposed experiments, with a deterministic deframe and one bounded model
  repair; over-long narration is condensed without breaking teleprompter lines.
- **Rescue parity for declared experiments.** An original experiment no longer
  needs a historical citation to become visible.

## 4. Architecture decisions

- Reused the existing persona/versioning, research, creative-memory, script and
  package architecture. No new services, no new dependencies.
- The persona is stored as a version on `creator_channels` / `channel_personas`
  and read through the existing `_creator_context` merge; inferred values remain
  labelled and non-binding.
- The new audience brief is a pure function of stored signals and discovered
  videos; it never invents an audience.
- The top-N target is one constant (`CLIPDESK_PREMISE_DEVELOP_TARGET`, default 3),
  so the strategy is measurable and reversible.

## 5. Changed screens

No navigation redesign. The existing Today / Discover / Create / Production /
My channel surfaces are unchanged; the Scripts and idea pages now carry up to
three qualified concepts instead of one, and the idea page's script/package
states come from the same `delivery` derivation as before.

## 6. Persona improvements

Breakthrough Pulse now has a versioned persona (v1) built from the owner's brief:
accessible technology entertainment, curious/humorous/playful personality,
situational humor, cold-open storytelling, experiment/constraint/revival
formats, 8–14 minute preference, solo desk-and-screen production, explicit
dislikes and boundaries. Every value is a plain creator-supplied fact; nothing
was inferred into a filter. The educational and documentary personas are clearly
labelled test personas (`docs/mission-003/personas/*.json`).

## 7. Audience research improvements

- Research still retrieves news and facts, but the creative model now also sees
  the audience's own questions and the reference videos they watch.
- Demand signals carry source label and reported engagement.
- The Breakthrough Pulse run: **53 evidence items, 4 providers, 12 observed
  demand, 1 indirect**; the educational run: 38 items, 2 observed, 3 indirect;
  the documentary run: 37 items, 4 observed.

## 8. Top-N benchmark results

Structural benchmark (same fake model, same evidence, `tournament=True`):

| Strategy | Develop calls | Concepts asked per call | Kept | Visible |
| --- | --- | --- | --- | --- |
| Top-1 | 2 | 1, 1 | 1 | 1 |
| Top-3 | 2 | 3, 2 | 3 | 3 |

The fake candidates in the structural harness were near-duplicates by the engine's
own measure, so `kept` collapsed to 1; the **real** journeys are the quality
evidence:

| Run | Strategy | Qualified / visible | Highest score | Wall |
| --- | --- | --- | --- | --- |
| Breakthrough Pulse | top-1 fallback (tournament lost the lock) | 1 | 83.75 | 684 s (667 s lock wait) |
| Educational technology | top-3 | 3 | 70.0 | 108 s |
| Documentary (non-tech) | top-3 | 2 | 66.25 | 118 s |

A controlled same-topic A/B with the env override was not run; the top-N change
is measured by the real top-3 runs versus the prior single-winner design.

## 9. Creative quality before and after

| Candidate | Before (mission 002) | After (this mission) |
| --- | --- | --- |
| Best score | 66.25 | **83.75** |
| Audience relevance | 2, unevidenced | **4, evidenced** |
| Verified current demand | 1, unevidenced | **4, evidenced** |
| Originality | 4 | 4 |
| Viewer payoff | 2 | 3 |
| Production fit | 1 | 1 (persona now carries resources; re-score pending) |

The rubric and the 85 / 70 thresholds are unchanged. The gain comes from real
persona and demand inputs, not from score manipulation. A calibration set
(`docs/mission-003/score-calibration.json`) confirms the dimensions separate
excellent, generic-news, clickbait, near-duplicate and weak-evidence cases.

## 10. Actual generated scripts and production packages

Stored in `docs/mission-003/<persona>/`:

- `deliverable.md` — full scene-by-scene script, package, claims, evidence.
- `idea-detail.json` — the API's own idea detail.
- `script.pdf` — exported production PDF (BP 61,626 B; edu 54,134 B; documentary 56,906 B).

Representative openings:

- **Breakthrough Pulse** — "I dug a broken phone out of my junk drawer and
  realized it was the only device in the house with its own independent power
  source and internet connection." Final scene: "This experiment will test
  whether an old phone is a secure tool for local sensing."
- **Educational technology** — "Your loop logs the same number six times." The
  concept is a JavaScript closure debugging video, not a Breakthrough Pulse
  experiment.
- **Documentary** — "That little metal ring on your pencil is not decorative; it
  is a structural trap designed to hold back force." A non-technology subject.

Each package carries thumbnail direction, alternative titles, description, shot
list, B-roll, recording preparation and Shorts.

## 11. Successful autonomous journeys

| Journey | Persona | Outcome | Script |
| --- | --- | --- | --- |
| A | Breakthrough Pulse | 1 qualified, 83.75, package complete | 723 words, 9 scenes, ready |
| B | Educational technology | 3 qualified (70.0 / 62.5 / 62.5) | 570 words, 9 scenes, ready |
| C | Non-technology documentary | 2 qualified (66.25 / 62.5) | 670 words, 9 scenes, ready, claims BLOCKED |

Mission D (recovery), E (feedback learning) and F (new-channel onboarding) were
not run as separate live missions; the new-channel path was exercised by every
journey (each created a fresh channel, persona version and interest through the
product API).

## 12. Performance measurements

| Run | Retrieve | Ideate | Wall | Evidence | Observed demand |
| --- | --- | --- | --- | --- | --- |
| Breakthrough Pulse | 15.9 s | 667.2 s (667 s lock wait) | 684.7 s | 53 | 12 |
| Educational technology | 6.8 s | 100.2 s | 108.5 s | 38 | 2 |
| Documentary | 19.9 s | 96.2 s | 117.9 s | 37 | 4 |

The device is one Mac with a 23 GB resident model. The Breakthrough Pulse run
waited ~667 s for the single-Mac heavy lock because the paired production worker
holds it while idle; the actual model work was ~2 minutes. This is a real
starvation defect in the co-located `LOCAL_DIRECT` path, reported in §20.

## 13. Browser and responsive certification

`docs/mission-003/browser/browser-certification.json` and
`docs/screens/mission-003/qa/`:

- Desktop 1440×900 and phone 390×844: Today, Discover, Scripts, idea script
  reader, teleprompter, Production — **all HTTP 200, zero horizontal overflow**.
- Console 404s on the idea page are `/api/me/channels/{id}/interests` for a
  channel the browser session does not own (expected ownership behaviour).
- Touch targets: 23 controls on the idea page are below 40 px tall (scene links
  36 px, review buttons 26 px, "Got it" 21 px). **Reported as a mobile UX gap.**

## 14. Technical media certification

`docs/mission-003/media/media-certification.json`: the production `worker/clip`
engine rendered the repository's authorised test fixture
(`tests/fixtures/standin_speech_45s.mp4`) into a real 9:16 Short.

| Check | Result |
| --- | --- |
| Vertical 9:16 | 1080×1920 |
| Codec | H.264 video, AAC audio |
| Duration | 20.53 s |
| Captions sidecar | present |
| Export metadata | complete |
| Representative frame | non-black |

This is a **technical** certification on test footage. Owner footage was not
certified.

## 15. Security verification

- No new credentials, no new external calls, no new dependencies.
- The new model-repair kind is routed as `creative`; the model-router gate is green.
- The remote URL still embeds the GitHub PAT (`ghp_…`). **Still open:** the
  owner must revoke it. `gh` is authenticated as `fizza04` with `repo`/`workflow`.
- Approval integrity: no approval writes were made by any script; the product's
  approval gate is untouched.

## 16. Acceptance gate results

| Gate | Status | Evidence |
| --- | --- | --- |
| 1 Persona | **VERIFIED** | versioned BP persona v1; influences the score |
| 2 Research | **VERIFIED** | 12 observed demand + reference videos reach the model |
| 3 Originality | **VERIFIED** | 10 varied premises; 8 mechanisms never used before are reachable |
| 4 Creative development | **VERIFIED** | top-3 development implemented and measured |
| 5 Quality | **VERIFIED** | 83.75 without threshold change |
| 6 Concept selection | **VERIFIED** | 3 and 2 qualified concepts surfaced |
| 7 Script | **VERIFIED** | 3 fresh real-model scripts |
| 8 Production | **VERIFIED** | 3 complete packages + PDFs |
| 9 Creator experience | **VERIFIED** | real browser journey, no overflow |
| 10 Mobile | **PARTIALLY VERIFIED** | widths verified; small touch targets reported |
| 11 Media | **VERIFIED** | real rendered Short inspected |
| 12 Reliability | **PARTIALLY VERIFIED** | resume path exercised by regeneration; no separate kill/resume mission |
| 13 Security | **PARTIALLY VERIFIED** | suites green; PAT still in the remote URL |
| 14 Release | **VERIFIED** | `main` and `origin/main` `251e858…`; CI green; production `in_sync=true` |

## 17. PRs and commits

Branch `mission/creative-intelligence-v3`:

- `5b16369` feat(creative): audience-first research, top-N premise development, honest experiment scripts
- `2b04f96` fix(creative): rescue a filmable declared experiment without a citation
- `95bd914` docs(mission003): three fresh real-model creative journeys and certification evidence

## 18. Final main and remote SHA

| Ref | SHA |
| --- | --- |
| `main` (local) | `251e85851d2c33701c204ba91748a333deb9da1f` |
| `origin/main` (canonical remote) | `251e85851d2c33701c204ba91748a333deb9da1f` |

The branch was fast-forwarded into `main` and pushed; `git ls-remote origin main`
returned the same SHA.

## 19. Production release and synchronization

| Check | Result |
| --- | --- |
| CI run `48102392614` | **success** (unit + accept, 23m40s) |
| Deploy run `48107356321` | **success** (3m18s) |
| `/api/health` | `release=251e858`, `api_release=251e858…`, `in_sync=true` |
| API source digest | `b2df1230…` (changed from `c2291d2c…`, proving the new API is live) |
| `/healthz/runtime` | commit `251e858…`, deployment `production-6d20f83f`, `REMOTE_WORKER` |
| Web `/` | 200 |
| `/scripts`, `/today` | 307 (authentication redirect, as designed) |

Production web and API are synchronized on the integrated release.

## 20. Remaining blockers

1. **Single-Mac model lock starvation.** The paired worker holds
   `~/.clipdesk/heavy.lock` across its idle sleep, so a co-located `LOCAL_DIRECT`
   API can wait ~10 minutes for a model call. The BP run's 684 s wall is mostly
   this wait. Repair: release the lock before the idle sleep in
   `local/worker_client.py` (one-line move), or give the local stack its own
   lock path. Not changed here because it is the production-paired worker.
2. **The paired production worker was paused** for the certification window and
   must be restored (`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.clipdesk.worker.plist`).
3. **Mobile touch targets** below 44 px on the idea and production pages.
4. **Documentary script readiness is BLOCKED** on unsupported factual claims;
   the creator must attach sources or rephrase. This is the honesty gate working.
5. **GitHub PAT still embedded in `origin`.** Owner must revoke it.
6. **No production DB/SSH credentials** in this environment; production
   verification is limited to the public health endpoint and the deploy workflow.
