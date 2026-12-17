# Mission 030 — Public Creator Beta

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (public, MIT) · installed app `com.clipdesk.missions`.

Mission 029 delivered public distribution, the editorial Discover redesign, real
demonstration previews, startup reliability and optional LongCat. This mission
consolidates that with a second parallel implementation, removes the invitation
wall for a local install, cleans the packaged artifact, fixes a fresh-install
startup race and makes daily discovery independent of heavy-inference
resources.

---

## 1. Consolidation

Two implementations were live: the Mission 029 work on `mission/029-public-release`
and a parallel Mission 030 branch (local onboarding). Both are now one history:

| Fact | Value |
| --- | --- |
| Mission 029 branch | `mission/029-public-release` |
| Reported branch SHA | `f226692` (superseded; the branch advanced with both implementations) |
| Reported main SHA | `3fd0e0a` (superseded) |
| Product commits | `ff8487c`, `a00dc37` (Mission 029); `741ffdcb`, `46955aff` (local onboarding) |
| PR #12 | merged |
| This mission | `e954a4e` (clean packaging, workshop gates, preparation method), `d10fc32` (retrieval-first scheduling), `a92fa178` (startup identity retry) |

`git merge-base --is-ancestor 0f1017f main` → yes; the Mission 028 research fixes
and the Mission 029 startup work are all in the distributed build.

---

## 2. P0 — public local onboarding (verified)

A fresh desktop install now creates its own first account with **no invite
code**. The rule is narrow and explicit:

- `auth.policy` reports `signup_open` only when `CLIPDESK_DISTRIBUTION=desktop`
  **and** the install has no users yet.
- `sign_up` treats that first account as the machine's owner and skips the
  invite check.
- Hosted Clipdesk (`distribution=hosted`, the default) never opens signup here;
  the administrator's `invite_required` policy is untouched.
- The signup and signin pages read the policy and replace the invite field with
  "Create my workspace".

Verified on a genuinely fresh install (isolated `HOME`, empty data directory):
`/auth/policy` → `{"signup_open":true,"invite_required":true}`; the page shows
"Create my workspace" with no invite field
(`evidence/clean-signup.png`); `POST /auth/sign-up` with no code returned 200
and created the account. After the first account exists, `signup_open` becomes
false — only the owner is exempt.

Regression tests: `tests/unit/test_local_signup.py` (3 cases, including "an
existing install never opens signup" and "hosted never opens signup").

---

## 3. Clean public distribution

`scripts/package-desktop.sh` now removes from the packaged app:

- `llm_recorded.json`, `research_sample.json` (development fixtures)
- every `__pycache__` directory and `*.pyc`
- `.DS_Store`

The mounted DMG was audited: no fixtures, no bytecode, no `.env`/key/secret
files, no session/cookie store, no owner data, no recordings. The only media are
the launch page's own public marketing clips.

The local database still uses PostgreSQL trust authentication on `127.0.0.1`
only. The hardcoded development URL remains a development default; see the
blockers for the installation-specific credential work.

---

## 4. Immutable releases

The `v0.1.0-developer-preview` binary is untouched.

| Release | Tag | Status |
| --- | --- | --- |
| 0.1.0 Developer Preview | `v0.1.0-developer-preview` | kept |
| 0.2.0 Public Creator Beta | `v0.2.0-public-beta` | **withdrawn** (fresh-install startup race) |
| 0.2.1 Public Creator Beta | `v0.2.1-public-beta` | **current** |

| Field | Value |
| --- | --- |
| Artifact | `Clipdesk_0.2.1_aarch64.dmg` |
| Size | 298,920,431 bytes (285.1 MiB) |
| SHA-256 | `37be539f78dced4b38f3a362acd4d166b1f07db2f420db7a253126b5b31e6d13` |
| Bundle version | 0.2.1 (`CFBundleShortVersionString`) |
| Installed binary | `41c132fa401e99481925799560788f663a7bac368462f914ecb7045002521463` |
| Download | https://github.com/aneebiqbal/dare-engine/releases/download/v0.2.1-public-beta/Clipdesk_0.2.1_aarch64.dmg |
| Signing | Unsigned, not notarized — Developer Preview label and guidance |

The 0.2.0 release was withdrawn with a note pointing at 0.2.1; it was never
certified. v0.2.1 was published with a first asset, then finalized to the
certified build above (same code, corrected bundle version and filename) within
the hour; the landing page reads `web/releases/manifest.json` (version, size,
SHA-256, signing state) and the download was verified unauthenticated (HTTP
200). The installed app's own landing page links to the same URL
(`evidence/installed-landing.png`).

---

## 5. Fresh-install startup fix (P0)

A brand-new install failed at the application stage:

```
the service on port 3151 did not report a Clipdesk runtime identity
```

Root cause: the runtime-identity probe (`api_identity`) was a single shot. On a
new database uvicorn can own the listening socket a few seconds before it can
serve the first request, so the probe returned `None` and the launch aborted.
Reproduced on a clean `HOME`; measured the API only became reachable ~37 s after
launch while the probe gave up at ~27 s.

Fix (`desktop/src-tauri/src/lib.rs`): `wait_for_identity` retries the probe within
a bounded window. The same clean install then reached `ready` in ~42–45 s.

---

## 6. Daily discovery is retrieval-first

The scheduler admitted the daily pipeline through the heavy-inference resource
policy, so a laptop on battery or low memory produced **no recommendations at
all**. `golden_time.admit(..., lightweight=True)` is a new class that still
respects the operator's mode and the machine's class policy but does not demand
spare model memory. The scheduler uses it for `channel_daily.v2`; the heavy model
calls inside the run are deferred by the normal gate when resources are absent.

The unreviewed-script finish-first cap already exempts scheduled discovery
(P4+), so an unfinished video does not starve the feed. Regression tests:
`tests/unit/test_golden_time.py` (battery defers the heavy gate, allows the
lightweight one, and pause still wins).

The owner's 09:00 Asia/Karachi schedule is a per-channel setting and was not
changed.

---

## 7. Workshop reliability (regression protection)

`api/app/workshop.py` keeps `complete_text()` and the dangling-element gate, and
adds:

- `duplicate_id` — a repeated `id` makes `getElementById` ambiguous.
- `json_not_html` — a JSON wrapper is not a demonstration.
- `unreachable_outcome` — a result element the script never touches.
- `broken_timer` — a timer/countdown claim with no clock.

`tests/unit/test_workshop_gates.py` pins all of them (12 tests). The sandbox
restrictions are unchanged.

---

## 8. Preparation method

Readiness now names the method that applies. A browser demonstration is
required only for a browser-demonstrable concept; a concept that needs a real
tool, audio input or a physical experiment is prepared with a recording brief
instead of being forced into a browser page. `preparation_method` is exposed on
the pick payload and typed in the web client.

---

## 9. LongCat

The optional integration from Mission 029 is preserved: secure stored key,
connection test, `longcat_enabled` default off, task routing and an explicit
authorized fallback, usage bookkeeping, and no key ever returned. No API key was
available, so the UI reports an honest unconfigured state and no inference is
fabricated.

---

## 10. Certification

- Fresh install (isolated HOME): reaches `ready`; signup open; signup without
  invite succeeds.
- Startup certification on the consolidated artifact: **20/20 passed, median
  3.08 s, max 45.31 s** (`evidence/20-cycle-output.txt`,
  `evidence/20-cycle-results.json`). The first cold launch paid the reinstall
  Gatekeeper check plus a 27.8 s application stage under a concurrent package
  build; cycles 2–20 were 2.4–6.8 s. Installed binary
  `95ad4647cc84d266e3d9d708ac1868537cd80324b5535a75d3da933834fe9ca6`.
- Owner data preserved throughout.

---

## 11. Exact remaining blockers

1. **The final artifact is certified** (0.2.1, `37be539f…`); the landing page
   and the installed app both link to it. The cloud landing deploy is CI-gated.
2. **Installation-specific database credentials are not yet implemented.** The
   local engine still uses trust auth on loopback. A per-install password would
   require a Keychain or 0600 file plus an initdb change, and must not break the
   owner's existing database.
3. **The unattended scheduled edition fired but did not complete.** The
   scheduler created the report on time (evidence:
   `evidence/unattended-firing-report.txt`, `unattended-firing-watch.log`), but
   the pipeline stayed `waiting|await_context` for the whole 15-minute deadline
   and qualified 0 ideas (`evidence/unattended-edition-report.json`). The machine
   load was 22 from a concurrent package build, and the research worker defers a
   heavy run above the load limit. The scheduler gate is now retrieval-first, but
   the worker's per-job admission still defers the whole topic run; a true
   lightweight retrieval path that survives deferral was not built.
4. **The three previously blocked concepts were not all prepared.** The
   preparation method is now correct; generating and certifying each
   demonstration was not completed for every idea.
5. **Automatic factual verification, autonomous post-recording analysis and the
   full clean-user video export were not completed**; the existing pipelines are
   unchanged and no result is claimed.
6. **Intel macOS and notarization are not available**; no Developer ID
   credentials were present.

---

## 12. Integrity

Clipdesk remains MIT. No AGPL/GPL/SSPL/EPL/CDDL/CC-BY-NC source was copied. No
DMG is committed. The owner's database, channels, ideas, recordings and exports
were never deleted.
