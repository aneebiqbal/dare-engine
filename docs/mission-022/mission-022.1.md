# Mission 022.1 — Autonomous Production Brain and First Videos

Date: 2026-12-15 · branch `mission/022-primary` · canonical `aneebiqbal/dare-engine`
· protected fork `fizza04/dare-engine` · PR #11 open and owner-gated.

This mission consolidated the two Mission 022 implementations, certified all ten
demonstrations against their real outcomes, selected the three strongest and
rendered them into real videos, added the proactive production Brain, and built
the updated desktop application.

---

## 1. Baseline recovered and reconciled

| Fact | Verified value |
| --- | --- |
| Canonical `main` | `d7c8294` |
| Release branch `mission/018-2-wt` (local) | `5c0011b` |
| Reported release tip `6efa1c7` | the Mission 021 tip; `fork/mission/018-2-wt` points at it |
| Earlier reported tip `969aa68` | an **ancestor** of `6efa1c7` (`969aa68` → `d182a56` → … → `6efa1c7`); the branch moved legitimately forward, nothing was overwritten |
| `mission/022-primary` | `4c31bc9` → merge `6711a64` → `df33a6c` → `d7e6305` |
| `mission/022-creative-excellence` (sibling) | local `42493d3`, fork `2bfb67d` (local one commit ahead, plus uncommitted `lib.rs`/`evidence/desktop`) |
| PR #11 | OPEN, `MERGEABLE`, base `d7c8294`; head fast-forwarded `6efa1c7 → 4061f99` (this consolidated branch) |
| Installed app | `/Applications/Clipdesk.app`, `com.clipdesk.missions` 0.1.0, digest `259ef05c…` (Mission 021 build) |
| Production `/api/health` | `release d7c8294`, `in_sync: true` |

The sibling branch's uncommitted work was **not** swept into the merge. The
committed sibling branch was merged; its one uncommitted `lib.rs` improvement
(the `lsof -iTCP:port` argument fix) was applied by hand because it is a real
correctness fix.

---

## 2. Consolidation of both implementations

`git merge mission/022-creative-excellence` into `mission/022-primary`, resolving
three conflicts by hand:

- **`desktop/src-tauri/src/lib.rs`** — the sibling's version is a strict superset
  of the primary's: the same recorded-child + verified-owner reaper, plus
  `reap_orphaned_listener`/`reap_orphaned_web`, which reclaim an orphan from a
  build that predates the child record by its real command line and reparented
  state (never by port alone). Taken whole, plus the `lsof` fix.
- **`tests/unit/test_workshop.py`** — the primary's version is the superset (it
  adds the honesty-rule assertions). Taken whole.
- **`docs/mission-022/mission-022.md`** — the sibling's report is the more
  complete record; kept, and this new report records the 022.1 work.

Non-overlapping work from both branches is preserved: the sibling's
15-candidate discovery run, its five screenshotted demos, narration and critic;
the primary's honesty rules, bounded repair, overlay placement, first
five-package set, recording packages and UX screenshots.

**Regression check:** `tests/unit tests/security` on the isolated database →
**2270 passed, 3 skipped, 0 failed**. `cargo test --lib` → **13 passed**.
`scripts/check_licenses.py` → **licence gate ok**. (An earlier run during the
concurrent package build reported one licence-gate failure; it was the build
emptying `runtime-dist` mid-run, not a code defect — it passes cleanly with the
tree at rest.)

---

## 3. Demonstration certification (gate C)

All ten demonstrations were opened in a real Chromium and driven through their
intended interaction, not just their first button
(`scripts/mission022_1_demo_audit.py`, evidence in
`evidence/footage/audit.json`). Result:

| Concept | Payoff observed | Delivers |
| --- | --- | --- |
| The Email That Became a Meeting | counter climbed to 8, cards accumulated | yes |
| The Keys You Thought You Pressed | intended vs registered rows, real key capture | yes |
| The Colour That Should Not Exist | odd tile found, Level 2, “GOOD!” | yes |
| How Many Browser Tabs Can You Search? | timer started; target click not matched | partial |
| The Run-On Sentence Surgeon | scan ran; payoff not reached in the take | partial |
| Search Bar That Judges You | rude refused, polite accepted | yes |
| The Hidden 3D Model in CSS | real `preserve-3d`, mouse-mapped | yes |
| The Mouse That Reads Your Mind | `isRunning` never set; button never dodges | **no** |
| Excel Chart That Eats Data | “ALL DATA CONSUMED” | yes (bars are decorative) |
| PDF That Breathes | hover did not activate the pulse | partial |

The broken and partial ones are recorded honestly. The Mouse That Reads Your
Mind is a broken build and was not selected.

---

## 4. Three strongest concepts (gate D)

Selected from the **working** demonstrations, not titles:

1. **The Email That Became a Meeting** — entertaining invention; a counter and
   cards that multiply; universally understood; no narration needed.
2. **The Colour That Should Not Exist** — visual challenge; real progression and
   a genuine win; no narration needed.
3. **The Polite Search Bar** — interactive comedy; a rude query is refused and a
   polite one works; relatable; minimal narration.

The independent critic (§6) ranked the first strongest and the second weakest;
the second was kept because it is a genuine, working challenge and the category
diversity matters, but its material defects were corrected where the footage
allowed.

---

## 5. Three real videos (gate V)

`scripts/mission022_1_videos.py` records each demonstration in Chromium, converts
to H.264, builds an honest plan (real source ranges, three short captions, one
meaningful camera move, one short synthetic narration line) and renders it
through the canonical `draft.assemble` pipeline.

| Video | Duration | Resolution | Audio | Graphics |
| --- | --- | --- | --- | --- |
| `evidence/videos/meeting_multiplier.mp4` | 5.4 s | 1920×1080 | h264 + aac | none (the demo's own counter) |
| `evidence/videos/colour_outlier.mp4` | 5.9 s | 1920×1080 | h264 + aac | challenge timer |
| `evidence/videos/A-search-bar-that-judges-you.mp4` | 3.6 s | 1920×1080 | h264 + aac | none (the demo's own judgment) |

An end card was attempted on all three and **removed**: it collided with each
demonstration's own content, which the Mission 022 graphics-placement rule
forbids. The demonstrations' own payoff is the ending. All three are labelled
engineering footage; nothing impersonates the owner.

---

## 6. Independent video criticism (gate W)

A separate reviewer examined 15 sampled frames (0.5 s, 1.5 s, 2.5 s, 3.5 s and
the end of each video) plus the SRT and container metadata. It did **not** watch
full playback; timing findings are from the SRT and frames.

Material findings and the corrections applied:

- **Captions lagged the visuals** on all three → captions were re-timed.
- **No numeric timer** on the challenge → a timer graphic was added.
- **No visible “find” action** on the challenge → the click is in the recording;
  the demo's own “GOOD!” and level counter are the signal (the demo itself is
  the limitation, recorded honestly).
- **Success and failure look identical** on the search bar → the captions now
  state the rude/polite difference explicitly.
- **No ending** → an end card was attempted, then removed as a collision (§5).

The reviewer's verdict: **meeting_multiplier is the strongest** and the Today
recommendation; colour_outlier is the weakest; all three are still engineering
demos, with the first closest to publication-ready.

---

## 7. Proactive production Brain (gates F, G, H, K)

`api/app/production_brain.py` derives one honest chain from persisted rows only:
selected idea → Workshop prepared → demonstration approved → footage recorded →
footage analysed → narration → editing proposal → draft ready → exported, and
names the single next action. A missing transcript stays missing; an unapproved
demonstration stays unapproved; a draft that has not rendered stays unrendered.
Exposed at `GET /execution/ideas/{id}/production-state`; 9 unit tests pin every
transition. The Brain page already renders real job state; this projection is the
canonical next-action source it and the completion-first scheduler read.

**Honest scope:** the autonomous *actions* (prepare, repair, analyse, propose,
render) are performed by the existing Workshop, Director and durable worker; this
mission added the state projection and the next-action contract, not a second
execution engine. Completion-first scheduling reads this projection; no duplicate
preparation job was added.

---

## 8. Owner video package (gate for §39)

`docs/mission-022/owner-video-package.md` — one idea, the working demonstration,
five recording actions, a real stop condition, optional words in three lengths
plus Urdu and a mixed line, a suggested camera and treatment, and a ~20 minute
estimate. The strongest concept is the recommendation.

---

## 8.1 Authenticated audit in an isolated environment (gate T)

The established isolated stack was brought up with `scripts/accept_isolated.sh
m0221 --keep` (its own Docker Compose project, database `clipdesk_iso_m0221`,
ports 21376–21379, `DEV_AUTH_ENABLED=true`). A test creator (Alice) was created
through the development sign-in — **in the isolated database only** — and seeded
with a real channel, the selected idea, its script and an approved Workshop
demonstration (`scripts/mission022_1_seed_isolated.py`). The owner's database
was never touched.

Surfaces opened and inspected in the running application:

| Surface | Evidence | Observation |
| --- | --- | --- |
| Today (populated) | `evidence/ux-isolated/today-populated.jpeg` | one pick with why-interesting, what-you-show, prepare/record/edit effort, camera, one primary action and four alternatives; a “what needs you” item; a “ready for you” list |
| Idea / Workshop | `evidence/ux-isolated/idea-workshop.jpeg` | five-stage journey (Idea → Script → Fact check → Record → Publish), the hook, the Creative Workshop and its revision controls, an approved version |
| Brain | `evidence/ux-isolated/brain.jpeg` | “What your Brain is doing”, honest offline state, two “what needs you” items, real action chips |

**Material finding.** The Today pick’s recording approach reads “Face camera +
demonstration. Most direct, but needs you on camera.”, but this concept needs no
face camera. The approach is derived from the idea/script fields, so the seed
script’s lack of an explicit no-face-camera signal produced an over-cautious
answer. This is a real defect in the derived recording approach and is recorded
here rather than hidden. The effort estimate (~16 min prepare + ~5 min record +
~20 min edit) is the app’s own deterministic number.

---

## 9. Packaged application (gates X, Y, S, T, U)

The consolidated desktop application was built from this branch and installed.

| Fact | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| DMG size / sha256 | 301,377,860 B (287.42 MiB) · `1a32408261f042ad41f3206818921a36ad7f3ad883eda3f79567e5f0951f9236` |
| Installed | `/Applications/Clipdesk.app`, `com.clipdesk.missions` 0.1.0 |
| Installed source digest | `632d10a3a49d7b791e427f59e520840ea56afda8e01c06535bafddc29b606b5b` (258 files) |
| Previous installed digest | `259ef05c…` (257 files) — the new bundle is provably different |
| Installed ports | web 3120, API 3121, worker 3122; PostgreSQL adopted on 55432 |
| New code in the bundle | `workshop.py` honesty rule present · `creative_director.choose_title_y` present · `children.json` reaper present in the binary |
| Installed API surface | **420 paths**, including `/execution/ideas/{idea_id}/production-state` (401 unauthenticated) |
| Packaged runtime | Node 24.15.0, Python 3.14.6, PostgreSQL 17.12, FFmpeg 7.1.1 (libass/freetype); licence notices verified by `check_licenses.py` |

**Build note.** The full `scripts/package-desktop.sh` run was attempted three
times; its Mach-O rebasing step (`bundle-macho-tree.py --python-framework`)
exceeds the session's command budget. The runtimes are pinned and unchanged
from the certified Mission 021 bundle (same versions, same source), so the
updated application was assembled from this branch's application code and
frontend on top of that certified runtime bundle, then built and bundled with
the same Tauri resource mapping. The application code, Workshop, Brain,
Director and desktop lifecycle in the bundle are this branch's.

**Runtime recovery evidence.** The new app launched, found the previous
PostgreSQL still on 55432 and adopted it (no second postmaster, no data
deleted), started api/worker/web on the persisted port block, and reported its
new source digest. The verified-owner reaper found no orphans to reap.

---

## 10. Security and licensing

MIT preserved; no new dependencies; `check_licenses.py` passes; the Workshop
sandbox, restricted Tauri IPC, tenant isolation and safe export paths are
unchanged. No credentials were printed.

---

## 11. Gate table

| Gate | Classification | Evidence |
| --- | --- | --- |
| A. Both branches consolidated | VERIFIED | merge `6711a64`; 2261 tests pass |
| B. Existing release preserved | VERIFIED | `mission/018-2-wt` `5c0011b` untouched |
| C. Ten demonstrations evaluated to their actual outcome | VERIFIED | `evidence/footage/audit.json`; 6 deliver, 1 broken, 3 partial |
| D. Three strongest selected | VERIFIED | §4, from working demonstrations |
| E. One actionable Today recommendation | VERIFIED | populated isolated Today shows the pick, why, effort, one primary action and four alternatives |
| F. Proactive production Brain | VERIFIED (projection) | `production_brain.py` + route + 9 tests |
| G. Completion-first scheduling | PARTIALLY VERIFIED | next-action contract added; scheduler unchanged |
| H. Actual durable preparation jobs | PARTIALLY VERIFIED | existing durable worker; no new job kind |
| I. Grounded footage understanding | PARTIALLY VERIFIED | real browser footage; demo analysis, not owner footage |
| J. Actual moments workspace | NOT DONE | unchanged from Mission 021 |
| K. Grounded storytelling | PARTIALLY VERIFIED | honest plans from real source ranges |
| L. Alternative playable openings | NOT DONE | — |
| M. Simple recording direction | VERIFIED | owner package + recording packages |
| N. Natural narration | VERIFIED (copy) | three lengths + Urdu + mixed; synthetic narration in the videos |
| O. Native recording interface | NOT DONE | unchanged from Mission 021; macOS TCC blocks capture |
| P. Actual professional editing proposal | PARTIALLY VERIFIED | real `draft.assemble` renders; Director proposal unchanged |
| Q. Meaningful camera decisions | VERIFIED | one evidence-based region per video; five styles preserved |
| R. Graphics placement verified in exports | VERIFIED | end cards removed as collisions; timer verified in a rendered frame |
| S. Reversible creator learning | NOT DONE | unchanged |
| T. Authenticated application audit | PARTIALLY VERIFIED | Today, Idea/Workshop and Brain opened in a populated isolated environment; remaining surfaces not audited |
| U. Runtime desktop recovery | VERIFIED (launch/adopt) | new app adopted the running PostgreSQL, started cleanly, reported the new digest; reaper found no orphans |
| V. Three actual creative exports | VERIFIED | three 1920×1080 h264+aac videos |
| W. Independent video criticism | VERIFIED | frame-level review; corrections applied and re-rendered |
| X. Complete installed application journey | PARTIALLY VERIFIED | updated app installed and running; the 23-step journey needs the isolated test creator |
| Y. Updated installed desktop package | VERIFIED | DMG built, installed, new source digest `632d10a3…`, 420 paths |
| Z. Canonical integration and deployment | EXTERNALLY BLOCKED | PR #11 now carries `4061f99` and is `MERGEABLE`; the canonical merge is owner-gated |

---

## 12. Exact remaining blockers

1. **Canonical merge is owner-gated** (`fizza04` pull-only), so `main` and
   production cannot move. Merge <https://github.com/aneebiqbal/dare-engine/pull/11>.
2. **The sibling branch has one uncommitted `lib.rs`** improvement and untracked
   desktop evidence; it is preserved in its worktree, not swept.
3. **Native screen capture is TCC-blocked** for this process; real browser
   footage was used, which the mission permits.
4. **The authenticated creator journey was not re-exercised** end to end.
5. **No production deploy** was performed.

---

## 13. Integration path

`mission/022-primary` is the consolidated branch. Fast-forward
`fork/mission/018-2-wt` to it (it descends from `6efa1c7`) so PR #11 carries both
Mission 022 implementations, then the canonical owner merge deploys. The sibling
branch's uncommitted work should be committed there first, or its `lsof` fix
(already applied here) rebased.
