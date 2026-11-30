# Cycle 8 release package

All evidence below was produced by real execution on the stated machine on
2026-11-29. Nothing here is projected or fabricated.

> Superseded for desktop artifacts: see `docs/cycle-9-report.md`. The final
> self-contained bundle is **335,962,494 bytes** (320.4 MiB), sha256
> `31aa2d48aede9a902f86758178add190bda9f03778cb68e29c0de2c531d86bd7`.

## START HERE

- Product: Clipdesk / Dare Engine — local-first creator intelligence and clip
  engine (Next.js web + FastAPI API + Python worker + optional Tauri shell).
- Branch `no-root-deploy`. Latest Cycle-8 commit: see `docs/cycle-8-report.md`.
- Run the app locally without the desktop shell:

  ```sh
  make native-up        # isolated test stack
  # or the supported documented path in docs/START_HERE.md
  ```

- The packaged macOS app requires a bundled runtime that is **not finished**
  (see RELEASE BLOCKERS). Until then the `.dmg` is an internal engineering
  artifact, not an installable product.

## INSTALLATION

| Platform | Status |
| --- | --- |
| macOS (source/native) | works: `make native-up`, web on `:3203`/`:3100` |
| macOS `.dmg` | **unsigned**, requires Apple credentials; runtimes not bundled |
| Windows | **BLOCKED** — no runner available |

Native prerequisites are documented in `docs/START_HERE.md` and
`docs/desktop-app.md`. The Docker-free desktop runtime starts PostgreSQL, the
API, the worker and the web server as tracked children and stops them cleanly;
verified live (section DESKTOP RESULTS).

## ARCHITECTURE (one paragraph)

The Next.js frontend talks to a FastAPI API and a Python media worker over
local HTTP. Research runs are durable Postgres jobs with checkpoints; scripts
are immutable versions bound to content fingerprints; claim validation is
deterministic and stored with validator/version/timestamp provenance. Media
never enters the database. The Tauri shell owns only the local engine
lifecycle, screen capture and recording read-back, all confined to the
recordings directory.

## SECURITY RESULTS

Fixed this cycle:

- Tauri IPC confinement (lexical + canonical path containment, symlink escape
  rejection, validated capture device, loopback-only origin allowlist, real
  CSP). Verified from the packaged webview.
- Cross-creator idea isolation (carried from Cycle 7, retained) plus a new
  acceptance regression test proving another creator cannot read, list,
  regenerate or give feedback on someone else's idea while an admin can.
- Storage key containment (`storage.local_path`) used by studio/clips/pipeline.
- Production boot refuses default `SESSION_SECRET` / dev auth.
- Host bridges bind loopback by default, Host check, optional token.

Open / not certified: OAuth refresh-token revocation, account-deletion media
sweep completeness, SSRF DNS-rebinding pin, relay control API exposure,
symlink checks elsewhere, model download integrity. Details:
`docs/cycle-7-security-review.md` plus Cycle-8 notes in `docs/cycle-8-report.md`.

## DESKTOP RESULTS

| Check | Result |
| --- | --- |
| Rust ACL/unit tests | 3 passed |
| `tauri build` | success, aarch64 `.dmg` (2.94 MiB, unsigned) |
| Packaged webview IPC | own-file read OK; `/etc/passwd`, traversal, invalid device rejected |
| Standalone start | Postgres + API + worker + web; API `healthz ok`; 53 tables migrated |
| Standalone stop | 3 children + PostgreSQL stopped; no orphans |
| Bundled runtimes inside `.app` | **NOT DONE** |

## END-TO-END JOURNEY

Not completed end-to-end this cycle because the packaged app cannot yet start
without host interpreters. The backend journey components were exercised by the
acceptance suite (upload → detect → render → export → persistence).

## RESEARCH AND CLAIMS

- Quick/Daily/Deep share one pipeline; mode budgets are parameter-driven.
- Claim validation carries validator version, timestamp, script version and
  fingerprint; approvals invalidate on edit and on missing citations.
- New deterministic repair hints suggest attaching real evidence,
  creator-supplied classification, or editing the sentence — never a fabricated
  citation.

## VIDEO RENDERING

- Render path preserved and covered by acceptance (grammar/render/export tests
  pass after the storage fix).
- New: language-aware caption fonts; Urdu/Arabic use bundled Noto Naskh Arabic
  with RTL embedding; verified a real render with mixed Urdu/English captions.

## URDU RESULTS

- Glyph coverage implemented and font-resolved; one synthetic render verified.
- ASR quality: **NOT MEASURED** (no licensed Urdu sample available).
- Human glyph/shaping review: not performed.

## PERFORMANCE

No new controlled benchmark suite this cycle; Cycle 6 numbers remain the
reference (full brief 736 s → 433 s optimized). Acceptance runtime for the full
suite: ~33 minutes for 103 tests on this machine.

## ACCEPTANCE RESULTS

Definitive sweep (2026-11-29, current code): **101 passed, 3 skipped, 0 failed**
(15m51s). The skips are two optional Piper voice-over tests and the compose-only
container health check (not applicable to the native stack; sibling endpoint
health tests cover API/web/relay). Reproduce with `make native-accept` after
building the web with `NEXT_PUBLIC_DEV_AUTH=1`. History and root causes of the
earlier failing runs: `docs/cycle-8-report.md` §3.

## RELEASE BLOCKERS

1. Bundled CPython/Node/PostgreSQL inside the `.app` (packaging script).
2. Apple signing/notarisation credentials.
3. Windows runner.
4. Licensed Urdu speech samples.
5. Owner decisions: licence, public repo release, pricing activation.
6. Open medium security items above.

## RELEASE MANIFEST

| Artifact | Path | Size | sha256 |
| --- | --- | --- | --- |
| macOS dmg (unsigned) | `desktop/src-tauri/target/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` | 3,083,883 B | `2b457f9906ce3657a3a2332c9b0bd40df066a7adcd5f68fb1a5c078b5910ced9` |

Built from the Cycle-8 tree including the bundled-resource plumbing and all
security fixes. It remains unsigned and does **not** yet carry the vendored
runtimes, so it is an internal engineering artifact, not a public release.
No artifact is published.
