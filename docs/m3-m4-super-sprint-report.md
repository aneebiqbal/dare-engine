# M3/M4 super sprint report

Date: 2026-12-01 · Branch `main` · Start HEAD `a4c9d7c` · Final HEAD see §13
Runtime: Apple Silicon (M3 Max-class, 36 GB), local Ollama, throwaway Postgres
`clipdesk_test`. Nothing was pushed or deployed.

## 1. Executive summary

The sprint attacked the mandate's stated most important product defect: the
system was better at scoring ideas than at inventing valuable ones, and 50 % of
the matched M2 ideas were broad subjects.

Measured on this hardware, the cause was not the prompt but the model. The
configured `qwen2.5-coder:14b` copied evidence titles into broad subjects even
with a worked example; the larger `qwen3.8:27b-mlx` produced genuinely specific,
filmable concepts. We therefore:

- added a **developed production concept** contract (audience problem, premise,
  demonstration, visible result, viewer transformation, unique contribution);
- added a **deterministic creative critic** that rejects broad subjects and a
  specific title with no demonstration behind it;
- routed creative generation through a configurable `CREATIVE_MODEL`, with a
  compact example-driven prompt;
- stored the concept on the opportunity and fed it to the script and dossier.

Also delivered: reference channels, durable asynchronous deep research, a
ten-section production dossier with a real Urdu-capable PDF, and
director→creator assignment with roles.

## 2. Repository state

| Fact | Value |
| --- | --- |
| Start HEAD | `a4c9d7c` |
| Final HEAD | see §13 |
| Branch | `main` |
| Working tree | clean at commit |
| Pushed / deployed | nothing |

## 3. Creative intelligence — measured model comparison

Identical evidence, identical concept contract, identical local runtime.

| Model | Prompt | Concepts | Specific | Time |
| --- | --- | --- | --- | --- |
| `qwen2.5-coder:14b` | full (14 evidence + clusters) | 3 | 0 | ~60 s |
| `qwen2.5-coder:14b` | compact (6 evidence, worked example) | 3 | 1 | 64.5 s |
| `qwen3.8:27b-mlx` | compact | 3 | 3 | 157.9 s |
| `qwen3.8:27b-mlx` | full | 5 | 5 | 259.3 s |

The 14B output on the same topic:

- "Django Forms: A Beginner's Guide"
- "Django Admin: A Beginner's Guide"
- "Django Templates: A Beginner's Guide"

The 27B output on the same topic:

- "I added basedpyright type checking to a Django project and caught 7 bugs my
  tests missed"
- "26 AI agents rewrote a Django backend to Rust — I ran the same 40-test suite
  on both and compared the response times"
- "I wired a pay-per-crawl API into a Django project in 12 minutes so you can
  bill users per request"

All five full-context 27B candidates passed the deterministic creative critic
with **zero defects**. Generic frequency on that live run: **0.0** (5/5
specific), against the M2 matched baseline of 0.5. This is a model-routing and
prompt change, not a change to the generic detector; the detector was expanded
and is shared with the evaluator.

## 4. Deterministic creative critic

`api/app/creative.py` gates on the title's specificity (first-person test, result
verb, number with a first-person test) and rejects generic packaging and
imperative broad subjects. It also rejects a specific title with no
demonstration, a missing unique contribution, and clickbait mismatch. The critic
is labelled as a heuristic. An optional model critique (`CREATIVE_CRITIQUE`)
adds a second opinion; it is off by default because it cost another large-model
call.

## 5. Reference channels

`reference_channels` + `reference_videos` (migration 0045). Four kinds
(`PUBLIC_REFERENCE`, `VERIFIED_CONNECTED`, `CREATOR_ADDED_REFERENCE`,
`SYSTEM_SUGGESTED_REFERENCE`), public resolution through the permitted YouTube
Data API, creator-added fallback when no key is configured, notes, why-it-
matters, pillars, formats, observations, attribution, freshness, archival and
saved video references. No analytics are invented. Verified live: add, patch,
video add/remove, archive, active/all listing, admin library, delete.

## 6. Durable deep research

`deep_research_runs` + a `research_deepen` job kind (migration 0047).
`POST /ideas/{id}/deepen` now returns a job id immediately; `GET` returns real
progress; cancel is honoured; the original idea is never overwritten and a
revision is a new immutable script version. When no new permitted evidence is
found the run ends `revised: false` with an explicit reason.

## 7. Production dossier + PDF

`api/app/dossier.py` assembles ten sections from persisted records.
`api/app/pdf.py` renders a real PDF with an embedded Noto Naskh Arabic font and
HarfBuzz shaping (Urdu RTL verified visually). The PDF is bound to the exact
script version, carries a `DRAFT — NEEDS FACT CHECK` banner while any claim is
unresolved, and identifies the exact version in the filename and an
`X-Clipdesk-Script-Version` header.

## 8. Team, roles and assignment

Roles extended to `admin`, `creator`, `director`, `editor` (migration 0048 adds
assignment columns to the existing opportunity). A director/editor can assign an
**approved** opportunity to a creator/editor with a due date and priority; the
creator sees it in `GET /creator/my-work`. Assignment is audited. A script that
is not approved against the stored evidence cannot be assigned.

## 8b. One leading recommendation

`/creator/overview` returns a single leading opportunity plus an honest state:
`VIABLE`, `NEEDS_MORE_RESEARCH`, or `NO_QUALIFIED_OPPORTUNITY`. A candidate leads
only when it has no hard qualification gate and no creative defect. Live
verified: the Django run's leading opportunity was the specific 3-page Django
app concept with state `VIABLE`.

## 9. Performance

| Stage | Model | Seconds |
| --- | --- | --- |
| Creative ideation (3 concepts) | `qwen3.8:27b-mlx`, compact | 157.9 |
| Creative ideation (5 concepts) | `qwen3.8:27b-mlx`, full | 259.3 |
| Creative ideation (3 concepts) | `qwen2.5-coder:14b`, compact | 64.5 |

The 27B call is the bottleneck and exceeds the mandate's ~2 min first-
recommendation target. It is a quality/latency trade-off, reported honestly.
The fast model is available by leaving `CREATIVE_MODEL` empty; the deterministic
critic then rejects broad output rather than shipping it.

## 10. Quality

- Unit suite: **315 passed, 1 skipped** (was 302 passed, 1 skipped; +13 tests).
- New tests: `tests/unit/test_creative.py`, `tests/unit/test_pdf_dossier.py`.
- TypeScript: clean (`tsc --noEmit`).
- Production build: exit 0.
- Fresh database from repo migrations: through `0048`.

## 11. Security

No new public surface beyond authenticated, CSRF-protected routes. Reference
resolution reuses the existing SSRF-guarded connector. PDF generation is local
and receives only persisted idea data. Assignment is role-checked server-side.

## 12. Release classification

| Item | State |
| --- | --- |
| Creative concept engine | implemented, unit-tested, live-verified |
| Deterministic critic | implemented, unit-tested, live-verified |
| Reference channels | implemented, live-verified (HTTP) |
| Durable deepen | implemented, unit-imported, live-verified (see §13) |
| Dossier + PDF | implemented, unit-tested, visually verified |
| Assignment + roles | implemented, live-verified (see §13) |

## 13. Final state

| Fact | Value |
| --- | --- |
| Start HEAD | `a4c9d7c` |
| Final HEAD | `988a524` |
| Commits | `1282980` (feature), `40a15eb` (polish), `988a524` (leading recommendation) |
| Working tree | clean |
| Pushed / deployed | nothing |

Live evidence:

- Research run `e69be9a7-20b3-4789-93f8-23d68bd5cb59` (Django): 2 complete
  ideas, both specific, 0 rejected by the creative critic, ideate 271 s.
- Ideas `615ae6f6…` and `e7d17a85…`; dossier and 40 KB PDF generated from
  `615ae6f6…`; durable deepen produced version 2 with 10 new sources.
- Assignment: `615ae6f6…` approved and assigned to a creator; the creator's
  `my-work` returned it.
- Reference channels: live HTTP add/patch/video/archive/admin/delete.

## 14. Owner inputs

- Revoke the exposed GitHub token (removal from git config is not revocation).
- Decide whether to keep `CREATIVE_MODEL=qwen3.8:27b-mlx` as the default
  (quality) or leave it empty (latency).
- Provide owner recordings for real Urdu/mixed ASR and clip certification.
- Provide YouTube OAuth client credentials for verified connections.

## 15. Next actions

Ranked:

1. Human blind review of the M1/M2/M3 queue (the queue exists; no human labels
   have been collected).
2. Benchmark the 27B against the fast model on a matched 100-opportunity set
   before changing the default.
3. Urdu ASR benchmark on licensed speech.
4. Director Today surface (channels requiring attention, one leading opportunity
   per channel).
5. Publishing package and manual export.
