# Cycle 7 report

Date: 2026-11-29. Branch `no-root-deploy`. Machine: Apple M3 Max, 36 GB,
Metal 4, ffmpeg 7.1.1 (VideoToolbox H.264), Ollama 11434, MLX bridge 8798.
Nothing was pushed. All "not measured" statements are honest gaps, not claims.

## 0. Git reconciliation (mandated)

The mandate reported HEAD `0873af4` and a clean tree. Both were stale:

| Fact | Reported | Actual at start of this window |
| --- | --- | --- |
| HEAD | `0873af4` | `7e19606` (one commit ahead) |
| Tree | clean | dirty: an unfinished quick/daily/deep research-modes patch |
| Commits | — | 199 at `7e19606` |

A second, concurrent workstream committed five more commits while this window
was running (`23a439e`, `f904186`, `7710d77`, `fd038d1`, `366228a`), which is why
the tree also contained a rewritten `/landing`, a new `/pricing` route, a repo
readiness audit and a commercial research doc that were not present when the
window began. This report separates what **this** window changed from what the
concurrent stream committed. Both are real work in the same tree; neither was
discarded.

This window's verified commit: **`0b2e1c0`** (code + tests + cycle-7 docs).
Final local HEAD after that commit: `0b2e1c0`. Tree clean except this report.
Push status: **not pushed**.

## 1. Implementation (this window)

### P0 — script/claim consistency (mandate §04)

Version-bound approval already existed at `7e19606`/`366228a`; this window closed
the remaining state gaps:

- **Evidence-bound approval.** New `missing_citations()`: a claim whose cited
  evidence id no longer exists cannot be approved, and blocks production
  transitions. Approval is now bound to script version + content fingerprint +
  still-present citations.
- **Edit-time claim detection.** `_store_version()` now runs
  `detect_uncited_specifics` over the edited hook/why-now/payoff/narration, so a
  creator edit cannot introduce a new unsupported number/date/entity and inherit
  an old approval.
- **Concurrent-edit guard.** Version numbers are reserved with
  `UPDATE … WHERE current_version = %s RETURNING`; a second concurrent edit gets
  `409` instead of two writers colliding on one version row.
- **Validation provenance.** Every deterministic validation now carries
  `validator` (`clipdesk-claim-validator-3`) and `validated_at`; stored claims on
  a version carry `script_version` and `script_fingerprint`.
- **Creator-supplied information stays distinct** (unchanged behaviour, kept):
  resolutions clear the workflow gate but never rewrite external status.

Tests added: missing citations, edit-introduced uncited specific, validator
metadata, per-creator access isolation.

### Security release gate (mandate §35)

Independent review written to `docs/cycle-7-security-review.md`. No confirmed
critical defect. Two high findings:

1. **Cross-creator IDOR on `/ideas*`** — any authenticated creator could list and
   mutate other creators' ideas. **Fixed in `0b2e1c0`**: `GET /ideas` filters by
   owner for non-admins and detail/patch/regenerate/review/feedback return 404 for
   non-owners (`_can_view`).
2. **Tauri IPC unrestricted + mis-scoped capability** — arbitrary path
   read/write latent, and as shipped the remote-origin page is denied the local
   capability (desktop engine dead). **Not fixed here**; requires one
   `tauri build` + click test before release. Documented in the ADR.

Medium/low findings (host bridges on `0.0.0.0` without auth, OAuth refresh-token
revocation, account-deletion media sweep, SSRF DNS-rebinding TOCTOU, default
`SESSION_SECRET`, relay control API exposed, symlink containment, model download
integrity) are recorded with file:line and fixes. They are **not** certified
resolved.

### Research modes (mandate §07)

Committed by the concurrent stream (`23a439e`): `/create` offers Quick /
Daily / Deep, sharing one pipeline; quick sets `script_limit=0`, deep widens
evidence. This window removed a global-state mutation: deep mode now passes
`evidence_limit` into `generate_with_user` via `execute_topic_run`, so two
concurrent runs cannot change each other's budget.

### Distribution architecture decision (mandate §13–§15)

`docs/cycle-7-desktop-architecture.md`. The current shell shells out to
`docker compose`, which violates "no Docker required". Recommendation:
embedded CPython + embedded PostgreSQL sidecar on macOS (schema/migrations
unchanged), platform adapters for Windows (whisper.cpp/Ollama CPU), graceful
owned-child shutdown only. SQLite migration was considered and rejected as a
data-durability risk. Windows certification remains **BLOCKED** (no runner).

### Model certification and Urdu (mandate §06, §10)

`docs/cycle-7-model-certification.md`.

- **"16k" is a context window, not a parameter count.** `ollama show` proves both
  `qwen2.5-coder:14b` and `qwen2.5-coder-16k:latest` reference the identical
  weight layer digest (`sha256:ac9bc7a6…`, 8,988,110,784 B); 16k only adds
  `{"num_ctx":16384}`. Both are 14.8 B, Q4_K_M, Apache-2.0, qwen2. Equivalence is
  artifact-level; generation parity and licence provenance are **unproven**.
  Production default remains the configured 14b; nothing was switched.
- **Urdu data:** FLEURS `ur_pk` (CC-BY-4.0, real transcripts, no word timestamps)
  and UrduSpeech (CC-BY-4.0, 156 h) are viable small-sample sources; Common Voice
  Urdu is CC0 but MDC-only. **No corpus downloaded.**
- **RTL is a real gap:** no `dir`/`lang`/Urdu font stack in `web/`; the worker's
  ASS renderer hardcodes DejaVu Sans, which lacks `ہ` (U+06C1) and `ے` (U+06D2)
  in the worker container. Urdu captions are likely defective until a font is
  bundled. Do not claim Urdu caption certification.

### Commercial and website

- `docs/commercial-research.md` (concurrent stream): verified competitor prices
  with source URLs and dates, sustainability patterns, billing-provider
  comparison, provisional tiers, must-stay-free core.
- `scripts/unit_economics.py` (this window): tested CLI cost model, 100 → 1 M
  users, three cost pools, `--json`, adjustable assumptions; 1 M local users does
  **not** imply 1 M cloud inference sessions (explicit cap).
- `/landing` and `/pricing`: truthful pages built across both streams; download
  CTA only when `web/public/downloads/*.dmg` exists (currently present, unsigned,
  gitignored), otherwise an honest empty state; cloud marked not available.

## 2. Product quality

- Unsupported claims remain visible and approval-gated. No fresh live journey was
  run by this window (the local stack was occupied by the concurrent stream and a
  full journey is 7–12 min each). Carry-forward from cycle 6: 6/18 unsupported or
  disputed on the last full journey; 190 synthetic pairs exact 1.0; 10 authentic
  claims pending human review.
- Compact scripts remain default-off pending human preference review.
- Clip review queue (11 candidates) remains **unlabelled**; no human labels were
  fabricated.
- **Targeted claim repair was not implemented** (gap, honestly).

## 3. Performance

No new inference benchmarks this window. Carry-forward (cycle 6, measured):
full live brief 736 s, optimized 433 s; ideation 179.5 → 62.6 s after payload
compression; isolated full script median 29.68 s vs compact 17.29 s (3 repeats,
same input). No time-to-first-evidence/idea/script timings were measured as
product metrics this cycle.

## 4. Quality gates (this window)

| Gate | Result |
| --- | --- |
| Unit suite | **281 passed, 1 skipped** (skip: no hardware encoder). Up from 266. |
| `tsc --noEmit` | clean |
| Production `next build` | exit 0 |
| Live API health (`127.0.0.1:18000/healthz`) | ok; OpenAPI 169 paths |
| Contract drift | none introduced; no new routes this window |
| Acceptance sweep | **not rerun by this window** — shared native stack was in use by the concurrent stream; cycle-6 result stands at 92 passed / 2 skipped / 3 env-failures-fixed |
| Browser journeys | `/landing` HTTP 200 with all sections and the real dmg link; visual/a11y verdict still pending a human |
| Multimodal ablation | not executed (no labelled clip set) |
| Urdu ASR | NOT MEASURED |

## 5. Commits

This window: `0b2e1c0` (HEAD). Concurrent stream in the same window:
`23a439e` `f904186` `7710d77` `fd038d1` `366228a`.
Cycle-6 baseline: `0873af4`. Push: none.

## 6. Blockers / exact owner inputs

1. Revoke the previously exposed GitHub token (removal from the remote URL did
   not revoke it).
2. Replace/remove the 33 MB watermarked `fixtures/gameplay_4min.mp4` before any
   public release; choose and apply a licence (MIT/Apache-2.0 recommended).
3. Apple signing/notarisation credentials; decide embedded Postgres vs documented
   external DB for self-hosters.
4. Google OAuth client credentials for channel-OAuth certification.
5. Licensed Urdu speech samples and owner recordings (accent/code-switching).
6. Human labels for clips, claims and scripts before any editorial-quality claim.
7. One `tauri build` + click test to settle the Tauri IPC finding.
8. A Windows machine/runner before any Windows support claim.

## 7. Classification

- **IMPLEMENTED + UNIT_TESTED:** evidence-bound approval, edit-time claim
  detection, concurrent-edit guard, validation provenance, idea owner isolation,
  deep-mode evidence plumbing, unit-economics model.
- **INTEGRATION_TESTED:** idea isolation logic only by unit test; lifecycle
  acceptance not rerun here.
- **LIVE_VERIFIED:** API health + OpenAPI 169 paths; `/landing` served.
- **HUMAN_VALIDATED:** none.
- **RELEASE_CERTIFIED:** nothing.

## 8. Supplemental verification window (second stream, same tree)

This section records work verified after the main reconciliation above.

- **Clean-build hydration.** The production `#418` mismatch reappeared in an
  incremental `.next`; after `rm -rf .next && npm run build` the console was
  clean on `/signin`, `/landing`, `/pricing`, `/admin/ideas`, `/create`.
  Conclusion: release builds must build from a clean directory and verify the
  browser console, not just the exit code.
- **Version-bound approval hardening tests** (this stream):
  `test_script_edit_invalidates_approval_until_reapproved` passes; lifecycle
  acceptance 6 passed after deterministic fixtures (resolvable e1 evidence,
  unique script hooks, bounded waits). Script edits preserve already-validated
  claims; new uncited narration assertions surface as unsupported.
- **Acceptance isolation fix:** durable-research acceptance now clears stale
  jobs before each test. Overlapping pytest sessions sharing `clipdesk_test`
  deleted each other's job rows and caused false failures; run one acceptance
  session at a time. Alone, durable research passes 3/3 in ~53 s.
- **Chunked sweep results:** chunk A 20/21 then durable 1/3 due to shared-DB
  interference; durable isolated 3/3. Chunk B result recorded below when the run
  completes.
- **No production writes:** added a helper guard refusing write SQL/TRUNCATE on
  managed Neon URLs unless `CLIPDESK_ALLOW_PRODUCTION_DB=1`.
