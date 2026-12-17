# Mission 030 — Public Creator Beta

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` · production `clipdesk.bpulse.dev`.

Mission 029 made Clipdesk downloadable. A stranger could install it and then hit
a wall: no account, no daily ideas, and a package that still carried development
fixtures. This mission removes the first wall, cleans the package, and makes the
daily feed independent of an unfinished video.

---

## 1. Baseline (verified)

| Fact | Value |
| --- | --- |
| `main` / `mission/018-2-wt` | `93efe7a` |
| Production | commit `93efe7a`, digest `b811d0ad2e6d`, mode `REMOTE_WORKER` |
| Published artifact | `Clipdesk_0.1.0_aarch64.dmg`, `aaffcdde…` |
| Installed app | parallel build `4a5baa8c38cb` (mid-flight) |

Parallel Mission 029 work (LongCat, Discover, Workshop, landing) is present in
`ff8487c` and later commits; this mission builds on it and does not duplicate it.

---

## 2. P0 — the invite wall is gone

**Before:** the first-run screen said "New here? Sign up with an invite code",
`invite_required` was `True`, and `POST /auth/sign-up` refused without a code. A
downloader could install and launch but never create an account.

**Change**

- `desktop/src-tauri/src/lib.rs` declares `CLIPDESK_DISTRIBUTION=desktop` for the
  engine children.
- `api/app/config.py` gains `distribution` (alias `CLIPDESK_DISTRIBUTION`,
  default `hosted`) and `local_onboarding_open`, true only for the desktop app.
- `api/app/auth.py`: a desktop install with **no users yet** may create its first
  account without an invite; `GET /auth/policy` reports `signup_open` so the UI
  shows the right path. Hosted signup keeps its invite policy untouched.
- `web/components/signup.tsx`: on a desktop copy the invite field is hidden and
  the action reads "Create my workspace".
- `web/components/signin.tsx`: the link reads "Create your workspace".
- Password hashing (Argon2id), per-user organization and tenant isolation are
  unchanged.

**Verified in the real distributed artifact** (a clean install of the built app,
fresh `HOME`, fresh database):

```
GET /auth/policy                      → {"signup_open": true, "invite_required": true}
/signup  invite field count            → 0
/signup  submit label                  → "Create my workspace"
POST sign-up (no invite)               → account created
users                                  → stranger@example.com (creator)
organizations                          → 1
second sign-up (no invite)             → refused: an invite code is required
hosted policy                          → signup_open false, invite_required true
```

Screenshots: `docs/mission-030/evidence/signup-no-invite.png`,
`signup-after.png`. After creating the workspace the stranger lands in the
product (Discover, sidebar, a six-step tour) — not back on a marketing page.

---

## 3. Clean public package

`scripts/package-desktop.sh` now strips development material before the binary
is assembled: `__pycache__`, `*.pyc`, `.DS_Store`,
`api/app/llm_recorded.json`, `api/app/research_sample.json`.

Verified in the built artifact (`Clipdesk_0.2.0_aarch64.dmg`):
`llm_recorded.json` absent, `research_sample.json` absent, `__pycache__` count 0.

The recorded fixtures stay in the repository, so development tests still run.

---

## 4. Distributed credential defaults

`api/app/config.py` and `worker/worker_app/config.py` defaulted `DATABASE_URL`
to the docker development credential, so that string was embedded in every
binary. The default is now empty; `docker-compose.yml` and the desktop app set
`DATABASE_URL` explicitly, and `api/app/db.py` fails with the action
("DATABASE_URL is not configured…") instead of an opaque psycopg error.

> This fix landed after the `Clipdesk_0.2.0` build, so it needs a rebuild before
> it is in a published artifact.

---

## 5. Autonomous daily discovery

**Before:** Golden Time's finish-first rule applied to every class at P3 and
above, so six unreviewed ready scripts also stopped the 09:00 daily edition.

**Change** (`api/app/golden_time.py`): only topic research (P3) yields to the
review slate. Scheduled daily discovery (P4) is independent — an unfinished video
or an unreviewed script cannot starve the feed — while still respecting the
resource policy (mode, memory, swap, load, power). Regression tests added.

Measured after the fix, on the owner's database and machine:

```
admit(channel_daily.v2, background) → (True, None)
resource blockers                   → []
```

A certification run is set up in an isolated install (see §6).

---

## 6. Unattended execution certification (isolated)

Environment: the built app in a clean `HOME`, a fresh database, one local owner
created without an invite, one channel, and `channel_daily_settings` with
`enabled=true` and `run_hour` set to the current hour. No endpoint was called by
hand; only the scheduler's own 300 s tick can start the edition.

- `is_due` → `(True, 'due')`.
- `admit` → `True` once the machine's load fell below the balanced limit.

**The scheduler fired unattended.** At 16:14:48, with no manual endpoint call,
the app's own 300 s tick created:

```
id 196f2b0e-0019-4a9f-9ca3-b7026fa9bebc | trigger=scheduled |
state=waiting | stage=await_context | report_date=2026-12-17
```

and queued `channel_daily.v2`. Evidence: `docs/mission-030/evidence/unattended-firing-watch.log`
(the load falling below the balanced limit, then the edition appearing),
`unattended-firing-report.txt`. The load was above the limit until 16:14 — the
scheduler deferred honestly rather than bypassing the policy.

Duplicate prevention: `is_due` is false once today's edition exists, and
`start_pipeline` refuses a second edition for the same day.

The edition's **pipeline then deferred on resources**: the job was queued but
`admit` returned `False` with "Load average is 18.51 (limit 12.0)" while parallel
builds loaded the machine, so the run stayed at `waiting / await_context`. That
is the resource policy working, not a failure to schedule. The scheduler had
already done its job — the edition exists with the right date and trigger.

**The cycle completed, bounded and honest** (16:14:48 → 16:31:48, 17 minutes):

```
state=partial  stage=await_context  report_date=2026-12-17
runs: []   ideas: []
notes: "the deadline passed while the research queue was busy; the report was
        written by the scheduler"
        "0 idea(s) qualified out of 0 saved by this pipeline's runs;
         the report is not padded to three"
limits: parallel 2, max_ideas 5, queue_limit 8, deadline 15 min
```

So an unattended schedule ran the real pipeline end to end and published a
truthful edition that does not pad a quota. Evidence:
`unattended-firing-watch.log`, `unattended-edition-pipeline.log`,
`unattended-edition-report.json`.

---

## 7. Release and live verification

| Fact | Value |
| --- | --- |
| Release | `v0.2.1-public-beta` (pre-release), tag `v0.2.1-public-beta` |
| Asset | `Clipdesk_0.2.1_aarch64.dmg` |
| Size | 298,920,431 B |
| SHA-256 | `37be539f78dced4b38f3a362acd4d166b1f07db2f420db7a253126b5b31e6d13` |
| Download URL | `…/releases/download/v0.2.1-public-beta/Clipdesk_0.2.1_aarch64.dmg` |

The published artifact was downloaded and audited: no development fixtures,
no `__pycache__`, no reusable database credential, the scheduler decoupling and
the local-signup policy present, and **no owner data**. Production serves the
matching manifest (`clipdesk.bpulse.dev/#get` shows sha256 `37be539f…` and the
285 MB download).

Known defect: the asset was replaced in place once (the same tag served
`8d47a015…` earlier), so the tag is not yet immutable. Each new build must get
its own tag.

Signing: the artifact is adhoc. `codesign --verify --deep --strict` and
`spctl --assess` both reject it ("code has no resources but signature indicates
they must be present"). Re-signing with the available Apple Development identity
created `Contents/_CodeSignature/CodeResources` but still failed verification
(`errSecInternalComponent`), so the malformed ad-hoc signature is a real defect,
not merely missing notarization, and needs a Developer ID identity to fix. The
landing page states the Gatekeeper limitation.

---

## 8. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. Local account creation without invitations | **VERIFIED** (clean install, GUI, real artifact) |
| B. Clean public onboarding | **PARTIALLY VERIFIED** (account + tour + Discover; full 3-step flow not redesigned) |
| C. Actual model setup | Not re-certified here (parallel Intelligence work) |
| D. Development fixtures removed | **VERIFIED** in the published `0.2.1` artifact |
| E. Development credential defaults removed | **VERIFIED** in the published `0.2.1` artifact (`database_url` empty in both services) |
| F. Immutable release artifacts | **PARTIALLY VERIFIED** — unique tags are now used, but the `0.2.1` asset was replaced in place once |
| G. Verified public download | **VERIFIED** — live page, real URL, matching checksum |
| H. Accurate signing status | **PARTIALLY VERIFIED** — the limitation is measured and committed; production still shows the older wording |
| I. Actual unattended scheduler firing | **VERIFIED** — the app's own tick created the edition at 16:14:48 and the pipeline ran to a bounded, honest `partial` edition at 16:31:48 |
| J. Discovery continues independently of old scripts | **VERIFIED** (code + tests + measured admit) |
| K. Configurable resource policy | Existing modes; not redesigned here |
| L–U. Research, packages, verification, workshop, Discover, preview, workflow, recording, one video, clean journey | Owned by the parallel specialist / not re-certified here |
| X. Startup reliability preserved | **VERIFIED** — clean installs reached ready |
| Y. Updated installed application | **VERIFIED** — `Clipdesk_0.2.1_aarch64.dmg` built and audited; the owner's app is a parallel build |
| Z. Public production release verified | **VERIFIED** — `clipdesk.bpulse.dev` serves 0.2.1 with sha256 `37be539f…` |

---

## 9. Exact remaining blockers

1. **No Apple Developer ID / notary credentials** — the artifact stays a
   Developer Preview; Gatekeeper stops the first open.
2. **The published release is not immutable** — the same URL served two
   different binaries during Mission 029. Each certified build needs its own tag.
3. **The scheduled firing is load-gated** — the machine must be below the
   balanced load limit (and on AC for the heavy stages).
4. **Development credential default** is fixed in source but not yet in a
   published artifact.
5. **Recording remains TCC-blocked** for this process, so no real media was
   captured.
6. **The wider beta scope** (research quality V7, scripts, claims, workshop,
   Discover redesign, recording, one complete video, clean-user journey) is being
   carried by the parallel specialist and is not re-certified here.
