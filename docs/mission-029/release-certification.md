# Mission 029 — Public Developer Preview: release certification

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` · protected fork `fizza04/dare-engine`.

This report certifies the **publicly downloadable artifact** — the thing a
stranger actually gets — rather than the source tree. A parallel specialist owns
the LongCat provider, the landing page and the Discover/editorial work on the
same branch; this file covers distribution, clean installation and release
honesty, and does not duplicate those systems.

---

## 1. Identities (verified, not assumed)

| Fact | Value |
| --- | --- |
| Canonical `main` at start of this work | `bb6b915` (then advancing under parallel work) |
| Published release tag | `v0.1.0-developer-preview` (pre-release) |
| Published | 2026-12-16T22:08:50Z |
| Asset | `Clipdesk_0.1.0_aarch64.dmg` |
| Asset size | 301,469,561 B |
| Asset SHA-256 | `aaffcddea5ec230621abd2446462b8f716456acb39b1b363b92942769f5ab10d` |
| GitHub digest header | `sha256:aaffcdde…` (matches) |
| Repo release manifest | `web/releases/manifest.json` (same size and checksum) |
| Installed app (owner) | digest `db86dd13ada5` at the start of this work; a newer parallel build `4a5baa8c38cb` has since been installed |

**Release-integrity note.** The same download URL served a *different*
artifact earlier in this session (`301,472,628 B`, `663c08ee…`) and was replaced
in place with `301,469,561 B` / `aaffcdde…`. A public download URL that changes
under its own checksum is a real hazard: anyone who recorded the first hash can
no longer verify what they have. The manifest and the GitHub asset digest agree
*now*; a stable, immutable release tag per build is the correct fix.

### Download URL is real

```
https://github.com/aneebiqbal/dare-engine/releases/download/v0.1.0-developer-preview/Clipdesk_0.1.0_aarch64.dmg
```

Verified by downloading it: HTTP 200, 301,469,561 bytes, SHA-256 equal to the
published digest. The manifest's checksum is not invented.

---

## 2. Artifact audit (mounted, read-only)

Bundle: `Contents/Resources/{app,node,web-standalone,runtime-python.tar.gz,
runtime-postgres.tar.gz,runtime-ffmpeg.tar.gz}`.

| Checked | Result |
| --- | --- |
| Owner database / `postgres` data dir | **absent** |
| Owner recordings / `storage` / `exports` | **absent** |
| Owner identifiers (user, channel, idea ids, session) | **absent** |
| Owner e-mail / channel names / idea titles | **absent** |
| API keys (`sk-`, `ghp_`, `AKIA`) | **absent** |
| `.env`, `.p12`, `.mobileprovision`, `.pem`, `.key` | **absent** |
| GitHub credentials | **absent** |

The only `aneebiqbal` strings in the bundle are the public repository URL in the
landing page's own links.

### Findings that must be fixed or stated

1. **Recorded AI fixtures ship in the artifact.**
   `app/api/app/llm_recorded.json` (12 KB of canned card answers) and
   `app/api/app/research_sample.json` are bundled, along with every
   `__pycache__` directory. Nothing loads them in normal use, but a public
   artifact should not carry development fixtures.
2. **The default provider was `recorded`, pointing at a container path.**
   With no local model the app resolved
   `RecordedLLM("/app/app/llm_recorded.json")` — a path that does not exist in
   the bundle — so the first AI call died with `FileNotFoundError` instead of
   saying no model is configured. Reproduced against the published bundle.
   **Fixed** in `api/app/config.py`: the default is now `stub`, so an
   unconfigured install refuses honestly. Regression test added.
3. **Hardcoded credential in a shipped default.**
   `api/app/config.py` still ships
   `database_url = "postgresql://clipdesk:clipdesk@db:5432/clipdesk"`. The
   packaged app always overrides `DATABASE_URL`, so it is inert here, but it is
   a credential in a distributed default and should move to the container env.

---

## 3. Signing and Gatekeeper (measured)

```
Signature=adhoc
TeamIdentifier=not set
codesign --verify: code has no resources but signature indicates they must be present
spctl --assess --type execute: REJECTED (same reason), also rejected with a
  simulated download quarantine flag
```

The published app is **adhoc-signed and not notarized**. A fresh download will
be stopped by Gatekeeper. Available signing material on this machine is two
**Apple Development** certificates (`ifizzaiq@gmail.com`, `Robert Struthers`) —
development identities, not a **Developer ID Application** identity — and there
are **no notary credentials** (`xcrun notarytool history` → "Must provide
credentials").

So a Developer ID signature and notarization are **not available**. The artifact
must be labelled honestly and the first-open instruction must be a per-app
approval (right-click → Open, or remove the app's quarantine attribute) — never a
global Gatekeeper disable. The current manifest wording ("macOS asks you to
confirm the first open") understates this.

---

## 4. Clean installation (isolated, fresh data directory)

Method: the published DMG's app was copied to a clean path and launched with
`HOME=/tmp/cleanhome029-*`, so it built a brand-new data directory, database and
runtime extraction. Nothing from the owner's machine was reachable.

| Cycle | State | Total | workspace | database | application |
| --- | --- | --- | --- | --- | --- |
| 1 | ready | 28.45 s | 3.67 s | 6.78 s | 18.00 s |
| 2 | ready | 28.56 s | 3.68 s | 7.30 s | 17.58 s |
| 3 | ready | 27.95 s | 3.82 s | 6.77 s | 17.36 s |

**3/3 isolated first launches reached `ready`** on the artifact current at the
start of this work, and a fourth on the artifact current at the end
(`aaffcdde…`, 28.56 s). Evidence:
`docs/mission-029/evidence/clean-launches.jsonl`.

Two earlier attempts failed with "the service on port 31xx did not report a
Clipdesk runtime identity". Those runs were made while **leftover test
processes from previous launches were still holding ports**; after killing the
whole test process tree the failures did not recur. Recorded here so the
measurement is not mistaken for an artifact defect.

First-run route: `/` serves the public landing page; `/desktop` redirects a new
user to `/signin`. Screenshots: `clean-first-run.png` (landing),
`clean-first-run-desktop.png` (sign-in).

---

## 5. Public first-run blocker: an invite code is required

`api/app/config.py` ships `invite_required: bool = True`, and `POST
/auth/sign-up` refuses without a code. The first-run screen confirms it:
"New here? **Sign up with an invite code**".

A stranger who downloads the preview from the landing page **cannot create an
account**. The landing page does not mention an invite requirement, so the
download is a dead end for a new user. This is the single largest gap between
"downloadable" and "usable".

Owner decision required (either):
- turn off `invite_required` for the public preview, or
- keep it invite-only and state that on the landing page plus issue codes.

---

## 5b. Unattended scheduling: measured, and blocked by design

The 09:00 Asia/Karachi schedule is configured. The app's scheduler loop calls
`daily_pipeline.scan_due()` on a 300 s tick, gated by
`golden_time.admit("channel_daily.v2", {"priority": PRIORITY_BACKGROUND})`.

Measured on the owner's live database and machine:

```
mode: balanced
admit(channel_daily.v2, background): (False,
  '6 finished videos are waiting for your review; new research waits until you
   archive, approve or record.')
resource blockers: ['The computer is on battery power.']
unreviewed ready scripts: 6
```

So the scheduled pipeline **does not start**, for two independent, deliberate
reasons:

1. **Finish-first admission.** Six ideas have a ready script awaiting review
   (`unreviewed_script_slate` cap is 3). New research yields until the creator
   archives, approves or records them.
2. **Golden Time power gate.** The Mac is on battery; heavy background inference
   is deferred.

A near-future schedule was set up to try to catch a firing (the owner's own
settings were temporarily moved to the current hour, with the blocking manual
report marked cancelled, then restored). No scheduled edition was created,
consistent with the admission result above.

This is not claimed as unattended operation. Firing requires: the creator
clearing the waiting slate, and the Mac on AC power. Evidence for the restored
owner state: `run_hour=9`, the manual report back to `done`.

---

## 6. Production landing page is behind the release

`https://clipdesk.bpulse.dev/#get` renders
"macOS (Apple Silicon) · **Not published yet**" — no URL, no checksum.

Root cause found and fixed: `scripts/deploy-pm2.sh` excluded any path named
`releases` from rsync. Each item is synced with a trailing slash, so the
transfer root is the item itself (`web/`), and the unanchored pattern dropped
`web/releases/manifest.json` — the only copy of the download URL and checksum.
The server therefore rebuilt the standalone from a stale manifest.

Fix (`a44cac3`): the `releases` exclude is removed (there is no root-level
`releases` directory), and `scripts/build-web-standalone.sh` now copies
`releases/` into the standalone explicitly instead of relying on Next's file
tracing. Verified with an rsync dry run that `web/releases/manifest.json` is
now transferred.

**Verified live after the `a44cac3` deploy** (production commit `a44cac3`):
`https://clipdesk.bpulse.dev/#get` now renders

> macOS app 0.1.0 · DEVELOPER PREVIEW
> macOS (Apple Silicon) · macOS 13+, Apple Silicon (M1 and later) ·
> sha256 `aaffcddea5ec…5ab10d` · **Download · 288 MB**
> macOS (Intel) · NOT PUBLISHED YET

with the release URL present in the page. The signing note was then corrected
(`2c5e480`) from "macOS asks you to confirm the first open" to the measured
reality: adhoc, Gatekeeper stops the first open, right-click → Open approves it
once. Screenshot: `docs/mission-029/evidence/landing-production-downloads.png`.

---

## 7. Fixes made in this pass

| File | Change |
| --- | --- |
| `api/app/config.py` | Default `llm_provider` `recorded` → `stub` (honest offline refusal) |
| `tests/unit/test_execution.py` | Regression test: the default provider must not be a recorded fixture |
| `docs/mission-029/evidence/` | Downloaded-artifact hash, clean-launch measurements, screenshots |

---

## 8. Acceptance gates

| Gate | Classification |
| --- | --- |
| Real public landing download section | **VERIFIED** — live at `clipdesk.bpulse.dev/#get`, real URL, real checksum, real size |
| Actual downloadable certified artifact | **VERIFIED** — URL, size and SHA-256 all match |
| Clean artifact without private owner data | **VERIFIED** (with findings: dev fixtures, inert credential default) |
| Verified installation | **VERIFIED** — 3/3 isolated first launches |
| Accurate platform support | **VERIFIED** — Apple Silicon only; Intel listed as not published |
| Secure optional LongCat integration | Owned by the parallel specialist; not re-certified here |
| Beautiful Discover / redesigned preview | Owned by the parallel specialist |
| Public first-run usable | **FAILED** — invite code required |
| Signed / notarized | **EXTERNALLY BLOCKED** — no Developer ID, no notary credentials; the download note now states the real Gatekeeper limitation |
| Production page offers the real download | **FAILED** — stale deploy |

---

## 9. Exact remaining blockers and owner actions

1. **No Apple Developer ID certificate and no notary credentials.** Action:
   add a *Developer ID Application* identity and notary App Store Connect
   credentials, then rebuild and notarize; until then keep the honest label and
   the per-app first-open instruction.
2. **`invite_required` is on.** Action: decide public-signup vs invite-only and
   make the landing page match.
3. **Production landing deploy is behind the release.** Action: land the current
   `main` through the authorized CI → deploy workflow.
4. **Development fixtures and `__pycache__` ship in the artifact.** Action:
   exclude them from `desktop/runtime-dist` packaging.
5. **Hardcoded `clipdesk:clipdesk@db:5432` default.** Action: move to container
   env only.
6. **Screen Recording is TCC-blocked** for this process; no real recording,
   analysis, edit or export was exercised in the clean install.
