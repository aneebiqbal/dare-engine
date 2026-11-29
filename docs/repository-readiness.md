# Repository release readiness (Cycle 7)

Audit performed 2026-11-29 on branch `no-root-deploy`. Secrets are reported by
file/location only; values are never reproduced.

## Findings

| Check | Result |
| --- | --- |
| Live token patterns in tracked files (`ghp_`, `github_pat_`, `npg_`, `AKIA`, private keys) | **none** |
| `.env` tracked | no (only `.env.example`) |
| Remote URL containing a token | sanitized earlier; current `origin` is a plain HTTPS URL |
| Tracked file > 2 MB | `fixtures/gameplay_4min.mp4` (33 MB) |
| Internal Neon host in docs/scripts | placeholder patterns in `docs/SETUP_KEYS.md`; test helpers default to `.env` |
| Personal GitHub username in docs | `aneebiqbal/dare-engine` references in deployment docs |
| Test admin credentials | fixture-only emails/passwords under `tests/` |

## Guards added

- `tests/acceptance/helpers.py` now refuses write SQL and `TRUNCATE` against any
  managed Neon URL unless `CLIPDESK_ALLOW_PRODUCTION_DB=1` is explicitly set.
  Acceptance runs must target the isolated test database.

## Release blockers / owner actions

1. **Revoke the previously exposed GitHub token.** Removing it from the remote
   does not revoke it. The truncated reference remains in `PROGRESS.md`.
2. **`fixtures/gameplay_4min.mp4` is a watermarked third-party trailer** and is
   not licensed for public redistribution. It must be replaced with a synthetic
   or properly licensed fixture before any public release; clip tests should use
   the deterministic stand-in.
3. Public release requires owner approval, a license decision (MIT/Apache-2.0
   recommended, not applied) and a clean SBOM for bundled runtimes/models.
4. macOS installer is not yet built/signed; Windows is configuration-only until
   a real Windows runner exists.

## Not done

- Git history rewriting (requires explicit authorization).
- License change (requires owner approval).
- Publishing anything publicly.
