# Platform-rule subsystem audit (Cycle 5)

Scope: verify what exists before changing it. Sources are the implementation,
its tests and the seeded documentation, not assumption.

## Verified present

| Requirement | Evidence |
| --- | --- |
| Versioned rule persistence | `api/app/migrations/0030_platform_rules.sql`; `platform_rule_versions` with `version`, `status`, `published_at` |
| Immutable published versions | `publish()` supersedes the old published row; a new edit creates a higher draft (`platform_rules.publish`, `create_draft`) |
| Source references and freshness | every seed carries `source_urls` and `verified_at` / `review_due_at`; `_version_row` exposes `review_required` past due date |
| Evidence classification | seed levels A-E documented in `shared/platform_rules_seed.py`; mandatory gates carry official sources (`test_mandatory_gates_exist_and_carry_policy_sources`) |
| Applicability conditions | `platform`/`format` on rule identity plus version `applicability` JSON; `applicable_versions(platform, format)` filters `all` |
| Mandatory policy gates | `POLICY_GATE` enforcement type exists and cannot be turned into an editorial preference by data model |
| Actual evaluation | `intelligence.execute_topic_run` calls `platform_rules.evaluate("topic_candidate", title)` per candidate and stores slug+version in `video_ideas.rules_applied` |
| Applied-version persistence | `rules_applied` column on `video_ideas`; version history preserves scripts and claims |
| Historical reproducibility | an idea's `rules_applied` names exact versions; the admin API can list version history |
| User-facing explanation | public `/platform-rules` lists published statements/sources/review state; idea detail now returns `rules[]` with statement, source URLs and enforcement type (`describe_applied_rules`) |
| Coverage of the five profiles | `test_seed_covers_five_platform_profiles`: YouTube long-form, Shorts, Live, TikTok, Instagram Reels |

## Gaps (honest)

- **No creator-editable weights.** `configurable_weight` exists in the schema but
  there is no endpoint or UI to change it per creator. Rules are applied with
  their curated defaults.
- **Gates are recorded, not machine-evaluated.** A `POLICY_GATE` statement is
  attached to a candidate and shown to the creator; there is no deterministic
  trigger that blocks an idea because the text matches a policy condition. The
  gate is advisory in practice, not enforced.
- **No measured ranking effect.** Changing a rule weight has no implemented
  path to change a score, so "test the effect of rule changes against actual
  recommendations" is currently NOT MEASURED.
- Rules never encode proprietary recommendation weights; the seed says so and
  `limitations` records the boundary.

## Decision

The subsystem is largely complete for documentation, versioning and audit. The
missing pieces are preference plumbing and real enforcement; both are product
decisions, not silent defects. No rule was invented this cycle and no folklore
was encoded as platform fact.
