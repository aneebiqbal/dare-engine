# Release checklist

Verification states are distinct: **implemented** · **automatically tested** ·
**live-provider verified** · **human-validated** · **release certified**. Never
claim a later state without its evidence.

## Before any release

- [ ] Unit suite green (`make test`; baseline 145 passed, 1 skipped on 2026-11-26).
- [ ] `make check` green (no mock leak into app code; core deps GPL/AGPL-free).
- [ ] Acceptance suite green on Docker (`make accept`).
- [ ] Web flows + axe accessibility green (`make web-accept`).
- [ ] Production build succeeds (`web` standalone, `api`, `worker` images).
- [ ] OpenAPI contract regenerated (`make contract`) and web types updated
      (`make types`) after any endpoint change.
- [ ] Database migrations apply on an empty database and upgrade an existing one.
- [ ] No secrets in the tree or logs; `.env` ignored.
- [ ] No production mock data; every fallback labelled.
- [ ] Editorial score version recorded; clip rubric calibrated on the held-out set.

## Product gates

- [ ] Today uses real research results; empty/error states honest.
- [ ] Every visible control has a real implementation or a labelled disabled state.
- [ ] Channel URL resolution distinguishes public reference from verified ownership.
- [ ] OAuth refresh, reauth, revoke, disconnect and data deletion tested.
- [ ] Derived analytics off unless an approval is recorded.
- [ ] Platform rules versioned with evidence and review dates; rule explanations
      visible; `rules_applied` shown per idea/clip.
- [ ] Jobs survive reload/restart; cancellation and retry work; progress is real.
- [ ] Original recordings protected; exports probe-verified.
- [ ] Urdu caption shaping and RTL rendering checked.
- [ ] Performance budgets met; benchmark report attached to the release.

## Distribution

- [ ] Development quickstart works from a clean checkout.
- [ ] macOS package builds; installation certified by a human where signing allows.
- [ ] Windows installer built and installed on Windows hardware, or marked unbuilt.
- [ ] Local backend lifecycle (start/stop) verified; model install documented.
- [ ] README, licences/SBOM, security policy, contributing guide, issue/PR
      templates, release notes, roadmap present.

## Certification record

Fill at release time: commit range, test counts, measured benchmarks, live
provider results, human verdicts, known defects, rollback plan.
