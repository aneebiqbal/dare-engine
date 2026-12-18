# Mission 032 — §1 Repository reconciliation

Date: 2026-12-18. Author: autonomous mission-032 pass.
Canonical repo: `aneebiqbal/dare-engine` (local `/Users/mac/Desktop/products/clipdesk`).

## Identities

| Thing | Value |
| --- | --- |
| Authoritative `main` | `458f1608` (Merge branch 'release/0.3.0') |
| Audited worktree branch | `mission/018-2-studio` @ `97e58b67` |
| Relation | `97e58b67` **is an ancestor of `main`**; `main` has 219 commits the branch lacks, the branch has **0** commits `main` lacks |
| Production | 0.3.0 installed (`/Applications/Clipdesk.app`, `CFBundleShortVersionString = 0.3.0`) |
| Stashes | 3 — preserved, untouched |
| Linked worktrees | 11 — preserved, untouched |

Because the branch tip is a strict ancestor of `main`, **every committed file on the
branch is already in `main`**. The only novel material is the working-tree state:
26 staged files, 15 unstaged files and 5 untracked paths.

## Method

For every staged and unstaged path, the working-tree content was compared with
`main` (`git diff main -- <path>`), then the differing files were read to decide
whether `main` was a strict superset (superseded) or the working tree carried
something `main` genuinely lacks.

## Staged changes (26) — nothing to recover

**17 already integrated, byte-identical to `main`:**

`CLAUDE.md`, `LICENSE_ALLOWLIST`, `api/app/studio_core.py`,
`docs/mission-018/REPORT.md`, `docs/mission-018/architecture-and-plan.md`,
`docs/mission-018/license-gate.md`, `docs/mission-018/mit-integration.md`,
all four `docs/mission-018/provenance/LICENSES/*`, `provenance/NOTICE.md`,
`provenance/upstream-sources.json`, `docs/mission-018/upstream-audit.md`,
`tests/unit/test_licenses.py`, `tests/unit/test_studio_core.py`,
`tests/unit/test_styling.py`.

**9 superseded — `main` is a strict superset (the staged copy is the older
mission-018 revision):**

| Path | Evidence |
| --- | --- |
| `api/app/camera.py` | `main` 547 lines vs 259; `main` adds `CAMERA_STYLES`, `sequence_regions`, `regions_for_content`, `camera_path_at`, the `center`/`progress` pan model and a `width/height <= 0` guard the staged copy lacks |
| `api/app/draft.py` | `main` 1472 lines vs 777 |
| `api/app/styling.py` | `main` 196 vs 174; `main` fixes the missing-`numpy` gradient path and the `auto` aspect letterbox |
| `tests/unit/test_camera.py` | `main` +45 lines |
| `tests/unit/test_draft.py` | `main` +113 lines |
| `scripts/check_licenses.py` | `main` +15 lines |
| `.github/workflows/license-check.yml` | `main` +6 lines |
| `AGENTS.md` | `main` +31 lines |
| `docs/TRANSFORMATION_LEDGER.md` | `main` +63 lines |

**Merging the staged snapshot would revert `main`.** It must not be merged.

## Unstaged changes (15) — mostly a regression, three genuine fixes

The branch's `web/` state predates the Mission-027 creator simplification.
Applying it would **revert** `main`:

- `web/components/chrome/nav-model.ts` — replaces the four destinations
  (Discover / Create / Library / Settings) with the pre-027 nine-item nav.
- `web/app/page.tsx` — replaces the Mission-027 Discover front door with the
  older `CreatorToday` door.
- `web/lib/api.ts` — deletes `authPolicy` (a live `main` endpoint client).
- `tests/acceptance/test_web_pages.py`, `tests/screenshots/capture.py`,
  `docs/pages.md` — point at `/welcome`, a route `main` removed in `74bfa5c8`.

**Genuinely missing from `main` and recovered** (the `/welcome` route removal was
never finished): `tests/acceptance/test_web_pages.py`,
`tests/screenshots/capture.py`, `docs/pages.md`, plus the same stale reference in
`scripts/capture_after.py`, `tests/screenshots/a11y.py`,
`tests/screenshots/redesign.py`, `.claude/skills/clipdesk-ui/SKILL.md`,
`docs/architecture-overview.md`, `docs/context/00-overview.md`,
`docs/context/06-web-app.md`, `docs/landing/launch-infrastructure.md`.
See `recover-welcome-route.patch`.

Not recovered (deliberately): `web/app/layout.tsx` and the
`pricing`/`privacy`/`terms` metadata edits. They are real SEO additions, but the
layout change sets a global `robots: { index: false }`, which would de-index the
marketing surface; that needs a decision, not a silent merge.

## Untracked (5) — complete, tested, out of creator scope

`api/app/growth.py` (90 lines), `web/components/admin/growth.tsx`,
`web/app/admin/growth/page.tsx`, `tests/unit/test_growth.py`,
`docs/CLIPDESK_GROWTH_OPERATING_GUIDE.md`.

A finished, admin-gated growth-analytics feature. All four tables it reads
(`launch_signups`, `user_daily_usage`, `billing_events`, `launch_event_counts`)
exist on `main`; its dependencies (`components/dash/kit`, `dashboard-sections`,
`lib/research-api`) exist; `pytest tests/unit/test_growth.py` → **3 passed**.
It is not a creator-experience change, so it is preserved as
`growth-feature-preservation.patch` rather than applied. That patch carries the
five new files only. Wiring it in needs three small hunks — `api/app/main.py`
register `growth_router`, `web/lib/api.ts` add `adminGrowthSummary`, and
`web/components/chrome/nav-model.ts` add the admin row — and the `api.ts` hunk
must **not** take the working tree's deletion of the live `authPolicy` client.
Both patches apply cleanly to `main` (`git apply --check`).

## Stashes (3) — preserved

```
stash@{0}: On main: local-ui-before-ff
stash@{1}: autostash
stash@{2}: On main: wip-preserved-before-merge-origin-main
```

## Integrity note — an external index reset, detected and reversed

At 20:43:51 and 20:44:01 (local) two `git reset` operations moved `HEAD` to
`HEAD` in the audited worktree and cleared its index, so the 26 staged files
appeared as 15 unstaged modifications plus untracked new files. `HEAD` never
moved (still `97e58b67`) and no working-tree content changed. The exact staged
set was restored with `git add` over the 26 recorded paths; the staged diff is
again **26 files, 3036 insertions, 8 deletions**, and the 3 stashes are intact.
The source of the two resets was not one of this pass's commands (this pass's
only `git reset` was the path-scoped one at 20:27 while exporting the Growth
patch); it is recorded here rather than hidden.

## Linked worktrees (11) — preserved, no uncommitted work discarded

| Worktree | Branch | Note |
| --- | --- | --- |
| `clipdesk` | `mission/018-2-studio` | the audited worktree |
| `clipdesk-m018-2` | `mission/018-2-wt` | merged into `main`; has uncommitted evidence PNGs |
| `clipdesk-m020` | `mission/020-creative-director` | merged; 1 modified doc |
| `clipdesk-m021` | `mission/021-creative-os` | merged; `desktop/node_modules` untracked |
| `clipdesk-m022` | `mission/022-creative-excellence` | **not merged** — 3 real exports + independent review |
| `clipdesk-m022-primary` | `main` | clean at `458f1608` |
| `clipdesk-m031-2` | `release/0.3.0` | merged |
| `clipdesk-mission006/007/008` | mission branches | merged |
| `~/.local/share/opencode/worktree/a469ff/di-3-clipdesk` | detached | 6 modified web components |

Notable **unmerged** branches (owner-gated, not merged here):
`mission/022-creative-excellence` (three real exports + independent video review),
`script-delivery/premium-studio` (Scripts workspace, relay/worker fixes),
`script-first/excellent-delivery` (editorial thumbnails and filming notes),
`worktree-agent-a7222f9c809ddba49` (connector Host header fix + scheduler test).

## Verdict

1. **No valuable legacy work is lost and no newer functionality needs reverting.**
   The 26 staged files are already in `main` or strictly older than it.
2. **Do not merge the snapshot.** It would revert the Mission-027 four-destination
   simplification and break the web acceptance references.
3. **Recovered** the one genuine gap: the unfinished `/welcome` route removal.
4. **Preserved** the complete Growth feature as a patch for an owner decision.
5. **Preserved** all 3 stashes, all 11 worktrees and every uncommitted change.

## §2 Creator-journey audit and corrections applied

A source audit of `main`'s creator journey (the installed app was not driven; see
the blockers in the accompanying report) found the material defects below. Five
are corrected in `creator-journey-fixes.patch`:

1. **Primary nav "Discover" pointed at the wrong product.** `nav-model.ts` sent
   Discover to `/discover` — the retired "What already exists" research tool
   (`components/discover.tsx`) — while the real editorial feed is `/`
   (`page.tsx` → `creator/discover-feed.tsx`). Discover now points at `/`, and
   `isActive` honours the row's `also` list for the `/` row.
2. **Invisible text on the Discover feed.** The "Demonstration not prepared"
   panels used `bg-graphite` / `text-bg`. `bg-graphite` is not a generated
   Tailwind colour (it is absent from `tailwind.config.ts`), and `text-bg`
   resolves to the page background, so the copy was invisible in the app's dark
   theme. Replaced with `bg-surface-2` / `text-text`.
3. **Invalid deep link.** `first_action` linked to
   `/research/ideas/<id>?tab=plan`; `plan` is not a valid tab
   (`idea|script|facts|record|publish`), so "See the action plan" silently
   landed on the Idea tab. Now `?tab=script`.
4. **Stale version in Settings.** `WEB_VERSION = "0.1.0"` while `web/package.json`
   is `0.3.0`.
5. **Skill registry drift.** `skills/registry.json` declared `creative-invention`
   1.1.0 with the pre-v1.2.0 summary while `SKILL.md` is 1.2.0. Registry updated.

Verified: `tsc --noEmit` clean; `pytest tests/unit/test_skill_registry.py` →
7 passed; full unit suite → 2357 passed, 2 skipped.

**Not corrected** (recorded for the owner, each needs a product or design
decision or a live runtime to verify):

- `/create` with no idea still renders the retired 1685-line research/approval
  console, not a chooser.
- The Studio never learns a recording happened (`RecordingCapture` has no
  `onRecorded`); the header, Understand and Moments keep their pre-recording copy.
- `/record` is a chrome-less dead-end with no back/review/export, and two
  inconsistent recording UIs exist (`RecordingStudio` vs `RecordingCapture`).
- The onboarding tour targets `data-tour` selectors that do not exist and teaches
  the deleted Today/Channels/Research/Production nav.
- Raw internal state is shown to creators (`display_status`, `production_status`,
  `readiness`, pipeline stage names).
- No spontaneous/quick recording (every capture requires an `ideaId`) and no
  "create your own idea".
- `Tabs` ARIA is incomplete; destructive flows use native `window.confirm`/`prompt`.

## Baseline health of `main` (measured, not assumed)

- `pytest tests/unit` (with CI's `CLIPDESK_ALLOW_SAMPLE_FIXTURES=true`) →
  **2357 passed, 2 skipped** (102.5 s). Without that env var, two
  `test_research.py` sample-feed tests fail — environmental, not a defect.
- `pytest tests/unit/test_no_mock.py tests/unit/test_licence.py tests/security`
  → **49 passed, 1 skipped**.
- `python scripts/check_licenses.py` → **licence gate ok (14 allowlisted licences, manifest checked)**.
- `tsc --noEmit` (web) → **clean**.
- `git apply --check` for all three mission patches against clean `main` → **clean**.
